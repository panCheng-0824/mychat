package com.chatsystem.service;

import com.chatsystem.model.ModelConfig;
import com.chatsystem.model.TtsVoice;
import com.chatsystem.repository.ModelConfigRepository;
import com.chatsystem.repository.TtsVoiceRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.time.ZonedDateTime;
import java.util.List;
import java.util.Optional;
import java.util.stream.Collectors;

/**
 * TTS 克隆音色业务：CRUD + 同步 model_configs.tts_speaker_options
 */
@Service
public class TtsVoiceService {

    private static final Logger log = LoggerFactory.getLogger(TtsVoiceService.class);

    private final TtsVoiceRepository voiceRepository;
    private final ModelConfigRepository modelConfigRepository;
    private final ModelConfigService modelConfigService;

    public TtsVoiceService(TtsVoiceRepository voiceRepository,
                           ModelConfigRepository modelConfigRepository,
                           ModelConfigService modelConfigService) {
        this.voiceRepository = voiceRepository;
        this.modelConfigRepository = modelConfigRepository;
        this.modelConfigService = modelConfigService;
    }

    public List<TtsVoice> listByModel(Long modelConfigId) {
        ensureTtsModel(modelConfigId);
        return voiceRepository.findByModelConfigId(modelConfigId);
    }

    public TtsVoice create(Long modelConfigId, String name, String refAudioUrl, String refText) {
        ensureTtsModel(modelConfigId);
        String trimmedName = requireName(name);
        String url = requireUrl(refAudioUrl);
        String text = requireRefText(refText);

        if (voiceRepository.findByModelConfigIdAndName(modelConfigId, trimmedName).isPresent()) {
            throw new IllegalArgumentException("该模型下已存在同名音色: " + trimmedName);
        }

        TtsVoice voice = new TtsVoice();
        voice.setModelConfigId(modelConfigId);
        voice.setName(trimmedName);
        voice.setRefAudioUrl(url);
        voice.setRefText(text);
        voice.setCreatedAt(ZonedDateTime.now().toString());
        voiceRepository.insert(voice);
        syncSpeakerOptions(modelConfigId);
        log.info("TTS 音色创建: modelId={}, voiceId={}, name={}", modelConfigId, voice.getId(), trimmedName);
        return voice;
    }

    public TtsVoice update(Long modelConfigId, Long voiceId, String name, String refAudioUrl, String refText) {
        ensureTtsModel(modelConfigId);
        TtsVoice existing = getOwnedVoice(modelConfigId, voiceId);
        String oldName = existing.getName();

        String trimmedName = requireName(name);
        if (!trimmedName.equals(oldName)) {
            Optional<TtsVoice> conflict = voiceRepository.findByModelConfigIdAndName(modelConfigId, trimmedName);
            if (conflict.isPresent() && !conflict.get().getId().equals(voiceId)) {
                throw new IllegalArgumentException("该模型下已存在同名音色: " + trimmedName);
            }
        }

        existing.setName(trimmedName);
        if (refAudioUrl != null && !refAudioUrl.isBlank()) {
            existing.setRefAudioUrl(requireUrl(refAudioUrl));
        }
        if (refText != null) {
            existing.setRefText(requireRefText(refText));
        }

        int rows = voiceRepository.update(existing);
        if (rows == 0) {
            throw new RuntimeException("更新音色失败");
        }
        syncSpeakerOptions(modelConfigId);

        // 若模型默认 Speaker 仍是旧名，跟随改名
        ModelConfig model = modelConfigService.getById(modelConfigId);
        if (oldName.equals(model.getTtsSpeaker()) && !oldName.equals(trimmedName)) {
            model.setTtsSpeaker(trimmedName);
            modelConfigRepository.update(model);
        }
        log.info("TTS 音色更新: modelId={}, voiceId={}, name={}", modelConfigId, voiceId, trimmedName);
        return existing;
    }

    public void delete(Long modelConfigId, Long voiceId) {
        ensureTtsModel(modelConfigId);
        TtsVoice existing = getOwnedVoice(modelConfigId, voiceId);
        int rows = voiceRepository.delete(voiceId, modelConfigId);
        if (rows == 0) {
            throw new RuntimeException("删除音色失败");
        }
        syncSpeakerOptions(modelConfigId);

        ModelConfig model = modelConfigService.getById(modelConfigId);
        if (existing.getName().equals(model.getTtsSpeaker())) {
            List<TtsVoice> remain = voiceRepository.findByModelConfigId(modelConfigId);
            model.setTtsSpeaker(remain.isEmpty() ? "" : remain.get(0).getName());
            modelConfigRepository.update(model);
        }
        log.info("TTS 音色删除: modelId={}, voiceId={}, name={}", modelConfigId, voiceId, existing.getName());
    }

