package com.chatsystem.repository;

import com.chatsystem.model.UserProfile;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;

import java.util.Optional;

/** 用户身份数据访问 */
@Repository
public class UserProfileRepository {
    private static final Logger log = LoggerFactory.getLogger(UserProfileRepository.class);
    private final JdbcTemplate jdbc;

    public UserProfileRepository(JdbcTemplate jdbc) { this.jdbc = jdbc; }

    private final RowMapper<UserProfile> mapper = (rs, rowNum) -> {
        UserProfile p = new UserProfile();
        p.setId(rs.getLong("id"));
        p.setSessionId(rs.getString("session_id"));
        p.setDisplayName(rs.getString("display_name"));
        p.setCreatedAt(rs.getString("created_at"));
        return p;
    };

    /** 查询用户默认身份 */
    public Optional<UserProfile> findBySessionId(String sessionId) {
        var list = jdbc.query("SELECT * FROM user_profiles WHERE session_id = ?", mapper, sessionId);
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    /** 创建或更新默认身份 */
    public void upsert(String sessionId, String displayName, String createdAt) {
        var existing = findBySessionId(sessionId);
        if (existing.isPresent()) {
            jdbc.update("UPDATE user_profiles SET display_name = ? WHERE session_id = ?", displayName, sessionId);
            log.info("更新默认身份: session={}, name={}", sessionId, displayName);
        } else {
            jdbc.update("INSERT INTO user_profiles (session_id, display_name, created_at) VALUES (?,?,?)",
                    sessionId, displayName, createdAt);
            log.info("创建默认身份: session={}, name={}", sessionId, displayName);
        }
    }

    /** 查询或创建群内身份，不存在时返回 null */
    public String getGroupDisplayName(String groupId, String sessionId) {
        var list = jdbc.query(
            "SELECT display_name FROM group_user_profiles WHERE group_id = ? AND session_id = ?",
            (rs, rowNum) -> rs.getString("display_name"), groupId, sessionId);
        return list.isEmpty() ? null : list.get(0);
    }

    /** 设置群内身份 */
    public void setGroupDisplayName(String groupId, String sessionId, String displayName, String createdAt) {
        jdbc.update(
            "INSERT INTO group_user_profiles (group_id, session_id, display_name, created_at) VALUES (?,?,?,?) " +
            "ON CONFLICT(group_id, session_id) DO UPDATE SET display_name = ?",
            groupId, sessionId, displayName, createdAt, displayName);
        log.info("群内身份设置: group={}, session={}, name={}", groupId, sessionId, displayName);
    }

    /** 获取用户在群内的最终显示名（群内身份 > 默认身份 > "用户"） */
    public String resolveDisplayName(String groupId, String sessionId) {
        String groupName = getGroupDisplayName(groupId, sessionId);
        if (groupName != null) return groupName;
        return findBySessionId(sessionId).map(UserProfile::getDisplayName).orElse("用户");
    }
}
