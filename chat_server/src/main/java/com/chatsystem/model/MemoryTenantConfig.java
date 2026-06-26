package com.chatsystem.model;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * Memory 租户配置 POJO —— 对应 memory_tenant_configs 表
 *
 * <p>每个租户（group_id）对应一条 Memory 配置记录，包含存储层、LLM Task、
 * Prompt、Ingest、Search、Rerank、Expiry、Injection、GrepRag 等全部配置，
 * 通过 configJson 字段以 JSON 格式统一存储，避免为每个参数单独建列。
 *
 * <p>chat_bot_agent 启动时通过 GET /api/memory/tenants/{tenant_id} 拉取完整配置。
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class MemoryTenantConfig {

    private Long id;
    /** 租户唯一标识 = group_id */
    private String tenantId;
    /** 租户名称，便于运维识别 */
    private String tenantName;
    /** 完整配置 JSON（存储层/LLM/Prompt/Ingest 等全部配置） */
    private String configJson;
    /** 状态：active / inactive / deleted */
    private String status;
    /** 创建时间（ISO 8601） */
    private String createdAt;
    /** 更新时间（ISO 8601） */
    private String updatedAt;
}
