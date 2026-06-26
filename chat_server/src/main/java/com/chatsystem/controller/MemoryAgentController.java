package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.service.MemoryAgentClient;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.util.Map;

/**
 * Memory Agent 操作 API —— 供 Web 前端调用，
 * 将请求转发到 chat_bot_agent 的 MCP 工具执行。
 *
 * <p>端点列表：
 * <ul>
 *   <li>POST /api/memory-agent/ingest  —— 内容入库</li>
 *   <li>POST /api/memory-agent/search  —— 记忆检索</li>
 *   <li>GET  /api/memory-agent/status/{tenantId} —— 状态查询</li>
 * </ul>
 */
@RestController
@RequestMapping("/api/memory-agent")
public class MemoryAgentController {

    private static final Logger log = LoggerFactory.getLogger(MemoryAgentController.class);
    private final MemoryAgentClient memoryAgentClient;

    public MemoryAgentController(MemoryAgentClient memoryAgentClient) {
        this.memoryAgentClient = memoryAgentClient;
    }

    /**
     * 内容入库 —— 将对话文本写入长期记忆存储。
     *
     * <p>请求体示例：
     * <pre>
     * {
     *   "tenant_id": "group-abc",
     *   "content": "用户：PostgreSQL 的查询优化有哪些方法？\nAI：可以从索引、查询计划、连接池入手...",
     *   "session_id": "web-debug-001",
     *   "force": false
     * }
     * </pre>
     */
    @PostMapping("/ingest")
    public ApiResponse<Map<String, Object>> ingest(@RequestBody Map<String, Object> body) {
        String tenantId = getString(body, "tenant_id");
        String content = getString(body, "content");
        String sessionId = getString(body, "session_id");
        @SuppressWarnings("unchecked")
        Map<String, Object> windowInfo = (Map<String, Object>) body.getOrDefault("window_info", Map.of());
        boolean force = Boolean.TRUE.equals(body.get("force"));

        log.info("POST /api/memory-agent/ingest: tenant={}, content_len={}", tenantId,
                content != null ? content.length() : 0);

        if (tenantId == null || tenantId.isBlank() || content == null || content.isBlank()) {
            return ApiResponse.error(400,"tenant_id 和 content 不能为空");
        }

        Map<String, Object> result = memoryAgentClient.ingest(tenantId, content, sessionId, windowInfo, force);

        if (result.containsKey("error")) {
            return ApiResponse.error(400,result.get("error").toString());
        }
        return ApiResponse.success("入库成功", result);
    }

    /**
     * 记忆检索 —— 从长期记忆中搜索相关内容。
     *
     * <p>请求体示例：
     * <pre>
     * {
     *   "tenant_id": "group-abc",
     *   "query": "PostgreSQL 查询优化",
     *   "top_k": 5,
     *   "score_threshold": 3.0
     * }
     * </pre>
     */
    @PostMapping("/search")
    public ApiResponse<Map<String, Object>> search(@RequestBody Map<String, Object> body) {
        String tenantId = getString(body, "tenant_id");
        String query = getString(body, "query");
        int topK = getInt(body, "top_k", 5);
        double scoreThreshold = getDouble(body, "score_threshold", 3.0);

        log.info("POST /api/memory-agent/search: tenant={}, query={}", tenantId, query);

        if (tenantId == null || tenantId.isBlank() || query == null || query.isBlank()) {
            return ApiResponse.error(400,"tenant_id 和 query 不能为空");
        }

        Map<String, Object> result = memoryAgentClient.search(tenantId, query, topK, scoreThreshold);

        if (result.containsKey("error")) {
            return ApiResponse.error(400,result.get("error").toString());
        }
        return ApiResponse.success("搜索完成", result);
    }

    /**
     * 状态查询 —— 查看指定租户的记忆统计信息。
     */
    @GetMapping("/status/{tenantId}")
    public ApiResponse<Map<String, Object>> status(@PathVariable String tenantId) {
        log.info("GET /api/memory-agent/status/{}", tenantId);

        if (tenantId == null || tenantId.isBlank()) {
            return ApiResponse.error("tenantId 不能为空");
        }

        Map<String, Object> result = memoryAgentClient.status(tenantId);
        return ApiResponse.success("状态查询完成", result);
    }

    // ---- 辅助方法 ----

    private String getString(Map<String, Object> map, String key) {
        Object v = map.get(key);
        return v != null ? v.toString() : null;
    }

    private int getInt(Map<String, Object> map, String key, int defaultValue) {
        Object v = map.get(key);
        if (v instanceof Number n) return n.intValue();
        if (v != null) {
            try { return Integer.parseInt(v.toString()); } catch (NumberFormatException ignored) {}
        }
        return defaultValue;
    }

    private double getDouble(Map<String, Object> map, String key, double defaultValue) {
        Object v = map.get(key);
        if (v instanceof Number n) return n.doubleValue();
        if (v != null) {
            try { return Double.parseDouble(v.toString()); } catch (NumberFormatException ignored) {}
        }
        return defaultValue;
    }
}
