package com.chatsystem.service;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;

import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * Scrapling REST 代理客户端 —— 将 chat_server 的请求转发到 chat_bot_agent 的 /api/scrapling 端点。
 *
 * <p>与 MemoryAgentClient（走 MCP JSON-RPC）不同，Scrapling 直接代理 REST API，
 * 保留 bot-agent 返回的结构化 JSON（content / data / elapsed_ms 等字段）。
 */
@Service
public class ScraplingAgentClient {

    private static final Logger log = LoggerFactory.getLogger(ScraplingAgentClient.class);

    @Value("${chat-bot-agent.base-url:http://localhost:5002}")
    private String botAgentBaseUrl;

    @Value("${chat-bot-agent.scrapling-read-timeout:120000}")
    private int scraplingReadTimeout;

    @Value("${chat-bot-agent.connect-timeout:5000}")
    private int connectTimeout;

    private final ObjectMapper objectMapper = new ObjectMapper();
    private volatile RestClient restClient;

    private RestClient getRestClient() {
        if (restClient == null) {
            synchronized (this) {
                if (restClient == null) {
                    log.info("初始化 ScraplingAgentClient: base_url={}, connect_timeout={}ms, read_timeout={}ms",
                            botAgentBaseUrl, connectTimeout, scraplingReadTimeout);
                    SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
                    factory.setConnectTimeout(Duration.ofMillis(connectTimeout));
                    factory.setReadTimeout(Duration.ofMillis(scraplingReadTimeout));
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
     * 查询 Scrapling 模块状态。
     */
    public Map<String, Object> getStatus() {
        return get("/api/scrapling/status");
    }

    /**
     * 抓取网页内容。
     */
    public Map<String, Object> fetch(Map<String, Object> body) {
        return post("/api/scrapling/fetch", body);
    }

    /**
     * 按 CSS 选择器结构化提取。
     */
    public Map<String, Object> select(Map<String, Object> body) {
        return post("/api/scrapling/select", body);
    }

    /**
     * 直接请求 HTTP 接口（GET/POST），可附带登录态 cookies。
     */
    public Map<String, Object> request(Map<String, Object> body) {
        return post("/api/scrapling/request", body);
    }

    public Map<String, Object> authStart(Map<String, Object> body) {
        return post("/api/scrapling/auth/start", body);
    }

    public Map<String, Object> authFinish(Map<String, Object> body) {
        return post("/api/scrapling/auth/finish", body);
    }

    public Map<String, Object> authCancel(Map<String, Object> body) {
        return post("/api/scrapling/auth/cancel", body);
    }

    public Map<String, Object> authProbe(Map<String, Object> body) {
        return post("/api/scrapling/auth/probe", body);
    }

    public Map<String, Object> getXhsStatus() {
        return get("/api/scrapling/xhs/status");
    }

    public Map<String, Object> xhsSearch(Map<String, Object> body) {
        return post("/api/scrapling/xhs/search", body);
    }

    public Map<String, Object> xhsNote(Map<String, Object> body) {
        return post("/api/scrapling/xhs/note", body);
    }

    public Map<String, Object> xhsComments(Map<String, Object> body) {
        return post("/api/scrapling/xhs/comments", body);
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> get(String path) {
        try {
            return getRestClient().get()
                    .uri(path)
                    .exchange((req, resp) -> parseResponse(path, resp.getStatusCode().value(), resp.getBody()));
        } catch (Exception e) {
            log.error("Scrapling GET 请求异常: path={}, error={}", path, e.getMessage(), e);
            return errorMap("连接 chat_bot_agent 失败: " + e.getMessage());
        }
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> post(String path, Map<String, Object> body) {
        try {
            return getRestClient().post()
                    .uri(path)
                    .contentType(MediaType.APPLICATION_JSON)
                    .body(body)
                    .exchange((req, resp) -> parseResponse(path, resp.getStatusCode().value(), resp.getBody()));
        } catch (Exception e) {
            log.error("Scrapling POST 请求异常: path={}, error={}", path, e.getMessage(), e);
            return errorMap("连接 chat_bot_agent 失败: " + e.getMessage());
        }
    }

    private Map<String, Object> parseResponse(String path, int statusCode, java.io.InputStream bodyStream) {
        try {
            if (bodyStream == null) {
                return errorMap("chat_bot_agent 返回空响应");
            }
            Map<String, Object> payload = objectMapper.readValue(bodyStream, new TypeReference<>() {});
            if (statusCode >= 400) {
                Object detail = payload.get("detail");
                String message = detail != null ? detail.toString() : ("HTTP " + statusCode);
                log.warn("Scrapling 代理失败: path={}, status={}, detail={}", path, statusCode, message);
                return errorMap(message);
            }
            return payload;
        } catch (Exception e) {
            log.error("Scrapling 响应解析失败: path={}, error={}", path, e.getMessage(), e);
            return errorMap("响应解析失败: " + e.getMessage());
        }
    }

    private Map<String, Object> errorMap(String message) {
        Map<String, Object> map = new LinkedHashMap<>();
        map.put("error", message);
        return map;
    }
}
