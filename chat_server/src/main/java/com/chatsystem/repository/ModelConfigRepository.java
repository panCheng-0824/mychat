package com.chatsystem.repository;

import com.chatsystem.model.ModelConfig;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Repository;

import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;

/**
 * 模型配置数据访问层（全局共享，不按用户隔离）
 */
@Repository
public class ModelConfigRepository {

    private static final Logger log = LoggerFactory.getLogger(ModelConfigRepository.class);
    private final JdbcTemplate jdbcTemplate;

    public ModelConfigRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    private static final RowMapper<ModelConfig> ROW_MAPPER = (rs, rowNum) -> {
        ModelConfig c = new ModelConfig();
        c.setId(rs.getLong("id"));
        c.setSessionId(rs.getString("session_id"));
        c.setName(rs.getString("name"));
        c.setProvider(rs.getString("provider"));
        c.setModel(rs.getString("model"));
        c.setBaseUrl(rs.getString("base_url"));
        c.setApiKey(rs.getString("api_key"));
        c.setIsDefault(rs.getInt("is_default"));
        c.setModelType(rs.getString("model_type"));
        c.setTtsSpeakerOptions(getColumnStringSafe(rs, "tts_speaker_options"));
        c.setTtsSpeaker(getColumnStringSafe(rs, "tts_speaker"));
        c.setTtsMode(getColumnStringSafe(rs, "tts_mode"));
        c.setTtsInstruct(getColumnStringSafe(rs, "tts_instruct"));
        c.setTtsLanguage(getColumnStringSafe(rs, "tts_language"));
        c.setCreatedAt(rs.getString("created_at"));
        return c;
    };

    private static String getColumnStringSafe(ResultSet rs, String column) {
        try {
            String v = rs.getString(column);
            return v == null ? "" : v;
        } catch (SQLException e) {
            return "";
        }
    }

    public int insert(ModelConfig config) {
        String sql = "INSERT INTO model_configs (session_id, name, provider, model, base_url, api_key, model_type, tts_speaker_options, tts_speaker, tts_mode, tts_instruct, tts_language, is_default, created_at) "
                + "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)";
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(connection -> {
            PreparedStatement ps = connection.prepareStatement(sql, new String[]{"id"});
            ps.setString(1, "");
            ps.setString(2, config.getName());
            ps.setString(3, config.getProvider());
            ps.setString(4, config.getModel());
            ps.setString(5, config.getBaseUrl());
            ps.setString(6, config.getApiKey());
            ps.setString(7, config.getModelType() != null ? config.getModelType() : "text");
            ps.setString(8, config.getTtsSpeakerOptions() != null ? config.getTtsSpeakerOptions() : "");
            ps.setString(9, config.getTtsSpeaker() != null ? config.getTtsSpeaker() : "");
            ps.setString(10, config.getTtsMode() != null ? config.getTtsMode() : "clone");
            ps.setString(11, config.getTtsInstruct() != null ? config.getTtsInstruct() : "");
            ps.setString(12, config.getTtsLanguage() != null ? config.getTtsLanguage() : "Auto");
            ps.setInt(13, config.getIsDefault() != null ? config.getIsDefault() : 0);
            ps.setString(14, config.getCreatedAt());
            return ps;
        }, keyHolder);
        if (keyHolder.getKey() != null) {
            config.setId(keyHolder.getKey().longValue());
        }
        log.debug("模型配置插入成功: id={}, name={}", config.getId(), config.getName());
        return 1;
    }

    public List<ModelConfig> findAll() {
        return jdbcTemplate.query("SELECT * FROM model_configs ORDER BY created_at DESC", ROW_MAPPER);
    }

    /** 按模型类型筛选（如 text / embedding） */
    public List<ModelConfig> findByModelType(String modelType) {
        String normalized = modelType == null ? "text" : modelType.trim().toLowerCase();
        return jdbcTemplate.query(
                "SELECT * FROM model_configs WHERE LOWER(COALESCE(model_type, 'text')) = ? ORDER BY is_default DESC, created_at DESC",
                ROW_MAPPER,
                normalized);
    }

    public Optional<ModelConfig> findById(Long id) {
        List<ModelConfig> list = jdbcTemplate.query(
                "SELECT * FROM model_configs WHERE id = ?", ROW_MAPPER, id);
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    public int update(ModelConfig config) {
        return jdbcTemplate.update(
                "UPDATE model_configs SET name=?, provider=?, model=?, base_url=?, api_key=?, model_type=?, tts_speaker_options=?, tts_speaker=?, tts_mode=?, tts_instruct=?, tts_language=?, is_default=? WHERE id=?",
                config.getName(), config.getProvider(), config.getModel(),
                config.getBaseUrl(), config.getApiKey(),
                config.getModelType() != null ? config.getModelType() : "text",
                config.getTtsSpeakerOptions() != null ? config.getTtsSpeakerOptions() : "",
                config.getTtsSpeaker() != null ? config.getTtsSpeaker() : "",
                config.getTtsMode() != null ? config.getTtsMode() : "clone",
                config.getTtsInstruct() != null ? config.getTtsInstruct() : "",
                config.getTtsLanguage() != null ? config.getTtsLanguage() : "Auto",
                config.getIsDefault() != null ? config.getIsDefault() : 0,
                config.getId());
    }

    /** 清空所有默认标记（全局仅一个默认模型） */
    public int unsetAllDefaults() {
        return jdbcTemplate.update("UPDATE model_configs SET is_default = 0");
    }

    /** 将指定配置设为默认 */
    public int setDefault(Long id) {
        unsetAllDefaults();
        return jdbcTemplate.update("UPDATE model_configs SET is_default = 1 WHERE id = ?", id);
    }

    /** 查找全局默认模型配置 */
    public Optional<ModelConfig> findDefault() {
        List<ModelConfig> list = jdbcTemplate.query(
                "SELECT * FROM model_configs WHERE is_default = 1 LIMIT 1",
                ROW_MAPPER);
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    public int delete(Long id) {
        int rows = jdbcTemplate.update("DELETE FROM model_configs WHERE id = ?", id);
        if (rows > 0) {
            log.info("模型配置删除成功: id={}", id);
        }
        return rows;
    }
}
