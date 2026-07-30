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
import com.chatsystem.service.AuthSupport;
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
    private final AuthSupport authSupport;
    private final RedisService redisService;
    private final SummaryRepository summaryRepository;
    private final com.fasterxml.jackson.databind.ObjectMapper objectMapper = new com.fasterxml.jackson.databind.ObjectMapper();

    public GroupController(GroupService groupService, MessageService messageService,
                           ContextBuilder contextBuilder, AgentRpcClient agentRpcClient,
                           PersonaResolverService personaResolver, AuthSupport authSupport,
                           RedisService redisService,
                           SummaryRepository summaryRepository) {
        this.groupService = groupService;
        this.messageService = messageService;
        this.contextBuilder = contextBuilder;
        this.agentRpcClient = agentRpcClient;
        this.personaResolver = personaResolver;
        this.authSupport = authSupport;
        this.redisService = redisService;
        this.summaryRepository = summaryRepository;
    }

    // ============================================================
    // 群聊 CRUD（不变）
    // ============================================================

    @PostMapping
    public ApiResponse<Group> createGroup(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        log.info("POST /api/groups - 创建群聊, user={}", username);
        Group group = new Group();
        group.setSessionId(username);
        group.setName(getString(body, "name"));
        group.setTopic(getString(body, "topic"));
        group.setScenario(getString(body, "scenario"));
        // 显式 chat_type；空则由 GroupService 根据成员数/topic 推断
        String chatType = getString(body, "chat_type");
        if (chatType != null && !chatType.isBlank()) {
            group.setChatType(chatType.trim());
        }
        // FP17：读取群聊配置参数
        group.setMaxParallelResponders(getInt(body, "max_parallel_responders", 3));
        group.setHistoryMessageLimit(getInt(body, "history_message_limit", 10));
        List<Long> memberIds = getLongList(body, "member_ids");
        Group created = groupService.createGroup(group, memberIds);
        log.info("群聊创建完成: group_id={}, chat_type={}, members={}",
                created.getGroupId(), created.getChatType(), memberIds.size());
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
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        List<Group> groups = groupService.getAllGroups(username);
        return ApiResponse.success(groups);
    }

    @GetMapping("/{id}")
    public ApiResponse<Group> getGroup(@PathVariable String id) {
        try {
            Group group = groupService.getGroup(id);
            return ApiResponse.success(group);
        } catch (IllegalArgumentException e) {
            return ApiResponse.error(404, e.getMessage());
        }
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
            @PathVariable String id,
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String traceId = MDC.get("traceId");
        String username = authSupport.requireUsername(authorization);
        log.info("[{}] POST /api/groups/{}/message, user={}", traceId, id, username);

        Group group = groupService.getGroupById(id);
        String chatType = resolveChatType(group);

        Message message = new Message();
        message.setGroupId(id);
        message.setSessionId(username);
        message.setSenderType("USER");
        String resolvedName = personaResolver.resolveSenderName(id, username);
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

        // 是否驱动数字人（舞台打开）：写入 ChatRun，供 SSE/Agent 分流
        // true → LiteAvatar 走 OAC inject；false → 不注入，前端可浏览器播 TTS + 音响 UI
        boolean avatarDrive = parseTruthy(body.get("avatar_drive"));
        String liveactMode = body.containsKey("liveact_mode")
                ? String.valueOf(body.get("liveact_mode")).trim()
                : "api";
        log.info("[{}] 数字人驱动标志: avatar_drive={}, liveact_mode={}, group_id={}", traceId, avatarDrive, liveactMode, id);

        // run_id：一次用户消息对应一次 Agent 执行；与 SSE stream_id 对齐，禁止断线重连隐式新建 run
        String runId = "run_" + UUID.randomUUID().toString().substring(0, 12);
        Map<String, String> runMeta = new LinkedHashMap<>();
        runMeta.put("run_id", runId);
        runMeta.put("conversation_id", id);
        runMeta.put("chat_type", chatType);
        runMeta.put("user_id", username);
        runMeta.put("user_message_id", saved.getId() != null ? String.valueOf(saved.getId()) : "");
        runMeta.put("turn_index", saved.getRound() != null ? String.valueOf(saved.getRound()) : "0");
        runMeta.put("sender_name", resolvedName);
        runMeta.put("status", "pending");
        runMeta.put("user_message", saved.getContent() != null ? saved.getContent() : "");
        runMeta.put("avatar_drive", avatarDrive ? "true" : "false");
        runMeta.put("liveact_mode", liveactMode);

        // ★ LiveAct 生成参数：从请求体穿透到 Agent 上下文
        runMeta.put("la_fps", String.valueOf(body.getOrDefault("la_fps", "20")));
        runMeta.put("la_main_prompt", String.valueOf(body.getOrDefault("la_main_prompt", "一个人在说话")));
        runMeta.put("la_prompt_json", String.valueOf(body.getOrDefault("la_prompt_json", "")));
        runMeta.put("la_stream_audio", String.valueOf(body.getOrDefault("la_stream_audio", "true")));

        redisService.saveChatRun(runId, runMeta);
        redisService.setStreamStatus(runId, "pending");

        Map<String, Object> result = new HashMap<>();
        result.put("message_id", runId); // 兼容旧前端字段名：实际为 run_id / stream_id
        result.put("run_id", runId);
        result.put("stream_id", runId);
        result.put("db_id", saved.getId());
        result.put("group_id", saved.getGroupId());
        result.put("chat_type", chatType);
        result.put("round", saved.getRound());
        result.put("turn_index", saved.getRound());
        result.put("sender_name", resolvedName);
        result.put("created_at", saved.getCreatedAt());
        result.put("avatar_drive", avatarDrive);

        log.info("[{}] 消息已接受: run_id={}, db_id={}, chat_type={}, turn={}, sender={}, avatar_drive={}",
                traceId, runId, saved.getId(), chatType, saved.getRound(), resolvedName, avatarDrive);
        return ApiResponse.success("消息已接受", result);
    }

    /** 解析布尔开关：支持 true/1/"true"/"1" */
    private static boolean parseTruthy(Object v) {
        if (v == null) {
            return false;
        }
        if (v instanceof Boolean b) {
            return b;
        }
        String s = v.toString().trim();
        return "1".equals(s) || "true".equalsIgnoreCase(s) || "yes".equalsIgnoreCase(s);
    }

    /** 解析会话类型：优先 chat_type，兼容旧数据 topic=自由对话 */
    private String resolveChatType(Group group) {
        if (group == null) {
            return "group";
        }
        if (group.getChatType() != null && !group.getChatType().isBlank()) {
            return group.getChatType();
        }
        return "自由对话".equals(group.getTopic()) ? "private" : "group";
    }

    // ============================================================
    // SSE 流式推送（增强：X-Message-Id + mention 上下文）
    // ============================================================

    @GetMapping(value = "/{id}/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter stream(@PathVariable String id,
                             @RequestParam("message") String message,
                             @RequestParam(value = "k", defaultValue = "10") int k,
                             @RequestParam(value = "message_id", required = false) String messageId,
                             @RequestParam(value = "run_id", required = false) String runIdParam,
                             @RequestParam(value = "sender_name", required = false) String senderNameParam,
                             @RequestParam(value = "token", required = false) String token,
                             @RequestHeader(value = "Authorization", required = false) String authorization) {
        String traceId = MDC.get("traceId");
        // run_id 优先：与 POST /message 返回值对齐；兼容旧字段 message_id
        final String runId = (runIdParam != null && !runIdParam.isBlank())
                ? runIdParam
                : ((messageId != null && !messageId.isBlank())
                ? messageId
                : "run_" + UUID.randomUUID().toString().substring(0, 12));
        log.info("[{}] GET /api/groups/{}/stream - run_id={}, window_k={}, sender_name={}",
                traceId, id, runId, k, senderNameParam);

        if (message == null || message.trim().isEmpty()) {
            log.warn("[{}] SSE 请求参数不合法: message 为空, run_id={}", traceId, runId);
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

        Group group = groupService.getGroupById(id);
        String chatType = resolveChatType(group);

        // 幂等：同一 run_id 已在 generating/done 时，不再重复启动 Agent
        String existingStatus = redisService.getStreamStatus(runId);
        if ("generating".equals(existingStatus) || "done".equals(existingStatus)) {
            log.warn("[{}] run_id={} 状态={}，拒绝重复启动 Agent，引导走 recover",
                    traceId, runId, existingStatus);
            SseEmitter refuseEmitter = new SseEmitter(SSE_TIMEOUT_MS);
            try {
                refuseEmitter.send(SseEmitter.event().name("error")
                        .data(Map.of(
                                "error", "该消息已在生成中或已完成，请使用 recover 恢复，勿重复触发",
                                "run_id", runId,
                                "status", existingStatus
                        ), MediaType.APPLICATION_JSON));
                refuseEmitter.complete();
            } catch (Exception e) {
                log.error("[{}] 幂等拒绝响应发送失败: run_id={}", traceId, runId);
            }
            return refuseEmitter;
        }

        redisService.setStreamStatus(runId, "generating");
        redisService.updateChatRunField(runId, "status", "generating");

        // 解析当前用户并存储会话元数据
        String username;
        try {
            username = authSupport.requireUsername(authorization, token);
        } catch (IllegalArgumentException e) {
            log.warn("[{}] SSE 未登录或 token 无效: {}", traceId, e.getMessage());
            SseEmitter errorEmitter = new SseEmitter();
            try {
                errorEmitter.send(SseEmitter.event().name("error")
                        .data(Map.of("error", e.getMessage()), MediaType.APPLICATION_JSON));
                errorEmitter.complete();
            } catch (Exception ex) {
                log.error("[{}] 发送认证错误响应失败", traceId);
            }
            return errorEmitter;
        }

        // sender_name：优先请求参数，其次 ChatRun 元数据，再 persona 解析
        Map<String, String> runMeta = redisService.getChatRun(runId);
        String senderName = senderNameParam;
        if (senderName == null || senderName.isBlank()) {
            senderName = runMeta.getOrDefault("sender_name", "");
        }
        if (senderName == null || senderName.isBlank()) {
            senderName = personaResolver.resolveSenderName(id, username);
        }
        Integer turnIndex = null;
        try {
            if (runMeta.containsKey("turn_index")) {
                turnIndex = Integer.parseInt(runMeta.get("turn_index"));
            }
        } catch (NumberFormatException ignored) {
            log.warn("[{}] ChatRun turn_index 非法: run_id={}, raw={}",
                    traceId, runId, runMeta.get("turn_index"));
        }

        redisService.setSessionMetaField(username, "current_message_id", runId);
        redisService.setSessionMetaField(username, "current_group_id", id);
        redisService.setSessionMetaField(username, "chat_mode", chatType);

        final String resolvedUsername = username;
        final String resolvedSenderName = senderName;
        final Integer resolvedTurnIndex = turnIndex;

        SseEmitter emitter = new SseEmitter(SSE_TIMEOUT_MS);

        emitter.onCompletion(() ->
                log.info("[{}] SSE 连接正常完成: group_id={}, run_id={}, chat_type={}",
                        traceId, id, runId, chatType));
        emitter.onTimeout(() ->
                log.warn("[{}] SSE 连接超时: group_id={}, run_id={}", traceId, id, runId));
        emitter.onError(throwable ->
                log.error("[{}] SSE 连接异常: group_id={}, run_id={}, error={}",
                        traceId, id, runId, throwable != null ? throwable.getMessage() : "unknown"));

        final String userMessage = message;
        final int windowK = k;

        CompletableFuture.runAsync(() -> {
            try {
                String mentionTarget = null;
                if (userMessage.contains("@")) {
                    int atIdx = userMessage.indexOf("@");
                    int endIdx = Math.min(userMessage.length(), atIdx + 20);
                    String afterAt = userMessage.substring(atIdx + 1, endIdx);
                    mentionTarget = afterAt.split("[\\s，。！？；：、\"'（）]")[0].trim();
                    if (mentionTarget.isEmpty()) mentionTarget = null;
                }

                String userId = resolvedUsername;

                log.info("[{}] 开始异步组装上下文: group_id={}, chat_type={}, run_id={}, userId={}, sender_name={}, mentionTarget={}",
                        traceId, id, chatType, runId, userId, resolvedSenderName, mentionTarget);
                Map<String, Object> context = contextBuilder.buildContext(
                        id, userMessage, windowK, userId, mentionTarget, resolvedSenderName, runId);
                if (resolvedTurnIndex != null) {
                    // 同一用户 turn 内的多条 AI 回复共享 turn_index，避免 DB round 自增污染
                    context.put("turn_index", resolvedTurnIndex);
                }
                // 数字人驱动：ChatRun 优先，缺省 false（关舞台 → 不 OAC inject）
                boolean avatarDrive = "true".equalsIgnoreCase(runMeta.getOrDefault("avatar_drive", "false"));
                context.put("avatar_drive", avatarDrive);
                String liveactMode = runMeta.getOrDefault("liveact_mode", "api");
                context.put("liveact_mode", liveactMode);

                // ★ LiveAct 生成参数：注入到每个 agent 定义中（Python 侧从 agent_def 读取）
                String laFps = runMeta.getOrDefault("la_fps", "20");
                String laMainPrompt = runMeta.getOrDefault("la_main_prompt", "一个人在说话");
                String laPromptJson = runMeta.getOrDefault("la_prompt_json", "");
                String laStreamAudio = runMeta.getOrDefault("la_stream_audio", "true");
                @SuppressWarnings("unchecked")
                List<Map<String, Object>> agents = (List<Map<String, Object>>) context.get("agents");
                if (agents != null) {
                    for (Map<String, Object> agent : agents) {
                        agent.put("liveact_fps", laFps);
                        agent.put("liveact_main_prompt", laMainPrompt);
                        agent.put("liveact_prompt_json", laPromptJson);
                        agent.put("liveact_stream_audio", laStreamAudio);
                    }
                }

                log.info("[{}] 上下文组装完成，开始 RPC: run_id={}, chat_type={}, avatar_drive={}, liveact_mode={}",
                        traceId, runId, chatType, avatarDrive, liveactMode);
                agentRpcClient.streamRpcCall(context, emitter, runId);

            } catch (Exception e) {
                log.error("[{}] SSE 流式推送异步执行异常: group_id={}, run_id={}, error={}",
                        traceId, id, runId, e.getMessage(), e);
                redisService.setStreamStatus(runId, "failed");
                redisService.updateChatRunField(runId, "status", "failed");
                try {
                    emitter.send(SseEmitter.event().name("error")
                            .data(Map.of("error", "服务内部异常: " + e.getMessage(), "run_id", runId,
                                    "message_id", runId),
                                    MediaType.APPLICATION_JSON));
                    emitter.complete();
                } catch (Exception ex) {
                    log.error("[{}] SSE error 发送失败: run_id={}", traceId, runId);
                    try { emitter.completeWithError(ex); } catch (Exception ignored) {}
                }
            }
        });

        return emitter;
    }

    /**
     * 断点续流端点：回放已缓冲 chunk；若仍在 generating，则轮询追尾新 chunk，直到 done/failed/超时。
     * 绝不重新触发 Agent —— 只读 Redis 缓冲区。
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
                        .data(Map.of("error", "消息已过期，无法恢复", "message_id", messageId, "run_id", messageId),
                                MediaType.APPLICATION_JSON));
                emitter.complete();
            } catch (Exception e) {
                log.error("[{}] 断点续流错误发送失败", traceId);
            }
            return emitter;
        }

        // 异步回放 + 追尾，避免阻塞 Tomcat 请求线程
        final long startFromSeq = Math.max(1, fromSeq);
        CompletableFuture.runAsync(() -> {
            try {
                long nextSeq = startFromSeq;
                String currentStatus = status;

                List<String> chunks = redisService.getStreamChunksFrom(messageId, nextSeq);
                log.info("[{}] 断点续流初始回放: messageId={}, status={}, fromSeq={}, remainingChunks={}",
                        traceId, messageId, currentStatus, nextSeq, chunks.size());

                Map<String, Object> recoveredData = new LinkedHashMap<>();
                recoveredData.put("message_id", messageId);
                recoveredData.put("run_id", messageId);
                recoveredData.put("from_seq", nextSeq);
                recoveredData.put("total_chunks", nextSeq - 1 + chunks.size());
                recoveredData.put("status", currentStatus);
                emitter.send(SseEmitter.event().name("recovered")
                        .data(recoveredData, MediaType.APPLICATION_JSON));

                for (String chunkJson : chunks) {
                    emitter.send(SseEmitter.event().name("message")
                            .data(chunkJson, MediaType.APPLICATION_JSON));
                    nextSeq++;
                }

                if ("done".equals(currentStatus)) {
                    emitter.send(SseEmitter.event().name("done")
                            .data(Map.of("message", "流式推送结束", "run_id", messageId), MediaType.APPLICATION_JSON));
                    emitter.complete();
                    return;
                }
                if ("failed".equals(currentStatus)) {
                    Map<String, String> runMeta = redisService.getChatRun(messageId);
                    String err = runMeta.getOrDefault("error", "消息生成失败");
                    emitter.send(SseEmitter.event().name("error")
                            .data(Map.of("error", err, "run_id", messageId, "message_id", messageId,
                                    "retryable", "true"), MediaType.APPLICATION_JSON));
                    emitter.complete();
                    return;
                }

                // generating / pending：轮询追尾，直到终态或超时
                log.info("[{}] 断点续流进入追尾轮询: run_id={}, nextSeq={}, status={}",
                        traceId, messageId, nextSeq, currentStatus);
                long deadline = System.currentTimeMillis() + SSE_TIMEOUT_MS - 10_000L;
                int idleRounds = 0;
                while (System.currentTimeMillis() < deadline) {
                    Thread.sleep(350);
                    currentStatus = redisService.getStreamStatus(messageId);
                    long count = redisService.getStreamChunkCount(messageId);
                    // chunk 下标从 0 开始；nextSeq 为 1-based 下一条
                    if (count >= nextSeq) {
                        List<String> more = redisService.getStreamChunksFrom(messageId, nextSeq);
                        for (String chunkJson : more) {
                            emitter.send(SseEmitter.event().name("message")
                                    .data(chunkJson, MediaType.APPLICATION_JSON));
                            nextSeq++;
                        }
                        idleRounds = 0;
                    } else {
                        idleRounds++;
                    }

                    if ("done".equals(currentStatus)) {
                        // 终态前再扫一次，避免 race 丢最后几条
                        List<String> tail = redisService.getStreamChunksFrom(messageId, nextSeq);
                        for (String chunkJson : tail) {
                            emitter.send(SseEmitter.event().name("message")
                                    .data(chunkJson, MediaType.APPLICATION_JSON));
                            nextSeq++;
                        }
                        emitter.send(SseEmitter.event().name("done")
                                .data(Map.of("message", "流式推送结束", "run_id", messageId), MediaType.APPLICATION_JSON));
                        emitter.complete();
                        log.info("[{}] 断点续流追尾完成(done): run_id={}, nextSeq={}", traceId, messageId, nextSeq);
                        return;
                    }
                    if ("failed".equals(currentStatus)) {
                        Map<String, String> runMeta = redisService.getChatRun(messageId);
                        String err = runMeta.getOrDefault("error", "消息生成失败");
                        emitter.send(SseEmitter.event().name("error")
                                .data(Map.of("error", err, "run_id", messageId, "message_id", messageId,
                                        "retryable", "true"), MediaType.APPLICATION_JSON));
                        emitter.complete();
                        log.warn("[{}] 断点续流追尾结束(failed): run_id={}", traceId, messageId);
                        return;
                    }
                    if (currentStatus == null) {
                        emitter.send(SseEmitter.event().name("error")
                                .data(Map.of("error", "流状态已过期", "run_id", messageId, "retryable", "true"),
                                        MediaType.APPLICATION_JSON));
                        emitter.complete();
                        return;
                    }
                    // 长时间无新 chunk 打心跳，保持连接
                    if (idleRounds > 0 && idleRounds % 20 == 0) {
                        emitter.send(SseEmitter.event().name("ping").data(""));
                        log.debug("[{}] recover 追尾心跳: run_id={}, nextSeq={}, status={}",
                                traceId, messageId, nextSeq, currentStatus);
                    }
                }

                log.warn("[{}] 断点续流追尾超时: run_id={}, nextSeq={}, status={}",
                        traceId, messageId, nextSeq, currentStatus);
                emitter.send(SseEmitter.event().name("error")
                        .data(Map.of("error", "恢复超时，请稍后重试", "run_id", messageId, "retryable", "true"),
                                MediaType.APPLICATION_JSON));
                emitter.complete();
            } catch (IOException | IllegalStateException e) {
                log.info("[{}] 断点续流客户端断开: run_id={}, error={}",
                        traceId, messageId, e.getMessage());
                try { emitter.complete(); } catch (Exception ignored) {}
            } catch (Exception e) {
                log.error("[{}] 断点续流异常: run_id={}, error={}",
                        traceId, messageId, e.getMessage(), e);
                try {
                    emitter.send(SseEmitter.event().name("error")
                            .data(Map.of("error", "恢复失败: " + e.getMessage(), "run_id", messageId,
                                    "retryable", "true"), MediaType.APPLICATION_JSON));
                    emitter.complete();
                } catch (Exception ignored) {}
            }
        });

        return emitter;
    }

    /**
     * 查询 ChatRun 状态（调试 / 前端轮询兜底）
     */
    @GetMapping("/{id}/runs/{runId}")
    public ApiResponse<Map<String, Object>> getRunStatus(@PathVariable String id,
                                                         @PathVariable String runId) {
        Map<String, String> meta = redisService.getChatRun(runId);
        String streamStatus = redisService.getStreamStatus(runId);
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("run_id", runId);
        result.put("conversation_id", id);
        result.put("stream_status", streamStatus);
        result.putAll(meta);
        result.put("chunk_count", redisService.getStreamChunkCount(runId));
        log.info("查询 ChatRun: run_id={}, stream_status={}, meta_keys={}",
                runId, streamStatus, meta.keySet());
        return ApiResponse.success(result);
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
