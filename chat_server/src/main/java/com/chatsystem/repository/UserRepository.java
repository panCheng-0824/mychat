package com.chatsystem.repository;

import com.chatsystem.model.User;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;

import java.util.Optional;

/** 用户账号数据访问 */
@Repository
public class UserRepository {
    private static final Logger log = LoggerFactory.getLogger(UserRepository.class);
    private final JdbcTemplate jdbc;

    public UserRepository(JdbcTemplate jdbc) { this.jdbc = jdbc; }

    private final RowMapper<User> mapper = (rs, rowNum) -> {
        User u = new User();
        u.setId(rs.getLong("id"));
        u.setUsername(rs.getString("username"));
        u.setPasswordHash(rs.getString("password_hash"));
        u.setToken(rs.getString("token"));
        u.setCreatedAt(rs.getString("created_at"));
        return u;
    };

    public Optional<User> findByUsername(String username) {
        var list = jdbc.query("SELECT * FROM users WHERE username = ?", mapper, username);
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    public Optional<User> findByToken(String token) {
        var list = jdbc.query("SELECT * FROM users WHERE token = ?", mapper, token);
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    public void insert(User user) {
        jdbc.update(
            "INSERT INTO users (username, password_hash, token, created_at) VALUES (?,?,?,?)",
            user.getUsername(), user.getPasswordHash(), user.getToken(), user.getCreatedAt());
        log.info("用户注册成功: {}", user.getUsername());
    }

    public void updateToken(Long id, String token) {
        jdbc.update("UPDATE users SET token = ? WHERE id = ?", token, id);
    }
}
