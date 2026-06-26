package com.chatsystem.model;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 消息 POJO —— 对应 SQLite messages 表
 *
 * <p>用途：存储群聊中每一条消息（用户发言 + AI 角色回复）。
 * 每条消息记录发送者类型、发送者名称、消息内容、@提及目标、所属轮次等信息。
 *
 * <p>查询场景：
 * <ul>
 *   <li>按 group_id + 时间倒序查询最近 K 条消息（上下文窗口）</li>
 *   <li>按 group_id + round 查询特定轮次的所有消息</li>
 * </ul>
 *
 * @author chat_server
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class Message {

    /** 消息主键 ID（数据库自增） */
    private Long id;

    /** 用户会话 ID（UUID 格式），用于多用户数据隔离 */
    private String sessionId;

    /** 所属群聊的业务 ID（UUID 格式），关联 groups.group_id */
    private String groupId;

    /** 发送者类型：USER（真实用户）或 AGENT（AI 角色） */
    private String senderType;

    /** 发送者名称：用户名或角色名（如"物理学教授"） */
    private String senderName;

    /** 消息文本内容 */
    private String content;

    /** @提及的目标角色名（可为 null，表示未 @任何人） */
    private String mentionTarget;

    /** 所属轮次编号（从 1 开始递增，同一轮次内可能有多条消息） */
    private Integer round;

    /** chat_agent 生成的消息唯一 ID，贯穿回答→总结→持久化 */
    private String chatMessageId;

    /** 消息创建时间（ISO 8601 格式，如 2026-06-14T10:30:00+08:00） */
    private String createdAt;
}
