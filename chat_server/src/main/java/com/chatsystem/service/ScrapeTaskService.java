package com.chatsystem.service;

import com.chatsystem.model.ScrapeTaskRecord;
import com.chatsystem.model.ModelConfig;
import com.chatsystem.repository.ScrapeLoginProfileRepository;
import com.chatsystem.repository.ScrapeTaskRepository;
import com.chatsystem.repository.ModelConfigRepository;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.time.Instant;
import java.time.ZonedDateTime;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

@Service
public class ScrapeTaskService {

    private static final Logger log = LoggerFactory.getLogger(ScrapeTaskService.class);

    private final ScrapeTaskRepository repository;
    private final ScrapeLoginProfileRepository loginProfileRepository;
    private final ModelConfigRepository modelConfigRepository;
    private final ObjectMapper objectMapper = new ObjectMapper();

    public ScrapeTaskService(
            ScrapeTaskRepository repository,
            ScrapeLoginProfileRepository loginProfileRepository,
            ModelConfigRepository modelConfigRepository) {
        this.repository = repository;
        this.loginProfileRepository = loginProfileRepository;
        this.modelConfigRepository = modelConfigRepository;
    }

    public List<Map<String, Object>> listTasks(String username) {
        return repository.findByUsername(username).stream().map(this::toTaskMap).toList();
    }

    public Map<String, Object> upsertTask(String username, Map<String, Object> body) {
        if (body == null || body.isEmpty()) {
            throw new IllegalArgumentException("任务内容不能为空");
        }

        String name = getString(body, "name");
        if (name == null || name.isBlank()) {
            throw new IllegalArgumentException("任务名称不能为空");
        }

        String tab = getString(body, "tab");
        if (tab == null || (!"fetch".equals(tab) && !"select".equals(tab) && !"api".equals(tab))) {
            throw new IllegalArgumentException("tab 必须是 fetch、select 或 api");
        }

        String url = getString(body, "url");
        if (url == null || url.isBlank()) {
            throw new IllegalArgumentException("url 不能为空");
        }

        boolean requiresLogin = parseBoolean(body.get("requires_login"), false);
        String loginProfileId = getString(body, "login_profile_id");
        String resolvedLoginProfileId = null;
        if (requiresLogin) {
            if (loginProfileId == null || loginProfileId.isBlank()) {
                throw new IllegalArgumentException("需要登录的任务必须选择登录配置");
            }
            final String trimmedProfileId = loginProfileId.trim();
            loginProfileRepository.findByIdAndUsername(trimmedProfileId, username)
                    .orElseThrow(() -> new IllegalArgumentException("登录配置不存在: " + trimmedProfileId));
            resolvedLoginProfileId = trimmedProfileId;
        }

        String id = getString(body, "id");
        if (id == null || id.isBlank()) {
            id = "task_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
        }

        var existing = repository.findByIdAndUsername(id, username);
        var sameId = repository.findById(id);
        if (sameId.isPresent() && !username.equals(sameId.get().getUsername())) {
            throw new IllegalArgumentException("任务 id 已被其他用户占用: " + id);
        }

        long nowMs = Instant.now().toEpochMilli();
        String nowIso = ZonedDateTime.now().toString();
        long createdAtMs = parseLong(body.get("created_at"), existing.map(this::parseCreatedAtMs).orElse(nowMs));
        long authUpdatedAt = resolveAuthUpdatedAt(body, existing.orElse(null), nowMs);

        validateTaskAdvancedOnSave(body);

        Map<String, Object> task = new LinkedHashMap<>(body);
        task.put("id", id);
        task.put("name", name.trim());
        task.put("tab", tab);
        task.put("requires_login", requiresLogin);
        if (resolvedLoginProfileId != null && !resolvedLoginProfileId.isBlank()) {
            task.put("login_profile_id", resolvedLoginProfileId);
        } else {
            task.remove("login_profile_id");
        }
        task.put("created_at", createdAtMs);
        task.put("updated_at", nowMs);
        if (authUpdatedAt > 0) {
            task.put("auth_updated_at", authUpdatedAt);
        } else {
            task.remove("auth_updated_at");
        }
        normalizeTaskAdvanced(task);

        ScrapeTaskRecord row = new ScrapeTaskRecord();
        row.setId(id);
        row.setUsername(username);
        row.setName(name.trim());
        row.setTab(tab);
        try {
            row.setConfigJson(objectMapper.writeValueAsString(task));
        } catch (Exception e) {
            throw new IllegalArgumentException("任务配置序列化失败: " + e.getMessage());
        }
        row.setUpdatedAt(nowIso);

        if (existing.isPresent()) {
            row.setCreatedAt(existing.get().getCreatedAt());
            int updated = repository.update(row);
            if (updated == 0) {
                throw new IllegalArgumentException("任务不存在或无权修改: " + id);
            }
        } else {
            row.setCreatedAt(nowIso);
            repository.insert(row);
        }

        log.info("抓取任务 upsert 成功: id={}, user={}, name={}", id, username, name);
        return task;
    }

