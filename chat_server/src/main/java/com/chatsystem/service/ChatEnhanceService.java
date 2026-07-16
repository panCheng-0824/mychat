package com.chatsystem.service;

import com.chatsystem.model.Message;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;

/**
 * 聊天增强服务 —— 处理「聊天触发的后台采集」等长任务。
 *
 * <p>设计原则：
 * <ul>
 *   <li>受理立即返回，真正抓取异步执行，避免卡住 chat_agent SSE</li>
 *   <li>结果写回群消息 + Redis 热数据，用户刷新或轮询即可看到</li>
 *   <li>失败也回灌一条说明消息，便于观测与重试</li>
 * </ul>
 */
@Service
public class ChatEnhanceService {

    private static final Logger log = LoggerFactory.getLogger(ChatEnhanceService.class);

    private final ScraplingAgentClient scraplingAgentClient;
    private final MessageService messageService;
    private final RedisService redisService;

    /** 与 chat_agent INTERNAL_SERVICE_TOKEN 对齐；为空则开发环境不校验 */
    @Value("${enhance.internal-token:}")
    private String internalToken;

    public ChatEnhanceService(
            ScraplingAgentClient scraplingAgentClient,
            MessageService messageService,
            RedisService redisService) {
        this.scraplingAgentClient = scraplingAgentClient;
        this.messageService = messageService;
        this.redisService = redisService;
    }

    public boolean checkInternalToken(String headerToken) {
        if (internalToken == null || internalToken.isBlank()) {
            log.debug("[enhance] internal-token 未配置，跳过校验（仅建议本地开发）");
            return true;
        }
        boolean ok = internalToken.equals(headerToken);
        if (!ok) {
            log.warn("[enhance] internal-token 校验失败");
        }
        return ok;
    }

    /**
     * 受理采集任务：生成 taskId 后异步执行，立即返回。
     */
    public Map<String, Object> acceptScrapeJob(
            String groupId,
            String keyword,
            String source,
            String runId,
            String sessionId) {
        String taskId = "scrape_" + UUID.randomUUID().toString().substring(0, 10);
        String src = (source == null || source.isBlank()) ? "xhs" : source.trim();
        String kw = keyword == null ? "" : keyword.trim();

        log.info(
                "[enhance] 受理采集任务: taskId={}, groupId={}, source={}, keyword='{}', runId={}",
                taskId, groupId, src, kw, runId);

        // 先发一条「进行中」系统消息，避免用户以为没反应
        persistAgentMessage(
                groupId,
                sessionId,
                "采集助手",
                "【采集进行中】正在后台搜索「" + kw + "」（任务 " + taskId + "）…",
                runId,
                taskId
        );

        // 异步执行；不依赖调用方等待
        CompletableFuture.runAsync(() -> runScrapeAndPostBack(groupId, kw, src, runId, sessionId, taskId));

        Map<String, Object> accepted = new LinkedHashMap<>();
        accepted.put("accepted", true);
        accepted.put("task_id", taskId);
        accepted.put("group_id", groupId);
        accepted.put("keyword", kw);
        accepted.put("source", src);
        accepted.put("run_id", runId);
        accepted.put("status", "queued");
        return accepted;
    }

    /**
     * 执行 Scrapling 搜索并回灌结果消息。
     * 注意：此处不能抛到外层打断 HTTP；所有异常本地消化。
     */
    void runScrapeAndPostBack(
            String groupId,
            String keyword,
            String source,
            String runId,
            String sessionId,
            String taskId) {
        long t0 = System.currentTimeMillis();
        log.info("[enhance] 开始执行采集: taskId={}, source={}, keyword='{}'", taskId, source, keyword);
        try {
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("keyword", keyword);
            body.put("page", 1);
            body.put("sort", "general");

            Map<String, Object> result;
            if ("xhs".equalsIgnoreCase(source)) {
                result = scraplingAgentClient.xhsSearch(body);
            } else {
                log.warn("[enhance] 暂不支持的 source={}，回退 xhs", source);
                result = scraplingAgentClient.xhsSearch(body);
            }

            if (result != null && result.containsKey("error")) {
                String err = String.valueOf(result.get("error"));
                log.error("[enhance] 采集失败: taskId={}, error={}", taskId, err);
                persistAgentMessage(
                        groupId,
                        sessionId,
                        "采集助手",
                        "【采集失败】关键词「" + keyword + "」：" + err + "（任务 " + taskId + "）",
                        runId,
                        taskId
                );
                return;
            }

            String summary = formatScrapeSummary(keyword, result);
            persistAgentMessage(groupId, sessionId, "采集助手", summary, runId, taskId);
            log.info(
                    "[enhance] 采集完成并回灌: taskId={}, elapsed={}ms, summary_len={}",
                    taskId, System.currentTimeMillis() - t0, summary.length());
        } catch (Exception e) {
            log.error("[enhance] 采集异常: taskId={}, error={}", taskId, e.getMessage(), e);
            try {
                persistAgentMessage(
                        groupId,
                        sessionId,
                        "采集助手",
                        "【采集异常】关键词「" + keyword + "」：" + e.getMessage() + "（任务 " + taskId + "）",
                        runId,
                        taskId
                );
            } catch (Exception persistErr) {
                log.error("[enhance] 失败消息也无法落库: {}", persistErr.getMessage(), persistErr);
            }
        }
    }

