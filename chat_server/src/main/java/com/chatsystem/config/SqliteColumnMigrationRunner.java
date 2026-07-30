package com.chatsystem.config;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.core.annotation.Order;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

import javax.sql.DataSource;

/**
 * 历史 SQLite 列迁移（仅 SQLite 生效）。
 * PostgreSQL 建表已由 {@code db/postgres/schema.sql} 完整覆盖，此处跳过。
 */
@Component
@Order(1)
public class SqliteColumnMigrationRunner implements ApplicationRunner {

    private static final Logger log = LoggerFactory.getLogger(SqliteColumnMigrationRunner.class);

    private final JdbcTemplate jdbcTemplate;
    private final DataSource dataSource;

    public SqliteColumnMigrationRunner(JdbcTemplate jdbcTemplate, DataSource dataSource) {
        this.jdbcTemplate = jdbcTemplate;
        this.dataSource = dataSource;
    }

    @Override
    public void run(ApplicationArguments args) {
        if (!isSqlite()) {
            log.info("当前数据源非 SQLite，跳过 SqliteColumnMigrationRunner");
            return;
        }
        ensureColumn("groups", "chat_type", "TEXT NOT NULL DEFAULT 'group'");
        migrateFreeChatToPrivate();
    }

    private boolean isSqlite() {
        try (var conn = dataSource.getConnection()) {
            String product = conn.getMetaData().getDatabaseProductName();
            return product != null && product.toLowerCase().contains("sqlite");
        } catch (Exception e) {
            return false;
        }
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
        return Boolean.TRUE.equals(jdbcTemplate.query(
                "PRAGMA table_info(" + table + ")",
                rs -> {
                    while (rs.next()) {
                        String name = rs.getString("name");
                        if (column.equalsIgnoreCase(name)) {
                            return true;
                        }
                    }
                    return false;
                }));
    }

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
