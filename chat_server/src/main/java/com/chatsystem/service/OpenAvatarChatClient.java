package com.chatsystem.service;

import com.chatsystem.config.DigitalHumanProperties;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientResponseException;

import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;
import java.security.cert.X509Certificate;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * OpenAvatarChat 控制面客户端 —— 健康检查、异步下载、上线/下线登记。
 */
@Service
public class OpenAvatarChatClient {

    private static final Logger log = LoggerFactory.getLogger(OpenAvatarChatClient.class);

    private final DigitalHumanProperties properties;
    private final ObjectMapper objectMapper = new ObjectMapper();
    private volatile RestClient restClient;

    public OpenAvatarChatClient(DigitalHumanProperties properties) {
        this.properties = properties;
    }

    private RestClient getRestClient() {
        if (restClient == null) {
            synchronized (this) {
                if (restClient == null) {
                    if (!properties.isOacVerifySsl()) {
                        disableSslVerification();
                    }
                    log.info("初始化 OpenAvatarChatClient: base_url={}, verify_ssl={}",
                            properties.getOacBaseUrl(), properties.isOacVerifySsl());
                    SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
                    factory.setConnectTimeout(Duration.ofMillis(properties.getOacConnectTimeoutMs()));
                    factory.setReadTimeout(Duration.ofMillis(properties.getOacReadTimeoutMs()));
                    restClient = RestClient.builder()
                            .requestFactory(factory)
                            .baseUrl(trimSlash(properties.getOacBaseUrl()))
                            .build();
                }
            }
        }
        return restClient;
    }

    /** OAC 是否可达（上线前置条件） */
    public boolean isHealthy() {
        try {
            Map<String, Object> body = get("/control/health");
            Object ok = body.get("ok");
            return Boolean.TRUE.equals(ok) || "true".equalsIgnoreCase(String.valueOf(ok));
        } catch (Exception e) {
            String msg = e.getMessage() != null ? e.getMessage() : "";
            if (msg.contains("Unrecognized SSL message") || msg.contains("SSL")) {
                log.warn("OAC 健康检查失败（疑似协议不匹配）: {} — 当前 oac-base-url={}，"
                                + "若 OAC 未启用证书请改用 http://localhost:8282",
                        msg, properties.getOacBaseUrl());
            } else {
                log.warn("OAC 健康检查失败: {}", msg);
            }
            return false;
        }
    }

    /** 健康详情（含 active_avatar / sessions），失败时返回 ok=false 不抛异常 */
    public Map<String, Object> getHealthDetail() {
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("oac_base_url", properties.getOacBaseUrl());
        try {
            Map<String, Object> body = get("/control/health");
            out.putAll(body);
            Object ok = body.get("ok");
            out.put("ok", Boolean.TRUE.equals(ok) || "true".equalsIgnoreCase(String.valueOf(ok)));
        } catch (Exception e) {
            out.put("ok", false);
            out.put("error", e.getMessage());
            out.put("sessions", List.of());
        }
        return out;
    }

    /** 当前可 inject 的会话列表 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> getSessions() {
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("oac_base_url", properties.getOacBaseUrl());
        try {
            Map<String, Object> body = get("/control/sessions");
            out.putAll(body);
            Object sessions = body.get("sessions");
            if (!(sessions instanceof List<?>)) {
                out.put("sessions", List.of());
            }
        } catch (Exception e) {
            out.put("sessions", List.of());
            out.put("error", e.getMessage());
        }
        return out;
    }

    public String getBaseUrl() {
        return properties.getOacBaseUrl();
    }

    public Map<String, Object> requireHealthy() {
        if (!isHealthy()) {
            throw new IllegalStateException(
                    "OpenAvatarChat 未启动或不可达: " + properties.getOacBaseUrl()
                            + "（请先启动 OAC，再执行下载/上线）");
        }
        return Map.of("ok", true, "base_url", properties.getOacBaseUrl());
    }

    /** 提交异步下载任务 */
    public Map<String, Object> startDownload(String avatarName) {
        requireHealthy();
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("avatar_name", avatarName);
        return post("/control/download-avatar", body);
    }

    /** 查询下载状态 */
    public Map<String, Object> getDownloadStatus(String avatarName) {
        requireHealthy();
        return get("/control/download-avatar/" + avatarName);
    }

    /** 在 OAC 侧登记上线 */
    public Map<String, Object> online(String avatarName) {
        requireHealthy();
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("avatar_name", avatarName);
        return post("/control/avatar/online", body);
    }

