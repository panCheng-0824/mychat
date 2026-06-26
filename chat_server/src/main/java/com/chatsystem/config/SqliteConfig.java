package com.chatsystem.config;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.transaction.PlatformTransactionManager;
import org.sqlite.SQLiteConfig;
import org.sqlite.SQLiteDataSource;

import javax.sql.DataSource;

/**
 * SQLite 数据源配置
 *
 * <p>职责：
 * <ul>
 *   <li>基于 application.yml 中的 spring.datasource.url 创建 SQLite DataSource Bean</li>
 *   <li>配置 WAL 模式提升并发读写性能</li>
 *   <li>开启外键约束保证数据完整性</li>
 * </ul>
 *
 * <p>数据库文件路径：由 application.yml 的 spring.datasource.url 指定，
 * 默认为 jdbc:sqlite:./data/chat_server.db，Docker 下挂载到 /data 目录。
 *
 * @author chat_server
 */
@Configuration
public class SqliteConfig {

    private static final Logger log = LoggerFactory.getLogger(SqliteConfig.class);

    @Value("${spring.datasource.url}")
    private String dbUrl;

    @Value("${spring.datasource.driver-class-name}")
    private String driverClassName;

    /**
     * 创建 SQLite DataSource Bean
     *
     * <p>对 SQLite 进行三项关键配置：
     * <ol>
     *   <li>WAL 模式 —— 允许读写并发，避免写操作阻塞读操作</li>
     *   <li>busy_timeout=5000ms —— 写入锁等待超时，避免高并发下立即报 SQLITE_BUSY</li>
     *   <li>foreign_keys=ON —— 开启外键约束，保证 group_members 等关联表的数据完整性</li>
     * </ol>
     *
     * @return 配置好的 SQLite DataSource
     */
    @Bean
    public DataSource dataSource() {
        log.info("初始化 SQLite 数据源...");
        log.info("  数据库文件路径: {}", dbUrl);

        // 使用 SQLite 专用配置对象，支持 WAL、超时等参数
        SQLiteConfig config = new SQLiteConfig();
        // 启用 WAL (Write-Ahead Logging) 模式：写操作不阻塞读操作，适合并发场景
        config.setJournalMode(SQLiteConfig.JournalMode.WAL);
        // 锁等待超时 5 秒：高并发时等待而非直接抛异常
        config.setBusyTimeout(5000);
        // 显式启用外键约束（SQLite 默认关闭）
        config.enforceForeignKeys(true);

        SQLiteDataSource dataSource = new SQLiteDataSource(config);
        dataSource.setUrl(dbUrl);

        log.info("SQLite 数据源初始化完成 (WAL模式, busy_timeout=5000ms, foreign_keys=ON)");
        return dataSource;
    }

    /**
     * 配置事务管理器
     *
     * <p>SQLite 支持 SERIALIZABLE 隔离级别。Spring JDBC 的事务管理基于此 DataSource，
     * 当使用 @Transactional 注解时会自动开启/提交/回滚事务。
     *
     * @param dataSource SQLite 数据源
     * @return 事务管理器
     */
    @Bean
    public PlatformTransactionManager transactionManager(DataSource dataSource) {
        log.info("配置 SQLite 事务管理器...");
        return new DataSourceTransactionManager(dataSource);
    }
}
