package com.chatsystem.repository;

import com.chatsystem.model.Agent;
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
import java.sql.Statement;
import java.util.List;
import java.util.Optional;

/**
 * 角色数据访问层 —— 负责 agents 表的 CRUD 操作（架构修正版：支持新字段）
 */
@Repository
public class AgentRepository {

    private static final Logger log = LoggerFactory.getLogger(AgentRepository.class);
    private final JdbcTemplate jdbcTemplate;

    public AgentRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    /** 角色行映射器（含新增字段安全读取） */
    private static final class AgentRowMapper implements RowMapper<Agent> {
        @Override
        public Agent mapRow(ResultSet rs, int rowNum) throws SQLException {
            Agent agent = new Agent();
            agent.setId(rs.getLong("id"));
            agent.setSessionId(rs.getString("session_id"));
            agent.setName(rs.getString("name"));
            agent.setSystemPrompt(rs.getString("system_prompt"));
            agent.setTags(rs.getString("tags"));
            agent.setAvatar(getColumnSafe(rs, "avatar"));
            agent.setNickname(getColumnSafe(rs, "nickname"));
            agent.setGender(getColumnSafe(rs, "gender"));
            agent.setBirthDate(getColumnSafe(rs, "birth_date"));
            agent.setHobbies(getColumnSafe(rs, "hobbies"));
            agent.setPersonality(getColumnSafe(rs, "personality"));
            agent.setCharType(getColumnSafe(rs, "char_type"));
            agent.setModelConfigId(getColumnLongSafe(rs, "model_config_id"));
            agent.setAsrModelConfigId(getColumnLongSafe(rs, "asr_model_config_id"));
            agent.setTtsModelConfigId(getColumnLongSafe(rs, "tts_model_config_id"));
            agent.setTtsSpeaker(getColumnSafe(rs, "tts_speaker"));
            agent.setLive2dModel(getColumnSafe(rs, "live2d_model"));
            agent.setAvatarEngine(getColumnSafe(rs, "avatar_engine"));
            agent.setDigitalHumanId(getColumnSafe(rs, "digital_human_id"));
            agent.setIsDefault(getColumnIntSafe(rs, "is_default"));
            agent.setCreatedAt(rs.getString("created_at"));
            return agent;
        }

        private static Integer getColumnIntSafe(ResultSet rs, String column) {
            try {
                int v = rs.getInt(column);
                return rs.wasNull() ? 0 : v;
            } catch (SQLException e) {
                return 0;
            }
        }

        private static Long getColumnLongSafe(ResultSet rs, String column) {
            try {
                long v = rs.getLong(column);
                return rs.wasNull() ? null : v;
            } catch (SQLException e) {
                return null;
            }
        }

        private static String getColumnSafe(ResultSet rs, String column) {
            try { return rs.getString(column); }
            catch (SQLException e) { return ""; }
        }
    }

    /** 插入新角色（含新增字段） */
    public int insert(Agent agent) {
        String sql = "INSERT INTO agents (session_id, name, system_prompt, tags, " +
                "avatar, nickname, gender, birth_date, hobbies, personality, char_type, model_config_id, asr_model_config_id, tts_model_config_id, tts_speaker, live2d_model, avatar_engine, digital_human_id, is_default, created_at) " +
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)";

