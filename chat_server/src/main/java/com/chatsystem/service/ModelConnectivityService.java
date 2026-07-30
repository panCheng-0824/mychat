package com.chatsystem.service;

import com.chatsystem.model.ModelTestResult;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.io.ByteArrayOutputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Base64;
import java.util.List;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

/**
 * 模型连通性测试服务 —— 向 Anthropic / OpenAI 兼容接口发送最小请求验证配置
 *
 * <p>按模型类型分发到对应端点与最小请求体：
 * <ul>
 *   <li>text      → /chat/completions（OpenAI） 或 /messages（Anthropic）</li>
 *   <li>embedding → /embeddings</li>
 *   <li>tts       → /audio/speech</li>
 *   <li>asr       → /audio/transcriptions（multipart，内置静音音频）</li>
 *   <li>rerank    → /rerank</li>
 * </ul>
 * embedding / asr / tts / rerank 仅 OpenAI 兼容提供商支持，Anthropic 仅支持 text。
 */
@Service
public class ModelConnectivityService {

    private static final Logger log = LoggerFactory.getLogger(ModelConnectivityService.class);
    private static final Duration CONNECT_TIMEOUT = Duration.ofSeconds(15);
    /** 通用读超时（LLM/连通性测试等） */
    private static final Duration READ_TIMEOUT = Duration.ofSeconds(180);
    /** ASR / TTS 单独放宽，长音频与分段合成更稳 */
    private static final Duration ASR_TTS_READ_TIMEOUT = Duration.ofSeconds(240);
    private static final String ANTHROPIC_VERSION = "2023-06-01";
    private static final Set<String> SUPPORTED_TYPES = Set.of("text", "embedding", "asr", "tts", "rerank");

    private final ObjectMapper objectMapper = new ObjectMapper();
    private final HttpClient httpClient = HttpClient.newBuilder()
            .connectTimeout(CONNECT_TIMEOUT)
            .build();

    /**
     * 测试模型配置连通性（默认按 text 类型）
     */
    public ModelTestResult testConnection(String provider, String model, String baseUrl, String apiKey) {
        return testConnection(provider, model, baseUrl, apiKey, "text");
    }

    /**
     * 测试模型配置连通性
     *
     * @param provider  anthropic / openai
     * @param model     模型名称
     * @param baseUrl   API Base URL
     * @param apiKey    API Key
     * @param modelType text / embedding / asr / tts / rerank
     * @return 测试结果（含耗时与描述）
     */
    public ModelTestResult testConnection(String provider, String model, String baseUrl, String apiKey, String modelType) {
        return testConnection(provider, model, baseUrl, apiKey, modelType, null, null, null);
    }

    /**
     * 测试模型可用性：text 执行问答，asr 执行转写，tts 生成音频。
     *
     * @param testInput   text 的问题 / tts 的待合成文本；其他类型为空时使用默认 ping
     * @param voice       TTS 声音名（OpenAI 用 voice，Qwen 等用 speaker，需由调用方传入）
     * @param audioBase64 ASR 测试音频 Base64，可带 data URL 前缀；为空时使用内置静音 WAV
     */
    public ModelTestResult testConnection(String provider, String model, String baseUrl, String apiKey,
                                          String modelType, String testInput, String voice, String audioBase64) {
        return testConnection(provider, model, baseUrl, apiKey, modelType, testInput, voice, audioBase64, null, null);
    }

