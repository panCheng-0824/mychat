package com.chatsystem.service;

import com.chatsystem.model.Message;
import com.chatsystem.model.RpcRequest;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;

/**
 * chat_agent MCP Streamable HTTP 客户端 —— 封装 JSON-RPC 2.0 流式请求，
 * 将 chat_agent 的逐块响应转发为 SSE 推送给前端，同时写入 Redis 缓冲区供断点续流。
 */
@Service
public class AgentRpcClient {

    private static final Logger log = LoggerFactory.getLogger(AgentRpcClient.class);

    @Value("${chat-agent.base-url:http://localhost:5001}")
    private String chatAgentBaseUrl;

    @Value("${chat-agent.read-timeout:120000}")
    private int readTimeout;

    @Value("${chat-agent.connect-timeout:5000}")
    private int connectTimeout;

    private static final int HEARTBEAT_INTERVAL_SEC = 30;
    private static final String RPC_METHOD = "group_chat";
    private static final String RPC_PATH = "/rpc";
    private static final String REQUEST_ID_PREFIX = "req_";

    private final ObjectMapper objectMapper = new ObjectMapper();
    private final RedisService redisService;
    private final MessageService messageService;
    private final SummaryService summaryService;

    private volatile RestClient restClient;

    public AgentRpcClient(RedisService redisService, MessageService messageService,
                          SummaryService summaryService) {
        this.redisService = redisService;
        this.messageService = messageService;
        this.summaryService = summaryService;
    }

    private RestClient getRestClient() {
        if (restClient == null) {
            synchronized (this) {
                if (restClient == null) {
                    log.info("初始化 AgentRpcClient: base_url={}, connect_timeout={}ms, read_timeout={}ms",
                            chatAgentBaseUrl, connectTimeout, readTimeout);
                    SimpleClientHttpRequestFactory requestFactory = new SimpleClientHttpRequestFactory();
                    requestFactory.setConnectTimeout(Duration.ofMillis(connectTimeout));
                    requestFactory.setReadTimeout(Duration.ofMillis(readTimeout));
                    requestFactory.setBufferRequestBody(true);
                    restClient = RestClient.builder()
                            .requestFactory(requestFactory)
                            .baseUrl(chatAgentBaseUrl)
                            .build();
                }
            }
        }
        return restClient;
    }

