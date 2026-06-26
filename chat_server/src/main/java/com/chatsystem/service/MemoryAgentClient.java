package com.chatsystem.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;

import java.time.Duration;
import java.util.Map;

/**
 * Memory Agent MCP 代理客户端 —— 将 chat_server 的 REST 请求转发为
 * chat_bot_agent 的 MCP JSON-RPC tools/call 协议。
 *
 * <p>chat_bot_agent 的 MCP 端点：
 * <pre>
 *   POST /mcp
 *   {"method": "tools/call", "params": {"name": "memory_ingest", "arguments": {...}}}
 *   响应: {"content": [{"type": "text", "text": "..."}]}
 * </pre>
 */
@Service
public class MemoryAgentClient {

    private static final Logger log = LoggerFactory.getLogger(MemoryAgentClient.class);

    @Value("${chat-bot-agent.base-url:http://localhost:5002}")
    private String botAgentBaseUrl;

    @Value("${chat-bot-agent.read-timeout:30000}")
    private int readTimeout;

    @Value("${chat-bot-agent.connect-timeout:5000}")
    private int connectTimeout;

    private static final String MCP_PATH = "/mcp";
    private final ObjectMapper objectMapper = new ObjectMapper();
    private volatile RestClient restClient;

    private RestClient getRestClient() {
        if (restClient == null) {
            synchronized (this) {
                if (restClient == null) {
                    log.info("初始化 MemoryAgentClient: base_url={}, connect_timeout={}ms, read_timeout={}ms",
                            botAgentBaseUrl, connectTimeout, readTimeout);
                    SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
                    factory.setConnectTimeout(Duration.ofMillis(connectTimeout));
                    factory.setReadTimeout(Duration.ofMillis(readTimeout));
                    restClient = RestClient.builder()
                            .requestFactory(factory)
                            .baseUrl(botAgentBaseUrl)
                            .build();
                }
            }
        }
        return restClient;
    }

    /**
     * 调用 MCP 工具并返回解析后的 body 字典。
     *
     * @param toolName  MCP 工具名，如 memory_ingest / memory_search / memory_status
     * @param arguments 工具参数字典
     * @return 解析后的响应 Map，失败返回包含 error 键的 Map
     */
    @SuppressWarnings("unchecked")
    Map<String, Object> callTool(String toolName, Map<String, Object> arguments) {
        Map<String, Object> body = Map.of(
                "method", "tools/call",
                "params", Map.of("name", toolName, "arguments", arguments)
        );

        try {
            Map<String, Object> mcpResponse = getRestClient().post()
                    .uri(MCP_PATH)
                    .contentType(MediaType.APPLICATION_JSON)
                    .body(body)
                    .exchange((req, resp) -> {
                        if (!resp.getStatusCode().is2xxSuccessful()) {
                            log.error("MCP 调用失败: tool={}, http_status={}", toolName, resp.getStatusCode().value());
                            return Map.<String, Object>of("error",
                                    "chat_bot_agent 返回 HTTP " + resp.getStatusCode().value());
                        }
                        return (Map<String, Object>) objectMapper.readValue(resp.getBody(), Map.class);
                    });

            // 解析 MCP 响应: {"content": [{"type": "text", "text": "{\"ingest_id\": \"...\"}"}]}
            if (mcpResponse == null) {
                return Map.of("error", "chat_bot_agent 返回空响应");
            }
            if (mcpResponse.containsKey("error")) {
                log.warn("MCP 调用返回错误: tool={}, error={}", toolName, mcpResponse.get("error"));
                return Map.of("error", mcpResponse.get("error").toString());
            }

            // 提取 content[0].text 并解析为 JSON
            Object contentObj = mcpResponse.get("content");
            if (contentObj instanceof java.util.List) {
                java.util.List<?> contentList = (java.util.List<?>) contentObj;
                if (!contentList.isEmpty() && contentList.get(0) instanceof Map) {
                    Map<String, Object> firstContent = (Map<String, Object>) contentList.get(0);
                    Object text = firstContent.get("text");
                    if (text instanceof String) {
                        return objectMapper.readValue((String) text, Map.class);
                    }
                }
            }

            log.warn("MCP 响应格式异常: tool={}, response={}", toolName, mcpResponse);
            return Map.of("error", "MCP 响应格式异常");

        } catch (Exception e) {
            log.error("MCP 调用异常: tool={}, error={}", toolName, e.getMessage(), e);
            return Map.of("error", "连接 chat_bot_agent 失败: " + e.getMessage());
        }
    }

    // ================================================================
    // 便捷方法 —— Memory 专用
    // ================================================================

    /**
     * 记忆入库
     */
    public Map<String, Object> ingest(String tenantId, String content, String sessionId,
                                      Map<String, Object> windowInfo, boolean force) {
        Map<String, Object> args = new java.util.LinkedHashMap<>();
        args.put("tenant_id", tenantId);
        args.put("content", content);
        args.put("session_id", sessionId != null ? sessionId : "web-" + System.currentTimeMillis());
        args.put("window_info", windowInfo != null ? windowInfo : Map.of());
        args.put("force", force);
        return callTool("memory_ingest", args);
    }

    /**
     * 记忆搜索
     */
    public Map<String, Object> search(String tenantId, String query, int topK, double scoreThreshold) {
        Map<String, Object> args = new java.util.LinkedHashMap<>();
        args.put("tenant_id", tenantId);
        args.put("query", query);
        args.put("top_k", topK);
        args.put("score_threshold", scoreThreshold);
        return callTool("memory_search", args);
    }

    /**
     * 记忆状态
     */
    public Map<String, Object> status(String tenantId) {
        Map<String, Object> args = new java.util.LinkedHashMap<>();
        args.put("tenant_id", tenantId);
        args.put("session_id", "");
        return callTool("memory_status", args);
    }
}
