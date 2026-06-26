package com.chatsystem.controller;

import com.chatsystem.model.Agent;
import com.chatsystem.model.ApiResponse;
import com.chatsystem.model.Group;
import com.chatsystem.model.Message;
import com.chatsystem.service.AgentRpcClient;
import com.chatsystem.service.ContextBuilder;
import com.chatsystem.service.GroupService;
import com.chatsystem.service.MessageService;
import com.chatsystem.service.RedisService;
import com.chatsystem.service.SummaryService;
import com.chatsystem.repository.SummaryRepository;
import com.chatsystem.service.PersonaResolverService;
import com.chatsystem.model.Summary;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.io.IOException;
import java.util.*;
import java.util.concurrent.CompletableFuture;

/**
 * 群聊 REST API 控制器（架构修正版）
 *
 * <p>新增能力：
 * <ul>
 *   <li>消息同步写 Redis 热数据</li>
 *   <li>SSE 端点返回 X-Message-Id 供断点续流</li>
 *   <li>上下文组装支持私聊加载（mention_target → 私聊上下文）</li>
 *   <li>GET stream/recover 断点续流端点</li>
 * </ul>
 */
@RestController
@RequestMapping("/api/groups")
public class GroupController {

    private static final Logger log = LoggerFactory.getLogger(GroupController.class);
    private static final long SSE_TIMEOUT_MS = 300_000L;  // 5分钟，多轮讨论需要较长时间
    private static final int DEFAULT_WINDOW_K = 10;

    private final GroupService groupService;
    private final MessageService messageService;
    private final ContextBuilder contextBuilder;
    private final AgentRpcClient agentRpcClient;
    private final PersonaResolverService personaResolver;
    private final RedisService redisService;
    private final SummaryRepository summaryRepository;
    private final com.fasterxml.jackson.databind.ObjectMapper objectMapper = new com.fasterxml.jackson.databind.ObjectMapper();

    public GroupController(GroupService groupService, MessageService messageService,
                           ContextBuilder contextBuilder, AgentRpcClient agentRpcClient,
                           PersonaResolverService personaResolver, RedisService redisService,
                           SummaryRepository summaryRepository) {
        this.groupService = groupService;
        this.messageService = messageService;
        this.contextBuilder = contextBuilder;
        this.agentRpcClient = agentRpcClient;
        this.personaResolver = personaResolver;
        this.redisService = redisService;
        this.summaryRepository = summaryRepository;
    }

    // ============================================================
    // 群聊 CRUD（不变）
    // ============================================================

    @PostMapping
    public ApiResponse<Group> createGroup(@RequestBody Map<String, Object> body) {
        log.info("POST /api/groups - 创建群聊");
        Group group = new Group();
        group.setSessionId(getString(body, "session_id"));
        group.setName(getString(body, "name"));
        group.setTopic(getString(body, "topic"));
        group.setScenario(getString(body, "scenario"));
        // FP17：读取群聊配置参数
        group.setMaxParallelResponders(getInt(body, "max_parallel_responders", 3));
        group.setHistoryMessageLimit(getInt(body, "history_message_limit", 10));
        List<Long> memberIds = getLongList(body, "member_ids");
        Group created = groupService.createGroup(group, memberIds);
        // 自动同步群档案到 Redis
        try {
            groupService.syncGroupProfileToRedis(created.getGroupId());
        } catch (Exception e) {
            log.warn("群聊创建后同步档案到 Redis 失败: groupId={}, error={}", created.getGroupId(), e.getMessage());
        }
        return ApiResponse.success("群聊创建成功", created);
    }

    @GetMapping
    public ApiResponse<List<Group>> getAllGroups(
            @RequestParam(value = "session_id", required = false) String sessionId) {
        List<Group> groups = groupService.getAllGroups(sessionId);
        return ApiResponse.success(groups);
    }

    @PostMapping("/{id}/members")
    public ApiResponse<Map<String, Object>> addMembers(@PathVariable String id, @RequestBody Map<String, Object> body) {
        List<Long> agentIds = getLongList(body, "agent_ids");
        int addedCount = groupService.addMembers(id, agentIds);
        // 自动同步群档案
        try { groupService.syncGroupProfileToRedis(id); }
        catch (Exception e) { log.warn("添加成员后同步档案失败: groupId={}", id, e.getMessage()); }
        return ApiResponse.success(Map.of("group_id", id, "added_count", addedCount));
    }

