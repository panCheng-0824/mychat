package com.chatsystem.service;

import com.chatsystem.model.Summary;
import com.chatsystem.model.ModelConfig;
import com.chatsystem.model.TtsVoice;
import com.chatsystem.repository.ModelConfigRepository;
import com.chatsystem.repository.SummaryRepository;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.util.*;

/**
 * 上下文组装服务 —— 从 Redis（热数据）和 SQLite（持久化 + 摘要）查询群聊相关的
 * 消息、摘要、角色信息，组装为 chat_agent 的 LangGraph State 所需的结构化上下文。
 *
 * <p><b>核心流程（6 步，架构修正版）：</b>
 * <ol>
 *   <li>查询 Redis 群聊最近 K 条消息（不存在则降级读 SQLite）</li>
 *   <li>查询 Redis 私聊最近 K 条消息（仅在 @指定角色时加载）</li>
 *   <li>查询 summaries 表 —— L3/L2/L1 摘要</li>
 *   <li>查询 groups 表 —— 群聊基本信息</li>
 *   <li>查询 group_members JOIN agents —— 参与角色列表</li>
 *   <li>拼装为结构化 Map（含 group_chat + private_chat 分层 history）</li>
 * </ol>
 */
@Service
public class ContextBuilder {

    private static final Logger log = LoggerFactory.getLogger(ContextBuilder.class);

    /** 默认滑动窗口大小：最近 10 条消息 */
    private static final int DEFAULT_WINDOW_K = 10;

    private final ObjectMapper objectMapper = new ObjectMapper();
    private final JdbcTemplate jdbcTemplate;
    private final SummaryRepository summaryRepository;
    private final RedisService redisService;
    private final ModelConfigRepository modelConfigRepository;
    private final TtsVoiceService ttsVoiceService;

    public ContextBuilder(JdbcTemplate jdbcTemplate,
                          SummaryRepository summaryRepository,
                          RedisService redisService,
                          ModelConfigRepository modelConfigRepository,
                          TtsVoiceService ttsVoiceService) {
        this.jdbcTemplate = jdbcTemplate;
        this.summaryRepository = summaryRepository;
        this.redisService = redisService;
        this.modelConfigRepository = modelConfigRepository;
        this.ttsVoiceService = ttsVoiceService;
    }

    /**
     * 构建群聊上下文（使用默认窗口大小 K=10）
     */
    public Map<String, Object> buildContext(String groupId, String userMessage) {
        return buildContext(groupId, userMessage, DEFAULT_WINDOW_K, null, null);
    }

    /**
     * 构建群聊上下文（可指定滑动窗口大小）
     */
    public Map<String, Object> buildContext(String groupId, String userMessage, int k) {
        return buildContext(groupId, userMessage, k, null, null);
    }

    /**
     * 构建群聊上下文（完整版 —— 含私聊上下文）
     *
     * @param groupId      群聊业务 ID
     * @param userMessage  当前用户消息
     * @param k            滑动窗口大小
     * @param userId       用户标识（用于加载私聊上下文，可为 null）
     * @param mentionTarget @指定的角色名（用于加载与该角色的私聊，可为 null）
     * @return 组装好的上下文字典
     */
    public Map<String, Object> buildContext(String groupId, String userMessage, int k,
                                            String userId, String mentionTarget) {
        return buildContext(groupId, userMessage, k, userId, mentionTarget, null, null);
    }

