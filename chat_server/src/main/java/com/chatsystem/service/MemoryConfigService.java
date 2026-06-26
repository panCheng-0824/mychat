package com.chatsystem.service;

import com.chatsystem.model.MemoryTenantConfig;
import com.chatsystem.model.ModelConfig;
import com.chatsystem.repository.MemoryConfigRepository;
import com.chatsystem.repository.ModelConfigRepository;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.time.ZonedDateTime;
import java.util.*;

/**
 * Memory 租户配置业务层 —— CRUD + 默认配置模板
 *
 * <p>chat_bot_agent 启动时通过 Controller 调用本服务拉取配置。
 */
@Service
public class MemoryConfigService {

    private static final Logger log = LoggerFactory.getLogger(MemoryConfigService.class);

    private final MemoryConfigRepository repository;
    private final ModelConfigRepository modelConfigRepository;
    private final ObjectMapper objectMapper = new ObjectMapper();

    public MemoryConfigService(MemoryConfigRepository repository,
                               ModelConfigRepository modelConfigRepository) {
        this.repository = repository;
        this.modelConfigRepository = modelConfigRepository;
    }

    /**
     * 创建租户配置
     *
     * @param config 前端传入的配置（tenantId 必填，configJson 可选——未传则使用默认模板）
     * @return 创建后的完整配置
     */
    public MemoryTenantConfig create(MemoryTenantConfig config) {
        validateCreate(config);

        String now = ZonedDateTime.now().toString();
        config.setCreatedAt(now);
        config.setUpdatedAt(now);
        if (config.getStatus() == null || config.getStatus().isBlank()) {
            config.setStatus("active");
        }
        if (config.getTenantName() == null) {
            config.setTenantName("");
        }
        // 未传 configJson 时使用默认配置模板
        if (config.getConfigJson() == null || config.getConfigJson().isBlank()) {
            config.setConfigJson(getDefaultConfigJson());
        }

        repository.insert(config);
        log.info("Memory 租户配置创建成功: tenantId={}, tenantName={}", config.getTenantId(), config.getTenantName());
        return config;
    }

    /**
     * 按 tenant_id 获取完整配置（chat_bot_agent 拉取用）
     */
    public MemoryTenantConfig getByTenantId(String tenantId) {
        return repository.findByTenantId(tenantId)
                .orElseThrow(() -> {
                    log.error("Memory 租户配置不存在: tenantId={}", tenantId);
                    return new IllegalArgumentException("Memory 租户配置不存在，tenantId=" + tenantId);
                });
    }

    /**
     * 更新租户配置（只更新 tenantName 和 configJson）
     */
    public MemoryTenantConfig update(String tenantId, MemoryTenantConfig incoming) {
        MemoryTenantConfig existing = getByTenantId(tenantId);

        if (incoming.getTenantName() != null && !incoming.getTenantName().isBlank()) {
            existing.setTenantName(incoming.getTenantName());
        }
        if (incoming.getConfigJson() != null && !incoming.getConfigJson().isBlank()) {
            existing.setConfigJson(incoming.getConfigJson());
        }
        existing.setUpdatedAt(ZonedDateTime.now().toString());

        int rows = repository.update(existing);
        if (rows == 0) {
            throw new RuntimeException("Memory 租户配置更新失败, tenantId=" + tenantId);
        }
        log.info("Memory 租户配置更新成功: tenantId={}", tenantId);
        return existing;
    }

    /**
     * 软删除：status 置为 "deleted"，数据保留
     */
    public void delete(String tenantId) {
        getByTenantId(tenantId); // 确保存在
        String now = ZonedDateTime.now().toString();
        int rows = repository.softDelete(tenantId, now);
        if (rows == 0) {
            throw new RuntimeException("Memory 租户配置软删除失败, tenantId=" + tenantId);
        }
    }