    /** 在 OAC 侧登记下线 */
    public Map<String, Object> offline(String avatarName) {
        requireHealthy();
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("avatar_name", avatarName);
        return post("/control/avatar/offline", body);
    }

    /**
     * 向 OAC 注入 PCM，驱动 LiteAvatar 口型。
     * 供前端「播音前对齐注入」使用。
     */
    public Map<String, Object> injectAudio(
            String audioBase64,
            int sampleRate,
            String text,
            String avatarName,
            String agentName,
            boolean finish) {
        requireHealthy();
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("audio_base64", audioBase64);
        body.put("sample_rate", sampleRate > 0 ? sampleRate : 24000);
        body.put("text", text != null ? text : "");
        body.put("finish", finish);
        if (avatarName != null && !avatarName.isBlank()) {
            body.put("avatar_name", avatarName);
        }
        if (agentName != null && !agentName.isBlank()) {
            body.put("agent_name", agentName);
        }
        log.info("OAC inject-audio: avatar={}, agent={}, sampleRate={}, b64Len={}",
                avatarName, agentName, sampleRate,
                audioBase64 != null ? audioBase64.length() : 0);
        return post("/control/inject-audio", body);
    }

    private Map<String, Object> get(String path) {
        try {
            String raw = getRestClient().get()
                    .uri(path)
                    .retrieve()
                    .body(String.class);
            return parseMap(raw);
        } catch (RestClientResponseException e) {
            throw wrapHttpError("GET " + path, e);
        } catch (IllegalStateException e) {
            throw e;
        } catch (Exception e) {
            throw new IllegalStateException("调用 OAC 失败: GET " + path + " — " + e.getMessage(), e);
        }
    }

    private Map<String, Object> post(String path, Map<String, Object> body) {
        try {
            String raw = getRestClient().post()
                    .uri(path)
                    .contentType(MediaType.APPLICATION_JSON)
                    .body(body)
                    .retrieve()
                    .body(String.class);
            return parseMap(raw);
        } catch (RestClientResponseException e) {
            throw wrapHttpError("POST " + path, e);
        } catch (IllegalStateException e) {
            throw e;
        } catch (Exception e) {
            throw new IllegalStateException("调用 OAC 失败: POST " + path + " — " + e.getMessage(), e);
        }
    }

    private RuntimeException wrapHttpError(String op, RestClientResponseException e) {
        String detail = e.getResponseBodyAsString();
        log.error("OAC {} 失败: status={}, body={}", op, e.getStatusCode().value(), detail);
        String msg = "OAC " + op + " 失败 HTTP " + e.getStatusCode().value();
        try {
            Map<String, Object> err = parseMap(detail);
            Object d = err.get("detail");
            if (d instanceof Map<?, ?> m) {
                Object message = m.get("message");
                if (message != null) msg = message.toString();
            } else if (d != null) {
                msg = d.toString();
            }
        } catch (Exception ignored) {
            if (detail != null && !detail.isBlank()) {
                msg = msg + ": " + detail.substring(0, Math.min(200, detail.length()));
            }
        }
        return new IllegalStateException(msg);
    }

    private Map<String, Object> parseMap(String raw) throws Exception {
        if (raw == null || raw.isBlank()) {
            return new LinkedHashMap<>();
        }
        return objectMapper.readValue(raw, new TypeReference<Map<String, Object>>() {});
    }

    private static String trimSlash(String url) {
        if (url == null) return "";
        return url.endsWith("/") ? url.substring(0, url.length() - 1) : url;
    }

    /** 本地自签证书：信任所有（仅开发环境） */
    private static void disableSslVerification() {
        try {
            TrustManager[] trustAll = new TrustManager[]{
                    new X509TrustManager() {
                        public void checkClientTrusted(X509Certificate[] chain, String authType) {}
                        public void checkServerTrusted(X509Certificate[] chain, String authType) {}
                        public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
                    }
            };
            SSLContext sc = SSLContext.getInstance("TLS");
            sc.init(null, trustAll, new java.security.SecureRandom());
            HttpsURLConnection.setDefaultSSLSocketFactory(sc.getSocketFactory());
            HostnameVerifier allHosts = (hostname, session) -> true;
            HttpsURLConnection.setDefaultHostnameVerifier(allHosts);
        } catch (Exception e) {
            log.warn("禁用 SSL 校验失败: {}", e.getMessage());
        }
    }
}