    /**
     * 向 chat_agent 发起流式 JSON-RPC 调用，将响应通过 SseEmitter 推给前端，
     * 同时写入 Redis 流式缓冲区供断点续流。
     *
     * @param context  上下文数据（由 ContextBuilder 组装）
     * @param emitter  SSE 发射器
     * @param messageId 消息 ID（用于断点续流和日志追踪）
     */
    public void streamRpcCall(Map<String, Object> context, SseEmitter emitter, String messageId) {
        String requestId = REQUEST_ID_PREFIX + UUID.randomUUID().toString().substring(0, 8);
        long startTime = System.currentTimeMillis();
        String threadId = context.get("thread_id") != null ? context.get("thread_id").toString() : "unknown";
        String traceId = MDC.get("traceId");

        // 从上下文中提取持久化所需字段
        String groupId = context.get("thread_id") != null ? context.get("thread_id").toString() : null;
        String sessionId = context.get("session_id") != null ? context.get("session_id").toString() : null;

        // 按 agent_name 累积流式内容
        java.util.Map<String, StringBuilder> agentContentAccumulator = new java.util.LinkedHashMap<>();

        log.info("[{}] 发起 RPC 调用: request_id={}, thread_id={}, messageId={}, method={}",
                traceId, requestId, threadId, messageId, RPC_METHOD);

        // 注入 traceId 到 context params（供 chat_agent 日志使用）
        context.put("_traceId", traceId);
        context.put("_messageId", messageId);

        RpcRequest rpcRequest = RpcRequest.builder()
                .jsonrpc("2.0")
                .method(RPC_METHOD)
                .params(context)
                .id(requestId)
                .build();

        // 心跳
        ScheduledExecutorService heartbeatExecutor = Executors.newSingleThreadScheduledExecutor(r -> {
            Thread t = new Thread(r, "sse-heartbeat-" + requestId);
            t.setDaemon(true);
            return t;
        });
        final AtomicLong lastDataTime = new AtomicLong(System.currentTimeMillis());

        ScheduledFuture<?> heartbeatFuture = heartbeatExecutor.scheduleAtFixedRate(() -> {
            try {
                long timeSinceLastData = System.currentTimeMillis() - lastDataTime.get();
                if (timeSinceLastData >= HEARTBEAT_INTERVAL_SEC * 1000L) {
                    emitter.send(SseEmitter.event().name("ping").data(""));
                    log.debug("[{}] 心跳 ping: request_id={}", traceId, requestId);
                }
            } catch (IOException e) {
                log.warn("[{}] 心跳发送失败: request_id={}, error={}", traceId, requestId, e.getMessage());
                heartbeatExecutor.shutdownNow();
            }
        }, HEARTBEAT_INTERVAL_SEC, HEARTBEAT_INTERVAL_SEC, TimeUnit.SECONDS);

        try {
            getRestClient().post()
                    .uri(RPC_PATH)
                    .contentType(MediaType.APPLICATION_JSON)
                    .header("X-Trace-Id", traceId)
                    .header("Accept", "application/x-ndjson")
                    .body(rpcRequest)
                    .exchange((clientRequest, clientResponse) -> {
                        log.info("[{}] RPC 连接已建立: request_id={}, http_status={}",
                                traceId, requestId, clientResponse.getStatusCode().value());

                        if (!clientResponse.getStatusCode().is2xxSuccessful()) {
                            String errorMsg = String.format("chat_agent 返回非 2xx 状态码: %d",
                                    clientResponse.getStatusCode().value());
                            log.error("[{}] RPC 调用失败: request_id={}, {}", traceId, requestId, errorMsg);
                            safeSendError(emitter, errorMsg, messageId);
                            redisService.setStreamStatus(messageId, "failed");
                            return null;
                        }

                        try (BufferedReader reader = new BufferedReader(
                                new InputStreamReader(clientResponse.getBody(), StandardCharsets.UTF_8))) {
                            String line;
                            int lineCount = 0;
                            while ((line = reader.readLine()) != null) {
                                if (line.trim().isEmpty()) continue;
                                lineCount++;
                                lastDataTime.set(System.currentTimeMillis());

                                try {
                                    processJsonlLine(line, emitter, requestId, lineCount, messageId,
                                            agentContentAccumulator, groupId, sessionId);
                                } catch (ClientDisconnectedException e) {
                                    log.info("[{}] 客户端已断开，停止流读取: messageId={}, lineCount={}",
                                            traceId, messageId, lineCount);
                                    break;
                                }
                            }
                            log.info("[{}] RPC 流式响应结束: messageId={}, total_lines={}",
                                    traceId, messageId, lineCount);

                            // 流结束后，将累积的 AI 消息持久化到数据库
                            persistAgentMessages(agentContentAccumulator, groupId, sessionId, traceId);
                        } catch (IOException e) {
                            log.error("[{}] 读取 RPC 响应流异常: messageId={}, error={}",
                                    traceId, messageId, e.getMessage(), e);
                            safeSendError(emitter, "读取 chat_agent 响应流异常: " + e.getMessage(), messageId);
                            redisService.setStreamStatus(messageId, "failed");
                        }

                        // 流式推送正常结束
                        redisService.setStreamStatus(messageId, "done");
                        safeSendDone(emitter, requestId);
                        return null;
                    });

        } catch (Exception e) {
            log.error("[{}] RPC 调用异常: messageId={}, error={}", traceId, messageId, e.getMessage(), e);
            safeSendError(emitter, "连接 chat_agent 失败: " + e.getMessage(), messageId);
            redisService.setStreamStatus(messageId, "failed");
        } finally {
            heartbeatFuture.cancel(false);
            heartbeatExecutor.shutdownNow();
            long elapsed = System.currentTimeMillis() - startTime;
            log.info("[{}] RPC 调用完成: messageId={}, 耗时 {}ms", traceId, messageId, elapsed);
        }
    }

