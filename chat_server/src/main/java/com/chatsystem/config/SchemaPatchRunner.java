package com.chatsystem.config;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;

import javax.sql.DataSource;
import java.sql.Connection;
import java.sql.DatabaseMetaData;
import java.sql.ResultSet;
import java.sql.Statement;

/**
 * 历史 SQLite 增量补丁（仅 SQLite 生效）。
 * PostgreSQL 使用完整 {@code db/postgres/schema.sql}，此处跳过 PRAGMA/IFNULL 逻辑。
 */
@Component
@Order(50)
public class SchemaPatchRunner implements ApplicationRunner {

    private static final Logger log = LoggerFactory.getLogger(SchemaPatchRunner.class);

    private final DataSource dataSource;

    public SchemaPatchRunner(DataSource dataSource) {
        this.dataSource = dataSource;
    }

    @Override
    public void run(ApplicationArguments args) {
        try (Connection conn = dataSource.getConnection()) {
            DatabaseMetaData meta = conn.getMetaData();
            String product = meta.getDatabaseProductName();
            if (product == null || !product.toLowerCase().contains("sqlite")) {
                log.info("当前数据源为 {}，跳过 SchemaPatchRunner", product);
                return;
            }
            try (Statement stmt = conn.createStatement()) {
                ensureColumn(stmt, "groups", "chat_type",
                        "ALTER TABLE groups ADD COLUMN chat_type TEXT NOT NULL DEFAULT 'group'");

                int updated = stmt.executeUpdate(
                        "UPDATE groups SET chat_type = 'private' "
                                + "WHERE topic = '自由对话' "
                                + "AND IFNULL(chat_type, 'group') = 'group' "
                                + "AND (SELECT COUNT(*) FROM group_members gm WHERE gm.group_id = groups.group_id) = 1"
                );
                if (updated > 0) {
                    log.info("SchemaPatch: 已将 {} 个自由对话会话标记为 private", updated);
                }
            }
        } catch (Exception e) {
            log.error("SchemaPatch 执行失败（不影响主启动，请检查库结构）: {}", e.getMessage(), e);
        }
    }

    private void ensureColumn(Statement stmt, String table, String column, String alterSql) throws Exception {
        if (columnExists(stmt, table, column)) {
            log.debug("SchemaPatch: {}.{} 已存在，跳过 ALTER", table, column);
            return;
        }
        log.info("SchemaPatch: 为 {}.{} 执行增量 ALTER", table, column);
        stmt.execute(alterSql);
        log.info("SchemaPatch: {}.{} 添加完成", table, column);
    }

    private boolean columnExists(Statement stmt, String table, String column) throws Exception {
        try (ResultSet rs = stmt.executeQuery("PRAGMA table_info(" + table + ")")) {
            while (rs.next()) {
                String name = rs.getString("name");
                if (column.equalsIgnoreCase(name)) {
                    return true;
                }
            }
        }
        return false;
    }
}
