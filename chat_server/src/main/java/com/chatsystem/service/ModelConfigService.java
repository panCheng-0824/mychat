package com.chatsystem.service;

import com.chatsystem.model.ModelConfig;
import com.chatsystem.model.ModelConfigView;
import com.chatsystem.model.ModelTestResult;
import com.chatsystem.model.TtsVoice;
import com.chatsystem.repository.ModelConfigRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.stereotype.Service;

import java.time.ZonedDateTime;
import java.util.Arrays;
import java.util.List;
import java.util.Optional;

/**
 * 模型配置业务层 —— 全局共享 CRUD + 连通性测试
 */
@Service
public class ModelConfigService {

    private static final Logger log = LoggerFactory.getLogger(ModelConfigService.class);

    private final ModelConfigRepository repository;
    private final ModelConnectivityService connectivityService;
    private final ObjectProvider<TtsVoiceService> ttsVoiceService;
    private final ObjectProvider<MinioStorageService> minioStorageService;

    public ModelConfigService(ModelConfigRepository repository,
                              ModelConnectivityService connectivityService,
                              ObjectProvider<TtsVoiceService> ttsVoiceService,
                              ObjectProvider<MinioStorageService> minioStorageService) {
        this.repository = repository;
        this.connectivityService = connectivityService;
        this.ttsVoiceService = ttsVoiceService;
        this.minioStorageService = minioStorageService;
    }

    public ModelConfigView create(ModelConfig config) {
        validate(config);
        config.setCreatedAt(ZonedDateTime.now().toString());
        repository.insert(config);
        log.info("模型配置创建成功: id={}, name={}, provider={}", config.getId(), config.getName(), config.getProvider());
        return ModelConfigView.from(config);
    }

    public List<ModelConfigView> listAll() {
        return repository.findAll().stream().map(ModelConfigView::from).toList();
    }

    public List<ModelConfigView> listByModelType(String modelType) {
        return repository.findByModelType(modelType).stream().map(ModelConfigView::from).toList();
    }

    /** 默认 text 模型：优先全局默认（若为 text），否则取第一个 text 配置 */
    public Optional<ModelConfig> findDefaultTextModel() {
        Optional<ModelConfig> globalDefault = repository.findDefault();
        if (globalDefault.isPresent() && isTextModel(globalDefault.get())) {
            return globalDefault;
        }
        List<ModelConfig> textModels = repository.findByModelType("text");
        return textModels.isEmpty() ? Optional.empty() : Optional.of(textModels.get(0));
    }

    public static boolean isTextModel(ModelConfig config) {
        if (config == null) {
            return false;
        }
        String type = config.getModelType();
        return type == null || type.isBlank() || "text".equalsIgnoreCase(type.trim());
    }

    public ModelConfig getTextModelById(Long id) {
        ModelConfig config = getById(id);
        if (!isTextModel(config)) {
            throw new IllegalArgumentException("所选模型不是 text（文本）类型");
        }
        return config;
    }

    public static boolean isAsrModel(ModelConfig config) {
        return config != null && "asr".equalsIgnoreCase(
                config.getModelType() == null ? "" : config.getModelType().trim());
    }

    public static boolean isTtsModel(ModelConfig config) {
        return config != null && "tts".equalsIgnoreCase(
                config.getModelType() == null ? "" : config.getModelType().trim());
    }

    public ModelConfig getAsrModelById(Long id) {
        ModelConfig config = getById(id);
        if (!isAsrModel(config)) {
            throw new IllegalArgumentException("所选模型不是 asr（语音识别）类型");
        }
        return config;
    }

    public ModelConfig getTtsModelById(Long id) {
        ModelConfig config = getById(id);
        if (!isTtsModel(config)) {
            throw new IllegalArgumentException("所选模型不是 tts（语音合成）类型");
        }
        return config;
    }

    public ModelConfig getById(Long id) {
        return repository.findById(id)
                .orElseThrow(() -> {
                    log.error("模型配置不存在: id={}", id);
                    return new IllegalArgumentException("模型配置不存在，id=" + id);
                });
    }