    /**
     * 处理单行 JSONL 响应：推 SSE + 写 Redis 缓冲 + 累积并分段持久化 AI 消息
     *
     * <p>当收到 type=done 事件时，立即将该角色的本轮累积内容保存为一条独立消息，
     * 然后清空累加器。这样每个角色在多轮讨论中的每次发言都会成为独立的数据库记录，
     * 前端刷新后各轮消息不会合并在一起。
     */
    @SuppressWarnings("unchecked")
    private void processJsonlLine(String jsonLine, SseEmitter emitter, String requestId, int lineNumber,
                                   String messageId, java.util.Map<String, StringBuilder> accumulator,
                                   String groupId, String sessionId) {
        try {
            Map<String, Object> eventData = objectMapper.readValue(jsonLine, Map.class);
            String traceId = MDC.get("traceId");
            String eventType = eventData.getOrDefault("type", "unknown").toString();
            String agentName = eventData.getOrDefault("agent_name", "unknown").toString();

            log.debug("[{}] RPC 行 #{}: type={}, agent_name={}",
                    traceId, lineNumber, eventType, agentName);

            // 累积 AI 消息内容（chunk / tool_result 类型）
            if ("chunk".equals(eventType) || "tool_result".equals(eventType)) {
                Object contentObj = eventData.get("content");
                if (contentObj != null) {
                    accumulator.computeIfAbsent(agentName, k -> new StringBuilder())
                            .append(contentObj.toString());
                }
            }

            // type=done 时立即持久化该角色本轮消息，并清空累加器以便下一轮独立存储
            if ("done".equals(eventType) && agentName != null && !"unknown".equals(agentName)) {
                String accumulatedContent = accumulator.getOrDefault(agentName, new StringBuilder()).toString().trim();
                if (!accumulatedContent.isEmpty() && groupId != null) {
                    try {
                        Message aiMsg = new Message();
                        aiMsg.setGroupId(groupId);
                        aiMsg.setSessionId(sessionId != null ? sessionId : "");
                        aiMsg.setSenderType("AGENT");
                        aiMsg.setSenderName(agentName);
                        aiMsg.setContent(accumulatedContent);
                        // 使用 chat_agent 生成的消息 ID
                        String chatMsgId = eventData.getOrDefault("message_id", "").toString();
                        aiMsg.setChatMessageId(chatMsgId);
                        messageService.saveMessage(aiMsg);

                        // 同步写 Redis 群聊热数据
                        Map<String, Object> redisMsg = new java.util.LinkedHashMap<>();
                        redisMsg.put("sender_type", "AGENT");
                        redisMsg.put("sender_name", agentName);
                        redisMsg.put("content", accumulatedContent);
                        redisMsg.put("round", aiMsg.getRound());
                        redisMsg.put("created_at", aiMsg.getCreatedAt());
                        redisMsg.put("chat_message_id", chatMsgId);
                        redisService.appendGroupMessage(groupId, redisMsg);

                        log.info("[{}] AI 消息已持久化(done): agent={}, group_id={}, chat_message_id={}, 内容长度={}",
                                traceId, agentName, groupId, chatMsgId, accumulatedContent.length());
                    } catch (Exception e) {
                        log.error("[{}] AI 消息持久化失败(done): agent={}, error={}",
                                traceId, agentName, e.getMessage(), e);
                    }
                }
                // 清空该角色的累加器，下一轮 done 时生成独立消息
                accumulator.remove(agentName);
            }

            // ---- FP11：round_end 事件 → 持久化该角色 L1 轮次笔记 ----
            if ("round_end".equals(eventType) && groupId != null) {
                log.info("[{}] 收到 round_end 事件: has_agent_name={}, has_l1_notes={}, has_message_id={}",
                        traceId,
                        eventData.containsKey("agent_name"),
                        eventData.containsKey("l1_notes"),
                        eventData.containsKey("message_id"));
                try {
                    Object roundObj = eventData.get("round");
                    int round = roundObj instanceof Number ? ((Number) roundObj).intValue() : 0;
                    String l1AgentName = eventData.getOrDefault("agent_name", "unknown").toString();
                    String topic = eventData.getOrDefault("current_topic", "未命名话题").toString();
                    String chatMsgId = eventData.getOrDefault("message_id", "").toString();

                    Object l1NotesObj = eventData.get("l1_notes");
                    if (l1NotesObj != null && !chatMsgId.isEmpty()) {
                        String l1NotesJson = objectMapper.writeValueAsString(l1NotesObj);
                        summaryService.saveL1Notes(groupId, topic, round, l1AgentName, chatMsgId, l1NotesJson);
                        log.info("[{}] round_end 持久化完成: group_id={}, round={}, agent={}, chat_msg_id={}",
                                traceId, groupId, round, l1AgentName, chatMsgId);
                    } else {
                        log.warn("[{}] round_end 跳过持久化: l1NotesNull={}, chatMsgIdEmpty={}",
                                traceId, l1NotesObj == null, chatMsgId.isEmpty());
                    }
                } catch (Exception e) {
                    log.error("[{}] round_end 持久化异常: group_id={}, error={}",
                            traceId, groupId, e.getMessage(), e);
                }
            }

            // ---- FP11：summary 事件 → 持久化 L2 摘要 + L3 综述 ----
            if ("summary".equals(eventType) && groupId != null) {
                try {
                    // L2 话题摘要列表
                    Object l2Obj = eventData.get("l2_summaries");
                    if (l2Obj instanceof List) {
                        List<?> l2List = (List<?>) l2Obj;
                        for (Object item : l2List) {
                            if (item instanceof Map) {
                                @SuppressWarnings("unchecked")
                                Map<String, Object> l2Map = (Map<String, Object>) item;
                                String topic = l2Map.getOrDefault("topic", "未命名话题").toString();
                                String roundRange = l2Map.getOrDefault("round_range", "").toString();
                                String l2Json = objectMapper.writeValueAsString(l2Map);
                                summaryService.triggerL2Summary(groupId, topic, roundRange, l2Json);
                            }
                        }
                    }

                    // L3 全局综述
                    Object l3Obj = eventData.get("l3_overview");
                    if (l3Obj instanceof String && !((String) l3Obj).isEmpty()) {
                        summaryService.saveL3Overview(groupId, (String) l3Obj);
                    }

                    log.info("[{}] summary 持久化完成: group_id={}, l2_count={}, l3={}",
                            traceId, groupId,
                            (l2Obj instanceof List ? ((List<?>) l2Obj).size() : 0),
                            (l3Obj instanceof String && !((String) l3Obj).isEmpty() ? "已保存" : "跳过"));
                } catch (Exception e) {
                    log.error("[{}] summary 持久化失败: group_id={}, error={}",
                            traceId, groupId, e.getMessage(), e);
                }
            }

            // 注入 messageId 到事件
            eventData.put("message_id", messageId);

            SseEmitter.SseEventBuilder eventBuilder = SseEmitter.event()
                    .name("message")
                    .data(eventData, MediaType.APPLICATION_JSON);
            emitter.send(eventBuilder);

            // 写入 Redis 流式缓冲区（供 FP14 断点续流）
            redisService.appendStreamChunk(messageId, jsonLine);

        } catch (com.fasterxml.jackson.core.JsonProcessingException e) {
            log.warn("[{}] JSONL 解析失败: line={}, error={}", MDC.get("traceId"), lineNumber, e.getMessage());
            safeRawSend(emitter, jsonLine);
        } catch (IOException | IllegalStateException e) {
            log.debug("[{}] SSE 发送失败 (客户端断开): line={}", MDC.get("traceId"), lineNumber);
            throw new ClientDisconnectedException();
        }
    }