    /**
     * 构建群聊/私聊上下文（完整版）
     *
     * @param senderName 用户发送者显示名（透传 Agent 防自问自答）
     * @param runId      本次执行 ID（与 SSE stream_id 对齐，用于 checkpoint 隔离）
     */
    public Map<String, Object> buildContext(String groupId, String userMessage, int k,
                                            String userId, String mentionTarget,
                                            String senderName, String runId) {
        String traceId = MDC.get("traceId");
        log.info("[{}] 开始组装上下文: group_id={}, window_size={}, userId={}, mentionTarget={}, run_id={}, sender_name={}",
                traceId, groupId, k, userId, mentionTarget, runId, senderName);

        Map<String, Object> context = new LinkedHashMap<>();

        // 步骤 1：群聊基本信息
        Map<String, Object> groupContext = queryGroupContext(groupId);
        String chatType = String.valueOf(groupContext.getOrDefault("chat_type", "group"));
        // 兜底：旧数据无 chat_type 时用 topic 推断
        if (!"private".equals(chatType) && !"group".equals(chatType)) {
            String topic = String.valueOf(groupContext.getOrDefault("topic", ""));
            chatType = "自由对话".equals(topic) ? "private" : "group";
        }

        // 步骤 2：历史消息（Redis 优先，SQLite 降级）
        List<Map<String, Object>> groupHistory = queryRecentMessagesFromRedis(groupId, k);

        // 步骤 3：私聊上下文（@指定单个角色时加载，@all / @所有人 跳过）
        List<Map<String, Object>> privateHistory = List.of();
        if (userId != null && mentionTarget != null && !mentionTarget.isEmpty()) {
            String targetLower = mentionTarget.toLowerCase();
            if (!"all".equals(targetLower) && !"所有人".equals(mentionTarget)) {
                privateHistory = queryPrivateMessages(userId, mentionTarget, k);
            }
        }

        // 步骤 4：三级摘要
        Map<String, Object> summaryContext = querySummaries(groupId);

        // 步骤 5：参与角色列表
        List<Map<String, Object>> agents = queryAgents(groupId);

        // 步骤 5b：默认全局模型配置（FP17：从 DB 查找，覆盖 env 兜底）
        Map<String, Object> defaultModel = queryDefaultModel(userId);

        // 步骤 6：拼装最终上下文
        // run_id：一次用户消息对应一次 Agent 执行；checkpoint 必须用 run_id 而不是 groupId
        String resolvedRunId = (runId != null && !runId.isBlank())
                ? runId
                : "run_" + java.util.UUID.randomUUID().toString().substring(0, 8);
        context.put("thread_id", groupId);
        context.put("run_id", resolvedRunId);
        context.put("chat_type", chatType);
        context.put("session_id", userId != null ? userId : "");
        context.put("sender_name", senderName != null ? senderName : "");
        context.put("group_context", groupContext);
        context.put("agents", agents);
        context.put("default_model", defaultModel);
        context.put("user_message", userMessage != null ? userMessage : "");
        // 新旧结构兼容：顶层 history_messages + 内层分层
        Map<String, Object> historyMessages = new LinkedHashMap<>();
        historyMessages.put("group_chat", groupHistory);
        historyMessages.put("private_chat", privateHistory);
        context.put("history_messages", historyMessages);
        // 兼容旧版 chat_agent：顶层也放一份 group_chat（把私聊合并进去做简单兼容）
        List<Map<String, Object>> mergedHistory = new ArrayList<>(groupHistory);
        if (!privateHistory.isEmpty()) {
            mergedHistory.addAll(privateHistory);
        }
        context.put("history_messages_merged", mergedHistory);
        context.put("summary_context", summaryContext);

        // TTS 格式约束已由 chat_agent _rewrite_for_tts 节点统一处理，不再注入到 prompt
        // context.put("tts_format_requirement", ...);

        if (log.isDebugEnabled()) {
            try {
                String contextJson = objectMapper.writerWithDefaultPrettyPrinter()
                        .writeValueAsString(context);
                log.debug("[{}] 上下文组装完成:\n{}", traceId, contextJson);
            } catch (JsonProcessingException e) {
                log.debug("[{}] 上下文组装完成（JSON 序列化失败: {}）", traceId, e.getMessage());
            }
        }

        log.info("[{}] 上下文组装完成: group_id={}, chat_type={}, run_id={}, group_history={}, private_history={}, agent_count={}, sender_name={}",
                traceId, groupId, chatType, resolvedRunId, groupHistory.size(), privateHistory.size(),
                agents.size(), senderName);
        return context;
    }

    // ================================================================
    // 群聊基本信息
    // ================================================================