        KeyHolder keyHolder = new GeneratedKeyHolder();
        int rows = jdbcTemplate.update(connection -> {
            PreparedStatement ps = connection.prepareStatement(sql, Statement.RETURN_GENERATED_KEYS);
            int i = 1;
            ps.setString(i++, agent.getSessionId());
            ps.setString(i++, agent.getName());
            ps.setString(i++, agent.getSystemPrompt());
            ps.setString(i++, agent.getTags());
            ps.setString(i++, agent.getAvatar() != null ? agent.getAvatar() : "");
            ps.setString(i++, agent.getNickname() != null ? agent.getNickname() : "");
            ps.setString(i++, agent.getGender() != null ? agent.getGender() : "");
            ps.setString(i++, agent.getBirthDate() != null ? agent.getBirthDate() : "");
            ps.setString(i++, agent.getHobbies() != null ? agent.getHobbies() : "");
            ps.setString(i++, agent.getPersonality() != null ? agent.getPersonality() : "");
            ps.setString(i++, agent.getCharType() != null ? agent.getCharType() : "AI");
            if (agent.getModelConfigId() != null) {
                ps.setLong(i++, agent.getModelConfigId());
            } else {
                ps.setNull(i++, java.sql.Types.INTEGER);
            }
            if (agent.getAsrModelConfigId() != null) {
                ps.setLong(i++, agent.getAsrModelConfigId());
            } else {
                ps.setNull(i++, java.sql.Types.INTEGER);
            }
            if (agent.getTtsModelConfigId() != null) {
                ps.setLong(i++, agent.getTtsModelConfigId());
            } else {
                ps.setNull(i++, java.sql.Types.INTEGER);
            }
            ps.setString(i++, agent.getTtsSpeaker() != null ? agent.getTtsSpeaker() : "");
            ps.setString(i++, agent.getLive2dModel() != null ? agent.getLive2dModel() : "");
            ps.setString(i++, agent.getAvatarEngine() != null ? agent.getAvatarEngine() : "live2d");
            ps.setString(i++, agent.getDigitalHumanId() != null ? agent.getDigitalHumanId() : "");
            ps.setInt(i++, agent.getIsDefault() != null ? agent.getIsDefault() : 0);
            ps.setString(i++, agent.getCreatedAt());
            return ps;
        }, keyHolder);