    @SuppressWarnings("unchecked")
    private String formatScrapeSummary(String keyword, Map<String, Object> result) {
        if (result == null) {
            return "【采集结果】关键词「" + keyword + "」：无返回数据。";
        }
        Object notesObj = result.get("notes");
        if (!(notesObj instanceof List<?> notes) || notes.isEmpty()) {
            return "【采集结果】关键词「" + keyword + "」：未找到相关笔记。";
        }

        StringBuilder sb = new StringBuilder();
        sb.append("【采集结果】关键词「").append(keyword).append("」共 ")
                .append(notes.size()).append(" 条（展示前 ")
                .append(Math.min(5, notes.size())).append(" 条）：\n");

        int i = 0;
        for (Object item : notes) {
            if (i >= 5) {
                break;
            }
            if (!(item instanceof Map<?, ?> note)) {
                continue;
            }
            // Map<?,?> 的 getOrDefault 返回值是 capture，不能嵌套传给另一个 getOrDefault
            String title = mapStr(note, "title", mapStr(note, "display_title", "无标题"));
            String url = mapStr(note, "note_url", mapStr(note, "url", ""));
            String liked = mapStr(note, "liked_count", mapStr(note, "likes", ""));
            sb.append(i + 1).append(". ").append(title);
            if (!url.isBlank() && !"null".equals(url)) {
                sb.append("\n   ").append(url);
            }
            if (!liked.isBlank() && !"null".equals(liked)) {
                sb.append("\n   点赞: ").append(liked);
            }
            sb.append("\n");
            i++;
        }
        return sb.toString().trim();
    }

    /** 从通配 Map 安全取字符串，避免 getOrDefault 的 capture 类型不兼容 */
    private static String mapStr(Map<?, ?> map, String key, String fallback) {
        Object v = map.get(key);
        if (v == null) {
            return fallback != null ? fallback : "";
        }
        String s = String.valueOf(v);
        return s.isBlank() || "null".equals(s) ? (fallback != null ? fallback : "") : s;
    }

    private void persistAgentMessage(
            String groupId,
            String sessionId,
            String senderName,
            String content,
            String runId,
            String taskId) {
        Message msg = new Message();
        msg.setGroupId(groupId);
        msg.setSessionId(sessionId != null ? sessionId : "");
        msg.setSenderType("AGENT");
        msg.setSenderName(senderName);
        msg.setContent(content);
        msg.setChatMessageId("enhance_" + taskId + "_" + UUID.randomUUID().toString().substring(0, 6));
        Message saved = messageService.saveMessage(msg);

        Map<String, Object> redisMsg = new LinkedHashMap<>();
        redisMsg.put("sender_type", "AGENT");
        redisMsg.put("sender_name", senderName);
        redisMsg.put("content", content);
        redisMsg.put("round", saved.getRound());
        redisMsg.put("created_at", saved.getCreatedAt());
        redisMsg.put("chat_message_id", saved.getChatMessageId());
        redisMsg.put("run_id", runId != null ? runId : "");
        redisMsg.put("enhance_task_id", taskId);
        redisService.appendGroupMessage(groupId, redisMsg);

        log.info(
                "[enhance] 消息已落库: groupId={}, dbId={}, taskId={}, runId={}, len={}",
                groupId, saved.getId(), taskId, runId, content.length());
    }
}