    /** 将指定音色设为模型默认 Speaker */
    public void setDefault(Long modelConfigId, Long voiceId) {
        ensureTtsModel(modelConfigId);
        TtsVoice voice = getOwnedVoice(modelConfigId, voiceId);
        ModelConfig model = modelConfigService.getById(modelConfigId);
        model.setTtsSpeaker(voice.getName());
        syncSpeakerOptions(modelConfigId);
        // sync 已写 options，再写 speaker
        model = modelConfigService.getById(modelConfigId);
        model.setTtsSpeaker(voice.getName());
        modelConfigRepository.update(model);
        log.info("TTS 默认音色: modelId={}, name={}", modelConfigId, voice.getName());
    }

    public Optional<TtsVoice> findByModelAndName(Long modelConfigId, String name) {
        if (modelConfigId == null || name == null || name.isBlank()) {
            return Optional.empty();
        }
        return voiceRepository.findByModelConfigIdAndName(modelConfigId, name.trim());
    }

    /** 按 Speaker 名解析克隆音色（角色绑定优先，否则模型默认） */
    public Optional<TtsVoice> resolveCloneVoice(Long modelConfigId, String preferredSpeaker) {
        if (modelConfigId == null) {
            return Optional.empty();
        }
        String speaker = preferredSpeaker != null ? preferredSpeaker.trim() : "";
        if (!speaker.isBlank()) {
            Optional<TtsVoice> byName = voiceRepository.findByModelConfigIdAndName(modelConfigId, speaker);
            if (byName.isPresent()) {
                return byName;
            }
        }
        ModelConfig model = modelConfigService.getById(modelConfigId);
        String defaultSpeaker = model.getTtsSpeaker() != null ? model.getTtsSpeaker().trim() : "";
        if (!defaultSpeaker.isBlank() && !defaultSpeaker.equals(speaker)) {
            return voiceRepository.findByModelConfigIdAndName(modelConfigId, defaultSpeaker);
        }
        List<TtsVoice> all = voiceRepository.findByModelConfigId(modelConfigId);
        return all.isEmpty() ? Optional.empty() : Optional.of(all.get(0));
    }

    private void syncSpeakerOptions(Long modelConfigId) {
        List<TtsVoice> voices = voiceRepository.findByModelConfigId(modelConfigId);
        ModelConfig model = modelConfigService.getById(modelConfigId);
        String options = voices.stream().map(TtsVoice::getName).collect(Collectors.joining("|"));
        // preset 模式：Speaker Options 由用户手动配置（如 Vivian|Serena），不自动覆盖
        String ttsMode = model.getTtsMode() != null ? model.getTtsMode().trim().toLowerCase() : "clone";
        if ("preset".equals(ttsMode)) {
            // preset 模式下不自动同步，保留用户手动的 Speaker Options
            return;
        }
        model.setTtsSpeakerOptions(options);
        String current = model.getTtsSpeaker() != null ? model.getTtsSpeaker().trim() : "";
        List<String> names = voices.stream().map(TtsVoice::getName).toList();
        if (!names.isEmpty() && (current.isBlank() || !names.contains(current))) {
            model.setTtsSpeaker(names.get(0));
        }
        if (names.isEmpty()) {
            model.setTtsSpeaker("");
        }
        modelConfigRepository.update(model);
    }

    private ModelConfig ensureTtsModel(Long modelConfigId) {
        ModelConfig config = modelConfigService.getById(modelConfigId);
        if (!ModelConfigService.isTtsModel(config)) {
            throw new IllegalArgumentException("仅 TTS 模型可配置克隆音色");
        }
        return config;
    }

    private TtsVoice getOwnedVoice(Long modelConfigId, Long voiceId) {
        TtsVoice voice = voiceRepository.findById(voiceId)
                .orElseThrow(() -> new IllegalArgumentException("音色不存在，id=" + voiceId));
        if (!modelConfigId.equals(voice.getModelConfigId())) {
            throw new IllegalArgumentException("音色不属于该模型配置");
        }
        return voice;
    }

    private static String requireName(String name) {
        if (name == null || name.isBlank()) {
            throw new IllegalArgumentException("音色名称不能为空");
        }
        String trimmed = name.trim();
        if (trimmed.contains("|") || trimmed.contains("｜")) {
            throw new IllegalArgumentException("音色名称不能包含竖线 |");
        }
        if (trimmed.length() > 64) {
            throw new IllegalArgumentException("音色名称过长（最多 64 字）");
        }
        return trimmed;
    }

    private static String requireUrl(String url) {
        if (url == null || url.isBlank()) {
            throw new IllegalArgumentException("请先上传参考音频");
        }
        return url.trim();
    }

    private static String requireRefText(String refText) {
        if (refText == null || refText.isBlank()) {
            throw new IllegalArgumentException("请填写参考音频逐字稿（ref_text）");
        }
        return refText.trim();
    }
}
