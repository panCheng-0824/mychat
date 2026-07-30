package com.chatsystem.service;

import com.chatsystem.model.Agent;
import com.chatsystem.model.ModelConfig;
import com.chatsystem.model.ModelTestResult;
import com.chatsystem.model.TtsVoice;
import com.chatsystem.repository.AgentRepository;
import com.chatsystem.util.RefAudioConverter;
import com.chatsystem.util.TtsTextSegmenter;
import com.chatsystem.util.WavAudioUtils;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.Optional;
import java.util.function.BiConsumer;

import com.chatsystem.function.TriConsumer;

/**
 * 聊天语音服务 —— 按角色绑定的 ASR / TTS 模型代理调用
 */
@Service
public class VoiceService {

    private static final Logger log = LoggerFactory.getLogger(VoiceService.class);

    private final AgentRepository agentRepository;
    private final ModelConfigService modelConfigService;
    private final ModelConnectivityService connectivityService;
    private final TtsVoiceService ttsVoiceService;
    private final ObjectProvider<MinioStorageService> minioStorageService;

    public VoiceService(AgentRepository agentRepository,
                        ModelConfigService modelConfigService,
                        ModelConnectivityService connectivityService,
                        TtsVoiceService ttsVoiceService,
                        ObjectProvider<MinioStorageService> minioStorageService) {
        this.agentRepository = agentRepository;
        this.modelConfigService = modelConfigService;
        this.connectivityService = connectivityService;
        this.ttsVoiceService = ttsVoiceService;
        this.minioStorageService = minioStorageService;
    }

    public ModelTestResult transcribeForAgent(Long agentId, String audioBase64) {
        Agent agent = getAgent(agentId);
        if (agent.getAsrModelConfigId() == null) {
            throw new IllegalArgumentException("该角色未绑定 ASR 模型");
        }
        ModelConfig config = modelConfigService.getAsrModelById(agent.getAsrModelConfigId());
        return connectivityService.transcribe(
                config.getProvider(), config.getModel(), config.getBaseUrl(), config.getApiKey(), audioBase64);
    }

    public ModelTestResult synthesizeForAgent(Long agentId, String text) {
        Agent agent = getAgent(agentId);
        if (agent.getTtsModelConfigId() == null) {
            throw new IllegalArgumentException("该角色未绑定 TTS 模型");
        }
        ModelConfig config = modelConfigService.getTtsModelById(agent.getTtsModelConfigId());
        String speaker = resolveSpeaker(agent, config);
        ClonePayload clone = resolveClonePayload(config.getId(), speaker);

        // 文本清洗已由 chat_agent _rewrite_for_tts 节点统一处理
        String cleaned = text;
        List<String> segments = TtsTextSegmenter.split(cleaned);
        if (segments.isEmpty()) {
            throw new IllegalArgumentException("TTS 文本不能为空");
        }
        if (segments.size() == 1) {
            return connectivityService.synthesize(
                    config.getProvider(), config.getModel(), config.getBaseUrl(), config.getApiKey(),
                    segments.get(0), speaker, clone.refAudioBase64(), clone.refText());
        }

        log.info("TTS 分段合成: agentId={}, segments={}, textLen={}, clone={}",
                agentId, segments.size(), text == null ? 0 : text.length(), clone.hasClone());
        long start = System.currentTimeMillis();
        List<byte[]> wavParts = new ArrayList<>();
        String mime = "audio/wav";
        for (int i = 0; i < segments.size(); i++) {
            String seg = segments.get(i);
            ModelTestResult part = connectivityService.synthesize(
                    config.getProvider(), config.getModel(), config.getBaseUrl(), config.getApiKey(),
                    seg, speaker, clone.refAudioBase64(), clone.refText());
            if (!part.isSuccess() || part.getOutputBase64() == null || part.getOutputBase64().isBlank()) {
                return part;
            }
            if (part.getOutputContentType() != null && !part.getOutputContentType().isBlank()) {
                mime = part.getOutputContentType();
            }
            wavParts.add(WavAudioUtils.decodeBase64Audio(part.getOutputBase64()));
            log.info("TTS 段完成: {}/{} chars={} bytes={}",
                    i + 1, segments.size(), seg.length(), wavParts.get(i).length);
        }

        byte[][] arr = wavParts.toArray(new byte[0][]);
        byte[] merged = WavAudioUtils.concatWavPcm16(arr);
        long latency = System.currentTimeMillis() - start;
        if (merged == null) {
            log.warn("TTS 分段音频无法拼接为 WAV，返回首段");
            ModelTestResult fallback = new ModelTestResult(true, latency,
                    "分段 TTS 部分成功（无法拼接，已返回首段）", 200);
            fallback.setOutputContentType(mime);
            fallback.setOutputBase64(Base64.getEncoder().encodeToString(wavParts.get(0)));
            return fallback;
        }
        ModelTestResult result = new ModelTestResult(true, latency,
                "分段 TTS 成功 · " + segments.size() + " 段", 200);
        result.setOutputContentType(mime.contains("wav") ? "audio/wav" : mime);
        result.setOutputBase64(Base64.getEncoder().encodeToString(merged));
        return result;
    }

