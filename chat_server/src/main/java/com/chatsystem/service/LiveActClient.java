package com.chatsystem.service;

import com.chatsystem.config.DigitalHumanProperties;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.MediaType;
import org.springframework.http.client.MultipartBodyBuilder;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientResponseException;

import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;
import java.io.IOException;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.security.cert.X509Certificate;
import java.time.Duration;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

@Service
public class LiveActClient {

    private static final Logger log = LoggerFactory.getLogger(LiveActClient.class);
    private final DigitalHumanProperties properties;
    private final ObjectMapper objectMapper = new ObjectMapper();
    private final ConcurrentHashMap<String, RestClient> clientCache = new ConcurrentHashMap<>();

    public LiveActClient(DigitalHumanProperties properties) {
        this.properties = properties;
    }

    private static void disableSsl() {
        try {
            TrustManager[] tm = new TrustManager[]{new X509TrustManager() {
                public void checkClientTrusted(X509Certificate[] c, String a) {}
                public void checkServerTrusted(X509Certificate[] c, String a) {}
                public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
            }};
            SSLContext sc = SSLContext.getInstance("TLS");
            sc.init(null, tm, new java.security.SecureRandom());
            HttpsURLConnection.setDefaultSSLSocketFactory(sc.getSocketFactory());
            HttpsURLConnection.setDefaultHostnameVerifier((h, s) -> true);
        } catch (Exception e) { log.warn("LiveAct SSL skip: {}", e.getMessage()); }
    }

    private RestClient clientFor(String baseUrl, int readTimeoutMs) {
        String key = baseUrl + "|" + readTimeoutMs;
        return clientCache.computeIfAbsent(key, k -> {
            disableSsl();
            SimpleClientHttpRequestFactory f = new SimpleClientHttpRequestFactory();
            f.setConnectTimeout(Duration.ofMillis(properties.getLiveactConnectTimeoutMs()));
            f.setReadTimeout(Duration.ofMillis(Math.max(1000, readTimeoutMs)));
            return RestClient.builder().requestFactory(f).baseUrl(trimSlash(baseUrl)).build();
        });
    }

    public Map<String, Object> startStream(
            String baseUrl, byte[] imageBytes, byte[] audioBytes,
            String taskId, int fps, String mainPrompt,
            String promptJson, boolean streamWithAudio) {

        if (baseUrl == null || baseUrl.isBlank())
            throw new IllegalStateException("LiveAct 未配置 API 地址");

        String tId = (taskId != null && !taskId.isBlank())
                ? taskId : "la_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);

        MultipartBodyBuilder b = new MultipartBodyBuilder();
        b.part("task_id", tId);
        b.part("img_file", new ByteArrayResource(imageBytes) {
            @Override public String getFilename() { return "input.png"; }
        }).contentType(MediaType.IMAGE_PNG);
        b.part("audio_file", new ByteArrayResource(audioBytes) {
            @Override public String getFilename() { return "input.wav"; }
        }).contentType(MediaType.parseMediaType("audio/wav"));
        b.part("fps", String.valueOf(fps > 0 ? fps : properties.getLiveactDefaultFps()));
        if (mainPrompt != null && !mainPrompt.isBlank()) b.part("main_prompt", mainPrompt);
        if (promptJson != null && !promptJson.isBlank()) b.part("prompt_json", promptJson);
        if (streamWithAudio) b.part("stream_with_audio", "true");

        try {
            String raw = clientFor(baseUrl, properties.getLiveactSubmitTimeoutMs())
                    .post().uri("/start_stream")
                    .contentType(MediaType.MULTIPART_FORM_DATA)
                    .body(b.build()).retrieve().body(String.class);
            Map<String, Object> r = parseMap(raw);
            r.putIfAbsent("task_id", tId);
            log.info("LiveAct start_stream ok: task_id={}", tId);
            return r;
        } catch (RestClientResponseException e) {
            log.error("LiveAct start_stream HTTP {}: {}", e.getStatusCode().value(), e.getResponseBodyAsString());
            if (e.getStatusCode().value() == 429) {
                Map<String, Object> out = new LinkedHashMap<>();
                out.put("status", "error"); out.put("task_id", "");
                out.put("message", "GPU 任务繁忙，请稍后再试");
                return out;
            }
            throw new IllegalStateException("LiveAct start_stream: " + e.getMessage(), e);
        } catch (Exception e) {
            throw new IllegalStateException("LiveAct: " + e.getMessage(), e);
        }
    }

