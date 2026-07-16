package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.model.ModelTestResult;
import com.chatsystem.service.AuthSupport;
import com.chatsystem.service.VoiceService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 聊天语音 REST API —— ASR 转写 / TTS 合成（后端代理，不暴露 API Key）
 */
@RestController
@RequestMapping("/api/voice")
public class VoiceController {

    private static final Logger log = LoggerFactory.getLogger(VoiceController.class);

    private final VoiceService voiceService;
    private final AuthSupport authSupport;

    public VoiceController(VoiceService voiceService, AuthSupport authSupport) {
        this.voiceService = voiceService;
        this.authSupport = authSupport;
    }

    @PostMapping("/asr")
    public ApiResponse<Map<String, Object>> asr(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        authSupport.requireUsername(authorization);
        Long agentId = parseLong(body.get("agent_id"));
        String audioBase64 = getString(body, "audio_base64");
        log.info("POST /api/voice/asr agent_id={}", agentId);
        ModelTestResult result = voiceService.transcribeForAgent(agentId, audioBase64);
        if (!result.isSuccess()) {
            throw new IllegalArgumentException(result.getMessage() != null ? result.getMessage() : "语音识别失败");
        }
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("text", result.getOutputText() != null ? result.getOutputText() : "");
        data.put("latency_ms", result.getLatencyMs());
        return ApiResponse.success("转写成功", data);
    }

    @PostMapping("/tts")
    public ApiResponse<Map<String, Object>> tts(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        authSupport.requireUsername(authorization);
        Long agentId = parseLong(body.get("agent_id"));
        String text = getString(body, "text");
        log.info("POST /api/voice/tts agent_id={}, text_len={}", agentId, text != null ? text.length() : 0);
        ModelTestResult result = voiceService.synthesizeForAgent(agentId, text);
        if (!result.isSuccess()) {
            throw new IllegalArgumentException(result.getMessage() != null ? result.getMessage() : "语音合成失败");
        }
        String audioBase64 = result.getOutputBase64() != null ? result.getOutputBase64().trim() : "";
        if (audioBase64.isEmpty()) {
            throw new IllegalArgumentException("语音合成成功但未返回音频数据，请检查 TTS 模型响应格式");
        }
        String contentType = result.getOutputContentType() != null ? result.getOutputContentType().trim() : "audio/mpeg";
        if (contentType.contains(";")) {
            contentType = contentType.split(";", 2)[0].trim();
        }
        if (contentType.isEmpty()) {
            contentType = "audio/mpeg";
        }
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("audio_base64", audioBase64);
        data.put("content_type", contentType);
        data.put("latency_ms", result.getLatencyMs());
        return ApiResponse.success("合成成功", data);
    }

    private static Long parseLong(Object v) {
        if (v == null) return null;
        if (v instanceof Number n) return n.longValue();
        String s = v.toString().trim();
        if (s.isEmpty()) return null;
        return Long.parseLong(s);
    }

    private static String getString(Map<String, Object> body, String key) {
        Object v = body.get(key);
        return v == null ? "" : v.toString();
    }
}