    private ClonePayload resolveClonePayload(Long modelConfigId, String speaker) {
        Optional<TtsVoice> voiceOpt = ttsVoiceService.resolveCloneVoice(modelConfigId, speaker);
        if (voiceOpt.isEmpty()) {
            return ClonePayload.empty();
        }
        TtsVoice voice = voiceOpt.get();
        MinioStorageService storage = minioStorageService.getIfAvailable();
        if (storage == null) {
            throw new IllegalStateException("MinIO 未启用，无法加载克隆参考音频");
        }
        try {
            byte[] raw = storage.fetchBytesByUrl(voice.getRefAudioUrl());
            String b64 = RefAudioConverter.ensureWavBase64(raw);
            return new ClonePayload(b64, voice.getRefText());
        } catch (Exception e) {
            log.error("拉取克隆参考音频失败: url={}, err={}", voice.getRefAudioUrl(), e.getMessage());
            throw new IllegalStateException("拉取克隆参考音频失败: " + e.getMessage());
        }
    }

    private Agent getAgent(Long agentId) {
        if (agentId == null) {
            throw new IllegalArgumentException("agent_id 不能为空");
        }
        return agentRepository.findById(agentId)
                .orElseThrow(() -> new IllegalArgumentException("角色不存在，id=" + agentId));
    }

    private String resolveSpeaker(Agent agent, ModelConfig ttsModel) {
        String agentSpeaker = agent.getTtsSpeaker() != null ? agent.getTtsSpeaker().trim() : "";
        if (!agentSpeaker.isBlank()) {
            return agentSpeaker;
        }
        String modelSpeaker = ttsModel.getTtsSpeaker() != null ? ttsModel.getTtsSpeaker().trim() : "";
        if (!modelSpeaker.isBlank()) {
            return modelSpeaker;
        }
        List<String> options = ModelConfigService.parseSpeakerOptions(ttsModel.getTtsSpeakerOptions());
        if (!options.isEmpty()) {
            return options.get(0);
        }
        Optional<TtsVoice> voice = ttsVoiceService.resolveCloneVoice(ttsModel.getId(), "");
        if (voice.isPresent()) {
            return voice.get().getName();
        }
        throw new IllegalArgumentException("该角色未配置 TTS Speaker / 克隆音色");
    }

    // ===== 流式语音（新模式） ================================================

    /**
     * 流式 ASR —— 增量转写，用于实时语音识别模式。
     *
     * <p>与 {@link #transcribeForAgent} 的区别：
     * <ul>
     *   <li>不封装为 ModelTestResult，直接返回文本</li>
     *   <li>接受 isFinal 参数（用于日志标记），逻辑与整段转写一致</li>
     * </ul>
     */
    public String transcribeRealtime(int agentId, String audioBase64, boolean isFinal) {
        Agent agent = getAgent((long) agentId);
        if (agent.getAsrModelConfigId() == null) {
            throw new IllegalArgumentException("该角色未绑定 ASR 模型");
        }
        ModelConfig config = modelConfigService.getAsrModelById(agent.getAsrModelConfigId());
        ModelTestResult result = connectivityService.transcribe(
            config.getProvider(), config.getModel(), config.getBaseUrl(), config.getApiKey(), audioBase64);
        if (!result.isSuccess()) {
            // 实时流式 ASR 允许空结果（早期音频片段太短，模型可能返回空文本）
            String msg = result.getMessage() != null ? result.getMessage() : "";
            if (msg.contains("未返回可用内容") || msg.contains("无可用内容")) {
                log.info("ASR 流式 [agent={}] partial={} 音频太短无内容，返回空字符串", agentId, !isFinal);
                return "";
            }
            throw new IllegalArgumentException(msg.isEmpty() ? "语音识别失败" : msg);
        }
        return result.getOutputText() != null ? result.getOutputText() : "";
    }

