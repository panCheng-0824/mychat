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
 *   <li>启动时执行 PostgreSQL 建表脚本 {@code db/postgres/schema.sql}</li>
 *   <li>启用 @Async 异步执行（FP11 L3 全局综述异步生成）</li>
 *   <li>提供 REST API + SSE 推送服务给前端 chat_web</li>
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
        log.info("  数据库: PostgreSQL");
        log.info("========================================");
        SpringApplication.run(Application.class, args);
        log.info("chat_server 启动完成！");
    }

    /**
     * 启动时幂等执行 PostgreSQL 建表脚本（CREATE IF NOT EXISTS + COMMENT）。
     * 业务数据请使用 {@code db/postgres/data_sync.sql} 单独导入，不在此执行。
     */
    @Bean
    public DataSourceInitializer dataSourceInitializer(DataSource dataSource) {
        log.info("开始初始化数据库表结构（执行 db/postgres/schema.sql）...");
        DataSourceInitializer initializer = new DataSourceInitializer();
        initializer.setDataSource(dataSource);

        ResourceDatabasePopulator populator = new ResourceDatabasePopulator();
        populator.addScript(new ClassPathResource("db/postgres/schema.sql"));
        populator.setContinueOnError(false);
        initializer.setDatabasePopulator(populator);
        initializer.setEnabled(true);

        log.info("DataSourceInitializer 配置完成");
        return initializer;
    }
}
