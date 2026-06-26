package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.model.MemoryTenantConfig;
import com.chatsystem.service.MemoryConfigService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

/**
 * Memory 配置 REST API
 *
 * <p>为 Memory Agent Platform 的每个租户（group_id）维护 Memory 配置，
 * 包括存储层（Neo4j + Milvus）、LLM Task 参数、Ingest / Search / Rerank / Expiry 策略等。
 *
 * <p>端点列表：
 * <ul>
 *   <li>POST   /api/memory/tenants            —— 创建租户配置</li>
 *   <li>GET    /api/memory/tenants            —— 列表</li>
 *   <li>GET    /api/memory/tenants/{tenant_id} —— 获取租户完整配置（chat_bot_agent 拉取用）</li>
 *   <li>PUT    /api/memory/tenants/{tenant_id} —— 更新配置</li>
 *   <li>DELETE /api/memory/tenants/{tenant_id} —— 软删除</li>
 * </ul>
 */
@RestController
@RequestMapping("/api/memory/tenants")
public class MemoryConfigController {

    private static final Logger log = LoggerFactory.getLogger(MemoryConfigController.class);
    private final MemoryConfigService memoryConfigService;

    public MemoryConfigController(MemoryConfigService memoryConfigService) {
        this.memoryConfigService = memoryConfigService;
    }

    /**
     * 创建租户配置
     *
     * <p>请求体示例：
     * <pre>
     * { "tenant_id": "group-001", "tenant_name": "测试群", "config_json": "{...}" }
     * </pre>
     * config_json 未传时自动填充默认配置。
     */
    @PostMapping
    public ApiResponse<MemoryTenantConfig> create(@RequestBody Map<String, Object> body) {
        log.info("POST /api/memory/tenants - 创建租户配置");

        MemoryTenantConfig config = new MemoryTenantConfig();
        config.setTenantId(getString(body, "tenant_id"));
        config.setTenantName(getString(body, "tenant_name"));
        config.setConfigJson(getConfigJsonString(body, "config_json"));

        MemoryTenantConfig created = memoryConfigService.create(config);
        return ApiResponse.success("Memory 租户配置创建成功", created);
    }

    /**
     * 列表查询
     *
     * @param status 可选，按状态过滤（如 ?status=active）
     */
    @GetMapping
    public ApiResponse<List<MemoryTenantConfig>> list(
            @RequestParam(value = "status", required = false) String status) {
        log.info("GET /api/memory/tenants - status={}", status);
        return ApiResponse.success(memoryConfigService.listAll(status));
    }

    /**
     * 获取租户完整配置（chat_bot_agent 启动时调用）
     *
     * @param tenantId 租户唯一标识（对应 group_id）
     * @return 包含全部配置的 MemoryTenantConfig 对象
     */
    @GetMapping("/{tenant_id}")
    public ApiResponse<MemoryTenantConfig> getByTenantId(@PathVariable("tenant_id") String tenantId) {
        log.info("GET /api/memory/tenants/{} - 获取租户配置", tenantId);
        MemoryTenantConfig config = memoryConfigService.getByTenantId(tenantId);
        return ApiResponse.success(config);
    }

    /**
     * 更新租户配置
     */
    @PutMapping("/{tenant_id}")
    public ApiResponse<MemoryTenantConfig> update(
            @PathVariable("tenant_id") String tenantId,
            @RequestBody Map<String, Object> body) {
        log.info("PUT /api/memory/tenants/{} - 更新租户配置", tenantId);

        MemoryTenantConfig config = new MemoryTenantConfig();
        config.setTenantName(getString(body, "tenant_name"));
        config.setConfigJson(getConfigJsonString(body, "config_json"));

        MemoryTenantConfig updated = memoryConfigService.update(tenantId, config);
        return ApiResponse.success("Memory 租户配置更新成功", updated);
    }

    /**
     * 软删除租户配置（status 置为 "deleted"，数据保留）
     */
    @DeleteMapping("/{tenant_id}")
    public ApiResponse<Void> delete(@PathVariable("tenant_id") String tenantId) {
        log.info("DELETE /api/memory/tenants/{} - 软删除租户配置", tenantId);
        memoryConfigService.delete(tenantId);
        return ApiResponse.success("Memory 租户配置已软删除", null);
    }

    /**
     * 解析配置 —— 展开模型引用为完整可用配置。
     *
     * <p>config_json 中 tasks 只存模型 ID，本端点从 model_configs 表补充
     * api_key / base_url 等敏感信息，chat_bot_agent 拿到后可直接创建 LLM 客户端。
     */
    @GetMapping("/{tenant_id}/resolved")
    public ApiResponse<Map<String, Object>> resolved(@PathVariable("tenant_id") String tenantId) {
        log.info("GET /api/memory/tenants/{}/resolved - 解析配置", tenantId);
        return ApiResponse.success(memoryConfigService.resolveConfig(tenantId));
    }

    // ---- 辅助方法 ----

    private String getString(Map<String, Object> map, String key) {
        Object value = map.get(key);
        return value != null ? value.toString() : null;
    }

    /**
     * 从请求体中提取 config_json。
     * 前端可能传 JSON 对象（Jackson 解析为 Map/List）或 JSON 字符串，统一转为字符串存储。
     */
    private String getConfigJsonString(Map<String, Object> body, String key) {
        Object value = body.get(key);
        if (value == null) {
            return null;
        }
        if (value instanceof String s) {
            return s;
        }
        // value 是 Jackson 解析出的 Map/List，用 toString 不够精确，直接用 Jackson 序列化
        try {
            return new com.fasterxml.jackson.databind.ObjectMapper().writeValueAsString(value);
        } catch (Exception e) {
            log.error("解析 config_json 失败, key={}, value={}", key, value, e);
            return null;
        }
    }
}
