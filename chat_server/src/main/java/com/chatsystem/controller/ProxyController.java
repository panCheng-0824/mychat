package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 代理下载端点 —— 绕过浏览器 CORS 限制，服务器端拉取外部资源
 * 用于在线点歌收藏时将封面图/音频下载到 MinIO
 */
@RestController
@RequestMapping("/api/proxy")
public class ProxyController {

    private static final Logger log = LoggerFactory.getLogger(ProxyController.class);

    private static final int MAX_FILE_SIZE = 200 * 1024 * 1024; // 200MB（QQ 音乐 FLAC 无损可达 100MB+）
    private static final int TIMEOUT_MS = 30_000;

    /**
     * 代理拉取外部资源（图片/音频通用）
     * GET /api/proxy/fetch?url=xxx
     */
    @GetMapping("/fetch")
    public void proxyFetch(@RequestParam("url") String url, HttpServletResponse response) throws Exception {
        // 解码 Base64 URL（避免 URL 参数传递含特殊字符的 URL）
        String targetUrl;
        try {
            targetUrl = new String(Base64.getUrlDecoder().decode(url), StandardCharsets.UTF_8);
        } catch (IllegalArgumentException e) {
            response.setStatus(400);
            response.getWriter().write("{\"error\":\"invalid url encoding\"}");
            return;
        }

        if (targetUrl.isBlank() || !targetUrl.startsWith("http")) {
            response.setStatus(400);
            response.getWriter().write("{\"error\":\"invalid url\"}");
            return;
        }

        log.debug("代理下载: {}", targetUrl);
        doProxyFetch(targetUrl, response);
    }

    /**
     * 解析 QQ/酷我/网易云歌曲播放地址（用于重新获取过期链接）
     * GET /api/proxy/resolve-qq?mid=xxx  → 返回 { "audioUrl": "..." }
     */
    @GetMapping("/resolve-qq")
    public ApiResponse<Map<String, String>> resolveQQUrl(@RequestParam("mid") String mid) throws Exception {
        if (mid.isBlank()) {
            return ApiResponse.error("mid 不能为空");
        }
        String apiUrl = "https://tang.api.s01s.cn/music_open_api.php?type=json&mid=" + mid;
        log.debug("解析 QQ 播放地址: {}", apiUrl);

        HttpURLConnection conn = (HttpURLConnection) URI.create(apiUrl).toURL().openConnection();
        conn.setConnectTimeout(TIMEOUT_MS);
        conn.setReadTimeout(TIMEOUT_MS);
        conn.setRequestProperty("User-Agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36");

        int code = conn.getResponseCode();
        if (code != 200) {
            return ApiResponse.error("QQ API 返回 " + code);
        }

        String json = new String(conn.getInputStream().readAllBytes(), StandardCharsets.UTF_8);
        conn.disconnect();

        // 提取最高质量播放地址
        com.fasterxml.jackson.databind.ObjectMapper mapper = new com.fasterxml.jackson.databind.ObjectMapper();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = mapper.readValue(json, Map.class);
        String bestUrl = null;
        String[] keys = {"song_play_url_sq", "song_play_url_pq", "song_play_url_hq", "song_play_url_standard", "song_play_url"};
        for (String k : keys) {
            Object v = data.get(k);
            if (v != null && !v.toString().isBlank()) {
                bestUrl = v.toString();
                break;
            }
        }
        if (bestUrl == null) {
            return ApiResponse.error("未找到可用的播放地址");
        }
        log.debug("解析到 QQ 播放地址: {}", bestUrl);
        Map<String, String> result = new LinkedHashMap<>();
        result.put("audioUrl", bestUrl);
        return ApiResponse.success("ok", result);
    }

    private void doProxyFetch(String targetUrl, HttpServletResponse response) throws Exception {

        HttpURLConnection conn = (HttpURLConnection) URI.create(targetUrl).toURL().openConnection();
        conn.setConnectTimeout(TIMEOUT_MS);
        conn.setReadTimeout(TIMEOUT_MS);
        conn.setRequestProperty("User-Agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36");
        // 音乐平台防盗链：QQ/酷我/网易云需要 Referer 才能下载
        final String host = URI.create(targetUrl).getHost();
        if (host != null) {
            if (host.contains("qq.com") || host.contains("qqmusic")) {
                conn.setRequestProperty("Referer", "https://y.qq.com/");
            } else if (host.contains("kuwo.cn")) {
                conn.setRequestProperty("Referer", "https://www.kuwo.cn/");
            } else if (host.contains("163.com") || host.contains("netease")) {
                conn.setRequestProperty("Referer", "https://music.163.com/");
            }
        }
        conn.setInstanceFollowRedirects(true);

        int code = conn.getResponseCode();
        if (code != 200) {
            response.setStatus(502);
            response.getWriter().write("{\"error\":\"upstream returned " + code + "\"}");
            conn.disconnect();
            return;
        }

        String contentType = conn.getContentType();
        int contentLength = conn.getContentLength();

        if (contentLength > MAX_FILE_SIZE) {
            response.setStatus(413);
            response.getWriter().write("{\"error\":\"file too large\"}");
            conn.disconnect();
            return;
        }

        // 设置响应头
        if (contentType != null) {
            response.setContentType(contentType);
        } else {
            response.setContentType(MediaType.APPLICATION_OCTET_STREAM_VALUE);
        }
        if (contentLength > 0) {
            response.setContentLength(contentLength);
        }
        response.setHeader("Cache-Control", "public, max-age=86400");
        response.setHeader("X-Proxy-Url", targetUrl);

        // 流式拷贝
        try (InputStream in = conn.getInputStream();
             OutputStream out = response.getOutputStream()) {
            byte[] buf = new byte[8192];
            int len;
            while ((len = in.read(buf)) != -1) {
                out.write(buf, 0, len);
            }
        } finally {
            conn.disconnect();
        }
    }
}