    private Map<String, Object> queryGroupContext(String groupId) {
        try {
            String sql = "SELECT name, topic, scenario, chat_type, max_parallel_responders, history_message_limit FROM groups WHERE group_id = ?";
            List<Map<String, Object>> rows = jdbcTemplate.queryForList(sql, groupId);
            if (rows.isEmpty()) {
                log.warn("未找到群聊记录: group_id={}", groupId);
                Map<String, Object> empty = new LinkedHashMap<>();
                empty.put("group_id", groupId);
                empty.put("name", "");
                empty.put("topic", "");
                empty.put("scenario", "");
                empty.put("chat_type", "group");
                empty.put("max_parallel_responders", 3);
                empty.put("history_message_limit", 10);
                return empty;
            }
            Map<String, Object> row = rows.get(0);
            Map<String, Object> result = new LinkedHashMap<>();
            result.put("group_id", groupId);
            result.put("name", row.getOrDefault("name", ""));
            result.put("topic", row.getOrDefault("topic", ""));
            result.put("scenario", row.getOrDefault("scenario", ""));
            Object chatTypeObj = row.get("chat_type");
            String chatType = chatTypeObj != null ? chatTypeObj.toString() : "";
            if (chatType.isBlank()) {
                // 兜底：旧数据无 chat_type 时用 topic 推断
                chatType = "自由对话".equals(String.valueOf(row.getOrDefault("topic", ""))) ? "private" : "group";
            }
            result.put("chat_type", chatType);
            result.put("max_parallel_responders", row.get("max_parallel_responders") instanceof Number n ? n.intValue() : 3);
            result.put("history_message_limit", row.get("history_message_limit") instanceof Number n ? n.intValue() : 10);
            return result;
        } catch (Exception e) {
            log.error("查询群聊基本信息失败: group_id={}, error={}", groupId, e.getMessage(), e);
            Map<String, Object> empty = new LinkedHashMap<>();
            empty.put("group_id", groupId);
            empty.put("name", "");
            empty.put("topic", "");
            empty.put("scenario", "");
            empty.put("chat_type", "group");
            empty.put("max_parallel_responders", 3);
            empty.put("history_message_limit", 10);
            return empty;
        }
    }

    // ================================================================
    // 历史消息（Redis 优先 → SQLite 降级）
    // ================================================================

    private List<Map<String, Object>> queryRecentMessagesFromRedis(String groupId, int k) {
        try {
            List<Map<String, Object>> fromRedis = redisService.getGroupMessages(groupId, k);
            if (!fromRedis.isEmpty()) {
                log.debug("从 Redis 加载群聊消息: group_id={}, count={}", groupId, fromRedis.size());
                return fromRedis;
            }
        } catch (Exception e) {
            log.warn("Redis 群聊消息查询异常，降级到 SQLite: group_id={}, error={}", groupId, e.getMessage());
        }
        // 降级到 SQLite
        return queryRecentMessagesFromSqlite(groupId, k);
    }

    /**
     * 从 SQLite 查询最近 K 条历史消息（降级方案）
     */
    private List<Map<String, Object>> queryRecentMessagesFromSqlite(String groupId, int k) {
        try {
            String sql = "SELECT sender_type, sender_name, content, round, created_at FROM messages " +
                    "WHERE group_id = ? ORDER BY created_at DESC LIMIT ?";
            List<Map<String, Object>> rows = jdbcTemplate.queryForList(sql, groupId, k);
            Collections.reverse(rows);
            List<Map<String, Object>> result = new ArrayList<>();
            for (Map<String, Object> row : rows) {
                Map<String, Object> msg = new LinkedHashMap<>();
                msg.put("sender_type", row.getOrDefault("sender_type", ""));
                msg.put("sender_name", row.getOrDefault("sender_name", ""));
                msg.put("content", row.getOrDefault("content", ""));
                msg.put("round", row.getOrDefault("round", 0));
                msg.put("created_at", row.getOrDefault("created_at", ""));
                result.add(msg);
            }
            log.debug("从 SQLite 加载群聊消息: group_id={}, count={}", groupId, result.size());
            return result;
        } catch (Exception e) {
            log.error("SQLite 历史消息查询失败: group_id={}, error={}", groupId, e.getMessage(), e);
            return Collections.emptyList();
        }
    }

