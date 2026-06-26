package com.chatsystem.service;

import com.chatsystem.model.ModelTestResult;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 模型连通性测试服务 —— 向 Anthropic / OpenAI 兼容接口发送最小请求验证配置
 */
@Service
public class ModelConnectivityService {

    private static final Logger log = LoggerFactory.getLogger(ModelConnectivityService.class);
    private static final Duration CONNECT_TIMEOUT = Duration.ofSeconds(10);
    private static final Duration READ_TIMEOUT = Duration.ofSeconds(30);
    private static final String ANTHROPIC_VERSION = "2023-06-01";

    private final ObjectMapper objectMapper = new ObjectMapper();
    private final HttpClient httpClient = HttpClient.newBuilder()
            .connectTimeout(CONNECT_TIMEOUT)
            .build();

    /**
     * 测试模型配置连通性
     *
     * @param provider anthropic / openai
     * @param model    模型名称
     * @param baseUrl  API Base URL
     * @param apiKey   API Key
     * @return 测试结果（含耗时与描述）
     */
    public ModelTestResult testConnection(String provider, String model, String baseUrl, String apiKey) {
        long start = System.currentTimeMillis();
        String normalizedProvider = provider == null ? "" : provider.trim().toLowerCase();

        if (model == null || model.isBlank()) {
            return fail(start, "模型名称不能为空", null);
        }
        if (baseUrl == null || baseUrl.isBlank()) {
            return fail(start, "API URL 不能为空", null);
        }
        if (apiKey == null || apiKey.isBlank()) {
            return fail(start, "API Key 不能为空", null);
        }
        if (!"anthropic".equals(normalizedProvider) && !"openai".equals(normalizedProvider)) {
            return fail(start, "不支持的提供商，仅支持 anthropic 或 openai", null);
        }

        try {
            String endpoint = resolveEndpoint(normalizedProvider, baseUrl.trim());
            String body = buildRequestBody(normalizedProvider, model.trim());
            HttpRequest request = buildRequest(normalizedProvider, endpoint, apiKey.trim(), body);

            log.info("开始测试模型连通性: provider={}, model={}, endpoint={}", normalizedProvider, model, endpoint);

            HttpResponse<String> response = httpClient.send(request, HttpResponse.BodyHandlers.ofString());
            long latency = System.currentTimeMillis() - start;
            int status = response.statusCode();

            if (status >= 200 && status < 300) {
                log.info("模型连通性测试成功: provider={}, model={}, latency={}ms", normalizedProvider, model, latency);
                return new ModelTestResult(true, latency, "连接成功，模型响应正常", status);
            }

            String errMsg = parseErrorMessage(response.body(), status);
            log.warn("模型连通性测试失败: provider={}, status={}, body={}", normalizedProvider, status, response.body());
            return new ModelTestResult(false, latency, errMsg, status);

        } catch (java.net.ConnectException e) {
            log.error("模型连通性测试连接失败: {}", e.getMessage());
            return fail(start, "无法连接到服务器，请检查 URL 是否正确", null);
        } catch (java.net.http.HttpTimeoutException e) {
            log.error("模型连通性测试超时: {}", e.getMessage());
            return fail(start, "连接超时，请检查网络或 URL", null);
        } catch (Exception e) {
            log.error("模型连通性测试异常: {}", e.getMessage(), e);
            return fail(start, "测试失败: " + e.getMessage(), null);
        }
    }

    private ModelTestResult fail(long start, String message, Integer httpStatus) {
        return new ModelTestResult(false, System.currentTimeMillis() - start, message, httpStatus);
    }

    /** 解析完整请求 URL */
    String resolveEndpoint(String provider, String baseUrl) {
        String url = baseUrl.endsWith("/") ? baseUrl.substring(0, baseUrl.length() - 1) : baseUrl;
        if ("anthropic".equals(provider)) {
            if (url.endsWith("/messages")) {
                return url;
            }
            return url + "/messages";
        }
        // openai 兼容
        if (url.endsWith("/chat/completions")) {
            return url;
        }
        return url + "/chat/completions";
    }

    private String buildRequestBody(String provider, String model) throws Exception {
        if ("anthropic".equals(provider)) {
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("model", model);
            body.put("max_tokens", 1);
            body.put("messages", new Object[]{
                    Map.of("role", "user", "content", "ping")
            });
            return objectMapper.writeValueAsString(body);
        }
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("model", model);
        body.put("max_tokens", 1);
        body.put("messages", new Object[]{
                Map.of("role", "user", "content", "ping")
        });
        return objectMapper.writeValueAsString(body);
    }

    private HttpRequest buildRequest(String provider, String endpoint, String apiKey, String body) {
        HttpRequest.Builder builder = HttpRequest.newBuilder()
                .uri(URI.create(endpoint))
                .timeout(READ_TIMEOUT)
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(body));

        if ("anthropic".equals(provider)) {
            builder.header("x-api-key", apiKey);
            builder.header("anthropic-version", ANTHROPIC_VERSION);
        } else {
            builder.header("Authorization", "Bearer " + apiKey);
        }
        return builder.build();
    }

    /** 从响应体提取可读错误信息 */
    private String parseErrorMessage(String body, int status) {
        if (body == null || body.isBlank()) {
            return "请求失败，HTTP " + status;
        }
        try {
            @SuppressWarnings("unchecked")
            Map<String, Object> json = objectMapper.readValue(body, Map.class);
            Object error = json.get("error");
            if (error instanceof Map<?, ?> errMap) {
                Object msg = errMap.get("message");
                if (msg != null) {
                    return "HTTP " + status + ": " + msg;
                }
            }
            Object msg = json.get("message");
            if (msg != null) {
                return "HTTP " + status + ": " + msg;
            }
        } catch (Exception ignored) {
            // 非 JSON 响应，使用截断原文
        }
        String snippet = body.length() > 120 ? body.substring(0, 120) + "…" : body;
        return "HTTP " + status + ": " + snippet;
    }
}
