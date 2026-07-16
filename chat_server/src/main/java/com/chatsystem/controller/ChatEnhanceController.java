package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.service.ChatEnhanceService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.util.Map;

/**
 * 聊天增强 API —— 供 chat_agent 回调（采集任务等）。
 *
 * <p>与面向用户的 ScraplingController 分离，避免把内部回调混进页面操作接口。
 */
@RestController
@RequestMapping("/api/groups/{groupId}/enhance")
public class ChatEnhanceController {

    private static final Logger log = LoggerFactory.getLogger(ChatEnhanceController.class);

    private final ChatEnhanceService chatEnhanceService;

    public ChatEnhanceController(ChatEnhanceService chatEnhanceService) {
        this.chatEnhanceService = chatEnhanceService;
    }

    /**
     * 聊天触发的后台采集。
     * 鉴权：Header X-Internal-Token（配置 enhance.internal-token；空则开发模式放行）。
     */
    @PostMapping("/scrape")
    public ApiResponse<Map<String, Object>> scrape(
            @PathVariable String groupId,
            @RequestHeader(value = "X-Internal-Token", required = false) String internalToken,
            @RequestBody Map<String, Object> body) {
        log.info("POST /api/groups/{}/enhance/scrape body={}", groupId, body);
        if (!chatEnhanceService.checkInternalToken(internalToken)) {
            return ApiResponse.error(401, "内部服务令牌无效");
        }
        String keyword = body.get("keyword") != null ? body.get("keyword").toString().trim() : "";
        if (keyword.isBlank()) {
            log.warn("[enhance] scrape 缺少 keyword: groupId={}", groupId);
            return ApiResponse.error(400, "keyword 不能为空");
        }
        String source = body.get("source") != null ? body.get("source").toString() : "xhs";
        String runId = body.get("run_id") != null ? body.get("run_id").toString() : "";
        String sessionId = body.get("session_id") != null ? body.get("session_id").toString() : "";

        Map<String, Object> accepted = chatEnhanceService.acceptScrapeJob(
                groupId, keyword, source, runId, sessionId);
        return ApiResponse.success("采集任务已受理", accepted);
    }
}