    public ModelTestResult testConnection(String provider, String model, String baseUrl, String apiKey,
                                          String modelType, String testInput, String voice, String audioBase64,
                                          String refAudioBase64, String refText) {
        long start = System.currentTimeMillis();
        String normalizedProvider = provider == null ? "" : provider.trim().toLowerCase();
        String normalizedType = (modelType == null || modelType.isBlank()) ? "text" : modelType.trim().toLowerCase();
        boolean hasClone = refAudioBase64 != null && !refAudioBase64.isBlank();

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
        if (!SUPPORTED_TYPES.contains(normalizedType)) {
            return fail(start, "不支持的模型类型: " + normalizedType, null);
        }
        if (!"text".equals(normalizedType) && "anthropic".equals(normalizedProvider)) {
            return fail(start, "Anthropic 暂不支持 " + normalizedType + " 类型的连通性测试", null);
        }
        if ("tts".equals(normalizedType) && !hasClone && (voice == null || voice.isBlank())) {
            return fail(start, "TTS 测试需指定 Speaker / Voice，或提供克隆参考音频", null);
        }
        if (hasClone && (refText == null || refText.isBlank())) {
            return fail(start, "提供 ref_audio 时必须同时提供 ref_text（参考音频逐字稿）", null);
        }

        try {
            String endpoint = resolveEndpoint(normalizedProvider, baseUrl.trim(), normalizedType);
            String effectiveInput = normalizeTestInput(normalizedType, testInput);
            HttpRequest request = buildRequest(normalizedProvider, normalizedType, endpoint, apiKey.trim(),
                    model.trim(), effectiveInput, voice, audioBase64, refAudioBase64, refText);

            log.info("开始测试模型连通性: provider={}, type={}, model={}, endpoint={}",
                    normalizedProvider, normalizedType, model, endpoint);

            if ("tts".equals(normalizedType)) {
                HttpResponse<byte[]> response = httpClient.send(request, HttpResponse.BodyHandlers.ofByteArray());
                return handleTtsResponse(start, normalizedType, model, response);
            }

            HttpResponse<String> response = httpClient.send(request, HttpResponse.BodyHandlers.ofString());
            long latency = System.currentTimeMillis() - start;
            int status = response.statusCode();
            if (status >= 200 && status < 300) {
                String outputText = parseUsabilityOutput(normalizedProvider, normalizedType, response.body());
                if (requiresTextOutput(normalizedType) && (outputText == null || outputText.isBlank())) {
                    return new ModelTestResult(false, latency, "模型响应成功但未返回可用内容", status);
                }
                log.info("模型连通性测试成功: type={}, model={}, latency={}ms", normalizedType, model, latency);
                ModelTestResult result = new ModelTestResult(true, latency, successMessage(normalizedType), status);
                result.setOutputText(outputText);
                return result;
            }

            String errMsg = parseErrorMessage(response.body(), status);
            log.warn("模型连通性测试失败: type={}, status={}, body={}", normalizedType, status, response.body());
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

    /** 解析完整请求 URL（按模型类型选择端点后缀） */
    String resolveEndpoint(String provider, String baseUrl, String modelType) {
        String url = baseUrl.endsWith("/") ? baseUrl.substring(0, baseUrl.length() - 1) : baseUrl;
        String suffix = endpointSuffix(provider, modelType);
        if (url.endsWith(suffix)) {
            return url;
        }
        return url + suffix;
    }

    private String endpointSuffix(String provider, String modelType) {
        switch (modelType) {
            case "embedding":
                return "/embeddings";
            case "tts":
                return "/audio/speech";
            case "asr":
                return "/audio/transcriptions";
            case "rerank":
                return "/rerank";
            case "text":
            default:
                return "anthropic".equals(provider) ? "/messages" : "/chat/completions";
        }
    }

    private HttpRequest buildRequest(String provider, String modelType, String endpoint, String apiKey, String model,
                                     String testInput, String voice, String audioBase64,
                                     String refAudioBase64, String refText)
            throws Exception {
        // ASR 走 multipart/form-data（需携带音频文件）
        if ("asr".equals(modelType)) {
            String boundary = "----mychatBoundary" + System.currentTimeMillis();
            byte[] body = buildAsrMultipartBody(boundary, model, audioBase64);
            HttpRequest.Builder builder = HttpRequest.newBuilder()
                    .uri(URI.create(endpoint))
                    .timeout(ASR_TTS_READ_TIMEOUT)
                    .header("Content-Type", "multipart/form-data; boundary=" + boundary)
                    .header("Authorization", "Bearer " + apiKey)
                    .POST(HttpRequest.BodyPublishers.ofByteArray(body));
            return builder.build();
        }

        // 其余类型走 JSON
        Duration readTimeout = "tts".equals(modelType) ? ASR_TTS_READ_TIMEOUT : READ_TIMEOUT;
        String body = buildJsonBody(model, modelType, testInput, voice, refAudioBase64, refText);
        HttpRequest.Builder builder = HttpRequest.newBuilder()
                .uri(URI.create(endpoint))
                .timeout(readTimeout)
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

    /** 按模型类型构造最小 JSON 请求体 */
    private String buildJsonBody(String model, String modelType, String testInput, String voice,
                                 String refAudioBase64, String refText) throws Exception {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("model", model);
        switch (modelType) {
            case "embedding":
                body.put("input", testInput);
                break;
            case "tts": {
                body.put("input", testInput);
                body.put("text", testInput); // 部分网关用 text
                if (voice != null && !voice.isBlank()) {
                    String speaker = voice.trim();
                    body.put("voice", speaker);
                    body.put("speaker", speaker);
                }
                if (refAudioBase64 != null && !refAudioBase64.isBlank()) {
                    body.put("ref_audio", stripDataUrlBase64(refAudioBase64.trim()));
                    body.put("ref_text", refText != null ? refText.trim() : "");
                }
                // 明确要带容器的音频（wav 兼容性最好），避免默认 PCM 导致浏览器无法播放
                body.put("response_format", "wav");
                break;
            }
            case "rerank":
                body.put("query", testInput);
                body.put("documents", new Object[]{"pong"});
                break;
            case "text":
            default:
                body.put("max_tokens", 256);
                body.put("messages", new Object[]{
                        Map.of("role", "user", "content", testInput)
                });
                break;
        }
        return objectMapper.writeValueAsString(body);
    }

    /** 构造 ASR multipart 请求体（model + 音频文件，按实际 MIME 设置文件名） */
    private byte[] buildAsrMultipartBody(String boundary, String model, String audioBase64) throws Exception {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] crlf = "\r\n".getBytes(StandardCharsets.UTF_8);
        AudioPayload audio = decodeAudioPayload(audioBase64);

        // model 字段
        out.write(("--" + boundary).getBytes(StandardCharsets.UTF_8));
        out.write(crlf);
        out.write("Content-Disposition: form-data; name=\"model\"".getBytes(StandardCharsets.UTF_8));
        out.write(crlf);
        out.write(crlf);
        out.write(model.getBytes(StandardCharsets.UTF_8));
        out.write(crlf);

        // language 提示（中文场景）
        out.write(("--" + boundary).getBytes(StandardCharsets.UTF_8));
        out.write(crlf);
        out.write("Content-Disposition: form-data; name=\"language\"".getBytes(StandardCharsets.UTF_8));
        out.write(crlf);
        out.write(crlf);
        out.write("chinese".getBytes(StandardCharsets.UTF_8));
        out.write(crlf);

        // file 字段
        out.write(("--" + boundary).getBytes(StandardCharsets.UTF_8));
        out.write(crlf);
        String disposition = "Content-Disposition: form-data; name=\"file\"; filename=\"" + audio.filename() + "\"";
        out.write(disposition.getBytes(StandardCharsets.UTF_8));
        out.write(crlf);
        out.write(("Content-Type: " + audio.contentType()).getBytes(StandardCharsets.UTF_8));
        out.write(crlf);
        out.write(crlf);
        out.write(audio.bytes());
        out.write(crlf);

        // 结束分隔符
        out.write(("--" + boundary + "--").getBytes(StandardCharsets.UTF_8));
        out.write(crlf);
        return out.toByteArray();
    }

    private record AudioPayload(byte[] bytes, String contentType, String filename) {}

    private AudioPayload decodeAudioPayload(String audioBase64) {
        if (audioBase64 == null || audioBase64.isBlank()) {
            return new AudioPayload(buildSilentWav(), "audio/wav", "ping.wav");
        }
        String raw = audioBase64.trim();
        String contentType = "audio/wav";
        String filename = "audio.wav";
        int commaIndex = raw.indexOf(',');
        if (raw.startsWith("data:") && commaIndex >= 0) {
            String header = raw.substring(5, commaIndex); // e.g. audio/webm;codecs=opus;base64
            String mime = header.split(";")[0].trim().toLowerCase();
            if (!mime.isBlank()) {
                contentType = mime;
            }
            filename = filenameForMime(contentType);
            raw = raw.substring(commaIndex + 1);
        }
        try {
            return new AudioPayload(Base64.getDecoder().decode(raw), contentType, filename);
        } catch (IllegalArgumentException e) {
            throw new IllegalArgumentException("音频 Base64 格式不正确", e);
        }
    }

    private static String filenameForMime(String contentType) {
        return switch (contentType) {
            case "audio/webm" -> "audio.webm";
            case "audio/mp4", "audio/m4a", "audio/x-m4a" -> "audio.m4a";
            case "audio/mpeg", "audio/mp3" -> "audio.mp3";
            case "audio/ogg", "audio/ogg;codecs=opus" -> "audio.ogg";
            case "audio/wav", "audio/wave", "audio/x-wav" -> "audio.wav";
            default -> "audio.bin";
        };
    }

    private byte[] decodeAudioBase64(String audioBase64) {
        return decodeAudioPayload(audioBase64).bytes();
    }

    /** 生成一段 0.1s 8kHz 单声道 16bit 静音 WAV，用于 ASR 连通性探测 */
    private byte[] buildSilentWav() {
        int sampleRate = 8000;
        int numSamples = sampleRate / 10; // 0.1s
        int bytesPerSample = 2;
        int dataSize = numSamples * bytesPerSample;
        int chunkSize = 36 + dataSize;

        ByteArrayOutputStream out = new ByteArrayOutputStream();
        writeAscii(out, "RIFF");
        writeIntLE(out, chunkSize);
        writeAscii(out, "WAVE");
        writeAscii(out, "fmt ");
        writeIntLE(out, 16);                       // Subchunk1Size (PCM)
        writeShortLE(out, 1);                      // AudioFormat = PCM
        writeShortLE(out, 1);                      // NumChannels = mono
        writeIntLE(out, sampleRate);               // SampleRate
        writeIntLE(out, sampleRate * bytesPerSample); // ByteRate
        writeShortLE(out, bytesPerSample);         // BlockAlign
        writeShortLE(out, 16);                     // BitsPerSample
        writeAscii(out, "data");
        writeIntLE(out, dataSize);
        out.write(new byte[dataSize], 0, dataSize); // 全 0 静音
        return out.toByteArray();
    }

    private void writeAscii(ByteArrayOutputStream out, String s) {
        out.write(s.getBytes(StandardCharsets.US_ASCII), 0, s.length());
    }

    private void writeIntLE(ByteArrayOutputStream out, int v) {
        out.write(v & 0xFF);
        out.write((v >> 8) & 0xFF);
        out.write((v >> 16) & 0xFF);
        out.write((v >> 24) & 0xFF);
    }

    private void writeShortLE(ByteArrayOutputStream out, int v) {
        out.write(v & 0xFF);
        out.write((v >> 8) & 0xFF);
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

    private ModelTestResult handleTtsResponse(long start, String modelType, String model, HttpResponse<byte[]> response) {
        long latency = System.currentTimeMillis() - start;
        int status = response.statusCode();
        byte[] bytes = response.body();
        if (status < 200 || status >= 300) {
            String body = bytes == null ? "" : new String(bytes, StandardCharsets.UTF_8);
            return new ModelTestResult(false, latency, parseErrorMessage(body, status), status);
        }
        if (bytes == null || bytes.length == 0) {
            return new ModelTestResult(false, latency, "TTS 返回空音频", status);
        }

        String headerCt = response.headers().firstValue("content-type").orElse("");
        String mime = normalizeAudioMime(headerCt);

        // 部分服务在 200 时仍返回 JSON 错误，或把音频包在 JSON 里
        if (looksLikeJson(bytes) || (mime != null && mime.contains("json"))) {
            return parseTtsJsonPayload(model, status, latency, bytes);
        }

        if (mime == null || mime.isBlank() || "application/octet-stream".equals(mime)) {
            mime = sniffAudioMime(bytes);
        }
        if (mime == null) {
            String snippet = new String(bytes, 0, Math.min(bytes.length, 120), StandardCharsets.UTF_8);
            return new ModelTestResult(false, latency,
                    "TTS 返回了无法识别的音频格式（非 mp3/wav）。响应开头: " + snippet, status);
        }

        log.info("模型可用性测试成功: type={}, model={}, latency={}ms, bytes={}, mime={}",
                modelType, model, latency, bytes.length, mime);
        ModelTestResult result = new ModelTestResult(true, latency, successMessage(modelType), status);
        result.setOutputContentType(mime);
        result.setOutputBase64(Base64.getEncoder().encodeToString(bytes));
        return result;
    }

    private ModelTestResult parseTtsJsonPayload(String model, int status, long latency, byte[] bytes) {
        String body = new String(bytes, StandardCharsets.UTF_8);
        try {
            @SuppressWarnings("unchecked")
            Map<String, Object> json = objectMapper.readValue(body, Map.class);
            Object err = json.get("error");
            if (err != null) {
                String msg = err instanceof Map<?, ?> m && m.get("message") != null
                        ? m.get("message").toString()
                        : err.toString();
                return new ModelTestResult(false, latency, "TTS 失败: " + msg, status);
            }
            String b64 = extractAudioBase64FromJson(json);
            if (b64 == null || b64.isBlank()) {
                String snippet = body.length() > 160 ? body.substring(0, 160) + "…" : body;
                return new ModelTestResult(false, latency,
                        "TTS 返回 JSON 而非音频二进制，无法解析。响应: " + snippet, status);
            }
            // 去掉 data URL 前缀
            String mime = "audio/mpeg";
            String raw = b64.trim();
            if (raw.startsWith("data:") && raw.contains(",")) {
                int comma = raw.indexOf(',');
                String header = raw.substring(5, comma);
                raw = raw.substring(comma + 1);
                if (header.contains(";")) {
                    mime = header.substring(0, header.indexOf(';')).trim();
                } else if (!header.isBlank()) {
                    mime = header.trim();
                }
            }
            byte[] audio = Base64.getDecoder().decode(raw.replaceAll("\\s", ""));
            if (audio.length == 0) {
                return new ModelTestResult(false, latency, "TTS JSON 中的音频为空", status);
            }
            String sniffed = sniffAudioMime(audio);
            if (sniffed != null) {
                mime = sniffed;
            }
            log.info("TTS JSON 音频解析成功: model={}, bytes={}, mime={}", model, audio.length, mime);
            ModelTestResult result = new ModelTestResult(true, latency, successMessage("tts"), status);
            result.setOutputContentType(mime);
            result.setOutputBase64(Base64.getEncoder().encodeToString(audio));
            return result;
        } catch (Exception e) {
            String snippet = body.length() > 120 ? body.substring(0, 120) + "…" : body;
            return new ModelTestResult(false, latency, "TTS 响应解析失败: " + snippet, status);
        }
    }

    @SuppressWarnings("unchecked")
    private String extractAudioBase64FromJson(Map<String, Object> json) {
        for (String key : List.of("audio_base64", "audio", "data", "output", "result")) {
            Object v = json.get(key);
            if (v instanceof String s && !s.isBlank()) {
                return s;
            }
            if (v instanceof Map<?, ?> nested) {
                Object inner = nested.get("audio");
                if (inner == null) inner = nested.get("audio_base64");
                if (inner == null) inner = nested.get("data");
                if (inner instanceof String s && !s.isBlank()) {
                    return s;
                }
                if (inner instanceof Map<?, ?> audioMap) {
                    Object data = audioMap.get("data");
                    if (data == null) data = audioMap.get("audio");
                    if (data instanceof String s && !s.isBlank()) {
                        return s;
                    }
                }
            }
        }
        return null;
    }

    private static boolean looksLikeJson(byte[] bytes) {
        int i = 0;
        while (i < bytes.length && Character.isWhitespace((char) (bytes[i] & 0xff))) {
            i++;
        }
        return i < bytes.length && (bytes[i] == '{' || bytes[i] == '[');
    }

    /** 去掉 content-type 参数，只保留 MIME */
    private static String normalizeAudioMime(String contentType) {
        if (contentType == null || contentType.isBlank()) {
            return null;
        }
        String mime = contentType.split(";", 2)[0].trim().toLowerCase();
        if (mime.isEmpty()) {
            return null;
        }
        return mime;
    }

    /** 根据魔数识别常见音频格式 */
    private static String sniffAudioMime(byte[] bytes) {
        if (bytes == null || bytes.length < 4) {
            return null;
        }
        // WAV: RIFF....WAVE
        if (bytes[0] == 'R' && bytes[1] == 'I' && bytes[2] == 'F' && bytes[3] == 'F') {
            return "audio/wav";
        }
        // OGG
        if (bytes[0] == 'O' && bytes[1] == 'g' && bytes[2] == 'g' && bytes[3] == 'S') {
            return "audio/ogg";
        }
        // FLAC
        if (bytes[0] == 'f' && bytes[1] == 'L' && bytes[2] == 'a' && bytes[3] == 'C') {
            return "audio/flac";
        }
        // MP3 with ID3
        if (bytes[0] == 'I' && bytes[1] == 'D' && bytes[2] == '3') {
            return "audio/mpeg";
        }
        // MP3 frame sync
        if ((bytes[0] & 0xff) == 0xff && (bytes[1] & 0xe0) == 0xe0) {
            return "audio/mpeg";
        }
        return null;
    }

    private String normalizeTestInput(String modelType, String testInput) {
        if (testInput != null && !testInput.isBlank()) {
            return testInput.trim();
        }
        return switch (modelType) {
            case "text" -> "请用一句话回答：当前模型是否可以正常用于问答？";
            case "tts" -> "这是一段语音合成模型可用性测试。";
            case "embedding", "rerank" -> "ping";
            default -> "ping";
        };
    }

    private boolean requiresTextOutput(String modelType) {
        return "text".equals(modelType) || "asr".equals(modelType);
    }

    private String successMessage(String modelType) {
        return switch (modelType) {
            case "text" -> "问答测试通过，模型返回正常";
            case "asr" -> "语音识别测试通过，已返回转写文本";
            case "tts" -> "语音合成测试通过，已生成音频";
            default -> "连接成功，模型响应正常";
        };
    }

    @SuppressWarnings("unchecked")
    private String parseUsabilityOutput(String provider, String modelType, String body) throws Exception {
        if (body == null || body.isBlank()) {
            return "";
        }
        if ("asr".equals(modelType)) {
            return extractAsrText(body.trim());
        }
        Map<String, Object> json = objectMapper.readValue(body, Map.class);
        if (!"text".equals(modelType)) {
            return "";
        }
        if ("anthropic".equals(provider)) {
            Object content = json.get("content");
            if (content instanceof List<?> list && !list.isEmpty() && list.get(0) instanceof Map<?, ?> first) {
                Object text = first.get("text");
                return text == null ? "" : text.toString();
            }
            return "";
        }
        Object choices = json.get("choices");
        if (choices instanceof List<?> list && !list.isEmpty() && list.get(0) instanceof Map<?, ?> first) {
            Object message = first.get("message");
            if (message instanceof Map<?, ?> msgMap) {
                Object content = msgMap.get("content");
                return content == null ? "" : content.toString();
            }
            Object text = first.get("text");
            return text == null ? "" : text.toString();
        }
        return "";
    }

    /**
     * 解析 ASR 响应为纯文本。
     * 兼容：纯文本、{"text":"..."}、{"text":[{Content:...}]}、顶层分段数组、Language/Text 行文本。
     */
    @SuppressWarnings("unchecked")
    private String extractAsrText(String trimmed) throws Exception {
        if (trimmed.isEmpty()) {
            return "";
        }
        // 纯文本（非 JSON）
        if (!trimmed.startsWith("{") && !trimmed.startsWith("[")) {
            return extractPlainAsrLabelText(trimmed);
        }
        if (trimmed.startsWith("[")) {
            return normalizeAsrText(trimmed);
        }
        try {
            Map<String, Object> json = objectMapper.readValue(trimmed, Map.class);
            Object text = firstNonNull(
                    json.get("text"),
                    json.get("result"),
                    json.get("transcription"),
                    json.get("output"));
            if (text == null && json.get("segments") instanceof List<?>) {
                text = json.get("segments");
            }
            if (text instanceof List<?> list) {
                return normalizeAsrSegments(list);
            }
            if (text instanceof Map<?, ?> map) {
                Object content = firstNonNull(map.get("Content"), map.get("content"), map.get("text"), map.get("Text"));
                return content == null ? "" : content.toString().trim();
            }
            if (text != null) {
                return normalizeAsrText(text.toString());
            }
            // 无 text 字段时，尝试把整个对象当分段容器
            if (json.get("Content") != null || json.get("content") != null) {
                return normalizeAsrSegments(List.of(json));
            }
            return "";
        } catch (Exception e) {
            // 可能是带引号的 JSON 字符串，或 Language/Text 混合
            return extractPlainAsrLabelText(trimmed);
        }
    }

    private static Object firstNonNull(Object... values) {
        if (values == null) {
            return null;
        }
        for (Object v : values) {
            if (v != null) {
                return v;
            }
        }
        return null;
    }

    /** 兼容 "Language: Chinese\\nText: 你好" 这类纯文本输出 */
    private static String extractPlainAsrLabelText(String raw) {
        String trimmed = raw.trim();
        for (String line : trimmed.split("\\R")) {
            String t = line.trim();
            if (t.regionMatches(true, 0, "Text:", 0, 5)) {
                return t.substring(5).trim();
            }
            if (t.regionMatches(true, 0, "text:", 0, 5)) {
                return t.substring(5).trim();
            }
        }
        return trimmed;
    }

    /**
     * 将 ASR 原始输出规范为可读纯文本。
     * 兼容 FunASR 等返回的分段 JSON：[{"Start":0,"End":3.06,"Speaker":0,"Content":"你好啊"}]
     */
    @SuppressWarnings("unchecked")
    private String normalizeAsrText(String raw) {
        if (raw == null || raw.isBlank()) {
            return "";
        }
        String trimmed = raw.trim();
        if (!trimmed.startsWith("[")) {
            return trimmed;
        }
        try {
            List<?> segments = objectMapper.readValue(trimmed, List.class);
            return normalizeAsrSegments(segments);
        } catch (Exception ignored) {
            // 非分段 JSON，原样返回
        }
        return trimmed;
    }

    private String normalizeAsrSegments(List<?> segments) {
        if (segments == null || segments.isEmpty()) {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        for (Object item : segments) {
            if (!(item instanceof Map<?, ?> map)) {
                if (item != null) {
                    String s = item.toString().trim();
                    if (!s.isEmpty() && !isSilenceToken(s)) {
                        sb.append(s);
                    }
                }
                continue;
            }
            Object content = firstNonNull(map.get("Content"), map.get("content"), map.get("text"), map.get("Text"));
            if (content == null) {
                continue;
            }
            String part = content.toString().trim();
            if (!part.isEmpty() && !isSilenceToken(part)) {
                sb.append(part);
            }
        }
        return sb.toString();
    }

    /** 过滤 ASR 模型返回的静音占位符（如 FunASR / SenseVoice 的 "silence" 片段） */
    private static boolean isSilenceToken(String text) {
        if (text == null || text.isBlank()) return false;
        String t = text.trim();
        return t.equalsIgnoreCase("silence")
            || t.equalsIgnoreCase("<silence>")
            || t.equalsIgnoreCase("[silence]")
            || t.equalsIgnoreCase("(silence)")
            || t.equalsIgnoreCase("<unk>")
            || t.equals("[noise]")
            || t.equalsIgnoreCase("<noise>");
    }

    /** 语音识别：将音频转写为文本 */
    public ModelTestResult transcribe(String provider, String model, String baseUrl, String apiKey, String audioBase64) {
        if (audioBase64 == null || audioBase64.isBlank()) {
            throw new IllegalArgumentException("请提供音频数据");
        }
        return testConnection(provider, model, baseUrl, apiKey, "asr", null, null, audioBase64);
    }

    /** 语音合成：将文本合成为音频 */
    public ModelTestResult synthesize(String provider, String model, String baseUrl, String apiKey,
                                    String text, String speaker) {
        return synthesize(provider, model, baseUrl, apiKey, text, speaker, null, null);
    }

    /** 语音合成（可选克隆参考音） */
    public ModelTestResult synthesize(String provider, String model, String baseUrl, String apiKey,
                                      String text, String speaker, String refAudioBase64, String refText) {
        if (text == null || text.isBlank()) {
            throw new IllegalArgumentException("合成文本不能为空");
        }
        boolean hasClone = refAudioBase64 != null && !refAudioBase64.isBlank();
        if (!hasClone && (speaker == null || speaker.isBlank())) {
            throw new IllegalArgumentException("TTS Speaker 不能为空");
        }
        return testConnection(provider, model, baseUrl, apiKey, "tts", text.trim(),
                speaker != null ? speaker.trim() : "", null, refAudioBase64, refText);
    }

    static String stripDataUrlBase64(String raw) {
        if (raw == null) return "";
        int comma = raw.indexOf(',');
        if (raw.startsWith("data:") && comma > 0) {
            return raw.substring(comma + 1);
        }
        return raw;
    }
}
