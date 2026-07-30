package com.chatsystem.repository;

import com.chatsystem.model.DigitalHuman;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;

@Repository
public class DigitalHumanRepository {

    private final JdbcTemplate jdbc;

    public DigitalHumanRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    private static final RowMapper<DigitalHuman> MAPPER = (rs, rowNum) -> mapRow(rs);

    private static DigitalHuman mapRow(ResultSet rs) throws SQLException {
        DigitalHuman d = new DigitalHuman();
        d.setId(rs.getString("id"));
        d.setUsername(rs.getString("username"));
        d.setCode(rs.getString("code"));
        d.setName(rs.getString("name"));
        d.setDescription(rs.getString("description"));
        d.setPreviewUrl(rs.getString("preview_url"));
        d.setTags(rs.getString("tags"));
        d.setEngine(rs.getString("engine"));
        d.setAvatarName(rs.getString("avatar_name"));
        d.setProvider(rs.getString("provider"));
        d.setProviderRepo(rs.getString("provider_repo"));
        d.setFps(rs.getInt("fps"));
        d.setUseGpu(rs.getInt("use_gpu"));
        d.setEnableFastMode(rs.getInt("enable_fast_mode"));
        d.setDebug(rs.getInt("debug"));
        d.setSampleRate(rs.getInt("sample_rate"));
        d.setLiveactPlayThreshold(rs.getInt("liveact_play_threshold"));
        d.setAutoDownload(rs.getInt("auto_download"));
        d.setCacheInMemory(rs.getInt("cache_in_memory"));
        d.setOnline(rs.getInt("online"));
        d.setEnabled(rs.getInt("enabled"));
        long agentId = rs.getLong("agent_id");
        d.setAgentId(rs.wasNull() ? null : agentId);
        d.setIsDefault(rs.getInt("is_default"));
        d.setSortOrder(rs.getInt("sort_order"));
        d.setResourceStatus(rs.getString("resource_status"));
        d.setCacheStatus(rs.getString("cache_status"));
        d.setLastError(rs.getString("last_error"));
        d.setCreatedAt(rs.getString("created_at"));
        d.setUpdatedAt(rs.getString("updated_at"));
        d.setLastOnlineAt(rs.getString("last_online_at"));
        d.setLastUsedAt(rs.getString("last_used_at"));
        return d;
    }

    public List<DigitalHuman> findByUsername(String username) {
        return jdbc.query(
                "SELECT * FROM digital_humans WHERE username = ? ORDER BY sort_order ASC, created_at DESC",
                MAPPER, username);
    }

    public Optional<DigitalHuman> findByIdAndUsername(String id, String username) {
        List<DigitalHuman> list = jdbc.query(
                "SELECT * FROM digital_humans WHERE id = ? AND username = ?",
                MAPPER, id, username);
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    public Optional<DigitalHuman> findById(String id) {
        if (id == null || id.isBlank()) {
            return Optional.empty();
        }
        List<DigitalHuman> list = jdbc.query(
                "SELECT * FROM digital_humans WHERE id = ?",
                MAPPER, id);
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    public boolean existsByCode(String username, String code, String excludeId) {
        if (excludeId == null) {
            Integer n = jdbc.queryForObject(
                    "SELECT COUNT(*) FROM digital_humans WHERE username = ? AND code = ?",
                    Integer.class, username, code);
            return n != null && n > 0;
        }
        Integer n = jdbc.queryForObject(
                "SELECT COUNT(*) FROM digital_humans WHERE username = ? AND code = ? AND id != ?",
                Integer.class, username, code, excludeId);
        return n != null && n > 0;
    }

    public void insert(DigitalHuman d) {
        jdbc.update("""
                INSERT INTO digital_humans (
                    id, username, code, name, description, preview_url, tags,
                    engine, avatar_name, provider, provider_repo,
                    fps, use_gpu, enable_fast_mode, debug, sample_rate, liveact_play_threshold,
                    auto_download, cache_in_memory, online, enabled,
                    agent_id, is_default, sort_order,
                    resource_status, cache_status, last_error,
                    created_at, updated_at, last_online_at, last_used_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                d.getId(), d.getUsername(), d.getCode(), d.getName(), d.getDescription(),
                d.getPreviewUrl(), d.getTags(), d.getEngine(), d.getAvatarName(),
                d.getProvider(), d.getProviderRepo(),
                d.getFps(), d.getUseGpu(), d.getEnableFastMode(), d.getDebug(), d.getSampleRate(), d.getLiveactPlayThreshold(),
                d.getAutoDownload(), d.getCacheInMemory(), d.getOnline(), d.getEnabled(),
                d.getAgentId(), d.getIsDefault(), d.getSortOrder(),
                d.getResourceStatus(), d.getCacheStatus(), d.getLastError(),
                d.getCreatedAt(), d.getUpdatedAt(), d.getLastOnlineAt(), d.getLastUsedAt());
    }

    public void update(DigitalHuman d) {
        jdbc.update("""
                UPDATE digital_humans SET
                    code=?, name=?, description=?, preview_url=?, tags=?,
                    engine=?, avatar_name=?, provider=?, provider_repo=?,
                    fps=?, use_gpu=?, enable_fast_mode=?, debug=?, sample_rate=?, liveact_play_threshold=?,
                    auto_download=?, cache_in_memory=?, online=?, enabled=?,
                    agent_id=?, is_default=?, sort_order=?,
                    resource_status=?, cache_status=?, last_error=?,
                    updated_at=?, last_online_at=?, last_used_at=?
                WHERE id=? AND username=?
                """,
                d.getCode(), d.getName(), d.getDescription(), d.getPreviewUrl(), d.getTags(),
                d.getEngine(), d.getAvatarName(), d.getProvider(), d.getProviderRepo(),
                d.getFps(), d.getUseGpu(), d.getEnableFastMode(), d.getDebug(), d.getSampleRate(), d.getLiveactPlayThreshold(),
                d.getAutoDownload(), d.getCacheInMemory(), d.getOnline(), d.getEnabled(),
                d.getAgentId(), d.getIsDefault(), d.getSortOrder(),
                d.getResourceStatus(), d.getCacheStatus(), d.getLastError(),
                d.getUpdatedAt(), d.getLastOnlineAt(), d.getLastUsedAt(),
                d.getId(), d.getUsername());
    }

    public void delete(String id, String username) {
        jdbc.update("DELETE FROM digital_humans WHERE id = ? AND username = ?", id, username);
    }
}
