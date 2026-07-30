package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.model.TtsVoice;
import com.chatsystem.service.TtsVoiceService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

/**
 * TTS 克隆音色 REST API（挂在模型配置下）
 */
@RestController
@RequestMapping("/api/model-configs/{modelId}/voices")
public class TtsVoiceController {

    private static final Logger log = LoggerFactory.getLogger(TtsVoiceController.class);
    private final TtsVoiceService ttsVoiceService;

    public TtsVoiceController(TtsVoiceService ttsVoiceService) {
        this.ttsVoiceService = ttsVoiceService;
    }

    @GetMapping
    public ApiResponse<List<TtsVoice>> list(@PathVariable("modelId") Long modelId) {
        return ApiResponse.success(ttsVoiceService.listByModel(modelId));
    }

    @PostMapping
    public ApiResponse<TtsVoice> create(@PathVariable("modelId") Long modelId,
                                        @RequestBody Map<String, Object> body) {
        log.info("POST /api/model-configs/{}/voices", modelId);
        TtsVoice voice = ttsVoiceService.create(
                modelId,
                getString(body, "name"),
                getString(body, "ref_audio_url"),
                getString(body, "ref_text")
        );
        return ApiResponse.success("音色创建成功", voice);
    }

    @PutMapping("/{voiceId}")
    public ApiResponse<TtsVoice> update(@PathVariable("modelId") Long modelId,
                                        @PathVariable("voiceId") Long voiceId,
                                        @RequestBody Map<String, Object> body) {
        log.info("PUT /api/model-configs/{}/voices/{}", modelId, voiceId);
        TtsVoice voice = ttsVoiceService.update(
                modelId,
                voiceId,
                getString(body, "name"),
                getString(body, "ref_audio_url"),
                getString(body, "ref_text")
        );
        return ApiResponse.success("音色更新成功", voice);
    }

    @DeleteMapping("/{voiceId}")
    public ApiResponse<Void> delete(@PathVariable("modelId") Long modelId,
                                    @PathVariable("voiceId") Long voiceId) {
        log.info("DELETE /api/model-configs/{}/voices/{}", modelId, voiceId);
        ttsVoiceService.delete(modelId, voiceId);
        return ApiResponse.success("音色已删除", null);
    }

    @PutMapping("/{voiceId}/default")
    public ApiResponse<Void> setDefault(@PathVariable("modelId") Long modelId,
                                        @PathVariable("voiceId") Long voiceId) {
        log.info("PUT /api/model-configs/{}/voices/{}/default", modelId, voiceId);
        ttsVoiceService.setDefault(modelId, voiceId);
        return ApiResponse.success("已设为默认音色", null);
    }

    private String getString(Map<String, Object> map, String key) {
        Object v = map.get(key);
        return v != null ? v.toString() : null;
    }
}