    // ================================================================
    // 私聊上下文（Redis）
    // ================================================================

    private List<Map<String, Object>> queryPrivateMessages(String userId, String agentName, int k) {
        try {
            List<Map<String, Object>> fromRedis = redisService.getPrivateMessages(userId, agentName, k);
            log.debug("加载私聊上下文: userId={}, agentName={}, count={}", userId, agentName, fromRedis.size());
            return fromRedis;
        } catch (Exception e) {
            log.warn("Redis 私聊消息查询失败: userId={}, agentName={}, error={}", userId, agentName, e.getMessage());
            return Collections.emptyList();
        }
    }

    // ================================================================
    // 三级摘要
    // ================================================================

    private Map<String, Object> querySummaries(String groupId) {
        Map<String, Object> summaryContext = new LinkedHashMap<>();
        try {
            Summary latestL3 = summaryRepository.getLatestByGroupIdAndLevel(groupId, 3);
            summaryContext.put("l3_overview", latestL3 != null ? latestL3.getSummaryJson() : "");

            List<Summary> allL2 = summaryRepository.findByGroupIdAndLevel(groupId, 2);
            List<Map<String, Object>> l2List = new ArrayList<>();
            int l2Limit = Math.min(allL2.size(), 3);
            for (int i = 0; i < l2Limit; i++) {
                Summary l2 = allL2.get(i);
                Map<String, Object> l2Item = new LinkedHashMap<>();
                l2Item.put("topic", l2.getTopic());
                l2Item.put("round_range", l2.getRoundRange());
                try {
                    Map<String, Object> l2Json = objectMapper.readValue(
                            l2.getSummaryJson(),
                            new com.fasterxml.jackson.core.type.TypeReference<Map<String, Object>>() {});
                    l2Item.putAll(l2Json);
                } catch (JsonProcessingException e) {
                    l2Item.put("summary", l2.getSummaryJson());
                }
                l2List.add(l2Item);
            }
            summaryContext.put("l2_summaries", l2List);

            Summary latestL1 = summaryRepository.getLatestByGroupIdAndLevel(groupId, 1);
            summaryContext.put("l1_notes", latestL1 != null ? latestL1.getSummaryJson() : "");

        } catch (Exception e) {
            log.error("查询摘要失败: group_id={}, error={}", groupId, e.getMessage(), e);
            summaryContext.putIfAbsent("l3_overview", "");
            summaryContext.putIfAbsent("l2_summaries", Collections.emptyList());
            summaryContext.putIfAbsent("l1_notes", "");
        }
        return summaryContext;
    }

    // ================================================================
    // 参与角色列表
    // ================================================================

    // ================================================================
    // 默认模型配置（FP17）
    // ================================================================

    /**
     * 查询默认全局模型配置。
     * 若未设置默认模型，返回空 Map（chat_agent 回退到环境变量）。
     */
    private Map<String, Object> queryDefaultModel(String ignoredUserId) {
        try {
            Optional<ModelConfig> opt = modelConfigRepository.findDefault();
            if (opt.isPresent()) {
                ModelConfig mc = opt.get();
                Map<String, Object> result = new LinkedHashMap<>();
                result.put("model", mc.getModel());
                result.put("base_url", mc.getBaseUrl());
                result.put("api_key", mc.getApiKey());
                result.put("provider", mc.getProvider());
                log.info("加载默认模型配置: name={}, model={}", mc.getName(), mc.getModel());
                return result;
            }
        } catch (Exception e) {
            log.warn("查询默认模型配置失败: error={}", e.getMessage());
        }
        return Map.of();
    }

