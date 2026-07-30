package com.chatsystem.model;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 模型配置对外展示 DTO —— API Key 脱敏
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class ModelConfigView {

    private Long id;
    private String name;
    private String provider;
    private String model;
    private String baseUrl;
    /** 脱敏后的 Key，如 sk-****abcd */
    private String apiKeyMasked;
    private boolean hasApiKey;
    /** FP17：是否为默认全局模型 */
    private Integer isDefault;
    /** 模型类型：text / embedding / asr / tts */
    private String modelType;
    /** TTS Speaker 选项（| 分隔） */
    private String ttsSpeakerOptions;
    /** TTS 默认 Speaker */
    private String ttsSpeaker;
    /** TTS 工作模式：clone / preset */
    private String ttsMode;
    /** TTS 风格指令（preset 模式） */
    private String ttsInstruct;
    /** TTS 语言（preset 模式） */
    private String ttsLanguage;
    private String createdAt;

    public static ModelConfigView from(ModelConfig config) {
        ModelConfigView view = new ModelConfigView();
        view.setId(config.getId());
        view.setName(config.getName());
        view.setProvider(config.getProvider());
        view.setModel(config.getModel());
        view.setBaseUrl(config.getBaseUrl());
        view.setHasApiKey(config.getApiKey() != null && !config.getApiKey().isBlank());
        view.setApiKeyMasked(maskApiKey(config.getApiKey()));
        view.setIsDefault(config.getIsDefault() != null ? config.getIsDefault() : 0);
        view.setModelType(config.getModelType() != null ? config.getModelType() : "text");
        view.setTtsSpeakerOptions(config.getTtsSpeakerOptions() != null ? config.getTtsSpeakerOptions() : "");
        view.setTtsSpeaker(config.getTtsSpeaker() != null ? config.getTtsSpeaker() : "");
        view.setTtsMode(config.getTtsMode() != null ? config.getTtsMode() : "clone");
        view.setTtsInstruct(config.getTtsInstruct() != null ? config.getTtsInstruct() : "");
        view.setTtsLanguage(config.getTtsLanguage() != null ? config.getTtsLanguage() : "Auto");
        view.setCreatedAt(config.getCreatedAt());
        return view;
    }

    /** API Key 脱敏：保留前 3 位 + 后 4 位 */
    static String maskApiKey(String key) {
        if (key == null || key.isBlank()) {
            return "";
        }
        if (key.length() <= 8) {
            return "****";
        }
        return key.substring(0, Math.min(3, key.length())) + "****" + key.substring(key.length() - 4);
    }
}