    /**
     * 流式 TTS —— 逐段合成并回调，用于 SSE 流式播报模式。
     *
     * <p>与 {@link #synthesizeForAgent} 的区别：
     * <ul>
     *   <li>不等待所有段落合成完再返回 — 每段合成后立即回调</li>
     *   <li>回调参数：(audioBase64, contentType, segmentText)</li>
     *   <li>异常通过回调传播，不中断后续段落的合成</li>
     * </ul>
     */
    public void streamTts(int agentId, String text, TriConsumer<String, String, String> onSegment) {
        Agent agent = getAgent((long) agentId);
        if (agent.getTtsModelConfigId() == null) {
            throw new IllegalArgumentException("该角色未绑定 TTS 模型");
        }
        ModelConfig config = modelConfigService.getTtsModelById(agent.getTtsModelConfigId());
        String speaker = resolveSpeaker(agent, config);
        ClonePayload clone = resolveClonePayload(config.getId(), speaker);

        // 文本清洗已由 chat_agent _rewrite_for_tts 节点统一处理
        String cleaned = text;
        List<String> segments = TtsTextSegmenter.split(cleaned);
        if (segments.isEmpty()) {
            throw new IllegalArgumentException("TTS 文本不能为空");
        }

        log.info("TTS 流式合成: agentId={}, segments={}, textLen={}, clone={}",
            agentId, segments.size(), text == null ? 0 : text.length(), clone.hasClone());

        if (segments.size() == 1) {
            ModelTestResult part = connectivityService.synthesize(
                config.getProvider(), config.getModel(), config.getBaseUrl(), config.getApiKey(),
                segments.get(0), speaker, clone.refAudioBase64(), clone.refText());
            if (!part.isSuccess()) {
                throw new IllegalArgumentException(
                    part.getMessage() != null ? part.getMessage() : "TTS 合成失败");
            }
            String b64 = part.getOutputBase64() != null ? part.getOutputBase64().trim() : "";
            if (b64.isEmpty()) {
                throw new IllegalArgumentException("TTS 返回空音频");
            }
            String mime = part.getOutputContentType() != null
                ? part.getOutputContentType().trim() : "audio/wav";
            if (mime.contains(";")) mime = mime.split(";", 2)[0].trim();
            onSegment.accept(b64, mime, segments.get(0));
            return;
        }

        // 多段：逐段合成并回调，不拼接
        int segIdx = 0;
        for (String seg : segments) {
            segIdx++;
            ModelTestResult part = connectivityService.synthesize(
                config.getProvider(), config.getModel(), config.getBaseUrl(), config.getApiKey(),
                seg, speaker, clone.refAudioBase64(), clone.refText());
            if (!part.isSuccess() || part.getOutputBase64() == null || part.getOutputBase64().isBlank()) {
                throw new IllegalArgumentException(
                    String.format("TTS 第 %d/%d 段合成失败: %s",
                        segIdx, segments.size(),
                        part.getMessage() != null ? part.getMessage() : "无输出"));
            }
            String b64 = part.getOutputBase64().trim();
            String mime = part.getOutputContentType() != null
                ? part.getOutputContentType().trim() : "audio/wav";
            if (mime.contains(";")) mime = mime.split(";", 2)[0].trim();
            log.info("TTS 流式段完成: {}/{} chars={} bytes={}",
                segIdx, segments.size(), seg.length(), b64.length());
            onSegment.accept(b64, mime, seg);
        }
    }

    private record ClonePayload(String refAudioBase64, String refText) {
        static ClonePayload empty() {
            return new ClonePayload(null, null);
        }

        boolean hasClone() {
            return refAudioBase64 != null && !refAudioBase64.isBlank();
        }
    }

    // 文本清洗已由 chat_agent _rewrite_for_tts 节点统一处理

}