    private List<Map<String, Object>> queryAgents(String groupId) {
        try {
            String sql = "SELECT a.name, a.system_prompt, a.tags, " +
                    "a.nickname, a.gender, a.personality, a.hobbies, a.birth_date, a.avatar, " +
                    "a.model_config_id, a.asr_model_config_id, a.tts_model_config_id, a.tts_speaker, " +
                    "a.avatar_engine, a.digital_human_id, dh.avatar_name AS liteavatar_name, " +
                    "dh.preview_url AS dh_preview_url, " +
                    "dh.liveact_play_threshold AS dh_liveact_play_threshold " +
                    "FROM group_members gm " +
                    "JOIN agents a ON gm.agent_id = a.id " +
                    "LEFT JOIN digital_humans dh ON dh.id = a.digital_human_id " +
                    "WHERE gm.group_id = ? AND (a.char_type IS NULL OR a.char_type = 'AI' OR a.char_type = '') " +
                    "ORDER BY gm.is_host DESC, a.name ASC";
            List<Map<String, Object>> rows = jdbcTemplate.queryForList(sql, groupId);
            List<Map<String, Object>> agents = new ArrayList<>();
            for (Map<String, Object> row : rows) {
                Map<String, Object> agent = new LinkedHashMap<>();
                agent.put("name", row.getOrDefault("name", ""));
                agent.put("system_prompt", row.getOrDefault("system_prompt", ""));
                Object tagsObj = row.get("tags");
                List<String> tagList = new ArrayList<>();
                if (tagsObj != null) {
                    String tagsStr = tagsObj.toString().trim();
                    if (!tagsStr.isEmpty()) {
                        for (String tag : tagsStr.split(",")) {
                            String trimmed = tag.trim();
                            if (!trimmed.isEmpty()) tagList.add(trimmed);
                        }
                    }
                }
                agent.put("tags", tagList);
                agent.put("nickname", row.getOrDefault("nickname", ""));
                agent.put("gender", row.getOrDefault("gender", ""));
                agent.put("personality", row.getOrDefault("personality", ""));
                agent.put("hobbies", row.getOrDefault("hobbies", ""));
                agent.put("birth_date", row.getOrDefault("birth_date", ""));
                agent.put("avatar", row.getOrDefault("avatar", ""));

                // 绑定角色专属 text 模型配置
                attachBoundModel(agent, row.get("model_config_id"), "llm");
                attachBoundModel(agent, row.get("asr_model_config_id"), "asr");
                attachBoundModel(agent, row.get("tts_model_config_id"), "tts");
                String agentTtsSpeaker = row.get("tts_speaker") != null ? row.get("tts_speaker").toString().trim() : "";
                if (!agentTtsSpeaker.isEmpty()) {
                    agent.put("tts_speaker", agentTtsSpeaker);
                }
                attachTtsClone(agent, row.get("tts_model_config_id"), agentTtsSpeaker);

                String avatarEngine = row.get("avatar_engine") != null ? row.get("avatar_engine").toString().trim() : "live2d";
                if (avatarEngine.isEmpty()) avatarEngine = "live2d";
                agent.put("avatar_engine", avatarEngine);
                String digitalHumanId = row.get("digital_human_id") != null ? row.get("digital_human_id").toString().trim() : "";
                if (!digitalHumanId.isEmpty()) {
                    agent.put("digital_human_id", digitalHumanId);
                }
                // LiveAct 数字人预览图（传给 Python 用于 start-stream）
                Object dhPreviewUrl = row.get("dh_preview_url");
                if (dhPreviewUrl != null && !dhPreviewUrl.toString().isBlank()) {
                    agent.put("preview_url", dhPreviewUrl.toString().trim());
                }
                Object dhPlayThreshold = row.get("dh_liveact_play_threshold");
                if (dhPlayThreshold != null) {
                    int threshold = ((Number) dhPlayThreshold).intValue();
                    agent.put("liveact_play_threshold", threshold);
                }
                Object liteavatarName = row.get("liteavatar_name");
                if (liteavatarName != null && !liteavatarName.toString().isBlank()) {
                    agent.put("liteavatar_name", liteavatarName.toString().trim());
                }

                agents.add(agent);
            }
            return agents;
        } catch (Exception e) {
            log.error("查询参与角色失败: group_id={}, error={}", groupId, e.getMessage(), e);
            return Collections.emptyList();
        }
    }