    // ================================================================
    // AI 消息持久化
    // ================================================================

    /**
     * 兜底持久化：流结束后将累加器中残留的内容（未收到 done 事件的内容）写入数据库。
     * 正常情况下所有 AI 消息已在收到 done 事件时分段持久化，此方法只在异常流程中生效。
     */
    private void persistAgentMessages(java.util.Map<String, StringBuilder> accumulator,
                                       String groupId, String sessionId, String traceId) {
        if (groupId == null || groupId.isEmpty()) {
            log.warn("[{}] 无法持久化 AI 消息: groupId 为空", traceId);
            return;
        }
        for (java.util.Map.Entry<String, StringBuilder> entry : accumulator.entrySet()) {
            String agentName = entry.getKey();
            String content = entry.getValue().toString().trim();
            if (content.isEmpty() || "unknown".equals(agentName)) {
                continue;
            }
            try {
                Message aiMsg = new Message();
                aiMsg.setGroupId(groupId);
                aiMsg.setSessionId(sessionId != null ? sessionId : "");
                aiMsg.setSenderType("AGENT");
                aiMsg.setSenderName(agentName);
                aiMsg.setContent(content);
                messageService.saveMessage(aiMsg);

                // 同步写 Redis 群聊热数据，确保下次 ContextBuilder 能查到这段 agent 回复
                java.util.Map<String, Object> redisMsg = new java.util.LinkedHashMap<>();
                redisMsg.put("sender_type", "AGENT");
                redisMsg.put("sender_name", agentName);
                redisMsg.put("content", content);
                redisMsg.put("round", aiMsg.getRound());
                redisMsg.put("created_at", aiMsg.getCreatedAt());
                redisService.appendGroupMessage(groupId, redisMsg);

                log.info("[{}] AI 消息已持久化: agent={}, group_id={}, db_id={}, content前20字={}",
                        traceId, agentName, groupId, aiMsg.getId(),
                        content.length() > 20 ? content.substring(0, 20) + "..." : content);
            } catch (Exception e) {
                log.error("[{}] AI 消息持久化失败: agent={}, group_id={}, error={}",
                        traceId, agentName, groupId, e.getMessage(), e);
            }
        }
    }

