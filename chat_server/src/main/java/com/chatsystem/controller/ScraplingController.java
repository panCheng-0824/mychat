package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.service.AuthSupport;
import com.chatsystem.service.ScrapeFormatService;
import com.chatsystem.service.ScrapeLoginProfileService;
import com.chatsystem.service.ScrapeTaskService;
import com.chatsystem.service.ScraplingAgentClient;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Scrapling 网页抓取 API —— 抓取/登录代理 bot-agent；
 * 登录配置与抓取任务持久化在 chat_server 数据库（按用户隔离）。
 */
@RestController
@RequestMapping("/api/scrapling")
public class ScraplingController {

    private static final Logger log = LoggerFactory.getLogger(ScraplingController.class);
    private final ScraplingAgentClient scraplingAgentClient;
    private final ScrapeTaskService scrapeTaskService;
    private final ScrapeLoginProfileService scrapeLoginProfileService;
    private final ScrapeFormatService scrapeFormatService;
    private final AuthSupport authSupport;

    public ScraplingController(
            ScraplingAgentClient scraplingAgentClient,
            ScrapeTaskService scrapeTaskService,
            ScrapeLoginProfileService scrapeLoginProfileService,
            ScrapeFormatService scrapeFormatService,
            AuthSupport authSupport) {
        this.scraplingAgentClient = scraplingAgentClient;
        this.scrapeTaskService = scrapeTaskService;
        this.scrapeLoginProfileService = scrapeLoginProfileService;
        this.scrapeFormatService = scrapeFormatService;
        this.authSupport = authSupport;
    }

    @GetMapping("/status")
    public ApiResponse<Map<String, Object>> status() {
        log.info("GET /api/scrapling/status");
        Map<String, Object> result = scraplingAgentClient.getStatus();
        if (result.containsKey("error")) {
            return ApiResponse.error(503, result.get("error").toString());
        }
        return ApiResponse.success("状态查询完成", result);
    }

    @PostMapping("/fetch")
    public ApiResponse<Map<String, Object>> fetch(@RequestBody Map<String, Object> body) {
        String url = getString(body, "url");
        log.info("POST /api/scrapling/fetch: url={}, mode={}", url, body.get("mode"));
        if (url == null || url.isBlank()) {
            return ApiResponse.error(400, "url 不能为空");
        }
        Map<String, Object> result = scraplingAgentClient.fetch(body);
        if (result.containsKey("error")) {
            return ApiResponse.error(503, result.get("error").toString());
        }
        return ApiResponse.success("抓取完成", result);
    }

    @PostMapping("/format")
    public ApiResponse<Map<String, Object>> format(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        authSupport.requireUsername(authorization);
        String content = getString(body, "content");
        String source = getString(body, "source");
        String url = getString(body, "url");
        String instruction = getString(body, "instruction");
        String outputFormat = getString(body, "output_format");
        log.info("POST /api/scrapling/format: source={}, output_format={}", source, outputFormat);
        if (content == null || content.isBlank()) {
            return ApiResponse.error(400, "content 不能为空");
        }
        try {
            Long modelConfigId = parseLong(body.get("model_config_id"));
            Map<String, Object> result = scrapeFormatService.format(
                    modelConfigId, source, outputFormat, content, url, instruction);
            return ApiResponse.success("格式化完成", result);
        } catch (IllegalArgumentException e) {
            return ApiResponse.error(400, e.getMessage());
        } catch (Exception e) {
            log.error("AI 格式化失败: {}", e.getMessage(), e);
            return ApiResponse.error(503, e.getMessage());
        }
    }

    @PostMapping("/select")
    public ApiResponse<Map<String, Object>> select(@RequestBody Map<String, Object> body) {
        String url = getString(body, "url");
        log.info("POST /api/scrapling/select: url={}", url);
        if (url == null || url.isBlank()) {
            return ApiResponse.error(400, "url 不能为空");
        }
        Object selectors = body.get("selectors");
        if (!(selectors instanceof Map<?, ?> selectorMap) || selectorMap.isEmpty()) {
            return ApiResponse.error(400, "selectors 不能为空");
        }
        Map<String, Object> result = scraplingAgentClient.select(body);
        if (result.containsKey("error")) {
            return ApiResponse.error(503, result.get("error").toString());
        }
        return ApiResponse.success("提取完成", result);
    }

