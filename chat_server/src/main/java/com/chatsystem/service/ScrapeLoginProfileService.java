package com.chatsystem.service;

import com.chatsystem.model.ScrapeLoginProfileRecord;
import com.chatsystem.repository.ScrapeLoginProfileRepository;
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
public class ScrapeLoginProfileService {

    private static final Logger log = LoggerFactory.getLogger(ScrapeLoginProfileService.class);
    private static final int DEFAULT_REFRESH_INTERVAL_HOURS = 168;

    private final ScrapeLoginProfileRepository repository;
    private final ObjectMapper objectMapper = new ObjectMapper();

    public ScrapeLoginProfileService(ScrapeLoginProfileRepository repository) {
        this.repository = repository;
    }

    public List<Map<String, Object>> listProfiles(String username) {
        return repository.findByUsername(username).stream().map(this::toProfileMap).toList();
    }

    public Map<String, Object> getProfile(String username, String profileId) {
        ScrapeLoginProfileRecord row = repository.findByIdAndUsername(profileId, username)
                .orElseThrow(() -> new IllegalArgumentException("登录配置不存在或无权访问: " + profileId));
        return toProfileMap(row);
    }

    public Map<String, Object> upsertProfile(String username, Map<String, Object> body) {
        if (body == null || body.isEmpty()) {
            throw new IllegalArgumentException("登录配置不能为空");
        }

        String siteName = getString(body, "site_name");
        if (siteName == null || siteName.isBlank()) {
            throw new IllegalArgumentException("站点名称不能为空");
        }

        String loginUrl = getString(body, "login_url");
        if (loginUrl == null || loginUrl.isBlank()) {
            throw new IllegalArgumentException("登录页 URL 不能为空");
        }
        if (!loginUrl.startsWith("http://") && !loginUrl.startsWith("https://")) {
            throw new IllegalArgumentException("登录页 URL 必须以 http:// 或 https:// 开头");
        }

        String id = getString(body, "id");
        if (id == null || id.isBlank()) {
            id = "login_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12);
        }

        var existing = repository.findByIdAndUsername(id, username);
        var sameId = repository.findById(id);
        if (sameId.isPresent() && !username.equals(sameId.get().getUsername())) {
            throw new IllegalArgumentException("登录配置 id 已被其他用户占用: " + id);
        }

        long nowMs = Instant.now().toEpochMilli();
        String nowIso = ZonedDateTime.now().toString();
        int refreshHours = parseInt(body.get("refresh_interval_hours"),
                existing.map(ScrapeLoginProfileRecord::getRefreshIntervalHours).orElse(DEFAULT_REFRESH_INTERVAL_HOURS));
        if (refreshHours < 1 || refreshHours > 8760) {
            throw new IllegalArgumentException("刷新间隔需在 1~8760 小时之间");
        }

        String newStorageState = extractStorageStateJson(body);
        long authUpdatedAt = parseLong(body.get("auth_updated_at"), 0);
        if (!newStorageState.isBlank()) {
            String oldStorageState = existing.map(this::extractStorageStateFromRow).orElse("");
            if (oldStorageState.isBlank() || !oldStorageState.equals(newStorageState)) {
                authUpdatedAt = nowMs;
            } else if (authUpdatedAt <= 0) {
                authUpdatedAt = existing.map(ScrapeLoginProfileRecord::getAuthUpdatedAt).orElse(Long.valueOf(0));
            }
        } else {
            authUpdatedAt = 0;
        }

        Map<String, Object> profile = new LinkedHashMap<>(body);
        profile.put("id", id);
        profile.put("site_name", siteName.trim());
        profile.put("login_url", loginUrl.trim());
        profile.put("refresh_interval_hours", refreshHours);
        profile.put("updated_at", nowMs);
        long createdAtMs = parseLong(body.get("created_at"),
                existing.map(this::parseCreatedAtMsFromRow).orElse(nowMs));
        profile.put("created_at", createdAtMs);
        if (authUpdatedAt > 0) {
            profile.put("auth_updated_at", authUpdatedAt);
        } else {
            profile.remove("auth_updated_at");
        }
        enrichProfileMeta(profile);

        ScrapeLoginProfileRecord row = new ScrapeLoginProfileRecord();
        row.setId(id);
        row.setUsername(username);
        row.setSiteName(siteName.trim());
        row.setLoginUrl(loginUrl.trim());
        row.setAuthUpdatedAt(authUpdatedAt);
        row.setRefreshIntervalHours(refreshHours);
        row.setUpdatedAt(nowIso);
        try {
            row.setConfigJson(objectMapper.writeValueAsString(profile));
        } catch (Exception e) {
            throw new IllegalArgumentException("登录配置序列化失败: " + e.getMessage());
        }

        if (existing.isPresent()) {
            row.setCreatedAt(existing.get().getCreatedAt());
            if (repository.update(row) == 0) {
                throw new IllegalArgumentException("登录配置不存在或无权修改: " + id);
            }
        } else {
            row.setCreatedAt(nowIso);
            repository.insert(row);
        }

        log.info("登录配置 upsert 成功: id={}, user={}, site={}", id, username, siteName);
        return toProfileMap(row);
    }