    public ModelConfigView update(Long id, ModelConfig incoming) {
        ModelConfig existing = getById(id);
        validate(incoming);

        existing.setName(incoming.getName().trim());
        existing.setProvider(incoming.getProvider().trim().toLowerCase());
        existing.setModel(incoming.getModel().trim());
        existing.setBaseUrl(incoming.getBaseUrl().trim());
        if (incoming.getModelType() != null && !incoming.getModelType().isBlank()) {
            existing.setModelType(incoming.getModelType().trim().toLowerCase());
        }
        existing.setTtsSpeakerOptions(incoming.getTtsSpeakerOptions() != null ? incoming.getTtsSpeakerOptions().trim() : "");
        existing.setTtsSpeaker(incoming.getTtsSpeaker() != null ? incoming.getTtsSpeaker().trim() : "");
        if (incoming.getTtsMode() != null && !incoming.getTtsMode().isBlank()) {
            existing.setTtsMode(incoming.getTtsMode().trim().toLowerCase());
        }
        if (incoming.getTtsInstruct() != null) {
            existing.setTtsInstruct(incoming.getTtsInstruct().trim());
        }
        if (incoming.getTtsLanguage() != null) {
            existing.setTtsLanguage(incoming.getTtsLanguage().trim());
        }

        String newKey = incoming.getApiKey();
        if (newKey != null && !newKey.isBlank() && !isPlaceholderKey(newKey)) {
            existing.setApiKey(newKey.trim());
        }

        repository.update(existing);
        log.info("模型配置更新成功: id={}, name={}", id, existing.getName());
        return ModelConfigView.from(existing);
    }

    public void delete(Long id) {
        getById(id);
        int rows = repository.delete(id);
        if (rows == 0) {
            throw new RuntimeException("模型配置删除失败");
        }
    }

    public ModelTestResult testConnection(Long id, String provider, String model, String baseUrl,
                                          String apiKey, String modelType, String testInput,
                                          String voice, String audioBase64) {
        String refAudio = null;
        String refText = null;
        if (id != null) {
            ModelConfig saved = getById(id);
            String key = (apiKey != null && !apiKey.isBlank() && !isPlaceholderKey(apiKey))
                    ? apiKey.trim() : saved.getApiKey();
            String effectiveVoice = voice;
            if (isTtsModel(saved)) {
                CloneRef clone = resolveCloneForTest(saved.getId(), voice);
                refAudio = clone.refAudioBase64();
                refText = clone.refText();
                if ((effectiveVoice == null || effectiveVoice.isBlank()) && clone.speaker() != null) {
                    effectiveVoice = clone.speaker();
                }
            }
            return connectivityService.testConnection(
                    saved.getProvider(), saved.getModel(), saved.getBaseUrl(), key, saved.getModelType(),
                    testInput, effectiveVoice, audioBase64, refAudio, refText);
        }
        return connectivityService.testConnection(provider, model, baseUrl, apiKey, modelType,
                testInput, voice, audioBase64, refAudio, refText);
    }

    private CloneRef resolveCloneForTest(Long modelConfigId, String voice) {
        TtsVoiceService voices = ttsVoiceService.getIfAvailable();
        if (voices == null) {
            return CloneRef.empty();
        }
        Optional<TtsVoice> opt = voices.resolveCloneVoice(modelConfigId, voice);
        if (opt.isEmpty()) {
            return CloneRef.empty();
        }
        TtsVoice v = opt.get();
        MinioStorageService storage = minioStorageService.getIfAvailable();
        if (storage == null) {
            throw new IllegalStateException("MinIO 未启用，无法加载克隆参考音频");
        }
        try {
            byte[] raw = storage.fetchBytesByUrl(v.getRefAudioUrl());
            return new CloneRef(
                    com.chatsystem.util.RefAudioConverter.ensureWavBase64(raw),
                    v.getRefText(),
                    v.getName());
        } catch (Exception e) {
            throw new IllegalStateException("拉取克隆参考音频失败: " + e.getMessage());
        }
    }

    private record CloneRef(String refAudioBase64, String refText, String speaker) {
        static CloneRef empty() {
            return new CloneRef(null, null, null);
        }
    }

