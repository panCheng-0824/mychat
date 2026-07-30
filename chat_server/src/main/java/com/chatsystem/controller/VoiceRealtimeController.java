package com.chatsystem.controller;

import com.chatsystem.dto.voice.VoiceRealtimeAsrReq;
import com.chatsystem.dto.voice.VoiceRealtimeAsrResp;
import com.chatsystem.model.ApiResponse;
import com.chatsystem.service.AuthSupport;
import com.chatsystem.service.VoiceService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.util.concurrent.CompletableFuture;

/**
 * 流式语音控制器 —— 新模式（与旧 VoiceController 并行）
 *
 * <h3>与旧模式的对比</h3>
 * <pre>
 *   旧 /api/voice/asr           → 等所有音频录完 → 上传整段 → 等待 → 出结果
 *   新 /api/voice/realtime/asr  → 每 800ms 上传增量 → 0.5~1s 出部分结果
 *
 *   旧 /api/voice/tts           → 全部文字 → 分段合成 → 拼成 1 个 WAV → 返回
 *   新 /api/voice/realtime/tts/stream → 全部文字 → 逐段 SSE 推送 → 前端收到一段播一段
 * </pre>
 *
 * <p><b>原则：</b>不修改旧代码，全部新增。用户可在前端切换模式对比效果。</p>
 */
@RestController
@RequestMapping("/api/voice/realtime")
public class VoiceRealtimeController {
    private static final Logger log = LoggerFactory.getLogger(VoiceRealtimeController.class);
    private final VoiceService voiceService;
    private final AuthSupport authSupport;

    public VoiceRealtimeController(VoiceService voiceService, AuthSupport authSupport) {
        this.voiceService = voiceService;
        this.authSupport = authSupport;
    }

    // ==================== 流式 ASR ====================

    /**
     * 增量语音识别 —— 边录音边上传，不等说完就出结果。
     *
     * <p>前端每 ~800ms 调用一次，{is_final}=false。
     * 用户停止录音时调用一次 {is_final}=true。</p>
     */
    @PostMapping("/asr")
    public ApiResponse<VoiceRealtimeAsrResp> asrRealtime(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody VoiceRealtimeAsrReq req) {
        authSupport.requireUsername(authorization);

        int agentId = req.getAgentId();
        boolean isFinal = req.isFinal();
        String audioBase64 = req.getAudioBase64();

        long t0 = System.currentTimeMillis();
        String text = voiceService.transcribeRealtime(agentId, audioBase64, isFinal);
        long latency = System.currentTimeMillis() - t0;
        log.info("ASR 流式 [agent={}] partial={} text=[{}] latency={}ms",
            agentId, !isFinal, text, latency);

        VoiceRealtimeAsrResp resp = new VoiceRealtimeAsrResp();
        resp.setText(text);
        resp.setPartial(!isFinal);
        resp.setLatencyMs(latency);
        return ApiResponse.success(isFinal ? "转写完成" : "中间结果", resp);
    }

    // ==================== 流式 TTS ====================

    /**
     * <h3>SSE 流式 TTS —— 逐段合成并推送</h3>
     *
     * <p>SSE 事件格式（每段一个 event）：<pre>
     *   data: {"audio_base64":"...", "content_type":"audio/wav"}
     * </pre>
     * 全部完成发送：<pre>
     *   data: [DONE]
     * </pre>
     */
    @GetMapping("/tts/stream")
    public SseEmitter ttsStream(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestParam int agent_id,
            @RequestParam String text) {
        authSupport.requireUsername(authorization);

        SseEmitter emitter = new SseEmitter(300_000L);
        log.info("TTS 流式 [agent={}] START text_len={}", agent_id, text.length());

        CompletableFuture.runAsync(() -> {
            try {
                voiceService.streamTts(agent_id, text,
                    (segmentAudioBase64, contentType, segmentText) -> {
                        try {
                            String ct = (contentType != null) ? contentType : "audio/wav";
                            // 对 segmentText 做 JSON 转义
                            String escapedText = segmentText
                                .replace("\\", "\\\\")
                                .replace("\"", "\\\"")
                                .replace("\n", "\\n")
                                .replace("\r", "\\r");
                            String json = "{\"audio_base64\":\"" + segmentAudioBase64
                                + "\",\"content_type\":\"" + ct + "\""
                                + ",\"segment_text\":\"" + escapedText + "\"}";
                            emitter.send(SseEmitter.event()
                                .data(json, MediaType.APPLICATION_JSON));
                        } catch (Exception e) {
                            log.warn("TTS 流式发送失败 [agent={}] {}", agent_id, e.getMessage());
                        }
                    }
                );
                emitter.send(SseEmitter.event().data("[DONE]"));
                emitter.complete();
                log.info("TTS 流式 [agent={}] DONE", agent_id);
            } catch (Exception e) {
                log.error("TTS 流式异常 [agent={}] {}", agent_id, e.getMessage(), e);
                try {
                    emitter.send(SseEmitter.event()
                        .data("{\"error\":\"" + e.getMessage() + "\"}"));
                } catch (Exception e2) { /* ignore */ }
                emitter.completeWithError(e);
            }
        });

        return emitter;
    }
}
