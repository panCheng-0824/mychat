package com.chatsystem.repository;

import com.chatsystem.model.MemoryTenantConfig;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Repository;

import java.sql.PreparedStatement;
import java.sql.Statement;
import java.util.List;
import java.util.Optional;

/**
 * Memory 租户配置数据访问层
 *
 * <p>使用 JdbcTemplate 操作 SQLite，与项目中其他 Repository 风格一致。
 * 表结构在 schema.sql 中定义，Spring 启动时由 DataSourceInitializer 自动建表。
 */
@Repository
public class MemoryConfigRepository {

    private static final Logger log = LoggerFactory.getLogger(MemoryConfigRepository.class);
    private final JdbcTemplate jdbcTemplate;

    public MemoryConfigRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    private static final RowMapper<MemoryTenantConfig> ROW_MAPPER = (rs, rowNum) -> {
        MemoryTenantConfig c = new MemoryTenantConfig();
        c.setId(rs.getLong("id"));
        c.setTenantId(rs.getString("tenant_id"));
        c.setTenantName(rs.getString("tenant_name"));
        c.setConfigJson(rs.getString("config_json"));
        c.setStatus(rs.getString("status"));
        c.setCreatedAt(rs.getString("created_at"));
        c.setUpdatedAt(rs.getString("updated_at"));
        return c;
    };

    /**
     * 插入新租户配置，自动回填自增主键 id
     */
    public int insert(MemoryTenantConfig config) {
        String sql = "INSERT INTO memory_tenant_configs (tenant_id, tenant_name, config_json, status, created_at, updated_at) "
                + "VALUES (?, ?, ?, ?, ?, ?)";
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(connection -> {
            PreparedStatement ps = connection.prepareStatement(sql, Statement.RETURN_GENERATED_KEYS);
            ps.setString(1, config.getTenantId());
            ps.setString(2, config.getTenantName() != null ? config.getTenantName() : "");
            ps.setString(3, config.getConfigJson() != null ? config.getConfigJson() : "{}");
            ps.setString(4, config.getStatus() != null ? config.getStatus() : "active");
            ps.setString(5, config.getCreatedAt());
            ps.setString(6, config.getUpdatedAt());
            return ps;
        }, keyHolder);
        if (keyHolder.getKey() != null) {
            config.setId(keyHolder.getKey().longValue());
        }
        log.debug("Memory 租户配置插入成功: id={}, tenantId={}", config.getId(), config.getTenantId());
        return 1;
    }

    /**
     * 按 tenant_id 查询（tenant_id 为唯一约束，最多返回一条）
     */
    public Optional<MemoryTenantConfig> findByTenantId(String tenantId) {
        List<MemoryTenantConfig> list = jdbcTemplate.query(
                "SELECT * FROM memory_tenant_configs WHERE tenant_id = ?", ROW_MAPPER, tenantId);
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    /**
     * 按主键 id 查询
     */
    public Optional<MemoryTenantConfig> findById(Long id) {
        List<MemoryTenantConfig> list = jdbcTemplate.query(
                "SELECT * FROM memory_tenant_configs WHERE id = ?", ROW_MAPPER, id);
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    /**
     * 列表查询，可选按 status 过滤（null 表示查全部，但不包括 deleted）
     */
    public List<MemoryTenantConfig> findAll(String statusFilter) {
        if (statusFilter != null && !statusFilter.isBlank()) {
            return jdbcTemplate.query(
                    "SELECT * FROM memory_tenant_configs WHERE status = ? ORDER BY created_at DESC",
                    ROW_MAPPER, statusFilter);
        }
        // 不传 status 时默认排除已软删除的记录
        return jdbcTemplate.query(
                "SELECT * FROM memory_tenant_configs WHERE status != 'deleted' ORDER BY created_at DESC",
                ROW_MAPPER);
    }

    /**
     * 全量更新 config_json、tenant_name 及 updated_at
     */
    public int update(MemoryTenantConfig config) {
        String sql = "UPDATE memory_tenant_configs SET tenant_name = ?, config_json = ?, updated_at = ? WHERE tenant_id = ?";
        int rows = jdbcTemplate.update(sql,
                config.getTenantName(),
                config.getConfigJson(),
                config.getUpdatedAt(),
                config.getTenantId());
        if (rows > 0) {
            log.debug("Memory 租户配置更新成功: tenantId={}", config.getTenantId());
        }
        return rows;
    }

    /**
     * 软删除：将 status 置为 "deleted" 并更新 updated_at
     */
    public int softDelete(String tenantId, String updatedAt) {
        String sql = "UPDATE memory_tenant_configs SET status = 'deleted', updated_at = ? WHERE tenant_id = ?";
        int rows = jdbcTemplate.update(sql, updatedAt, tenantId);
        if (rows > 0) {
            log.info("Memory 租户配置软删除成功: tenantId={}", tenantId);
        }
        return rows;
    }
}