    private void validate(ModelConfig config) {
        if (config.getName() == null || config.getName().isBlank()) {
            throw new IllegalArgumentException("配置名称不能为空");
        }
        if (config.getProvider() == null || config.getProvider().isBlank()) {
            throw new IllegalArgumentException("提供商不能为空");
        }
        String p = config.getProvider().trim().toLowerCase();
        if (!"anthropic".equals(p) && !"openai".equals(p)) {
            throw new IllegalArgumentException("提供商仅支持 anthropic 或 openai");
        }
        if (config.getModel() == null || config.getModel().isBlank()) {
            throw new IllegalArgumentException("模型名称不能为空");
        }
        if (config.getBaseUrl() == null || config.getBaseUrl().isBlank()) {
            throw new IllegalArgumentException("API URL 不能为空");
        }
        if (config.getApiKey() == null || config.getApiKey().isBlank()) {
            throw new IllegalArgumentException("API Key 不能为空");
        }
        validateTtsSpeaker(config);
    }

    private void validateTtsSpeaker(ModelConfig config) {
        if (!isTtsModel(config)) {
            config.setTtsSpeakerOptions("");
            config.setTtsSpeaker("");
            config.setTtsMode("clone");
            config.setTtsInstruct("");
            config.setTtsLanguage("Auto");
            return;
        }
        String options = config.getTtsSpeakerOptions() != null ? config.getTtsSpeakerOptions().trim() : "";
        String speaker = config.getTtsSpeaker() != null ? config.getTtsSpeaker().trim() : "";
        String mode = config.getTtsMode() != null ? config.getTtsMode().trim().toLowerCase() : "clone";
        String instruct = config.getTtsInstruct() != null ? config.getTtsInstruct().trim() : "";
        String language = config.getTtsLanguage() != null ? config.getTtsLanguage().trim() : "Auto";
        config.setTtsSpeakerOptions(options);
        config.setTtsSpeaker(speaker);
        config.setTtsMode(mode);
        config.setTtsInstruct(instruct);
        config.setTtsLanguage(language);
        if (!mode.equals("clone") && !mode.equals("preset")) {
            throw new IllegalArgumentException("tts_mode 仅支持 clone 或 preset");
        }
        List<String> speakers = parseSpeakerOptions(options);
        // clone 模式：允许先建配置再上传克隆音色；有选项时默认 Speaker 必须合法
        // preset 模式：内置 speaker 列表必填，默认 Speaker 必须在列表中
        if (!speakers.isEmpty() && speaker.isBlank()) {
            throw new IllegalArgumentException("TTS 模型需选择默认 Speaker");
        }
        if (!speaker.isBlank() && !speakers.isEmpty() && !speakers.contains(speaker)) {
            throw new IllegalArgumentException("默认 Speaker 必须在选项列表中");
        }
        // preset 模式：speaker 选项必须有值（内置音色列表）
        if (mode.equals("preset") && speakers.isEmpty()) {
            throw new IllegalArgumentException("preset 模式需填写内置 Speaker 选项（如 Vivian|甜美女声=Serena|阳光男声=Ryan，支持别名=原名格式）");
        }
    }

    /** 对外暴露，供 Agent 绑定校验复用。
     *  支持别名格式：甜美女声=Vivian → 提取值 "Vivian" */
    public static List<String> parseSpeakerOptions(String raw) {
        if (raw == null || raw.isBlank()) {
            return List.of();
        }
        return Arrays.stream(raw.split("[|｜]"))
                .map(String::trim)
                .filter(s -> !s.isEmpty())
                .map(s -> {
                    int eq = s.indexOf('=');
                    return eq > 0 ? s.substring(eq + 1).trim() : s;
                })
                .toList();
    }

    private boolean isPlaceholderKey(String key) {
        return key.contains("****");
    }

    public void setDefault(Long id) {
        getById(id);
        int rows = repository.setDefault(id);
        if (rows == 0) {
            throw new RuntimeException("设置默认模型失败");
        }
        log.info("默认模型设置成功: id={}", id);
    }

    public Optional<ModelConfig> findDefault() {
        return repository.findDefault();
    }
}
