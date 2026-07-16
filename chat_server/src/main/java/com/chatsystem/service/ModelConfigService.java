package com.chatsystem.service;

import com.chatsystem.model.ModelConfig;
import com.chatsystem.model.ModelConfigView;
import com.chatsystem.model.ModelTestResult;
import com.chatsystem.repository.ModelConfigRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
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

    public ModelConfigService(ModelConfigRepository repository, ModelConnectivityService connectivityService) {
        this.repository = repository;
        this.connectivityService = connectivityService;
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
        if (id != null) {
            ModelConfig saved = getById(id);
            String key = (apiKey != null && !apiKey.isBlank() && !isPlaceholderKey(apiKey))
                    ? apiKey.trim() : saved.getApiKey();
            return connectivityService.testConnection(
                    saved.getProvider(), saved.getModel(), saved.getBaseUrl(), key, saved.getModelType(),
                    testInput, voice, audioBase64);
        }
        return connectivityService.testConnection(provider, model, baseUrl, apiKey, modelType,
                testInput, voice, audioBase64);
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
            return;
        }
        String options = config.getTtsSpeakerOptions() != null ? config.getTtsSpeakerOptions().trim() : "";
        String speaker = config.getTtsSpeaker() != null ? config.getTtsSpeaker().trim() : "";
        config.setTtsSpeakerOptions(options);
        config.setTtsSpeaker(speaker);
        List<String> speakers = parseSpeakerOptions(options);
        if (!speakers.isEmpty() && speaker.isBlank()) {
            throw new IllegalArgumentException("TTS 模型需选择默认 Speaker");
        }
        if (!speaker.isBlank() && !speakers.isEmpty() && !speakers.contains(speaker)) {
            throw new IllegalArgumentException("默认 Speaker 必须在选项列表中");
        }
    }

    static List<String> parseSpeakerOptions(String raw) {
        if (raw == null || raw.isBlank()) {
            return List.of();
        }
        return Arrays.stream(raw.split("[|｜]"))
                .map(String::trim)
                .filter(s -> !s.isEmpty())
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
