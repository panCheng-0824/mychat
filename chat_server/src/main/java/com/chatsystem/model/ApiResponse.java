package com.chatsystem.model;

/**
 * 统一 API 响应包装类
 *
 * <p>所有 REST API 端点统一使用此类封装响应数据，确保前端收到的 JSON 格式一致。
 * 无论成功还是失败，响应体都包含三个字段：code（状态码）、message（描述信息）、
 * data（业务数据）。
 *
 * <p>使用示例：
 * <pre>{@code
 * // 成功响应
 * return ApiResponse.success(group);
 * // 响应 JSON: {"code":200, "message":"操作成功", "data":{...}}
 *
 * // 失败响应
 * return ApiResponse.error(400, "角色名称不能为空");
 * // 响应 JSON: {"code":400, "message":"角色名称不能为空", "data":null}
 * }</pre>
 *
 * @param <T> 业务数据的类型
 * @author chat_server
 */
public class ApiResponse<T> {

    /** HTTP 状态码（如 200 成功、400 参数错误、500 服务器错误） */
    private int code;

    /** 响应描述信息（中文，便于前端直接展示） */
    private String message;

    /** 业务数据（成功时返回，失败时为 null） */
    private T data;

    /**
     * 私有构造器，通过静态工厂方法创建实例
     */
    private ApiResponse(int code, String message, T data) {
        this.code = code;
        this.message = message;
        this.data = data;
    }

    /**
     * 创建成功响应
     *
     * @param data 业务数据
     * @param <T>  数据类型
     * @return 包含业务数据的成功响应（code=200, message="操作成功"）
     */
    public static <T> ApiResponse<T> success(T data) {
        return new ApiResponse<>(200, "操作成功", data);
    }

    /**
     * 创建成功响应（自定义成功消息）
     *
     * @param message 成功描述信息
     * @param data    业务数据
     * @param <T>     数据类型
     * @return 成功响应
     */
    public static <T> ApiResponse<T> success(String message, T data) {
        return new ApiResponse<>(200, message, data);
    }

    /**
     * 创建成功响应（仅消息，无数据）
     *
     * @param message 成功描述信息
     * @param <T>     数据类型（通常为 Void）
     * @return 成功响应（data 为 null）
     */
    public static <T> ApiResponse<T> successMessage(String message) {
        return new ApiResponse<>(200, message, null);
    }

    /**
     * 创建失败响应
     *
     * @param code    错误状态码（如 400、404、500）
     * @param message 错误描述信息（中文）
     * @param <T>     数据类型
     * @return 错误响应（data 为 null）
     */
    public static <T> ApiResponse<T> error(int code, String message) {
        return new ApiResponse<>(code, message, null);
    }

    public static <T> ApiResponse<T> error( String message) {
        return new ApiResponse<>(400, message, null);
    }

    // ========== getter / setter ==========

    public int getCode() {
        return code;
    }

    public void setCode(int code) {
        this.code = code;
    }

    public String getMessage() {
        return message;
    }

    public void setMessage(String message) {
        this.message = message;
    }

    public T getData() {
        return data;
    }

    public void setData(T data) {
        this.data = data;
    }
}