    private void attachBoundModel(Map<String, Object> agent, Object modelConfigIdObj, String prefix) {
        if (modelConfigIdObj == null) {
            return;
        }
        try {
            Long modelConfigId = ((Number) modelConfigIdObj).longValue();
            Optional<ModelConfig> mcOpt = modelConfigRepository.findById(modelConfigId);
            if (mcOpt.isPresent()) {
                ModelConfig mc = mcOpt.get();
                agent.put(prefix + "_model", mc.getModel());
                agent.put(prefix + "_base_url", mc.getBaseUrl());
                agent.put(prefix + "_api_key", mc.getApiKey());
                agent.put(prefix + "_provider", mc.getProvider() != null ? mc.getProvider() : "openai");
                if ("tts".equals(prefix)) {
                    String modelSpeaker = mc.getTtsSpeaker() != null ? mc.getTtsSpeaker().trim() : "";
                    if (!modelSpeaker.isEmpty()) {
                        agent.put("tts_model_speaker", modelSpeaker);
                    }
                    String options = mc.getTtsSpeakerOptions() != null ? mc.getTtsSpeakerOptions().trim() : "";
                    if (!options.isEmpty()) {
                        agent.put("tts_speaker_options", options);
                    }
                    if (!agent.containsKey("tts_speaker") && !modelSpeaker.isEmpty()) {
                        agent.put("tts_speaker", modelSpeaker);
                    }
                    // ★ 新增：TTS 模式 / 指令 / 语言
                    String ttsMode = mc.getTtsMode() != null ? mc.getTtsMode().trim().toLowerCase() : "clone";
                    agent.put("tts_mode", ttsMode);
                    String ttsInstruct = mc.getTtsInstruct() != null ? mc.getTtsInstruct().trim() : "";
                    if (!ttsInstruct.isEmpty()) {
                        agent.put("tts_instruct", ttsInstruct);
                    }
                    String ttsLanguage = mc.getTtsLanguage() != null ? mc.getTtsLanguage().trim() : "";
                    if (!ttsLanguage.isEmpty() && !"auto".equalsIgnoreCase(ttsLanguage)) {
                        agent.put("tts_language", ttsLanguage);
                    }
                }
                log.debug("角色 {} 绑定 {} 模型: provider={}, model={}",
                        agent.get("name"), prefix, mc.getProvider(), mc.getModel());
            }
        } catch (Exception e) {
            log.warn("读取角色 {} 的 {} 模型配置失败: {}", agent.get("name"), prefix, e.getMessage());
        }
    }

    /** 附加克隆音色 URL / 文稿，供 chat_agent 合成时拉取。
     *  preset 模式下不加载克隆音色（CustomVoice 用内置 speaker）。 */
    private void attachTtsClone(Map<String, Object> agent, Object modelConfigIdObj, String preferredSpeaker) {
        if (modelConfigIdObj == null) {
            return;
        }
        try {
            Long modelConfigId = ((Number) modelConfigIdObj).longValue();
            // preset 模式跳过克隆
            String ttsMode = agent.get("tts_mode") != null ? agent.get("tts_mode").toString() : "clone";
            if ("preset".equals(ttsMode)) {
                return;
            }
            String speaker = preferredSpeaker;
            if (speaker == null || speaker.isBlank()) {
                Object existing = agent.get("tts_speaker");
                speaker = existing != null ? existing.toString() : "";
            }
            Optional<TtsVoice> voiceOpt = ttsVoiceService.resolveCloneVoice(modelConfigId, speaker);
            if (voiceOpt.isEmpty()) {
                return;
            }
            TtsVoice voice = voiceOpt.get();
            agent.put("tts_ref_audio_url", voice.getRefAudioUrl());
            agent.put("tts_ref_text", voice.getRefText());
            if (!agent.containsKey("tts_speaker") || agent.get("tts_speaker") == null
                    || agent.get("tts_speaker").toString().isBlank()) {
                agent.put("tts_speaker", voice.getName());
            }
        } catch (Exception e) {
            log.warn("读取角色 {} 的 TTS 克隆音色失败: {}", agent.get("name"), e.getMessage());
        }
    }
}
