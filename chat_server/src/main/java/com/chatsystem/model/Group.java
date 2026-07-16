package com.chatsystem.model;

import com.fasterxml.jackson.annotation.JsonProperty;
import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 群聊 POJO —— 对应 SQLite groups 表
 *
 * <p>用途：存储每个群聊会话的基本信息（群名、主题、场景描述）。
 * 一个群聊包含多个角色成员，角色成员关系通过 group_members 表管理。
 *
 * <p>字段说明：
 * <ul>
 *   <li>id：数据库内部自增主键，不对外暴露</li>
 *   <li>groupId：业务群聊 ID（UUID 格式），对外暴露，全局唯一</li>
 *   <li>sessionId：归属的用户会话</li>
 *   <li>topic：学习/讨论主题</li>
 *   <li>scenario：场景描述，定义讨论背景与氛围（可选）</li>
 * </ul>
 *
 * @author chat_server
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class Group {

    /** 内部主键 ID（数据库自增，不对外暴露） */
    private Long id;

    /** 业务群聊 ID（UUID 格式），对外暴露，全局唯一 */
    private String groupId;

    /** 用户会话 ID（UUID 格式），归属哪个用户 */
    private String sessionId;

    /** 群聊名称（如"量子物理学习小组"） */
    private String name;

    /** 学习/讨论主题（如"量子隧穿效应"） */
    private String topic;

    /** 场景描述（可选），定义讨论背景与氛围 */
    private String scenario;

    /**
     * 会话类型：group（多角色群聊）或 private（一对一私聊）。
     * 业务判断应使用本字段，不要再依赖 topic === "自由对话"。
     */
    @JsonProperty("chat_type")
    private String chatType = "group";

    /** FP17：并行模式下同时发言的角色数上限（默认 3） */
    @JsonProperty("max_parallel_responders")
    private Integer maxParallelResponders = 3;

    /** FP17：角色可见的历史消息条数上限（默认 10） */
    @JsonProperty("history_message_limit")
    private Integer historyMessageLimit = 10;

    /** 群聊创建时间（ISO 8601 格式） */
    private String createdAt;
}
