package com.chatsystem;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.context.annotation.Bean;
import org.springframework.core.io.ClassPathResource;
import org.springframework.jdbc.datasource.init.DataSourceInitializer;
import org.springframework.jdbc.datasource.init.ResourceDatabasePopulator;
import org.springframework.scheduling.annotation.EnableAsync;

import javax.sql.DataSource;

/**
 * Spring Boot 启动类 —— 智能聊天群业务层服务
 *
 * <p>职责：
 * <ul>
 *   <li>启动 Spring Boot 内嵌 Tomcat（端口 8080）</li>
 *   <li>启动时自动执行 schema.sql 建表脚本，初始化五张业务表</li>
 *   <li>启用 @Async 异步执行（FP11 L3 全局综述异步生成）</li>
 *   <li>提供 REST API + SSE 推送服务给前端 chat_web</li>
 * </ul>
 *
 * <p>五张核心表：
 * <ul>
 *   <li>messages —— 消息记录</li>
 *   <li>agents —— 角色定义</li>
 *   <li>groups —— 群聊定义</li>
 *   <li>group_members —— 群聊-角色成员关系</li>
 *   <li>summaries —— 摘要（L1/L2/L3）</li>
 * </ul>
 *
 * @author chat_server
 */
@SpringBootApplication
@EnableAsync  // FP11：启用异步执行，支持 L3 全局综述的非阻塞生成
public class Application {

    private static final Logger log = LoggerFactory.getLogger(Application.class);

    public static void main(String[] args) {
        log.info("========================================");
        log.info("  chat_server 业务层服务启动中...");
        log.info("  端口: 8080");
        log.info("  数据库: SQLite (jdbc:sqlite)");
        log.info("========================================");
        SpringApplication.run(Application.class, args);
        log.info("chat_server 启动完成！");
    }

    /**
     * 配置 DataSourceInitializer Bean，在 Spring 容器初始化数据源后自动执行建表脚本。
     *
     * <p>执行时机：DataSource 初始化完成后，其他 Bean 初始化之前。
     * <p>设计意图：不使用 spring.sql.init 自动配置，而是显式声明 Bean，
     * 以便更精确地控制建表顺序和异常处理。
     *
     * @param dataSource SQLite 数据源（由 SqliteConfig 注入）
     * @return 配置了 schema.sql 执行器的 DataSourceInitializer
     */
    @Bean
    public DataSourceInitializer dataSourceInitializer(DataSource dataSource) {
        log.info("开始初始化数据库表结构（执行 schema.sql）...");
        DataSourceInitializer initializer = new DataSourceInitializer();
        initializer.setDataSource(dataSource);

        ResourceDatabasePopulator populator = new ResourceDatabasePopulator();
        // 从 classpath 加载 schema.sql 建表脚本
        populator.addScript(new ClassPathResource("schema.sql"));
        // 建表脚本中使用了 CREATE TABLE IF NOT EXISTS，重复执行不会报错
        initializer.setDatabasePopulator(populator);
        // 建表失败则停止启动，避免在不完整的数据库上运行
        initializer.setEnabled(true);

        log.info("DataSourceInitializer 配置完成，将在数据源初始化后执行 schema.sql");
        return initializer;
    }

    /**
     * 增量迁移初始化器 —— 为已有数据库补全新增字段。
     *
     * <p>CREATE TABLE IF NOT EXISTS 不会修改已存在的旧表结构，
     * 因此需要通过 ALTER TABLE 为旧库添加新列。字段已存在时会报错，
     * 设置 continueOnError=true 跳过，不影响启动。
     */
    @Bean
    public DataSourceInitializer migrationInitializer(DataSource dataSource) {
        log.info("开始配置数据库增量迁移（执行 migration.sql）...");
        DataSourceInitializer initializer = new DataSourceInitializer();
        initializer.setDataSource(dataSource);

        ResourceDatabasePopulator populator = new ResourceDatabasePopulator();
        populator.addScript(new ClassPathResource("migration.sql"));
        populator.setContinueOnError(true);
        initializer.setDatabasePopulator(populator);
        initializer.setEnabled(true);

        log.info("MigrationInitializer 配置完成，将在 schema.sql 之后执行 migration.sql");
        return initializer;
    }
}
