package com.chatsystem.service;

import com.chatsystem.model.Agent;
import com.chatsystem.model.ModelConfig;
import com.chatsystem.model.ModelTestResult;
import com.chatsystem.repository.AgentRepository;
import com.chatsystem.util.TtsTextSegmenter;
import com.chatsystem.util.WavAudioUtils;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.Base64;
import java.util.List;

/**
 * 聊天语音服务 —— 按角色绑定的 ASR / TTS 模型代理调用
 */
@Service
public class VoiceService {

    private static final Logger log = LoggerFactory.getLogger(VoiceService.class);

    private final AgentRepository agentRepository;
    private final ModelConfigService modelConfigService;
    private final ModelConnectivityService connectivityService;

    public VoiceService(AgentRepository agentRepository,
                        ModelConfigService modelConfigService,
                        ModelConnectivityService connectivityService) {
        this.agentRepository = agentRepository;
        this.modelConfigService = modelConfigService;
        this.connectivityService = connectivityService;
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
        List<String> segments = TtsTextSegmenter.split(text);
        if (segments.isEmpty()) {
            throw new IllegalArgumentException("TTS 文本不能为空");
        }
        if (segments.size() == 1) {
            return connectivityService.synthesize(
                    config.getProvider(), config.getModel(), config.getBaseUrl(), config.getApiKey(),
                    segments.get(0), speaker);
        }

        log.info("TTS 分段合成: agentId={}, segments={}, textLen={}",
                agentId, segments.size(), text == null ? 0 : text.length());
        long start = System.currentTimeMillis();
        List<byte[]> wavParts = new ArrayList<>();
        String mime = "audio/wav";
        for (int i = 0; i < segments.size(); i++) {
            String seg = segments.get(i);
            ModelTestResult part = connectivityService.synthesize(
                    config.getProvider(), config.getModel(), config.getBaseUrl(), config.getApiKey(),
                    seg, speaker);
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
            // 无法拼接（非统一 wav）时退回首段，避免整段失败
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
        throw new IllegalArgumentException("该角色未配置 TTS Speaker");
    }
}
