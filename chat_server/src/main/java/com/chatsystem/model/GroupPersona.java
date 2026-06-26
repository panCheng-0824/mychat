package com.chatsystem.model;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 群内用户人设面具 POJO —— 对应 SQLite group_personas 表
 *
 * <p>用户在某群内可创建多个人设面具，切换使用不同身份发言。
 * isActive=1 的为当前激活使用的人设。
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class GroupPersona {

    private Long id;
    /** 群聊 ID */
    private String groupId;
    /** 用户会话 ID */
    private String sessionId;
    /** 关联角色 ID（可选） */
    private Long agentId;
    /** 头像 */
    private String avatar;
    /** 人设昵称 */
    private String nickname;
    /** 性格简述 */
    private String personality;
    /** 是否当前激活 */
    private Integer isActive;
    /** 创建时间 */
    private String createdAt;
}
