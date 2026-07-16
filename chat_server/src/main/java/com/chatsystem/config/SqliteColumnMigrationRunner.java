package com.chatsystem.config;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.core.annotation.Order;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

import java.util.List;
import java.util.Map;

/**
 * SQLite 幂等列迁移 —— 避免 migration.sql 里 ALTER 在列已存在时刷 duplicate column 堆栈。
 *
 * <p>CREATE TABLE IF NOT EXISTS 不会给旧表补列，因此仍需运行时检测。
 */
@Component
@Order(1)
public class SqliteColumnMigrationRunner implements ApplicationRunner {

    private static final Logger log = LoggerFactory.getLogger(SqliteColumnMigrationRunner.class);

    private final JdbcTemplate jdbcTemplate;

    public SqliteColumnMigrationRunner(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    @Override
    public void run(ApplicationArguments args) {
        ensureColumn("groups", "chat_type", "TEXT NOT NULL DEFAULT 'group'");
        migrateFreeChatToPrivate();
    }

    private void ensureColumn(String table, String column, String columnDef) {
        if (columnExists(table, column)) {
            log.info("列已存在，跳过迁移: {}.{}", table, column);
            return;
        }
        String sql = "ALTER TABLE " + table + " ADD COLUMN " + column + " " + columnDef;
        log.info("为旧库补列: {}", sql);
        jdbcTemplate.execute(sql);
        log.info("补列完成: {}.{}", table, column);
    }

    private boolean columnExists(String table, String column) {
        List<Map<String, Object>> cols = jdbcTemplate.queryForList(
                "PRAGMA table_info(" + table + ")");
        for (Map<String, Object> col : cols) {
            Object name = col.get("name");
            if (name != null && column.equalsIgnoreCase(name.toString())) {
                return true;
            }
        }
        return false;
    }

    /**
     * 兼容：历史「自由对话」且仅 1 个成员的会话标为 private。
     */
    private void migrateFreeChatToPrivate() {
        if (!columnExists("groups", "chat_type")) {
            return;
        }
        try {
            int updated = jdbcTemplate.update(
                    "UPDATE groups SET chat_type = 'private' "
                            + "WHERE topic = '自由对话' AND chat_type = 'group' "
                            + "AND (SELECT COUNT(*) FROM group_members gm WHERE gm.group_id = groups.group_id) = 1");
            if (updated > 0) {
                log.info("已将 {} 条「自由对话」会话迁移为 chat_type=private", updated);
            }
        } catch (Exception e) {
            log.warn("自由对话 → private 迁移跳过: {}", e.getMessage());
        }
    }
}
