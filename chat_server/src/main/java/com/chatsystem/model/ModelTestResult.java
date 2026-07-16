package com.chatsystem.model;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 模型测试结果：包含连通性、可用性输出和耗时信息。
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class ModelTestResult {

    /** 是否连通成功 */
    private boolean success;
    /** 请求耗时（毫秒） */
    private long latencyMs;
    /** 结果描述（成功或失败原因） */
    private String message;
    /** HTTP 状态码（失败时有值） */
    private Integer httpStatus;
    /** 文本类输出：问答回答、ASR 转写文本等 */
    private String outputText;
    /** 二进制输出的 MIME 类型，如 audio/mpeg */
    private String outputContentType;
    /** 二进制输出的 Base64，如 TTS 生成的音频 */
    private String outputBase64;

    public ModelTestResult(boolean success, long latencyMs, String message, Integer httpStatus) {
        this.success = success;
        this.latencyMs = latencyMs;
        this.message = message;
        this.httpStatus = httpStatus;
    }
}