    // ================================================================
    // 安全发送方法
    // ================================================================

    private void safeSendError(SseEmitter emitter, String errorMsg, String messageId) {
        try {
            Map<String, String> errorData = new java.util.LinkedHashMap<>();
            errorData.put("error", errorMsg);
            errorData.put("message_id", messageId);
            emitter.send(SseEmitter.event().name("error").data(errorData, MediaType.APPLICATION_JSON));
            log.debug("[{}] 已发送 SSE error 事件: {}", MDC.get("traceId"), errorMsg);
        } catch (IOException e) {
            log.warn("[{}] SSE error 事件发送失败: {}", MDC.get("traceId"), e.getMessage());
        }
    }

    private void safeSendDone(SseEmitter emitter, String requestId) {
        try {
            Map<String, String> doneData = new java.util.LinkedHashMap<>();
            doneData.put("message", "流式推送结束");
            emitter.send(SseEmitter.event().name("done").data(doneData, MediaType.APPLICATION_JSON));
            emitter.complete();
            log.debug("[{}] 已发送 SSE done 事件: request_id={}", MDC.get("traceId"), requestId);
        } catch (IOException e) {
            log.warn("[{}] SSE done 事件发送失败: request_id={}", MDC.get("traceId"), e.getMessage());
        }
    }

    private void safeRawSend(SseEmitter emitter, String rawData) {
        try {
            emitter.send(SseEmitter.event().name("message").data(rawData, MediaType.APPLICATION_JSON));
        } catch (IOException ex) {
            log.warn("[{}] SSE 原始数据发送失败: {}", MDC.get("traceId"), ex.getMessage());
        }
    }

    /** 客户端断开时抛出的内部异常，用于终止 RPC 流读取 */
    private static class ClientDisconnectedException extends RuntimeException {
    }
}
