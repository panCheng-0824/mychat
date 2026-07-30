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
    private static final String RPC_METHOD_GROUP = "group_chat";
    private static final String RPC_METHOD_PRIVATE = "private_chat";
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
     * 向 chat_agent 发起流式 JSON-RPC 调用。
     *
     * <p>messageId 参数实际是 run_id / stream_id，用于断点续流与幂等；
     * 不要用它覆盖 Agent 输出的 agent_message_id。
     */
    public void streamRpcCall(Map<String, Object> context, SseEmitter emitter, String messageId) {
        String requestId = REQUEST_ID_PREFIX + UUID.randomUUID().toString().substring(0, 8);
        long startTime = System.currentTimeMillis();
        String threadId = context.get("thread_id") != null ? context.get("thread_id").toString() : "unknown";
        String traceId = MDC.get("traceId");
        String chatType = context.get("chat_type") != null ? context.get("chat_type").toString() : "group";
        // 按 chat_type 分流：私聊走 private_chat 快路径，群聊走 group_chat
        String rpcMethod = "private".equalsIgnoreCase(chatType) ? RPC_METHOD_PRIVATE : RPC_METHOD_GROUP;
        String runId = context.get("run_id") != null ? context.get("run_id").toString() : messageId;

        // 从上下文中提取持久化所需字段
        String groupId = context.get("thread_id") != null ? context.get("thread_id").toString() : null;
        String sessionId = context.get("session_id") != null ? context.get("session_id").toString() : null;
        Integer turnIndex = null;
        Object turnObj = context.get("turn_index");
        if (turnObj instanceof Number n) {
            turnIndex = n.intValue();
        } else if (turnObj != null) {
            try {
                turnIndex = Integer.parseInt(turnObj.toString());
            } catch (NumberFormatException ignored) {
                log.warn("[{}] turn_index 非法: {}", traceId, turnObj);
            }
        }

        // 按 agent_name 累积流式内容
        java.util.Map<String, StringBuilder> agentContentAccumulator = new java.util.LinkedHashMap<>();

        log.info("[{}] 发起 RPC 调用: request_id={}, thread_id={}, run_id={}, chat_type={}, method={}, sender_name={}, turn_index={}, avatar_drive={}",
                traceId, requestId, threadId, runId, chatType, rpcMethod,
                context.getOrDefault("sender_name", ""), turnIndex,
                context.getOrDefault("avatar_drive", false));

        // 注入 traceId / run_id 到 context params（供 chat_agent 日志与 checkpoint 使用）
        context.put("_traceId", traceId);
        context.put("_messageId", messageId);
        context.put("run_id", runId);
        context.put("chat_type", chatType);
        // avatar_drive：缺省 false，避免关舞台时仍注入 OAC
        Object driveObj = context.get("avatar_drive");
        boolean avatarDrive = driveObj instanceof Boolean b
                ? b
                : "true".equalsIgnoreCase(String.valueOf(driveObj));
        context.put("avatar_drive", avatarDrive);
        log.info("[{}] avatar_drive 归一化: {} → {}", traceId, driveObj, avatarDrive);

        RpcRequest rpcRequest = RpcRequest.builder()
                .jsonrpc("2.0")
                .method(rpcMethod)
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
            } catch (Exception e) {
                log.info("[{}] 心跳发送失败（连接可能已关闭）: request_id={}, error={}",
                        traceId, requestId, e.getMessage());
                heartbeatExecutor.shutdownNow();
            }
        }, HEARTBEAT_INTERVAL_SEC, HEARTBEAT_INTERVAL_SEC, TimeUnit.SECONDS);

        final Integer resolvedTurnIndex = turnIndex;
        // 客户端断开后禁止再 send/complete，避免 IllegalStateException 噪音并把 run 误标 failed
        final java.util.concurrent.atomic.AtomicBoolean clientGone =
                new java.util.concurrent.atomic.AtomicBoolean(false);
        try {
            getRestClient().post()
                    .uri(RPC_PATH)
                    .contentType(MediaType.APPLICATION_JSON)
                    .header("X-Trace-Id", traceId)
                    .header("Accept", "application/x-ndjson")
                    .body(rpcRequest)
                    .exchange((clientRequest, clientResponse) -> {
                        log.info("[{}] RPC 连接已建立: request_id={}, run_id={}, http_status={}",
                                traceId, requestId, runId, clientResponse.getStatusCode().value());

                        if (!clientResponse.getStatusCode().is2xxSuccessful()) {
                            String errorMsg = String.format("chat_agent 返回非 2xx 状态码: %d",
                                    clientResponse.getStatusCode().value());
                            log.error("[{}] RPC 调用失败: request_id={}, {}", traceId, requestId, errorMsg);
                            safeSendError(emitter, errorMsg, messageId);
                            redisService.setStreamStatus(messageId, "failed");
                            redisService.updateChatRunField(runId, "status", "failed");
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
                                            agentContentAccumulator, groupId, sessionId, resolvedTurnIndex);
                                } catch (ClientDisconnectedException e) {
                                    clientGone.set(true);
                                    log.info("[{}] 客户端已断开，停止流读取: run_id={}, lineCount={}",
                                            traceId, runId, lineCount);
                                    break;
                                }
                            }
                            log.info("[{}] RPC 流式响应结束: run_id={}, total_lines={}, client_gone={}",
                                    traceId, runId, lineCount, clientGone.get());

                            // 流结束后，将累积的 AI 消息持久化到数据库（即使客户端断开也要落库）
                            persistAgentMessages(agentContentAccumulator, groupId, sessionId, traceId, resolvedTurnIndex);
                        } catch (IOException e) {
                            log.error("[{}] 读取 RPC 响应流异常: run_id={}, error={}",
                                    traceId, runId, e.getMessage(), e);
                            if (!clientGone.get()) {
                                safeSendError(emitter, "读取 chat_agent 响应流异常: " + e.getMessage(), messageId);
                                redisService.setStreamStatus(messageId, "failed");
                                redisService.updateChatRunField(runId, "status", "failed");
                            }
                            return null;
                        }

                        // 正常结束（含客户端中途断开）：标记 done；断开时不再向 emitter 写
                        redisService.setStreamStatus(messageId, "done");
                        redisService.updateChatRunField(runId, "status", "done");
                        if (clientGone.get()) {
                            safeCompleteQuietly(emitter, requestId);
                        } else {
                            safeSendDone(emitter, requestId);
                        }
                        return null;
                    });

        } catch (Exception e) {
            // 客户端断开引发的 IllegalStateException / broken pipe：降级为 INFO，不标 failed
            if (clientGone.get() || isEmitterClosedError(e)) {
                log.info("[{}] RPC 结束时 emitter 已关闭（多为客户端断开）: run_id={}, error={}",
                        traceId, runId, e.getMessage());
                redisService.setStreamStatus(messageId, "done");
                redisService.updateChatRunField(runId, "status", "done");
                safeCompleteQuietly(emitter, requestId);
            } else {
                log.error("[{}] RPC 调用异常: run_id={}, error={}", traceId, runId, e.getMessage(), e);
                safeSendError(emitter, "连接 chat_agent 失败: " + e.getMessage(), messageId);
                redisService.setStreamStatus(messageId, "failed");
                redisService.updateChatRunField(runId, "status", "failed");
            }
        } finally {
            heartbeatFuture.cancel(false);
            heartbeatExecutor.shutdownNow();
            long elapsed = System.currentTimeMillis() - startTime;
            log.info("[{}] RPC 调用完成: run_id={}, chat_type={}, 耗时 {}ms",
                    traceId, runId, chatType, elapsed);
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
                                   String groupId, String sessionId, Integer turnIndex) {
        try {
            Map<String, Object> eventData = objectMapper.readValue(jsonLine, Map.class);
            String traceId = MDC.get("traceId");
            String eventType = eventData.getOrDefault("type", "unknown").toString();
            String agentName = eventData.getOrDefault("agent_name", "unknown").toString();

            log.debug("[{}] RPC 行 #{}: type={}, agent_name={}",
                    traceId, lineNumber, eventType, agentName);

            // ★ TRACE-DEBUG: chunk 事件打印 content
            if ("chunk".equals(eventType)) {
                Object cObj = eventData.get("content");
                Object csObj = eventData.get("chunk_seq");
                log.info("[TRACE-CHUNK] JAVA-RECV #{} | type=chunk | agent={} | chunk_seq={} | content={}",
                        lineNumber, agentName, csObj,
                        cObj != null ? "\"" + cObj.toString() + "\"" : "null");
            }

            // 累积 AI 消息内容：仅 chunk / sync_reply 进入正文
            // tool_result / web_sources / memory_refs 等增强元数据不入库，避免污染气泡
            if ("chunk".equals(eventType)) {
                Object contentObj = eventData.get("content");
                if (contentObj != null) {
                    accumulator.computeIfAbsent(agentName, k -> new StringBuilder())
                            .append(contentObj.toString());
                }
            } else if ("tool_call".equals(eventType)
                    || "tool_result".equals(eventType)
                    || "web_sources".equals(eventType)
                    || "memory_refs".equals(eventType)
                    || "scrape_job".equals(eventType)
                    || "process".equals(eventType)) {
                log.info("[{}] 增强事件透传: type={}, agent={}, keys={}",
                        traceId, eventType, agentName, eventData.keySet());
            }

            // LiteAvatar 同步模式：TTS 完成后一次性出字
            if ("sync_reply".equals(eventType) && agentName != null && !"unknown".equals(agentName)) {
                String syncContent = eventData.getOrDefault("content", "").toString().trim();
                if (!syncContent.isEmpty()) {
                    accumulator.put(agentName, new StringBuilder(syncContent));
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
                        // 同一用户 turn 内的 AI 回复共享 turn_index，避免 round 自增漂移
                        if (turnIndex != null && turnIndex > 0) {
                            aiMsg.setRound(turnIndex);
                        }
                        // 使用 chat_agent 生成的消息 ID（agent_message_id）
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

                        log.info("[{}] AI 消息已持久化(done): agent={}, group_id={}, agent_message_id={}, turn={}, db_id={}, 内容长度={}",
                                traceId, agentName, groupId, chatMsgId, aiMsg.getRound(), aiMsg.getId(),
                                accumulatedContent.length());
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

            // ---- FP11：summary 事件 → 持久化 L2 摘要 + L3 综述（失败不影响主回复） ----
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
                                try {
                                    String l2Json = objectMapper.writeValueAsString(l2Map);
                                    summaryService.triggerL2Summary(groupId, topic, roundRange, l2Json);
                                } catch (Exception l2Ex) {
                                    log.error("[{}] 单条 L2 持久化失败（继续）: topic={}, error={}",
                                            traceId, topic, l2Ex.getMessage());
                                }
                            }
                        }
                    }

                    // L3 全局综述
                    Object l3Obj = eventData.get("l3_overview");
                    if (l3Obj instanceof String && !((String) l3Obj).isEmpty()) {
                        try {
                            summaryService.saveL3Overview(groupId, (String) l3Obj);
                        } catch (Exception l3Ex) {
                            log.error("[{}] L3 持久化失败（不影响主回复）: error={}",
                                    traceId, l3Ex.getMessage());
                        }
                    }

                    log.info("[{}] summary 持久化完成: group_id={}, l2_count={}, l3={}",
                            traceId, groupId,
                            (l2Obj instanceof List ? ((List<?>) l2Obj).size() : 0),
                            (l3Obj instanceof String && !((String) l3Obj).isEmpty() ? "已保存" : "跳过"));
                } catch (Exception e) {
                    log.error("[{}] summary 持久化失败（不影响主回复）: group_id={}, error={}",
                            traceId, groupId, e.getMessage(), e);
                }
            }

            // sync_reply 的 PCM：浏览器主播音路径尽量保留，便于音画分离时直接播；
            // 过大仍剥离，前端改走 /api/voice/tts，避免 SSE Broken pipe。
            if ("sync_reply".equals(eventType)) {
                Object audio = eventData.get("audio_base64");
                if (audio != null) {
                    int audioLen = audio.toString().length();
                    boolean browserPlayback = Boolean.TRUE.equals(eventData.get("browser_playback"))
                            || Boolean.TRUE.equals(eventData.get("playback_fallback"));
                    // 约 3MB Base64，覆盖常见回复；超长再剥离
                    int maxKeepChars = browserPlayback ? 3_000_000 : 0;
                    if (!browserPlayback || audioLen > maxKeepChars) {
                        eventData.remove("audio_base64");
                        eventData.put("audio_omitted", true);
                        eventData.put("audio_omitted_chars", audioLen);
                        log.info("[{}] sync_reply 已剥离 audio_base64（{} 字符, browser_playback={}）",
                                traceId, audioLen, browserPlayback);
                    } else {
                        log.info("[{}] sync_reply 保留 audio_base64 供浏览器播音（{} 字符）",
                                traceId, audioLen);
                    }
                }
            }

            // 保留 Agent 的 agent_message_id；另注入 stream/run id，避免互相覆盖导致 L1 关联断裂
            Object agentMessageId = eventData.get("message_id");
            eventData.put("stream_message_id", messageId);
            eventData.put("run_id", messageId);
            if (agentMessageId != null && !agentMessageId.toString().isBlank()) {
                eventData.put("agent_message_id", agentMessageId.toString());
                // 前端历史逻辑读 message_id；对 done/round_end 保留 agent id，其余用 stream id 做续流标记
                if (!"done".equals(eventType) && !"round_end".equals(eventType) && !"sync_reply".equals(eventType)) {
                    eventData.put("message_id", messageId);
                }
            } else {
                eventData.put("message_id", messageId);
            }

            SseEmitter.SseEventBuilder eventBuilder = SseEmitter.event()
                    .name("message")
                    .data(eventData, MediaType.APPLICATION_JSON);
            emitter.send(eventBuilder);

            // 写入 Redis 流式缓冲区（供 FP14 断点续流）——存增强后的事件（无大音频）
            try {
                redisService.appendStreamChunk(messageId, objectMapper.writeValueAsString(eventData));
            } catch (Exception e) {
                redisService.appendStreamChunk(messageId, jsonLine);
            }

        } catch (com.fasterxml.jackson.core.JsonProcessingException e) {
            log.warn("[{}] JSONL 解析失败: line={}, error={}", MDC.get("traceId"), lineNumber, e.getMessage());
            safeRawSend(emitter, jsonLine);
        } catch (IOException | IllegalStateException e) {
            log.info("[{}] SSE 发送失败 (客户端断开): line={}, error={}",
                    MDC.get("traceId"), lineNumber, e.getMessage());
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
                                       String groupId, String sessionId, String traceId,
                                       Integer turnIndex) {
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
                if (turnIndex != null && turnIndex > 0) {
                    aiMsg.setRound(turnIndex);
                }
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
            // 写入 ChatRun.error，供 recover / 前端重试读取
            try {
                redisService.updateChatRunField(messageId, "status", "failed");
                redisService.updateChatRunField(messageId, "error", errorMsg != null ? errorMsg : "unknown");
            } catch (Exception ignored) {
                log.warn("[{}] 写入 ChatRun 失败信息异常: run_id={}", MDC.get("traceId"), messageId);
            }
            Map<String, Object> errorData = new java.util.LinkedHashMap<>();
            errorData.put("error", errorMsg);
            errorData.put("message_id", messageId);
            errorData.put("run_id", messageId);
            errorData.put("retryable", true);
            emitter.send(SseEmitter.event().name("error").data(errorData, MediaType.APPLICATION_JSON));
            log.warn("[{}] 已发送 SSE error 事件: run_id={}, error={}",
                    MDC.get("traceId"), messageId, errorMsg);
        } catch (Exception e) {
            // IllegalStateException: emitter 已 complete；IOException: broken pipe
            log.info("[{}] SSE error 事件发送跳过（连接已关闭）: {}", MDC.get("traceId"), e.getMessage());
        }
    }

    private void safeSendDone(SseEmitter emitter, String requestId) {
        try {
            Map<String, String> doneData = new java.util.LinkedHashMap<>();
            doneData.put("message", "流式推送结束");
            doneData.put("request_id", requestId);
            emitter.send(SseEmitter.event().name("done").data(doneData, MediaType.APPLICATION_JSON));
            emitter.complete();
            log.debug("[{}] 已发送 SSE done 事件: request_id={}", MDC.get("traceId"), requestId);
        } catch (Exception e) {
            log.info("[{}] SSE done 发送跳过（连接已关闭）: request_id={}, error={}",
                    MDC.get("traceId"), requestId, e.getMessage());
            safeCompleteQuietly(emitter, requestId);
        }
    }

    /** 客户端已断开：只 complete，不再 send */
    private void safeCompleteQuietly(SseEmitter emitter, String requestId) {
        try {
            emitter.complete();
            log.debug("[{}] SSE emitter 静默 complete: request_id={}", MDC.get("traceId"), requestId);
        } catch (Exception e) {
            log.debug("[{}] SSE emitter complete 忽略: request_id={}, error={}",
                    MDC.get("traceId"), requestId, e.getMessage());
        }
    }

    private static boolean isEmitterClosedError(Throwable e) {
        for (Throwable t = e; t != null; t = t.getCause()) {
            String msg = t.getMessage() != null ? t.getMessage() : "";
            if (t instanceof IllegalStateException && msg.contains("already completed")) {
                return true;
            }
            if (msg.contains("Broken pipe") || msg.contains("disconnected client")
                    || msg.contains("AsyncRequestNotUsable")) {
                return true;
            }
        }
        return false;
    }

    private void safeRawSend(SseEmitter emitter, String rawData) {
        try {
            // ★ TRACE-DEBUG: 如果是 chunk 事件，打印发送给前端的 content
            if (rawData.contains("\"type\":\"chunk\"")) {
                log.info("[TRACE-CHUNK] JAVA-SEND | rawData={}", rawData.substring(0, Math.min(rawData.length(), 200)));
            }
            emitter.send(SseEmitter.event().name("message").data(rawData, MediaType.APPLICATION_JSON));
        } catch (Exception ex) {
            log.info("[{}] SSE 原始数据发送跳过（连接已关闭）: {}", MDC.get("traceId"), ex.getMessage());
        }
    }

    /** 客户端断开时抛出的内部异常，用于终止 RPC 流读取 */
    private static class ClientDisconnectedException extends RuntimeException {
    }
}