    @GetMapping("/{id}/members")
    public ApiResponse<List<Agent>> getMembers(@PathVariable String id) {
        return ApiResponse.success(groupService.getMembers(id));
    }

    @DeleteMapping("/{id}/members/{agentId}")
    public ApiResponse<Void> removeMember(@PathVariable String id, @PathVariable Long agentId) {
        groupService.removeMember(id, agentId);
        // 自动同步群档案
        try { groupService.syncGroupProfileToRedis(id); }
        catch (Exception e) { log.warn("移除成员后同步档案失败: groupId={}", id, e.getMessage()); }
        return ApiResponse.success(null);
    }

    @DeleteMapping("/{id}")
    public ApiResponse<Void> deleteGroup(@PathVariable String id) {
        groupService.deleteGroup(id);
        return ApiResponse.success(null);
    }

    @DeleteMapping("/{groupId}/messages/{messageId}")
    public ApiResponse<Void> deleteMessage(@PathVariable String groupId, @PathVariable Long messageId) {
        messageService.deleteMessage(messageId);
        return ApiResponse.success(null);
    }

    @DeleteMapping("/{groupId}/messages")
    public ApiResponse<Void> clearMessages(@PathVariable String groupId) {
        messageService.clearMessages(groupId);
        redisService.clearGroupMessages(groupId);
        summaryRepository.deleteByGroupId(groupId);  // FP11：清除总结
        return ApiResponse.success("会话内容已清除", null);
    }

    /**
     * 查询该群聊所有 L1 总结（按 chat_message_id 索引）
     */
    @GetMapping("/{groupId}/summaries")
    public ApiResponse<Map<String, Map<String, Object>>> getRoundSummaries(@PathVariable String groupId) {
        List<Summary> summaries = summaryRepository.findByGroupIdAndLevel(groupId, 1);
        Map<String, Map<String, Object>> result = new LinkedHashMap<>();
        for (Summary s : summaries) {
            try {
                if (s.getChatMessageId() != null && !s.getChatMessageId().isEmpty()) {
                    Map<String, Object> data = objectMapper.readValue(
                            s.getSummaryJson(),
                            new com.fasterxml.jackson.core.type.TypeReference<Map<String, Object>>() {}
                    );
                    data.put("chat_message_id", s.getChatMessageId());
                    data.put("agent_name", s.getAgentName() != null ? s.getAgentName() : "");
                    result.put(s.getChatMessageId(), data);
                }
            } catch (Exception e) {
                log.warn("解析 L1 笔记失败: group_id={}, chat_message_id={}", groupId, s.getChatMessageId());
            }
        }
        return ApiResponse.success(result);
    }

    /**
     * 查询指定消息的 L1 总结
     */
    @GetMapping("/{groupId}/summaries/{chatMessageId}")
    public ApiResponse<Map<String, Object>> getMessageSummary(
            @PathVariable String groupId,
            @PathVariable String chatMessageId) {
        List<Summary> allL1 = summaryRepository.findByGroupIdAndLevel(groupId, 1);
        Summary found = null;
        for (Summary s : allL1) {
            if (chatMessageId.equals(s.getChatMessageId())) {
                found = s;
                break;
            }
        }
        if (found == null) {
            return ApiResponse.success("暂无总结", null);
        }
        try {
            Map<String, Object> data = objectMapper.readValue(
                    found.getSummaryJson(),
                    new com.fasterxml.jackson.core.type.TypeReference<Map<String, Object>>() {}
            );
            return ApiResponse.success(data);
        } catch (Exception e) {
            log.error("解析 L1 笔记 JSON 失败: group_id={}, chat_message_id={}, error={}",
                    groupId, chatMessageId, e.getMessage());
            return ApiResponse.error(400, "总结数据解析失败");
        }
    }

    @PutMapping("/{id}")
    public ApiResponse<Group> updateGroup(@PathVariable String id, @RequestBody Map<String, Object> body) {
        Group updated = groupService.updateGroup(id,
                getString(body, "name"), getString(body, "topic"), getString(body, "scenario"),
                getInt(body, "max_parallel_responders", null),
                getInt(body, "history_message_limit", null));
        // 自动同步群档案
        try { groupService.syncGroupProfileToRedis(id); }
        catch (Exception e) { log.warn("更新群聊后同步档案失败: groupId={}", id, e.getMessage()); }
        return ApiResponse.success("群聊更新成功", updated);
    }