    public Map<String, Object> taskStatus(String baseUrl, String taskId) {
        if (baseUrl == null || baseUrl.isBlank())
            throw new IllegalStateException("LiveAct 未配置 API 地址");
        try {
            String raw = clientFor(baseUrl, properties.getLiveactStatusTimeoutMs())
                    .get().uri("/task_status/" + taskId).retrieve().body(String.class);
            return parseMap(raw);
        } catch (Exception e) {
            throw new IllegalStateException("LiveAct task_status: " + e.getMessage(), e);
        }
    }

    public String getStreamUrl(String baseUrl, String taskId) {
        return trimSlash(baseUrl) + "/stream/" + taskId + "/live.m3u8";
    }

    // ==================== 磁盘缓存 ====================

    /** 本地缓存目录：{liveactCacheDir}/liveact-{code}/ */
    private Path cacheDir(String code) {
        return Path.of(properties.getLiveactCacheDir()).resolve("liveact-" + code).normalize();
    }

    /** 拼接后的完整 mp4 本地路径 */
    private Path outputMp4Path(String code) {
        return cacheDir(code).resolve("output.mp4");
    }

    /**
     * 清空指定 code 的本地缓存目录，确保新生成不会混入旧分片。
     */
    public void clearCache(String code) {
        Path dir = cacheDir(code);
        if (Files.isDirectory(dir)) {
            try {
                try (var stream = Files.walk(dir)) {
                    stream.sorted(java.util.Comparator.reverseOrder())
                          .forEach(p -> {
                              try { Files.deleteIfExists(p); } catch (IOException ignored) {}
                          });
                }
                log.info("LiveAct 已清空缓存目录: code={}, dir={}", code, dir);
            } catch (IOException e) {
                log.warn("LiveAct 清空缓存目录失败: {}", dir, e);
            }
        }
    }

    /**
     * 从本地磁盘缓存目录读取指定文件（.m3u8 / .ts）。
     */
    public byte[] readLocalFile(String code, String filename) {
        Path dir = cacheDir(code);
        if (!Files.isDirectory(dir)) {
            throw new IllegalStateException("本地缓存目录不存在: " + dir);
        }

        // m3u8：直接返回磁盘上缓存的 live.m3u8（含正确 #EXTINF 时长）
        if (filename.toLowerCase().endsWith(".m3u8")) {
            Path cachedM3u8 = dir.resolve("live.m3u8");
            if (Files.exists(cachedM3u8)) {
                try {
                    byte[] data = Files.readAllBytes(cachedM3u8);
                    log.debug("LiveAct 磁盘 m3u8 命中: code={}, size={}", code, data.length);
                    return data;
                } catch (IOException e) {
                    log.warn("LiveAct 读磁盘 m3u8 失败: {}", cachedM3u8, e);
                }
            }
            // 兜底：无缓存时扫描 ts 生成 m3u8
            List<Path> tsFiles = new ArrayList<>();
            try (DirectoryStream<Path> stream = Files.newDirectoryStream(dir, "*.ts")) {
                for (Path p : stream) {
                    // 排除 segments/ 子目录下的 ts（那是 buildLocalSegment 生成的段）
                    if (!p.getParent().equals(dir)) continue;
                    tsFiles.add(p);
                }
            } catch (IOException e) {
                throw new IllegalStateException("扫描本地 ts 分片失败: " + dir, e);
            }
            if (tsFiles.isEmpty()) {
                throw new IllegalStateException("本地缓存目录中没有 .ts 分片: " + dir);
            }
            Collections.sort(tsFiles);

            StringBuilder m3u8 = new StringBuilder();
            m3u8.append("#EXTM3U\n");
            m3u8.append("#EXT-X-VERSION:3\n");
            m3u8.append("#EXT-X-TARGETDURATION:1\n");
            m3u8.append("#EXT-X-MEDIA-SEQUENCE:0\n");
            for (Path ts : tsFiles) {
                m3u8.append("#EXTINF:1.000,\n");
                m3u8.append(ts.getFileName().toString()).append("\n");
            }
            m3u8.append("#EXT-X-ENDLIST\n");

            return m3u8.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);
        }