    @PostMapping("/request")
    public ApiResponse<Map<String, Object>> request(@RequestBody Map<String, Object> body) {
        String url = getString(body, "url");
        String method = getString(body, "method");
        log.info("POST /api/scrapling/request: method={}, url={}", method, url);
        if (url == null || url.isBlank()) {
            return ApiResponse.error(400, "url 不能为空");
        }
        if (method != null && !method.isBlank()) {
            String normalized = method.trim().toUpperCase();
            if (!"GET".equals(normalized) && !"POST".equals(normalized)) {
                return ApiResponse.error(400, "method 仅支持 GET 或 POST");
            }
            body.put("method", normalized);
        }
        Map<String, Object> result = scraplingAgentClient.request(body);
        if (result.containsKey("error")) {
            return ApiResponse.error(503, result.get("error").toString());
        }
        return ApiResponse.success("接口请求完成", result);
    }

    @PostMapping("/auth/start")
    public ApiResponse<Map<String, Object>> authStart(@RequestBody(required = false) Map<String, Object> body) {
        log.info("POST /api/scrapling/auth/start");
        Map<String, Object> payload = body != null ? body : Map.of();
        Map<String, Object> result = scraplingAgentClient.authStart(payload);
        if (result.containsKey("error")) {
            return ApiResponse.error(503, result.get("error").toString());
        }
        return ApiResponse.success("登录窗口已打开", result);
    }

    @PostMapping("/auth/finish")
    public ApiResponse<Map<String, Object>> authFinish(@RequestBody Map<String, Object> body) {
        log.info("POST /api/scrapling/auth/finish: session_id={}", body.get("session_id"));
        Map<String, Object> result = scraplingAgentClient.authFinish(body);
        if (result.containsKey("error")) {
            return ApiResponse.error(503, result.get("error").toString());
        }
        return ApiResponse.success("登录态已保存", result);
    }

    @PostMapping("/auth/cancel")
    public ApiResponse<Map<String, Object>> authCancel(@RequestBody Map<String, Object> body) {
        log.info("POST /api/scrapling/auth/cancel: session_id={}", body.get("session_id"));
        Map<String, Object> result = scraplingAgentClient.authCancel(body);
        if (result.containsKey("error")) {
            return ApiResponse.error(503, result.get("error").toString());
        }
        return ApiResponse.success("登录已取消", result);
    }

    // ---------- 小红书 API 示例（xhshow + 官方 Web API）----------

    @GetMapping("/xhs/status")
    public ApiResponse<Map<String, Object>> xhsStatus() {
        log.info("GET /api/scrapling/xhs/status");
        Map<String, Object> result = scraplingAgentClient.getXhsStatus();
        if (result.containsKey("error")) {
            return ApiResponse.error(503, result.get("error").toString());
        }
        return ApiResponse.success("小红书模块状态", result);
    }

    @PostMapping("/xhs/search")
    public ApiResponse<Map<String, Object>> xhsSearch(@RequestBody Map<String, Object> body) {
        log.info("POST /api/scrapling/xhs/search: keyword={}", body.get("keyword"));
        Map<String, Object> result = scraplingAgentClient.xhsSearch(body);
        if (result.containsKey("error")) {
            return ApiResponse.error(503, result.get("error").toString());
        }
        return ApiResponse.success("搜索完成", result);
    }

    @PostMapping("/xhs/note")
    public ApiResponse<Map<String, Object>> xhsNote(@RequestBody Map<String, Object> body) {
        log.info("POST /api/scrapling/xhs/note: note_id={}", body.get("note_id"));
        Map<String, Object> result = scraplingAgentClient.xhsNote(body);
        if (result.containsKey("error")) {
            return ApiResponse.error(503, result.get("error").toString());
        }
        return ApiResponse.success("笔记详情", result);
    }

    @PostMapping("/xhs/comments")
    public ApiResponse<Map<String, Object>> xhsComments(@RequestBody Map<String, Object> body) {
        log.info("POST /api/scrapling/xhs/comments: note_id={}", body.get("note_id"));
        Map<String, Object> result = scraplingAgentClient.xhsComments(body);
        if (result.containsKey("error")) {
            return ApiResponse.error(503, result.get("error").toString());
        }
        return ApiResponse.success("评论列表", result);
    }

    // ---------- 站点登录配置 ----------

    @GetMapping("/login-profiles")
    public ApiResponse<Map<String, Object>> listLoginProfiles(
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        List<Map<String, Object>> profiles = scrapeLoginProfileService.listProfiles(username);
        return ApiResponse.success("登录配置列表", Map.of("profiles", profiles, "count", profiles.size()));
    }

