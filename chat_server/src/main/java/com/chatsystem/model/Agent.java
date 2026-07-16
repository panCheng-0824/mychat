package com.chatsystem.model;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 角色 POJO —— 对应 SQLite agents 表（架构修正版：7 个新字段）
 *
 * <p>用途：存储 AI 角色和用户自身角色的定义信息。
 * charType='AI' 为 AI 角色，charType='USER' 为用户自身角色。
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class Agent {

    private Long id;
    private String sessionId;
    /** 角色名称，同一 session 下唯一 */
    private String name;
    /** 系统提示词（AI 角色必填，用户角色可选） */
    private String systemPrompt;
    /** 能力标签，逗号分隔 */
    private String tags;

    // ==== 新增字段 ====

    /** 头像（base64 编码或 URL） */
    private String avatar;
    /** 昵称（显示用别称） */
    private String nickname;
    /** 性别：男 / 女 / 其他 */
    private String gender;
    /** 出生日期（ISO date: 2000-01-01） */
    private String birthDate;
    /** 爱好，逗号分隔 */
    private String hobbies;
    /** 性格描述 */
    private String personality;
    /** 角色类型：AI / USER */
    private String charType;

    /** 绑定的 text 模型配置 ID（可为空，空则使用全局默认） */
    private Long modelConfigId;

    /** 绑定的 ASR 模型配置 ID（可为空） */
    private Long asrModelConfigId;

    /** 绑定的 TTS 模型配置 ID（可为空） */
    private Long ttsModelConfigId;

    /** 角色使用的 TTS Speaker（与 tts 模型配置的选项对应） */
    private String ttsSpeaker = "";

    /** Live2D 数字人模型名（Cubism 资源目录，如 Haru） */
    private String live2dModel;

    /** 自由对话数字人引擎：live2d / liteavatar */
    private String avatarEngine = "live2d";

    /** 绑定的数字人角色卡 ID（digital_humans.id，liteavatar 时使用） */
    private String digitalHumanId = "";

    /** 绑定数字人的 LiteAvatar 资源路径（查询时 JOIN digital_humans.avatar_name） */
    private String liteavatarName = "";

    /** 是否为默认用户人设（仅 USER 类型：1=默认） */
    private Integer isDefault;

    /** 创建时间（ISO 8601） */
    private String createdAt;
}