        // ts 文件：直接读磁盘
        Path filePath = dir.resolve(filename);
        if (!Files.exists(filePath)) {
            throw new IllegalStateException("本地文件不存在: " + filePath);
        }
        try {
            return Files.readAllBytes(filePath);
        } catch (IOException e) {
            throw new IllegalStateException("读取本地文件失败: " + filePath, e);
        }
    }

    /**
     * 代理拉取 HLS 流文件（m3u8 / ts）。
     * 优先从本地磁盘缓存读取；未命中则从 WaaS 拉取并写入磁盘。
     * <p>
     * 落盘目录：{liveactCacheDir}/liveact-{code}/{filename}
     * 其中 code 是数字人编码（如 c001），与 taskId 无关。
     */
    public byte[] proxyStreamFile(String baseUrl, String taskId, String code, String filename) {
        if (baseUrl == null || baseUrl.isBlank())
            throw new IllegalStateException("LiveAct 未配置 API 地址");

        // 1. 优先读本地磁盘
        Path localPath = cacheDir(code).resolve(filename);
        if (Files.exists(localPath)) {
            try {
                byte[] cached = Files.readAllBytes(localPath);
                log.debug("LiveAct 磁盘缓存命中: code={}, file={}, size={}",
                        code, filename, cached.length);
                return cached;
            } catch (IOException e) {
                log.warn("LiveAct 读磁盘缓存失败: {}", localPath, e);
            }
        }

        // 2. 从 WaaS 拉取
        try {
            byte[] data = clientFor(baseUrl, 30_000)
                    .get().uri("/stream/" + taskId + "/" + filename)
                    .retrieve().body(byte[].class);

            // 3. 写入本地磁盘
            try {
                Files.createDirectories(cacheDir(code));
                Files.write(localPath, data);
                log.debug("LiveAct 分片落盘: code={}, file={}, size={}",
                        code, filename, data.length);
            } catch (IOException e) {
                log.warn("LiveAct 写入磁盘缓存失败: {}", localPath, e);
            }

            return data;
        } catch (Exception e) {
            throw new IllegalStateException(
                    "LiveAct stream proxy: " + e.getMessage(), e);
        }
    }

    /**
     * 下载生成完成的视频文件（mp4）。
     * 优先读本地 {liveact-{code}}/output.mp4；
     * 不存在则通过 HLS 流收集 .ts 分片拼接并落盘。
     */
    public byte[] downloadResult(String baseUrl, String taskId, String code) {
        if (baseUrl == null || baseUrl.isBlank())
            throw new IllegalStateException("LiveAct 未配置 API 地址");

        Path mp4Path = outputMp4Path(code);

        // 1. 本地 mp4 已存在 → 直接返回
        if (Files.exists(mp4Path)) {
            try {
                byte[] cached = Files.readAllBytes(mp4Path);
                log.info("LiveAct 本地 mp4 命中: code={}, size={}", code, cached.length);
                return cached;
            } catch (IOException e) {
                log.warn("LiveAct 读取本地 mp4 失败: {}", mp4Path, e);
            }
        }

        // 2. 获取 m3u8 播放列表（proxyStreamFile 会先查磁盘）
        log.info("LiveAct 开始拼接下载: code={}, taskId={}", code, taskId);
        byte[] m3u8Bytes = proxyStreamFile(baseUrl, taskId, code, "live.m3u8");
        String m3u8 = new String(m3u8Bytes, java.nio.charset.StandardCharsets.UTF_8);
        List<String> segments = parseHlsSegments(m3u8);
        if (segments.isEmpty()) {
            throw new IllegalStateException("m3u8 未包含任何 .ts 分片");
        }

        // 3. 收集所有 .ts 分片
        List<byte[]> chunks = new ArrayList<>();
        for (String seg : segments) {
            byte[] chunk = proxyStreamFile(baseUrl, taskId, code, seg);
            chunks.add(chunk);
        }

        // 4. 拼接为完整 mp4
        return concatAndSave(chunks, code);
    }

    /**
     * 基于本地缓存目录中已有 .ts 分片，拼接为完整 mp4。
     * 不从网络拉取，不依赖 WaaS。
     *
     * @param code 数字人编码（如 c001），对应本地目录 liveact-{code}
     */
    public byte[] buildFromLocal(String code) {
        Path dir = cacheDir(code);
        if (!Files.isDirectory(dir)) {
            throw new IllegalStateException("本地缓存目录不存在: " + dir);
        }

        Path mp4Path = outputMp4Path(code);
        if (Files.exists(mp4Path)) {
            try {
                byte[] cached = Files.readAllBytes(mp4Path);
                log.info("LiveAct 本地 mp4 已存在(无需重建): code={}, size={}", code, cached.length);
                return cached;
            } catch (IOException e) {
                log.warn("LiveAct 读取本地 mp4 失败，重新拼合: {}", mp4Path, e);
            }
        }

        // 扫描目录下所有 .ts 文件，按文件名排序
        List<Path> tsFiles = new ArrayList<>();
        try (DirectoryStream<Path> stream = Files.newDirectoryStream(dir, "*.ts")) {
            for (Path p : stream) {
                tsFiles.add(p);
            }
        } catch (IOException e) {
            throw new IllegalStateException("扫描本地 ts 分片失败: " + dir, e);
        }

        if (tsFiles.isEmpty()) {
            throw new IllegalStateException("本地缓存目录中没有 .ts 分片: " + dir);
        }

        Collections.sort(tsFiles); // segment_000.ts < segment_001.ts < ...

        List<byte[]> chunks = new ArrayList<>();
        for (Path ts : tsFiles) {
            try {
                chunks.add(Files.readAllBytes(ts));
            } catch (IOException e) {
                throw new IllegalStateException("读取本地 ts 文件失败: " + ts, e);
            }
        }

        log.info("LiveAct 本地拼合: code={}, tsFiles={}, dir={}", code, tsFiles.size(), dir);
        return concatAndSave(chunks, code);
    }

    /** 拼接字节数组并落盘到 output.mp4 */
    private byte[] concatAndSave(List<byte[]> chunks, String code) {
        byte[] mp4;
        try (java.io.ByteArrayOutputStream bos = new java.io.ByteArrayOutputStream()) {
            for (byte[] chunk : chunks) {
                bos.write(chunk);
            }
            mp4 = bos.toByteArray();
        } catch (IOException e) {
            throw new IllegalStateException("拼接失败: " + e.getMessage(), e);
        }

        // 落盘
        Path mp4Path = outputMp4Path(code);
        try {
            Files.createDirectories(cacheDir(code));
            Files.write(mp4Path, mp4);
            log.info("LiveAct mp4 已落盘: code={}, path={}, size={}", code, mp4Path, mp4.length);
        } catch (IOException e) {
            log.warn("LiveAct 写入 mp4 落盘失败: {}", mp4Path, e);
        }

        return mp4;
    }

    /** 解析 HLS m3u8 播放列表，提取所有 .ts 分片文件名 */
    static List<String> parseHlsSegments(String m3u8) {
        List<String> segments = new ArrayList<>();
        for (String line : m3u8.split("\\R")) {
            String trimmed = line.trim();
            if (trimmed.endsWith(".ts") && !trimmed.startsWith("#")) {
                segments.add(trimmed);
            }
        }
        return segments;
    }

    /** 解析 HLS m3u8，计算所有 #EXTINF 累计时长（秒） */
    public static double parseTotalDuration(String m3u8) {
        double total = 0;
        for (String line : m3u8.split("\\R")) {
            String trimmed = line.trim();
            if (trimmed.startsWith("#EXTINF:")) {
                String numStr = trimmed.substring("#EXTINF:".length()).replaceAll(",.*", "").strip();
                try {
                    total += Double.parseDouble(numStr);
                } catch (NumberFormatException ignored) {
                    // 忽略解析失败的行
                }
            }
        }
        return total;
    }

    private Map<String, Object> parseMap(String raw) throws Exception {
        if (raw == null || raw.isBlank()) return new LinkedHashMap<>();
        return objectMapper.readValue(raw, new TypeReference<Map<String, Object>>() {});
    }

    private static String trimSlash(String url) {
        return url == null ? "" : url.endsWith("/") ? url.substring(0, url.length() - 1) : url;
    }

    // ==================== 本地分段视频拼接 ====================

    /** 每个 TS 分片的默认时长（秒）—— HLS 标准段长 */
    public static final double DEFAULT_TS_DURATION_SEC = 1.0;

    /**
     * 基于本地缓存 TS 分片，按指定时长循环拼合一段 HLS 视频。
     *
     * <p>工作流：
     * <ol>
     *   <li>扫描 {cacheDir}/liveact-{code}/ 下所有 .ts 文件，按文件名排序</li>
     *   <li>计算总 TS 数，若不够则循环（segIndex % totalTs）</li>
     *   <li>写入 segments/{segmentId}/ 目录：硬链接 ts 文件 + 生成 m3u8</li>
     *   <li>返回相对路径供 HLS 播放</li>
     * </ol>
     *
     * @param code       数字人编码
     * @param durationSec 目标视频时长（秒）
     * @param fps        帧率（保留，未来扩展）
     * @param segmentId  段 ID（如 "seg_001"）
     * @param tsDurationSec 每个 TS 分片的大约时长（秒），默认 2.0
     * @return Map 含 stream_url 字段
     */
    public Map<String, Object> buildLocalSegment(
            String code, double durationSec, int fps, String segmentId, double tsDurationSec) {

        Path srcDir = cacheDir(code);
        if (!Files.isDirectory(srcDir)) {
            throw new IllegalStateException("本地缓存目录不存在: " + srcDir);
        }

        // 扫描源 TS 文件
        List<Path> srcTsFiles = new ArrayList<>();
        try (DirectoryStream<Path> stream = Files.newDirectoryStream(srcDir, "*.ts")) {
            for (Path p : stream) srcTsFiles.add(p);
        } catch (IOException e) {
            throw new IllegalStateException("扫描本地 ts 分片失败: " + srcDir, e);
        }
        Collections.sort(srcTsFiles);

        if (srcTsFiles.isEmpty()) {
            throw new IllegalStateException("本地缓存目录中没有 .ts 分片: " + srcDir);
        }

        // 输出目录：liveact-{code}/segments/{segmentId}/
        Path segDir = srcDir.resolve("segments").resolve(segmentId);
        try {
            if (Files.exists(segDir)) {
                try (var walk = Files.walk(segDir)) {
                    walk.sorted(java.util.Comparator.reverseOrder())
                        .forEach(p -> { try { Files.deleteIfExists(p); } catch (IOException ignored) {} });
                }
            }
            Files.createDirectories(segDir);
        } catch (IOException e) {
            throw new IllegalStateException("创建段目录失败: " + segDir, e);
        }

        // 计算需要的 TS 数量
        int totalSrc = srcTsFiles.size();
        int needed = (int) Math.ceil(durationSec / tsDurationSec);
        if (needed <= 0) needed = 1;

        log.info("LiveAct 本地拼段: code={}, segId={}, duration={}s, tsDuration={}s, needed={}, srcTs={}",
                code, segmentId, durationSec, tsDurationSec, needed, totalSrc);

        // 生成 M3U8
        StringBuilder m3u8 = new StringBuilder();
        m3u8.append("#EXTM3U\n");
        m3u8.append("#EXT-X-VERSION:3\n");
        m3u8.append("#EXT-X-TARGETDURATION:").append((int) Math.ceil(tsDurationSec)).append("\n");
        m3u8.append("#EXT-X-MEDIA-SEQUENCE:0\n");

        for (int i = 0; i < needed; i++) {
            int srcIdx = i % totalSrc;
            Path srcFile = srcTsFiles.get(srcIdx);
            String segName = String.format("segment_%03d.ts", i);
            Path dstFile = segDir.resolve(segName);

            try {
                // 硬链接（共享 inode，零拷贝）；不支持则退化为拷贝
                Files.createLink(dstFile, srcFile);
            } catch (IOException e) {
                try {
                    Files.copy(srcFile, dstFile);
                } catch (IOException copyErr) {
                    throw new IllegalStateException("复制 TS 分片失败: " + srcFile, copyErr);
                }
            }

            // 最后一个分片按实际剩余时长截断，保证视频总时长 === 音频时长
            double segDuration = tsDurationSec;
            if (i == needed - 1) {
                double remaining = durationSec - (needed - 1) * tsDurationSec;
                if (remaining > 0 && remaining < tsDurationSec) {
                    segDuration = remaining;
                }
            }
            m3u8.append("#EXTINF:").append(String.format("%.3f", segDuration)).append(",\n");
            m3u8.append(segName).append("\n");
        }

        m3u8.append("#EXT-X-ENDLIST\n");

        // 写入 M3U8 文件
        Path m3u8Path = segDir.resolve("live.m3u8");
        try {
            Files.writeString(m3u8Path, m3u8.toString());
        } catch (IOException e) {
            throw new IllegalStateException("写入 M3U8 失败: " + m3u8Path, e);
        }

        log.info("LiveAct 本地拼段完成: code={}, segId={}, tsCount={}, m3u8={}",
                code, segmentId, needed, m3u8Path);

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("segment_id", segmentId);
        result.put("ts_count", needed);
        result.put("duration_sec", durationSec);
        // 流地址由 controller 拼接完整路径
        return result;
    }

    /**
     * 读取本地段视频文件（M3U8 / TS）。
     *
     * @param code      数字人编码
     * @param segmentId 段 ID
     * @param filename  文件名（live.m3u8 或 segment_000.ts）
     */
    public byte[] readLocalSegmentFile(String code, String segmentId, String filename) {
        Path segDir = cacheDir(code).resolve("segments").resolve(segmentId);
        if (!Files.isDirectory(segDir)) {
            throw new IllegalStateException("段目录不存在: " + segDir);
        }
        Path filePath = segDir.resolve(filename);
        if (!Files.exists(filePath)) {
            throw new IllegalStateException("段文件不存在: " + filePath);
        }
        try {
            return Files.readAllBytes(filePath);
        } catch (IOException e) {
            throw new IllegalStateException("读取段文件失败: " + filePath, e);
        }
    }
}
