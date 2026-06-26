package com.chatsystem.model;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 模型连通性测试结果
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
}
