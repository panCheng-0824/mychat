package com.chatsystem.model;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * TTS 克隆音色 —— 对应 tts_voices 表
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class TtsVoice {

    private Long id;
    private Long modelConfigId;
    /** 音色名称（用作 Speaker 绑定值） */
    private String name;
    /** 参考音频 MinIO 公开 URL */
    private String refAudioUrl;
    /** 参考音频逐字稿 */
    private String refText;
    private String createdAt;
}