    // ============================================================
    // 群档案同步（供智能体查询群基础素材）
    // ============================================================

    /**
     * 手动触发群档案同步到 Redis
     */
    @PostMapping("/{id}/sync-profile")
    public ApiResponse<Map<String, Object>> syncProfile(@PathVariable String id) {
        log.info("POST /api/groups/{}/sync-profile - 手动同步群档案", id);
        groupService.syncGroupProfileToRedis(id);
        Map<String, Object> profile = groupService.buildGroupProfile(id);
        return ApiResponse.success("群档案已同步到 Redis", Map.of(
                "group_id", id,
                "member_count", profile.get("members") instanceof List<?> m ? m.size() : 0,
                "synced_at", profile.get("synced_at")
        ));
    }

    /**
     * 查询群档案（Redis 优先，降级 DB）
     */
    @GetMapping("/{id}/profile")
    public ApiResponse<Map<String, Object>> getProfile(@PathVariable String id) {
        log.info("GET /api/groups/{}/profile - 查询群档案", id);
        Map<String, Object> profile = redisService.getGroupProfile(id);
        if (profile == null) {
            log.info("群档案 Redis 未命中，从 DB 组装: groupId={}", id);
            profile = groupService.buildGroupProfile(id);
        }
        return ApiResponse.success(profile);
    }

    // ============================================================
    // 消息发送（增强：写 Redis + 生成 messageId）
    // ============================================================

    @PostMapping("/{id}/message")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public ApiResponse<Map<String, Object>> sendMessage(
            @PathVariable String id, @RequestBody Map<String, Object> body) {
        String traceId = MDC.get("traceId");
        log.info("[{}] POST /api/groups/{}/message", traceId, id);

        Group group = groupService.getGroupById(id);

        Message message = new Message();
        message.setGroupId(id);
        String sessionId = getString(body, "session_id");
        message.setSessionId(sessionId != null ? sessionId : group.getSessionId());
        message.setSenderType("USER");
        String resolvedName = personaResolver.resolveSenderName(id,
                sessionId != null ? sessionId : group.getSessionId());
        message.setSenderName(resolvedName);
        message.setContent(getString(body, "content"));
        message.setMentionTarget(getString(body, "mention_target"));

        Message saved = messageService.saveMessage(message);

        // 同步写 Redis 群聊热数据
        Map<String, Object> redisMsg = new LinkedHashMap<>();
        redisMsg.put("sender_type", saved.getSenderType());
        redisMsg.put("sender_name", saved.getSenderName());
        redisMsg.put("content", saved.getContent());
        redisMsg.put("mention_target", saved.getMentionTarget());
        redisMsg.put("round", saved.getRound());
        redisMsg.put("created_at", saved.getCreatedAt());
        redisService.appendGroupMessage(id, redisMsg);

        // 生成 messageId（用于 SSE 流式追踪和断点续流）
        String messageId = "msg_" + UUID.randomUUID().toString().substring(0, 8);

        Map<String, Object> result = new HashMap<>();
        result.put("message_id", messageId);
        result.put("db_id", saved.getId());
        result.put("group_id", saved.getGroupId());
        result.put("round", saved.getRound());
        result.put("created_at", saved.getCreatedAt());

        log.info("[{}] 消息已接受: messageId={}, db_id={}, round={}", traceId, messageId, saved.getId(), saved.getRound());
        return ApiResponse.success("消息已接受", result);
    }

    // ============================================================
    // SSE 流式推送（增强：X-Message-Id + mention 上下文）
    // ============================================================