    public void deleteProfile(String username, String profileId) {
        if (profileId == null || profileId.isBlank()) {
            throw new IllegalArgumentException("profile_id 不能为空");
        }
        if (repository.deleteByIdAndUsername(profileId, username) == 0) {
            throw new IllegalArgumentException("登录配置不存在或无权删除: " + profileId);
        }
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> importProfile(String username, Map<String, Object> body) {
        if (body == null || body.isEmpty()) {
            throw new IllegalArgumentException("导入内容不能为空");
        }
        Map<String, Object> payload = new LinkedHashMap<>(body);
        payload.remove("version");
        if (payload.get("storage_state") instanceof Map<?, ?> storageState) {
            try {
                payload.put("storage_state_json", objectMapper.writeValueAsString(storageState));
            } catch (Exception e) {
                throw new IllegalArgumentException("storage_state 序列化失败: " + e.getMessage());
            }
            payload.remove("storage_state");
        }
        return upsertProfile(username, payload);
    }

    public Map<String, Object> exportProfile(String username, String profileId) {
        Map<String, Object> profile = getProfile(username, profileId);
        Map<String, Object> exported = new LinkedHashMap<>();
        exported.put("version", 1);
        exported.put("id", profile.get("id"));
        exported.put("site_name", profile.get("site_name"));
        exported.put("login_url", profile.get("login_url"));
        exported.put("auth_updated_at", profile.get("auth_updated_at"));
        exported.put("refresh_interval_hours", profile.get("refresh_interval_hours"));
        exported.put("created_at", profile.get("created_at"));
        exported.put("updated_at", profile.get("updated_at"));
        Object storageStateJson = profile.get("storage_state_json");
        if (storageStateJson != null && !storageStateJson.toString().isBlank()) {
            try {
                exported.put("storage_state", objectMapper.readValue(storageStateJson.toString(), new TypeReference<>() {}));
            } catch (Exception e) {
                exported.put("storage_state_json", storageStateJson);
            }
        }
        Object cookiesJson = profile.get("cookies_json");
        if (cookiesJson != null) {
            exported.put("cookies_json", cookiesJson);
        }
        return exported;
    }

    public boolean hasValidAuth(Map<String, Object> profile) {
        return !extractStorageStateJson(profile).isBlank();
    }

    public boolean isAuthStale(Map<String, Object> profile) {
        if (!hasValidAuth(profile)) {
            return true;
        }
        long authUpdatedAt = parseLong(profile.get("auth_updated_at"), 0);
        if (authUpdatedAt <= 0) {
            return true;
        }
        int hours = parseInt(profile.get("refresh_interval_hours"), DEFAULT_REFRESH_INTERVAL_HOURS);
        long elapsedMs = Instant.now().toEpochMilli() - authUpdatedAt;
        return elapsedMs > (long) hours * 3600L * 1000L;
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> toProfileMap(ScrapeLoginProfileRecord row) {
        try {
            Map<String, Object> profile = objectMapper.readValue(row.getConfigJson(), new TypeReference<>() {});
            profile.put("id", row.getId());
            profile.put("site_name", row.getSiteName());
            profile.put("login_url", row.getLoginUrl());
            profile.put("auth_updated_at", row.getAuthUpdatedAt() > 0 ? row.getAuthUpdatedAt() : null);
            profile.put("refresh_interval_hours", row.getRefreshIntervalHours());
            enrichProfileMeta(profile);
            return profile;
        } catch (Exception e) {
            log.error("解析登录配置 JSON 失败: id={}, error={}", row.getId(), e.getMessage());
            Map<String, Object> fallback = new LinkedHashMap<>();
            fallback.put("id", row.getId());
            fallback.put("site_name", row.getSiteName());
            fallback.put("login_url", row.getLoginUrl());
            fallback.put("storage_state_json", "");
            fallback.put("cookies_json", "");
            fallback.put("auth_updated_at", row.getAuthUpdatedAt() > 0 ? row.getAuthUpdatedAt() : null);
            fallback.put("refresh_interval_hours", row.getRefreshIntervalHours());
            enrichProfileMeta(fallback);
            return fallback;
        }
    }

    private void enrichProfileMeta(Map<String, Object> profile) {
        profile.put("has_auth", hasValidAuth(profile));
        profile.put("auth_stale", isAuthStale(profile));
    }

    @SuppressWarnings("unchecked")
    private String extractStorageStateJson(Map<String, Object> body) {
        Object direct = body.get("storage_state_json");
        if (direct != null && !direct.toString().isBlank()) {
            return direct.toString().trim();
        }
        Object nested = body.get("advanced");
        if (nested instanceof Map<?, ?> map) {
            Object value = map.get("storage_state_json");
            if (value != null && !value.toString().isBlank()) {
                return value.toString().trim();
            }
        }
        return "";
    }

    private String extractStorageStateFromRow(ScrapeLoginProfileRecord row) {
        try {
            Map<String, Object> profile = objectMapper.readValue(row.getConfigJson(), new TypeReference<>() {});
            return extractStorageStateJson(profile);
        } catch (Exception e) {
            return "";
        }
    }

    private long parseCreatedAtMsFromRow(ScrapeLoginProfileRecord row) {
        try {
            Map<String, Object> profile = objectMapper.readValue(row.getConfigJson(), new TypeReference<>() {});
            return parseLong(profile.get("created_at"), Instant.now().toEpochMilli());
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

    private int parseInt(Object value, int defaultValue) {
        if (value instanceof Number number) {
            return number.intValue();
        }
        if (value != null) {
            try {
                return Integer.parseInt(value.toString());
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
}