    public void deleteTask(String username, String taskId) {
        if (taskId == null || taskId.isBlank()) {
            throw new IllegalArgumentException("task_id 不能为空");
        }
        int rows = repository.deleteByIdAndUsername(taskId, username);
        if (rows == 0) {
            throw new IllegalArgumentException("任务不存在或无权删除: " + taskId);
        }
    }

    public Map<String, Object> getTask(String username, String taskId) {
        ScrapeTaskRecord row = repository.findByIdAndUsername(taskId, username)
                .orElseThrow(() -> new IllegalArgumentException("任务不存在或无权访问: " + taskId));
        return toTaskMap(row);
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> importTask(String username, Map<String, Object> body) {
        if (body == null || body.isEmpty()) {
            throw new IllegalArgumentException("导入内容不能为空");
        }
        Map<String, Object> payload = new LinkedHashMap<>(body);
        payload.remove("version");
        return upsertTask(username, payload);
    }

    public Map<String, Object> exportTask(String username, String taskId) {
        Map<String, Object> task = getTask(username, taskId);
        Map<String, Object> exported = new LinkedHashMap<>();
        exported.put("version", 1);
        exported.putAll(task);
        return exported;
    }

    private boolean parseBoolean(Object value, boolean defaultValue) {
        if (value instanceof Boolean bool) {
            return bool;
        }
        if (value != null) {
            return Boolean.parseBoolean(value.toString());
        }
        return defaultValue;
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> toTaskMap(ScrapeTaskRecord row) {
        try {
            Map<String, Object> task = objectMapper.readValue(row.getConfigJson(), new TypeReference<>() {});
            task.put("id", row.getId());
            task.put("name", row.getName());
            task.put("tab", row.getTab());
            normalizeTaskAdvanced(task);
            enrichAuthUpdatedAt(task);
            return task;
        } catch (Exception e) {
            log.error("解析抓取任务 JSON 失败: id={}, error={}", row.getId(), e.getMessage());
            Map<String, Object> fallback = new LinkedHashMap<>();
            fallback.put("id", row.getId());
            fallback.put("name", row.getName());
            fallback.put("tab", row.getTab());
            fallback.put("url", "");
            fallback.put("mode", "http");
            fallback.put("advanced", Map.of(
                    "timeout", null,
                    "max_length", null,
                    "cookies_json", "",
                    "storage_state_json", "",
                    "ai_format_model_config_id", null,
                    "ai_format_instruction", ""
            ));
            return fallback;
        }
    }

    private long parseCreatedAtMs(ScrapeTaskRecord row) {
        try {
            Map<String, Object> task = objectMapper.readValue(row.getConfigJson(), new TypeReference<>() {});
            return parseLong(task.get("created_at"), Instant.now().toEpochMilli());
        } catch (Exception e) {
            return Instant.now().toEpochMilli();
        }
    }

    private long parseLong(Object value, long defaultValue) {
        if (value instanceof Number number) {
            return number.longValue();
        }
        if (value != null) {
            try {
                return Long.parseLong(value.toString());
            } catch (NumberFormatException ignored) {
                return defaultValue;
            }
        }
        return defaultValue;
    }

    private String getString(Map<String, Object> map, String key) {
        Object value = map.get(key);
        return value != null ? value.toString() : null;
    }

    @SuppressWarnings("unchecked")
    private void normalizeTaskAdvanced(Map<String, Object> task) {
        Object advancedObj = task.get("advanced");
        if (!(advancedObj instanceof Map<?, ?>)) {
            return;
        }
        Map<String, Object> advanced = (Map<String, Object>) advancedObj;
        Object timeout = advanced.get("timeout");
        if (timeout instanceof Number number) {
            int sec = number.intValue();
            if (sec > 120) {
                sec = Math.round(sec / 1000.0f);
            }
            if (sec < 5) {
                advanced.put("timeout", null);
            } else {
                advanced.put("timeout", Math.min(120, sec));
            }
        }
        Object maxLength = advanced.get("max_length");
        if (maxLength instanceof Number number) {
            int len = number.intValue();
            if (len <= 0) {
                advanced.put("max_length", len);
            } else if (len < 500) {
                advanced.put("max_length", 500);
            } else {
                advanced.put("max_length", Math.min(100_000, len));
            }
        }
        Object modelConfigId = advanced.get("ai_format_model_config_id");
        if (modelConfigId == null || (modelConfigId instanceof String s && s.isBlank())) {
            advanced.put("ai_format_model_config_id", null);
        } else {
            Long id = parseModelConfigId(modelConfigId);
            if (id == null || id <= 0) {
                advanced.put("ai_format_model_config_id", null);
            } else {
                advanced.put("ai_format_model_config_id", sanitizeTextModelConfigId(id));
            }
        }
        Object instruction = advanced.get("ai_format_instruction");
        if (instruction == null) {
            advanced.put("ai_format_instruction", "");
        } else {
            advanced.put("ai_format_instruction", instruction.toString().trim());
        }
    }

    private long resolveAuthUpdatedAt(Map<String, Object> body, ScrapeTaskRecord existing, long nowMs) {
        String newStorageState = extractStorageStateJson(body);
        if (newStorageState.isBlank()) {
            return 0;
        }
        String oldStorageState = existing != null ? extractStorageStateJsonFromConfig(existing) : "";
        if (oldStorageState.isBlank() || !oldStorageState.equals(newStorageState)) {
            return nowMs;
        }
        long preserved = parseLong(body.get("auth_updated_at"), 0);
        if (preserved > 0) {
            return preserved;
        }
        long fromExisting = existing != null ? parseAuthUpdatedAtFromConfig(existing) : 0;
        if (fromExisting > 0) {
            return fromExisting;
        }
        return parseLong(body.get("updated_at"), nowMs);
    }

    @SuppressWarnings("unchecked")
    private void enrichAuthUpdatedAt(Map<String, Object> task) {
        if (extractStorageStateJson(task).isBlank()) {
            task.remove("auth_updated_at");
            return;
        }
        if (parseLong(task.get("auth_updated_at"), 0) > 0) {
            return;
        }
        long fallback = parseLong(task.get("updated_at"), 0);
        if (fallback > 0) {
            task.put("auth_updated_at", fallback);
        }
    }

    @SuppressWarnings("unchecked")
    private String extractStorageStateJson(Map<String, Object> body) {
        Object advanced = body.get("advanced");
        if (!(advanced instanceof Map<?, ?> advancedMap)) {
            return "";
        }
        Object value = advancedMap.get("storage_state_json");
        return value != null ? value.toString().trim() : "";
    }

    private String extractStorageStateJsonFromConfig(ScrapeTaskRecord row) {
        try {
            Map<String, Object> task = objectMapper.readValue(row.getConfigJson(), new TypeReference<>() {});
            return extractStorageStateJson(task);
        } catch (Exception e) {
            return "";
        }
    }

    private long parseAuthUpdatedAtFromConfig(ScrapeTaskRecord row) {
        try {
            Map<String, Object> task = objectMapper.readValue(row.getConfigJson(), new TypeReference<>() {});
            return parseLong(task.get("auth_updated_at"), 0);
        } catch (Exception e) {
            return 0;
        }
    }

    @SuppressWarnings("unchecked")
    private void validateTaskAdvancedOnSave(Map<String, Object> body) {
        Object advancedObj = body.get("advanced");
        if (!(advancedObj instanceof Map<?, ?> advancedMap)) {
            return;
        }
        Object raw = advancedMap.get("ai_format_model_config_id");
        if (raw == null || (raw instanceof String s && s.isBlank())) {
            return;
        }
        Long id = parseModelConfigId(raw);
        if (id == null || id <= 0) {
            throw new IllegalArgumentException("AI 格式化模型配置 id 无效");
        }
        ModelConfig config = modelConfigRepository.findById(id)
                .orElseThrow(() -> new IllegalArgumentException("AI 格式化模型配置不存在: " + id));
        if (!ModelConfigService.isTextModel(config)) {
            throw new IllegalArgumentException("AI 格式化只能选用 text（文本）类型模型");
        }
    }

    private Long parseModelConfigId(Object value) {
        if (value instanceof Number number) {
            return number.longValue();
        }
        try {
            return Long.parseLong(value.toString().trim());
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private Long sanitizeTextModelConfigId(long id) {
        return modelConfigRepository.findById(id)
                .filter(ModelConfigService::isTextModel)
                .map(ModelConfig::getId)
                .orElse(null);
    }
}