    @GetMapping("/login-profiles/{profileId}")
    public ApiResponse<Map<String, Object>> getLoginProfile(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @PathVariable String profileId) {
        String username = authSupport.requireUsername(authorization);
        Map<String, Object> profile = scrapeLoginProfileService.getProfile(username, profileId);
        return ApiResponse.success("登录配置", Map.of("profile", profile));
    }

    @PostMapping("/login-profiles/{profileId}/probe")
    public ApiResponse<Map<String, Object>> probeLoginProfile(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @PathVariable String profileId) {
        String username = authSupport.requireUsername(authorization);
        Map<String, Object> profile = scrapeLoginProfileService.probeProfile(username, profileId);
        return ApiResponse.success("登录态探活完成", Map.of("profile", profile));
    }

    @PostMapping("/login-profiles/upsert")
    public ApiResponse<Map<String, Object>> upsertLoginProfile(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        Map<String, Object> profile = scrapeLoginProfileService.upsertProfile(username, body);
        return ApiResponse.success("登录配置已保存", Map.of("profile", profile));
    }

    @DeleteMapping("/login-profiles/{profileId}")
    public ApiResponse<Map<String, Object>> deleteLoginProfile(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @PathVariable String profileId) {
        String username = authSupport.requireUsername(authorization);
        scrapeLoginProfileService.deleteProfile(username, profileId);
        return ApiResponse.success("登录配置已删除", Map.of("profile_id", profileId));
    }

    @PostMapping("/login-profiles/import")
    public ApiResponse<Map<String, Object>> importLoginProfile(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        Map<String, Object> profile = scrapeLoginProfileService.importProfile(username, body);
        return ApiResponse.success("登录配置已导入", Map.of("profile", profile));
    }

    @GetMapping("/login-profiles/{profileId}/export")
    public ApiResponse<Map<String, Object>> exportLoginProfile(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @PathVariable String profileId) {
        String username = authSupport.requireUsername(authorization);
        Map<String, Object> exported = scrapeLoginProfileService.exportProfile(username, profileId);
        return ApiResponse.success("登录配置导出", Map.of("export", exported));
    }

    // ---------- 抓取任务 ----------

    @GetMapping("/tasks")
    public ApiResponse<Map<String, Object>> listTasks(
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        List<Map<String, Object>> tasks = scrapeTaskService.listTasks(username);
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("tasks", tasks);
        payload.put("count", tasks.size());
        return ApiResponse.success("任务列表", payload);
    }

    @GetMapping("/tasks/{taskId}")
    public ApiResponse<Map<String, Object>> getTask(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @PathVariable String taskId) {
        String username = authSupport.requireUsername(authorization);
        Map<String, Object> task = scrapeTaskService.getTask(username, taskId);
        return ApiResponse.success("任务详情", Map.of("task", task));
    }

    @PostMapping("/tasks/upsert")
    public ApiResponse<Map<String, Object>> upsertTask(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        Map<String, Object> task = scrapeTaskService.upsertTask(username, body);
        return ApiResponse.success("任务已保存", Map.of("task", task));
    }

    @DeleteMapping("/tasks/{taskId}")
    public ApiResponse<Map<String, Object>> deleteTask(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @PathVariable String taskId) {
        String username = authSupport.requireUsername(authorization);
        scrapeTaskService.deleteTask(username, taskId);
        return ApiResponse.success("任务已删除", Map.of("task_id", taskId));
    }

    @PostMapping("/tasks/import")
    public ApiResponse<Map<String, Object>> importTask(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        Map<String, Object> task = scrapeTaskService.importTask(username, body);
        return ApiResponse.success("任务已导入", Map.of("task", task));
    }

    @GetMapping("/tasks/{taskId}/export")
    public ApiResponse<Map<String, Object>> exportTask(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @PathVariable String taskId) {
        String username = authSupport.requireUsername(authorization);
        Map<String, Object> exported = scrapeTaskService.exportTask(username, taskId);
        return ApiResponse.success("任务导出", Map.of("export", exported));
    }

    private String getString(Map<String, Object> map, String key) {
        Object v = map.get(key);
        return v != null ? v.toString() : null;
    }

    private Long parseLong(Object value) {
        if (value == null) {
            return null;
        }
        if (value instanceof Number number) {
            return number.longValue();
        }
        String text = value.toString().trim();
        if (text.isEmpty()) {
            return null;
        }
        try {
            return Long.parseLong(text);
        } catch (NumberFormatException e) {
            throw new IllegalArgumentException("model_config_id 格式无效");
        }
    }
}