    @GetMapping(value = "/{id}/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter stream(@PathVariable String id,
                             @RequestParam("message") String message,
                             @RequestParam(value = "k", defaultValue = "10") int k,
                             @RequestParam(value = "message_id", required = false) String messageId,
                             @RequestParam(value = "session_id", required = false) String sessionId) {
        String traceId = MDC.get("traceId");
        log.info("[{}] GET /api/groups/{}/stream - messageId={}, window_k={}", traceId, id, messageId, k);

        if (message == null || message.trim().isEmpty()) {
            log.warn("[{}] SSE 请求参数不合法: message 为空", traceId);
            SseEmitter errorEmitter = new SseEmitter();
            try {
                errorEmitter.send(SseEmitter.event().name("error")
                        .data(Map.of("error", "消息内容不能为空"), MediaType.APPLICATION_JSON));
                errorEmitter.complete();
            } catch (Exception e) {
                log.error("[{}] 发送参数错误响应失败", traceId);
            }
            return errorEmitter;
        }

        groupService.getGroupById(id);

        // 生成或复用 messageId
        final String msgId = (messageId != null && !messageId.isEmpty())
                ? messageId
                : "msg_" + UUID.randomUUID().toString().substring(0, 8);

        // 设置流式状态为 generating
        redisService.setStreamStatus(msgId, "generating");

        // 存储会话元数据
        if (sessionId != null && !sessionId.isEmpty()) {
            redisService.setSessionMetaField(sessionId, "current_message_id", msgId);
            redisService.setSessionMetaField(sessionId, "current_group_id", id);
            redisService.setSessionMetaField(sessionId, "chat_mode", "group");
        }

        SseEmitter emitter = new SseEmitter(SSE_TIMEOUT_MS);

        emitter.onCompletion(() ->
                log.info("[{}] SSE 连接正常完成: group_id={}, messageId={}", traceId, id, msgId));
        emitter.onTimeout(() ->
                log.warn("[{}] SSE 连接超时: group_id={}, messageId={}", traceId, id, msgId));
        emitter.onError(throwable ->
                log.error("[{}] SSE 连接异常: group_id={}, messageId={}, error={}",
                        traceId, id, msgId, throwable != null ? throwable.getMessage() : "unknown"));

        final String userMessage = message;
        final int windowK = k;

        CompletableFuture.runAsync(() -> {
            try {
                // 从请求参数解析 mention_target（如果有 @ 指定角色）
                String mentionTarget = null;
                // mention_target 通过 userMessage 内容解析（前端在发送消息时提取）
                // 这里简化：需要前端在 SSE 连接时传 mention_target 参数
                // 暂时通过解析消息内容中的 @ 模式提取
                if (userMessage.contains("@")) {
                    // 尝试提取 @角色名 模式
                    int atIdx = userMessage.indexOf("@");
                    int endIdx = Math.min(userMessage.length(), atIdx + 20);
                    String afterAt = userMessage.substring(atIdx + 1, endIdx);
                    // 简单提取：到空格或中文标点为止
                    mentionTarget = afterAt.split("[\\s，。！？；：、\"'（）]")[0].trim();
                    if (mentionTarget.isEmpty()) mentionTarget = null;
                }

                String userId = sessionId;

                log.info("[{}] 开始异步组装上下文: group_id={}, userId={}, mentionTarget={}",
                        traceId, id, userId, mentionTarget);
                Map<String, Object> context = contextBuilder.buildContext(
                        id, userMessage, windowK, userId, mentionTarget);

                log.info("[{}] 上下文组装完成，开始 RPC 流式调用: messageId={}", traceId, msgId);
                agentRpcClient.streamRpcCall(context, emitter, msgId);

            } catch (Exception e) {
                log.error("[{}] SSE 流式推送异步执行异常: group_id={}, messageId={}, error={}",
                        traceId, id, msgId, e.getMessage(), e);
                redisService.setStreamStatus(msgId, "failed");
                try {
                    emitter.send(SseEmitter.event().name("error")
                            .data(Map.of("error", "服务内部异常: " + e.getMessage(), "message_id", msgId),
                                    MediaType.APPLICATION_JSON));
                    emitter.complete();
                } catch (Exception ex) {
                    log.error("[{}] SSE error 发送失败: messageId={}", traceId, msgId);
                    try { emitter.completeWithError(ex); } catch (Exception ignored) {}
                }
            }
        });

        // 响应头返回 X-Message-Id 供前端存储
        return emitter;
    }

