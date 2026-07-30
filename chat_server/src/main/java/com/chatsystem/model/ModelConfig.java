package com.chatsystem.model;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 模型配置 POJO —— 对应 model_configs 表
 *
 * <p>存储 LLM 连接信息（Anthropic / OpenAI 兼容），供角色绑定使用。
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class ModelConfig {

    private Long id;
    /** 用户会话 ID，与角色隔离策略一致 */
    private String sessionId;
    /** 配置显示名称 */
    private String name;
    /** 提供商：anthropic / openai */
    private String provider;
    /** 模型 ID */
    private String model;
    /** API Base URL */
    private String baseUrl;
    /** API Key（列表接口不回传明文） */
    private String apiKey;
    /** 是否为默认全局模型（0=否, 1=是），同一 session 下只允许一个默认 */
    private Integer isDefault = 0;
    /** 模型类型：text / embedding / asr / tts，默认 text */
    private String modelType = "text";
    /** TTS Speaker 选项，| 或 ｜ 分隔 */
    private String ttsSpeakerOptions = "";
    /** TTS 默认 Speaker */
    private String ttsSpeaker = "";
    /** TTS 工作模式：clone=语音克隆 / preset=预设音色，默认 clone */
    private String ttsMode = "clone";
    /** TTS 风格指令（preset 模式下传给模型的 instruct 参数） */
    private String ttsInstruct = "";
    /** TTS 语言（preset 模式下的 language 参数），默认 Auto 自动检测 */
    private String ttsLanguage = "Auto";
    /** 创建时间（ISO 8601） */
    private String createdAt;
}
