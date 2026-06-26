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
import java.sql.Statement;
import java.util.List;
import java.util.Optional;

/**
 * 模型配置数据访问层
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
        c.setCreatedAt(rs.getString("created_at"));
        return c;
    };

    public int insert(ModelConfig config) {
        String sql = "INSERT INTO model_configs (session_id, name, provider, model, base_url, api_key, model_type, is_default, created_at) "
                + "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)";
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(connection -> {
            PreparedStatement ps = connection.prepareStatement(sql, Statement.RETURN_GENERATED_KEYS);
            ps.setString(1, config.getSessionId());
            ps.setString(2, config.getName());
            ps.setString(3, config.getProvider());
            ps.setString(4, config.getModel());
            ps.setString(5, config.getBaseUrl());
            ps.setString(6, config.getApiKey());
            ps.setString(7, config.getModelType() != null ? config.getModelType() : "text");
            ps.setInt(8, config.getIsDefault() != null ? config.getIsDefault() : 0);
            ps.setString(9, config.getCreatedAt());
            return ps;
        }, keyHolder);
        if (keyHolder.getKey() != null) {
            config.setId(keyHolder.getKey().longValue());
        }
        log.debug("模型配置插入成功: id={}, name={}", config.getId(), config.getName());
        return 1;
    }

    public List<ModelConfig> findAll(String sessionId) {
        if (sessionId != null && !sessionId.isBlank()) {
            return jdbcTemplate.query(
                    "SELECT * FROM model_configs WHERE session_id = ? ORDER BY created_at DESC",
                    ROW_MAPPER, sessionId);
        }
        return jdbcTemplate.query("SELECT * FROM model_configs ORDER BY created_at DESC", ROW_MAPPER);
    }

    public Optional<ModelConfig> findById(Long id) {
        List<ModelConfig> list = jdbcTemplate.query(
                "SELECT * FROM model_configs WHERE id = ?", ROW_MAPPER, id);
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    public int update(ModelConfig config) {
        return jdbcTemplate.update(
                "UPDATE model_configs SET name=?, provider=?, model=?, base_url=?, api_key=?, model_type=?, is_default=? WHERE id=?",
                config.getName(), config.getProvider(), config.getModel(),
                config.getBaseUrl(), config.getApiKey(),
                config.getModelType() != null ? config.getModelType() : "text",
                config.getIsDefault() != null ? config.getIsDefault() : 0,
                config.getId());
    }

    /**
     * 将指定 session 下所有模型配置的 is_default 置为 0
     */
    public int unsetDefaults(String sessionId) {
        return jdbcTemplate.update(
                "UPDATE model_configs SET is_default = 0 WHERE session_id = ?", sessionId);
    }

    /**
     * 将指定 id 的模型配置设为默认（先清空同 session 下的其他默认）
     */
    public int setDefault(Long id) {
        // 先找到该配置的 session_id
        Optional<ModelConfig> opt = findById(id);
        if (opt.isEmpty()) return 0;
        String sessionId = opt.get().getSessionId();
        unsetDefaults(sessionId);
        return jdbcTemplate.update(
                "UPDATE model_configs SET is_default = 1 WHERE id = ?", id);
    }

    /**
     * 查找指定 session 下的默认模型配置
     */
    public Optional<ModelConfig> findDefault(String sessionId) {
        List<ModelConfig> list = jdbcTemplate.query(
                "SELECT * FROM model_configs WHERE session_id = ? AND is_default = 1 LIMIT 1",
                ROW_MAPPER, sessionId);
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