        if (keyHolder.getKey() != null) {
            agent.setId(keyHolder.getKey().longValue());
        }
        log.debug("角色插入成功: id={}, name={}, charType={}", agent.getId(), agent.getName(), agent.getCharType());
        return rows;
    }

    /** 查询全部 AI 角色（全局共享） */
    public List<Agent> findAiAgents() {
        return jdbcTemplate.query(
            "SELECT * FROM agents WHERE char_type = 'AI' OR char_type IS NULL OR char_type = '' ORDER BY created_at DESC",
            new AgentRowMapper());
    }

    /** 查询指定用户的 USER 角色 */
    public List<Agent> findUserAgents(String username) {
        return jdbcTemplate.query(
            "SELECT * FROM agents WHERE session_id = ? AND char_type = 'USER' ORDER BY created_at DESC",
            new AgentRowMapper(), username);
    }

    /** 按 session_id 查询（兼容旧调用，USER 类型使用） */
    public List<Agent> findAll(String sessionId) {
        if (sessionId != null && !sessionId.isEmpty()) {
            return jdbcTemplate.query(
                "SELECT * FROM agents WHERE session_id = ? ORDER BY created_at DESC",
                new AgentRowMapper(), sessionId);
        }
        return findAiAgents();
    }

    /** 按用户 + charType 查询 */
    public List<Agent> findBySessionAndType(String sessionId, String charType) {
        if ("AI".equalsIgnoreCase(charType)) {
            return findAiAgents();
        }
        if ("USER".equalsIgnoreCase(charType)) {
            return findUserAgents(sessionId);
        }
        return findAll(sessionId);
    }

    public Optional<Agent> findById(Long id) {
        List<Agent> result = jdbcTemplate.query(
            "SELECT * FROM agents WHERE id = ?", new AgentRowMapper(), id);
        return result.isEmpty() ? Optional.empty() : Optional.of(result.get(0));
    }

    public Optional<Agent> findByNameAndSession(String name, String sessionId) {
        List<Agent> result = jdbcTemplate.query(
            "SELECT * FROM agents WHERE name = ? AND session_id = ?",
            new AgentRowMapper(), name, sessionId);
        return result.isEmpty() ? Optional.empty() : Optional.of(result.get(0));
    }

    /** AI 角色名称全局唯一校验 */
    public Optional<Agent> findAiByName(String name) {
        List<Agent> result = jdbcTemplate.query(
            "SELECT * FROM agents WHERE name = ? AND (char_type = 'AI' OR char_type IS NULL OR char_type = '')",
            new AgentRowMapper(), name);
        return result.isEmpty() ? Optional.empty() : Optional.of(result.get(0));
    }

    /** 统计全局 AI 角色数量 */
    public long countAiAgents() {
        Long c = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM agents WHERE char_type = 'AI' OR char_type IS NULL OR char_type = ''",
                Long.class);
        return c != null ? c : 0;
    }

    /** 更新角色（含新字段） */
    public int update(Agent agent) {
        String sql = "UPDATE agents SET name=?, system_prompt=?, tags=?, " +
                "avatar=?, nickname=?, gender=?, birth_date=?, hobbies=?, personality=?, char_type=?, model_config_id=?, asr_model_config_id=?, tts_model_config_id=?, tts_speaker=?, live2d_model=?, avatar_engine=?, digital_human_id=?, is_default=? WHERE id=?";
        int rows = jdbcTemplate.update(sql,
                agent.getName(), agent.getSystemPrompt(), agent.getTags(),
                agent.getAvatar() != null ? agent.getAvatar() : "",
                agent.getNickname() != null ? agent.getNickname() : "",
                agent.getGender() != null ? agent.getGender() : "",
                agent.getBirthDate() != null ? agent.getBirthDate() : "",
                agent.getHobbies() != null ? agent.getHobbies() : "",
                agent.getPersonality() != null ? agent.getPersonality() : "",
                agent.getCharType() != null ? agent.getCharType() : "AI",
                agent.getModelConfigId(),
                agent.getAsrModelConfigId(),
                agent.getTtsModelConfigId(),
                agent.getTtsSpeaker() != null ? agent.getTtsSpeaker() : "",
                agent.getLive2dModel() != null ? agent.getLive2dModel() : "",
                agent.getAvatarEngine() != null ? agent.getAvatarEngine() : "live2d",
                agent.getDigitalHumanId() != null ? agent.getDigitalHumanId() : "",
                agent.getIsDefault() != null ? agent.getIsDefault() : 0,
                agent.getId());
        if (rows > 0) {
            log.info("角色更新成功: id={}, name={}", agent.getId(), agent.getName());
        }
        return rows;
    }

    public int delete(Long id) {
        int rows = jdbcTemplate.update("DELETE FROM agents WHERE id = ?", id);
        if (rows > 0) log.info("角色删除成功: id={}", id);
        return rows;
    }

    public List<Agent> findByIds(List<Long> ids) {
        if (ids == null || ids.isEmpty()) return List.of();
        String placeholders = String.join(",", ids.stream().map(id -> "?").toArray(String[]::new));
        return jdbcTemplate.query(
            "SELECT * FROM agents WHERE id IN (" + placeholders + ") ORDER BY created_at DESC",
            new AgentRowMapper(), ids.toArray());
    }

    /** 查询用户默认人设 */
    public Optional<Agent> findDefaultUserPersona(String sessionId) {
        List<Agent> list = jdbcTemplate.query(
                "SELECT * FROM agents WHERE session_id=? AND char_type='USER' AND is_default=1 LIMIT 1",
                new AgentRowMapper(), sessionId);
        if (!list.isEmpty()) return Optional.of(list.get(0));
        list = jdbcTemplate.query(
                "SELECT * FROM agents WHERE session_id=? AND char_type='USER' ORDER BY created_at ASC LIMIT 1",
                new AgentRowMapper(), sessionId);
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    /** 清除 session 下所有用户人设的默认标记 */
    public void clearDefaultUserPersonas(String sessionId) {
        jdbcTemplate.update("UPDATE agents SET is_default=0 WHERE session_id=? AND char_type='USER'", sessionId);
    }

    /** 设为默认用户人设 */
    public void setDefaultUserPersona(String sessionId, Long agentId) {
        clearDefaultUserPersonas(sessionId);
        jdbcTemplate.update("UPDATE agents SET is_default=1 WHERE id=? AND session_id=? AND char_type='USER'",
                agentId, sessionId);
        log.info("默认用户人设已设置: session={}, agentId={}", sessionId, agentId);
    }

    public long countBySessionAndType(String sessionId, String charType) {
        Long c = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM agents WHERE session_id=? AND char_type=?",
                Long.class, sessionId, charType);
        return c != null ? c : 0;
    }
}
