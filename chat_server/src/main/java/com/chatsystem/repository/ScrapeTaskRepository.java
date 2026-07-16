package com.chatsystem.repository;

import com.chatsystem.model.ScrapeTaskRecord;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Optional;

@Repository
public class ScrapeTaskRepository {

    private static final Logger log = LoggerFactory.getLogger(ScrapeTaskRepository.class);

    private final JdbcTemplate jdbc;

    private static final RowMapper<ScrapeTaskRecord> MAPPER = (rs, rowNum) -> {
        ScrapeTaskRecord row = new ScrapeTaskRecord();
        row.setId(rs.getString("id"));
        row.setUsername(rs.getString("username"));
        row.setName(rs.getString("name"));
        row.setTab(rs.getString("tab"));
        row.setConfigJson(rs.getString("config_json"));
        row.setCreatedAt(rs.getString("created_at"));
        row.setUpdatedAt(rs.getString("updated_at"));
        return row;
    };

    public ScrapeTaskRepository(JdbcTemplate jdbcTemplate) {
        this.jdbc = jdbcTemplate;
    }

    public List<ScrapeTaskRecord> findByUsername(String username) {
        return jdbc.query(
                "SELECT * FROM scrape_tasks WHERE username = ? ORDER BY updated_at DESC",
                MAPPER,
                username
        );
    }

    public Optional<ScrapeTaskRecord> findByIdAndUsername(String id, String username) {
        List<ScrapeTaskRecord> list = jdbc.query(
                "SELECT * FROM scrape_tasks WHERE id = ? AND username = ?",
                MAPPER,
                id,
                username
        );
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    public Optional<ScrapeTaskRecord> findById(String id) {
        List<ScrapeTaskRecord> list = jdbc.query(
                "SELECT * FROM scrape_tasks WHERE id = ?",
                MAPPER,
                id
        );
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    public void insert(ScrapeTaskRecord row) {
        jdbc.update(
                "INSERT INTO scrape_tasks (id, username, name, tab, config_json, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                row.getId(),
                row.getUsername(),
                row.getName(),
                row.getTab(),
                row.getConfigJson(),
                row.getCreatedAt(),
                row.getUpdatedAt()
        );
        log.info("抓取任务已创建: id={}, user={}, name={}", row.getId(), row.getUsername(), row.getName());
    }

    public int update(ScrapeTaskRecord row) {
        int rows = jdbc.update(
                "UPDATE scrape_tasks SET name = ?, tab = ?, config_json = ?, updated_at = ? WHERE id = ? AND username = ?",
                row.getName(),
                row.getTab(),
                row.getConfigJson(),
                row.getUpdatedAt(),
                row.getId(),
                row.getUsername()
        );
        log.info("抓取任务已更新: id={}, user={}, rows={}", row.getId(), row.getUsername(), rows);
        return rows;
    }

    public int deleteByIdAndUsername(String id, String username) {
        int rows = jdbc.update("DELETE FROM scrape_tasks WHERE id = ? AND username = ?", id, username);
        log.info("抓取任务已删除: id={}, user={}, rows={}", id, username, rows);
        return rows;
    }
}
