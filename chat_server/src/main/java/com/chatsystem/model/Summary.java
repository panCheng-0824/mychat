package com.chatsystem.model;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 摘要 POJO —— 对应 SQLite summaries 表
 *
 * <p>用途：存储三级摘要数据，作为上下文组装时的长期记忆注入 prompt。
 *
 * <p>摘要级别说明：
 * <ul>
 *   <li>Level 1（轮次笔记）：每轮讨论结束后生成的即时笔记</li>
 *   <li>Level 2（话题摘要）：当话题切换时，将多个 L1 合并为话题级摘要</li>
 *   <li>Level 3（全局综述）：整个群聊对话的全局总结</li>
 * </ul>
 *
 * <p>round_range 格式示例：
 * <ul>
 *   <li>"3"：仅覆盖第 3 轮</li>
 *   <li>"3-7"：覆盖第 3 轮到第 7 轮</li>
 * </ul>
 *
 * @author chat_server
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class Summary {

    /** 摘要主键 ID（数据库自增） */
    private Long id;

    /** 所属群聊的业务 ID（UUID 格式） */
    private String groupId;

    /** 摘要级别：1=轮次笔记(L1), 2=话题摘要(L2), 3=全局综述(L3) */
    private Integer level;

    /** 话题标签（如"量子隧穿"、"波粒二象性"） */
    private String topic;

    /** 覆盖的轮次范围（如"3-7" 表示第 3 轮到第 7 轮） */
    private String roundRange;

    /** 结构化摘要内容（JSON 格式字符串，包含关键点、开放问题等字段） */
    private String summaryJson;

    /** 关联的 chat_agent 消息 ID（chat_message_id，贯穿回答→总结→持久化） */
    private String chatMessageId;

    /** 绑定的发言人名称（L1 级别专用，L2/L3 为空） */
    private String agentName;

    /** 摘要创建时间（ISO 8601 格式） */
    private String createdAt;
}
