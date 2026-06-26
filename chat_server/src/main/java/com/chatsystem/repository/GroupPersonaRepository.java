package com.chatsystem.repository;

import com.chatsystem.model.Agent;
import com.chatsystem.model.GroupPersona;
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

/** 群内人设面具数据访问层 */
@Repository
public class GroupPersonaRepository {

    private static final Logger log = LoggerFactory.getLogger(GroupPersonaRepository.class);
    private final JdbcTemplate jdbc;

    public GroupPersonaRepository(JdbcTemplate jdbc) { this.jdbc = jdbc; }

    private final RowMapper<GroupPersona> mapper = (rs, rowNum) -> {
        GroupPersona p = new GroupPersona();
        p.setId(rs.getLong("id"));
        p.setGroupId(rs.getString("group_id"));
        p.setSessionId(rs.getString("session_id"));
        p.setAgentId(rs.getLong("agent_id") != 0 ? rs.getLong("agent_id") : null);
        p.setAvatar(rs.getString("avatar"));
        p.setNickname(rs.getString("nickname"));
        p.setPersonality(rs.getString("personality"));
        p.setIsActive(rs.getInt("is_active"));
        p.setCreatedAt(rs.getString("created_at"));
        return p;
    };

    /** 创建人设面具 */
    public int insert(GroupPersona p) {
        String sql = "INSERT INTO group_personas (group_id, session_id, agent_id, avatar, nickname, personality, is_active, created_at) VALUES (?,?,?,?,?,?,?,?)";
        KeyHolder kh = new GeneratedKeyHolder();
        int rows = jdbc.update(con -> {
            PreparedStatement ps = con.prepareStatement(sql, Statement.RETURN_GENERATED_KEYS);
            ps.setString(1, p.getGroupId());
            ps.setString(2, p.getSessionId());
            ps.setObject(3, p.getAgentId());
            ps.setString(4, p.getAvatar() != null ? p.getAvatar() : "");
            ps.setString(5, p.getNickname());
            ps.setString(6, p.getPersonality() != null ? p.getPersonality() : "");
            ps.setInt(7, p.getIsActive() != null ? p.getIsActive() : 0);
            ps.setString(8, p.getCreatedAt());
            return ps;
        }, kh);
        if (kh.getKey() != null) p.setId(kh.getKey().longValue());
        log.info("人设面具创建: group={}, nickname={}", p.getGroupId(), p.getNickname());
        return rows;
    }

    /** 查询群内所有人设 */
    public List<GroupPersona> findByGroupAndSession(String groupId, String sessionId) {
        return jdbc.query("SELECT * FROM group_personas WHERE group_id=? AND session_id=? ORDER BY created_at DESC", mapper, groupId, sessionId);
    }

    /** 获取当前激活的人设（is_active=1） */
    public GroupPersona findActive(String groupId, String sessionId) {
        var list = jdbc.query("SELECT * FROM group_personas WHERE group_id=? AND session_id=? AND is_active=1 LIMIT 1", mapper, groupId, sessionId);
        return list.isEmpty() ? null : list.get(0);
    }

    /** 停用群内所有人设 */
    public void deactivateAll(String groupId, String sessionId) {
        jdbc.update("UPDATE group_personas SET is_active=0 WHERE group_id=? AND session_id=?", groupId, sessionId);
    }

    /** 激活指定人设 */
    public void activate(Long id) {
        jdbc.update("UPDATE group_personas SET is_active=1 WHERE id=?", id);
    }

    /** 按 agent_id 激活本群用户人设（不存在则创建绑定） */
    public void setActiveByAgentId(String groupId, String sessionId, Agent agent) {
        deactivateAll(groupId, sessionId);
        int updated = jdbc.update(
                "UPDATE group_personas SET is_active=1 WHERE group_id=? AND session_id=? AND agent_id=?",
                groupId, sessionId, agent.getId());
        if (updated == 0) {
            GroupPersona p = new GroupPersona();
            p.setGroupId(groupId);
            p.setSessionId(sessionId);
            p.setAgentId(agent.getId());
            p.setNickname(displayName(agent));
            p.setAvatar(agent.getAvatar() != null ? agent.getAvatar() : "");
            p.setPersonality(agent.getPersonality() != null ? agent.getPersonality() : "");
            p.setIsActive(1);
            p.setCreatedAt(java.time.ZonedDateTime.now().toString());
            insert(p);
        }
        log.info("群内激活人设: group={}, agentId={}, name={}", groupId, agent.getId(), agent.getName());
    }

    private static String displayName(Agent agent) {
        if (agent.getNickname() != null && !agent.getNickname().isBlank()) {
            return agent.getNickname();
        }
        return agent.getName();
    }

    /** 删除人设 */
    public int delete(Long id, String sessionId) {
        int rows = jdbc.update("DELETE FROM group_personas WHERE id=? AND session_id=?", id, sessionId);
        if (rows > 0) log.info("人设面具删除: id={}", id);
        return rows;
    }
}