    /**
     * 解析配置 —— 将 config_json 中的模型 ID 引用展开为完整配置。
     *
     * <p>config_json 中 tasks 存储的是模型 ID 引用 {id, name, provider, model}，
     * 缺少 api_key 和 base_url。本方法从 model_configs 表补全，返回可直接使用的配置。
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> resolveConfig(String tenantId) {
        MemoryTenantConfig tenant = getByTenantId(tenantId);
        Map<String, Object> config;
        try {
            String json = tenant.getConfigJson();
            config = (json == null || json.isBlank())
                    ? new LinkedHashMap<>()
                    : objectMapper.readValue(json, Map.class);
        } catch (Exception e) {
            log.error("解析 config_json 失败: tenantId={}, error={}", tenantId, e.getMessage());
            throw new RuntimeException("配置 JSON 解析失败", e);
        }

        // 展开 tasks 中的模型引用
        Map<String, Object> tasks = (Map<String, Object>) config.get("tasks");
        if (tasks != null) {
            for (Map.Entry<String, Object> entry : tasks.entrySet()) {
                Object taskValue = entry.getValue();
                if (taskValue instanceof Map) {
                    Map<String, Object> taskMap = (Map<String, Object>) taskValue;
                    Object modelId = taskMap.get("id");
                    if (modelId instanceof Number) {
                        Optional<ModelConfig> modelOpt = modelConfigRepository.findById(
                                ((Number) modelId).longValue());
                        if (modelOpt.isPresent()) {
                            ModelConfig mc = modelOpt.get();
                            taskMap.put("api_key", mc.getApiKey() != null ? mc.getApiKey() : "");
                            taskMap.put("base_url", mc.getBaseUrl() != null ? mc.getBaseUrl() : "");
                            taskMap.put("provider", mc.getProvider() != null ? mc.getProvider() : "");
                            taskMap.put("model", mc.getModel() != null ? mc.getModel() : "");
                            taskMap.put("max_tokens", 2048); // 默认值，可后续配置化
                            log.debug("任务 {} 模型引用已展开: id={}, model={}",
                                    entry.getKey(), modelId, mc.getModel());
                        } else {
                            log.warn("任务 {} 引用的模型不存在: id={}", entry.getKey(), modelId);
                        }
                    }
                }
            }
        }

        // 确保基本结构存在
        config.putIfAbsent("storage", new LinkedHashMap<>());
        config.putIfAbsent("ingest", new LinkedHashMap<>());
        config.putIfAbsent("search", Map.of("recall_count", 20));
        config.putIfAbsent("rerank", Map.of("top_k", 5, "score_threshold", 3.0,
                "weights", Map.of("relevance", 0.6, "freshness", 0.2, "authority", 0.2)));
        config.putIfAbsent("expiry", new LinkedHashMap<>());
        config.putIfAbsent("injection", new LinkedHashMap<>());
        config.putIfAbsent("greprag", Map.of("enable_llm_channel", true));

        config.put("tenant_id", tenantId);
        config.put("tenant_name", tenant.getTenantName());
        log.info("配置解析完成: tenantId={}, tasks={}", tenantId, tasks != null ? tasks.keySet() : "none");
        return config;
    }

    /**
     * 列表查询，可选按 status 过滤
     */
    public List<MemoryTenantConfig> listAll(String statusFilter) {
        return repository.findAll(statusFilter);
    }

    // ---- 校验 ----

    private void validateCreate(MemoryTenantConfig config) {
        if (config.getTenantId() == null || config.getTenantId().isBlank()) {
            throw new IllegalArgumentException("tenant_id 不能为空");
        }
        // 检查唯一性
        Optional<MemoryTenantConfig> existing = repository.findByTenantId(config.getTenantId());
        if (existing.isPresent()) {
            throw new IllegalArgumentException("租户配置已存在: tenantId=" + config.getTenantId());
        }
    }

    // ---- 默认配置 JSON 模板 ----

    /**
     * 返回完整的默认配置 JSON 字符串。
     *
     * <p>包含所有配置区域的标准默认值。LLM api_key 不填，由 chat_bot_agent
     * 启动时从环境变量读取并注入；其他参数使用 Memory 设计文档中的推荐值。
     */
    public static String getDefaultConfigJson() {
        return """
                {
                  "storage": {
                    "neo4j_uri": "bolt://localhost:7687",
                    "neo4j_user": "neo4j",
                    "neo4j_password": "",
                    "milvus_host": "localhost",
                    "milvus_port": "19530"
                  },
                  "llm": {
                    "provider": "anthropic",
                    "api_key": "",
                    "base_url": "http://127.0.0.1:15721",
                    "tasks": {
                      "summarize": { "model": "claude-haiku-4-5", "max_tokens": 2048 },
                      "merge_judge": { "model": "claude-sonnet-4-6", "max_tokens": 4096 },
                      "rerank": { "model": "claude-sonnet-4-6", "max_tokens": 4096 },
                      "inject_select": { "model": "claude-haiku-4-5", "max_tokens": 1024 },
                      "expiry_review": { "model": "claude-haiku-4-5", "max_tokens": 2048 }
                    }
                  },
                  "ingest": {
                    "max_tokens": 64000, "max_rounds": 15, "max_age": 300,
                    "overlap": 2, "auto_ingest": true,
                    "merge_mode": "default", "merge_candidate_limit": 20
                  },
                  "search": { "recall_count": 20 },
                  "rerank": {
                    "top_k": 5, "score_threshold": 3.0,
                    "weights": { "relevance": 0.6, "freshness": 0.2, "authority": 0.2 }
                  },
                  "expiry": {
                    "default_ttl_days": 90, "min_importance_to_keep": 0.5,
                    "citation_decay_days": 30, "cleanup_interval_hours": 24
                  },
                  "injection": {
                    "budget_tokens": 2000,
                    "priorities": { "persona": 0.4, "knowledge": 0.4, "recent_summary": 0.2 }
                  },
                  "greprag": { "enable_llm_channel": true }
                }""";
    }
}
