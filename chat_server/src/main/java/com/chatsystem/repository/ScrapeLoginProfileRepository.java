package com.chatsystem.repository;

import com.chatsystem.model.ScrapeLoginProfileRecord;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Optional;

@Repository
public class ScrapeLoginProfileRepository {

    private static final Logger log = LoggerFactory.getLogger(ScrapeLoginProfileRepository.class);

    private final JdbcTemplate jdbc;

    private static final RowMapper<ScrapeLoginProfileRecord> MAPPER = (rs, rowNum) -> {
        ScrapeLoginProfileRecord row = new ScrapeLoginProfileRecord();
        row.setId(rs.getString("id"));
        row.setUsername(rs.getString("username"));
        row.setSiteName(rs.getString("site_name"));
        row.setLoginUrl(rs.getString("login_url"));
        row.setConfigJson(rs.getString("config_json"));
        row.setAuthUpdatedAt(rs.getLong("auth_updated_at"));
        row.setRefreshIntervalHours(rs.getInt("refresh_interval_hours"));
        row.setCreatedAt(rs.getString("created_at"));
        row.setUpdatedAt(rs.getString("updated_at"));
        return row;
    };

    public ScrapeLoginProfileRepository(JdbcTemplate jdbcTemplate) {
        this.jdbc = jdbcTemplate;
    }

    public List<ScrapeLoginProfileRecord> findByUsername(String username) {
        return jdbc.query(
                "SELECT * FROM scrape_login_profiles WHERE username = ? ORDER BY updated_at DESC",
                MAPPER,
                username
        );
    }

    public Optional<ScrapeLoginProfileRecord> findByIdAndUsername(String id, String username) {
        List<ScrapeLoginProfileRecord> list = jdbc.query(
                "SELECT * FROM scrape_login_profiles WHERE id = ? AND username = ?",
                MAPPER,
                id,
                username
        );
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    public Optional<ScrapeLoginProfileRecord> findById(String id) {
        List<ScrapeLoginProfileRecord> list = jdbc.query(
                "SELECT * FROM scrape_login_profiles WHERE id = ?",
                MAPPER,
                id
        );
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    public void insert(ScrapeLoginProfileRecord row) {
        jdbc.update(
                """
                INSERT INTO scrape_login_profiles
                (id, username, site_name, login_url, config_json, auth_updated_at, refresh_interval_hours, created_at, updated_at)
                VALUES (?,?,?,?,?,?,?,?,?)
                """,
                row.getId(),
                row.getUsername(),
                row.getSiteName(),
                row.getLoginUrl(),
                row.getConfigJson(),
                row.getAuthUpdatedAt(),
                row.getRefreshIntervalHours(),
                row.getCreatedAt(),
                row.getUpdatedAt()
        );
        log.info("登录配置已创建: id={}, user={}, site={}", row.getId(), row.getUsername(), row.getSiteName());
    }

    public int update(ScrapeLoginProfileRecord row) {
        int rows = jdbc.update(
                """
                UPDATE scrape_login_profiles
                SET site_name = ?, login_url = ?, config_json = ?, auth_updated_at = ?,
                    refresh_interval_hours = ?, updated_at = ?
                WHERE id = ? AND username = ?
                """,
                row.getSiteName(),
                row.getLoginUrl(),
                row.getConfigJson(),
                row.getAuthUpdatedAt(),
                row.getRefreshIntervalHours(),
                row.getUpdatedAt(),
                row.getId(),
                row.getUsername()
        );
        log.info("登录配置已更新: id={}, user={}, rows={}", row.getId(), row.getUsername(), rows);
        return rows;
    }

    public int deleteByIdAndUsername(String id, String username) {
        int rows = jdbc.update("DELETE FROM scrape_login_profiles WHERE id = ? AND username = ?", id, username);
        log.info("登录配置已删除: id={}, user={}, rows={}", id, username, rows);
        return rows;
    }
}