    /**
     * 断点续流端点：前端断线重连后从指定 chunk_seq 续推
     */
    @GetMapping(value = "/{id}/stream/recover", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter recoverStream(@PathVariable String id,
                                    @RequestParam("message_id") String messageId,
                                    @RequestParam(value = "from_seq", defaultValue = "1") long fromSeq) {
        String traceId = MDC.get("traceId");
        log.info("[{}] GET /api/groups/{}/stream/recover - messageId={}, fromSeq={}",
                traceId, id, messageId, fromSeq);

        SseEmitter emitter = new SseEmitter(SSE_TIMEOUT_MS);

        String status = redisService.getStreamStatus(messageId);
        if (status == null) {
            log.warn("[{}] 断点续流: 消息已过期或不存在, messageId={}", traceId, messageId);
            try {
                emitter.send(SseEmitter.event().name("error")
                        .data(Map.of("error", "消息已过期，无法恢复", "message_id", messageId),
                                MediaType.APPLICATION_JSON));
                emitter.complete();
            } catch (Exception e) {
                log.error("[{}] 断点续流错误发送失败", traceId);
            }
            return emitter;
        }

        List<String> chunks = redisService.getStreamChunksFrom(messageId, fromSeq);
        log.info("[{}] 断点续流: messageId={}, status={}, fromSeq={}, remainingChunks={}",
                traceId, messageId, status, fromSeq, chunks.size());

        // 发送 recovered 事件告知前端恢复位置
        try {
            Map<String, Object> recoveredData = new LinkedHashMap<>();
            recoveredData.put("message_id", messageId);
            recoveredData.put("from_seq", fromSeq);
            recoveredData.put("total_chunks", fromSeq - 1 + chunks.size());
            recoveredData.put("status", status);
            emitter.send(SseEmitter.event().name("recovered")
                    .data(recoveredData, MediaType.APPLICATION_JSON));
        } catch (IOException e) {
            log.warn("[{}] recovered 事件发送失败: {}", traceId, e.getMessage());
        }

        // 逐个推送剩余 chunk
        for (String chunkJson : chunks) {
            try {
                emitter.send(SseEmitter.event().name("message")
                        .data(chunkJson, MediaType.APPLICATION_JSON));
            } catch (IOException e) {
                log.warn("[{}] 断点续流 chunk 发送异常: messageId={}", traceId, messageId);
                break;
            }
        }

        // 如果已完成，发送 done；否则 emitter 保持连接等待新 chunk
        if ("done".equals(status)) {
            try {
                emitter.send(SseEmitter.event().name("done")
                        .data(Map.of("message", "流式推送结束"), MediaType.APPLICATION_JSON));
                emitter.complete();
            } catch (IOException e) {
                log.warn("[{}] done 事件发送失败: {}", traceId, e.getMessage());
            }
        } else if ("failed".equals(status)) {
            try {
                emitter.send(SseEmitter.event().name("error")
                        .data(Map.of("error", "消息生成失败"), MediaType.APPLICATION_JSON));
                emitter.complete();
            } catch (IOException e) {
                log.warn("[{}] error 事件发送失败: {}", traceId, e.getMessage());
            }
        }

        return emitter;
    }

    // ============================================================
    // 历史消息
    // ============================================================

    @GetMapping("/{id}/history")
    public ApiResponse<List<Message>> getHistory(
            @PathVariable String id,
            @RequestParam(defaultValue = "50") int limit,
            @RequestParam(defaultValue = "0") int offset) {
        return ApiResponse.success(messageService.getHistory(id, limit, offset));
    }

    // ============================================================
    // 辅助方法
    // ============================================================

    private String getString(Map<String, Object> map, String key) {
        Object value = map.get(key);
        return value != null ? value.toString() : null;
    }

    /**
     * 从请求体中读取整数值，支持 Number 和 String 类型。
     * 若不存在或解析失败，返回默认值 defaultValue。
     */
    private Integer getInt(Map<String, Object> map, String key, Integer defaultValue) {
        Object value = map.get(key);
        if (value == null) return defaultValue;
        if (value instanceof Number num) return num.intValue();
        if (value instanceof String str) {
            try { return Integer.parseInt(str.trim()); }
            catch (NumberFormatException e) {
                log.warn("无法将 '{}' 解析为 Integer: key={}", str, key);
                return defaultValue;
            }
        }
        return defaultValue;
    }

    @SuppressWarnings("unchecked")
    private List<Long> getLongList(Map<String, Object> map, String key) {
        Object value = map.get(key);
        if (value == null) return List.of();
        if (value instanceof List<?> list) {
            List<Long> result = new ArrayList<>();
            for (Object item : list) {
                if (item instanceof Number num) result.add(num.longValue());
                else if (item instanceof String str) {
                    try { result.add(Long.parseLong(str)); }
                    catch (NumberFormatException e) { log.warn("无法将 '{}' 解析为 Long", str); }
                }
            }
            return result;
        }
        if (value instanceof String str && !str.isEmpty()) {
            List<Long> result = new ArrayList<>();
            for (String part : str.split(",")) {
                try { result.add(Long.parseLong(part.trim())); }
                catch (NumberFormatException e) { log.warn("无法将 '{}' 解析为 Long", part.trim()); }
            }
            return result;
        }
        return List.of();
    }
}
