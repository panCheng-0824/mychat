package com.chatsystem.service;

import com.chatsystem.model.ModelConfig;
import com.chatsystem.model.ModelConfigView;
import com.chatsystem.model.ModelTestResult;
import com.chatsystem.repository.ModelConfigRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.time.ZonedDateTime;
import java.util.List;
import java.util.Optional;

/**
 * 模型配置业务层 —— CRUD + 连通性测试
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
        validate(config, true);
        config.setCreatedAt(ZonedDateTime.now().toString());
        repository.insert(config);
        log.info("模型配置创建成功: id={}, name={}, provider={}", config.getId(), config.getName(), config.getProvider());
        return ModelConfigView.from(config);
    }

    public List<ModelConfigView> listAll(String sessionId) {
        return repository.findAll(sessionId).stream().map(ModelConfigView::from).toList();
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
        validate(incoming, false);

        existing.setName(incoming.getName().trim());
        existing.setProvider(incoming.getProvider().trim().toLowerCase());
        existing.setModel(incoming.getModel().trim());
        existing.setBaseUrl(incoming.getBaseUrl().trim());
        if (incoming.getModelType() != null && !incoming.getModelType().isBlank()) {
            existing.setModelType(incoming.getModelType().trim().toLowerCase());
        }

        // Key 为空或占位符时保留原值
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

    /**
     * 测试连通性：支持按 id 测试已保存配置，或直接传入参数测试（保存前）
     */
    public ModelTestResult testConnection(Long id, String provider, String model, String baseUrl, String apiKey) {
        if (id != null) {
            ModelConfig saved = getById(id);
            String key = (apiKey != null && !apiKey.isBlank() && !isPlaceholderKey(apiKey))
                    ? apiKey.trim() : saved.getApiKey();
            return connectivityService.testConnection(
                    saved.getProvider(), saved.getModel(), saved.getBaseUrl(), key);
        }
        return connectivityService.testConnection(provider, model, baseUrl, apiKey);
    }

    private void validate(ModelConfig config, boolean requireSession) {
        if (requireSession && (config.getSessionId() == null || config.getSessionId().isBlank())) {
            throw new IllegalArgumentException("session_id 不能为空");
        }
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
    }

    /** 判断是否为前端传来的占位 Key（含 ****） */
    private boolean isPlaceholderKey(String key) {
        return key.contains("****");
    }

    /**
     * 将指定模型配置设为默认全局模型。
     * 同一 session 下只允许一个默认，设置新的默认会自动取消旧的。
     */
    public void setDefault(Long id) {
        getById(id);  // 确保存在
        int rows = repository.setDefault(id);
        if (rows == 0) {
            throw new RuntimeException("设置默认模型失败");
        }
        log.info("默认模型设置成功: id={}", id);
    }

    /**
     * 查找默认模型配置（供 ContextBuilder 使用）
     */
    public Optional<ModelConfig> findDefault(String sessionId) {
        return repository.findDefault(sessionId);
    }
}
