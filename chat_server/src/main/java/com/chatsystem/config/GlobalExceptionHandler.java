package com.chatsystem.config;

import com.chatsystem.model.ApiResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.MissingServletRequestParameterException;
import org.springframework.web.bind.annotation.ControllerAdvice;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.context.request.async.AsyncRequestNotUsableException;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;

/**
 * 全局异常处理器
 *
 * <p>使用 Spring @ControllerAdvice 统一拦截所有 Controller 抛出的异常，
 * 将异常转换为统一的 ApiResponse JSON 格式返回，确保前端始终收到一致的错误响应结构。
 *
 * <p>处理策略：
 * <ul>
 *   <li>业务异常（IllegalArgumentException）→ HTTP 400，含中文错误描述</li>
 *   <li>参数缺失/格式错误 → HTTP 400，含具体参数名提示</li>
 *   <li>未知异常（RuntimeException 等）→ HTTP 500，记录完整堆栈，对外模糊提示</li>
 * </ul>
 *
 * <p>红线要求：所有 catch 块必须有 log.error 记录，绝不静默吞异常。
 *
 * @author chat_server
 */
@ControllerAdvice
public class GlobalExceptionHandler {

    private static final Logger log = LoggerFactory.getLogger(GlobalExceptionHandler.class);

    /**
     * 处理业务校验异常（IllegalArgumentException）
     *
     * <p>场景：Service 层参数校验失败、名称重复、角色不存在等。
     * 返回 HTTP 400 Bad Request，前端可直接展示 message 中的中文提示。
     *
     * @param ex 业务异常
     * @return 400 错误响应
     */
    @ExceptionHandler(IllegalArgumentException.class)
    public ResponseEntity<ApiResponse<Void>> handleIllegalArgument(IllegalArgumentException ex) {
        log.error("业务校验异常: {}", ex.getMessage());
        return ResponseEntity
                .status(HttpStatus.BAD_REQUEST)
                .body(ApiResponse.error(400, ex.getMessage()));
    }

    @ExceptionHandler(IllegalStateException.class)
    public ResponseEntity<ApiResponse<Void>> handleIllegalState(IllegalStateException ex) {
        log.error("业务状态异常: {}", ex.getMessage());
        return ResponseEntity
                .status(HttpStatus.BAD_REQUEST)
                .body(ApiResponse.error(400, ex.getMessage()));
    }

    /**
     * 处理请求体解析异常（JSON 格式错误等）
     *
     * <p>场景：前端发送了格式错误的 JSON，Spring 无法反序列化。
     *
     * @param ex JSON 解析异常
     * @return 400 错误响应
     */
    @ExceptionHandler(HttpMessageNotReadableException.class)
    public ResponseEntity<ApiResponse<Void>> handleMessageNotReadable(HttpMessageNotReadableException ex) {
        log.error("请求体解析失败: {}", ex.getMessage());
        return ResponseEntity
                .status(HttpStatus.BAD_REQUEST)
                .body(ApiResponse.error(400, "请求体格式错误，请检查 JSON 格式是否正确"));
    }

    /**
     * 处理缺少必需参数异常
     *
     * @param ex 参数缺失异常
     * @return 400 错误响应
     */
    @ExceptionHandler(MissingServletRequestParameterException.class)
    public ResponseEntity<ApiResponse<Void>> handleMissingParam(MissingServletRequestParameterException ex) {
        log.error("缺少必需参数: parameter={}", ex.getParameterName());
        return ResponseEntity
                .status(HttpStatus.BAD_REQUEST)
                .body(ApiResponse.error(400, "缺少必需参数: " + ex.getParameterName()));
    }

    /**
     * 处理参数类型转换异常（如要求 Long 却传了字符串）
     *
     * @param ex 类型转换异常
     * @return 400 错误响应
     */
    @ExceptionHandler(MethodArgumentTypeMismatchException.class)
    public ResponseEntity<ApiResponse<Void>> handleTypeMismatch(MethodArgumentTypeMismatchException ex) {
        log.error("参数类型不匹配: name={}, value={}, requiredType={}",
                ex.getName(), ex.getValue(),
                ex.getRequiredType() != null ? ex.getRequiredType().getSimpleName() : "unknown");
        return ResponseEntity
                .status(HttpStatus.BAD_REQUEST)
                .body(ApiResponse.error(400, String.format(
                        "参数 '%s' 类型错误，期望 %s 类型",
                        ex.getName(),
                        ex.getRequiredType() != null ? ex.getRequiredType().getSimpleName() : "正确")));
    }

    /**
     * SSE 客户端断开（Broken pipe）——不要再写 ApiResponse JSON，否则会二次报 Content-Type 冲突。
     */
    @ExceptionHandler(AsyncRequestNotUsableException.class)
    public ResponseEntity<Void> handleAsyncRequestNotUsable(AsyncRequestNotUsableException ex) {
        log.info("SSE/异步请求客户端已断开: {}", ex.getMessage());
        return ResponseEntity.status(HttpStatus.NO_CONTENT).build();
    }

    /**
     * 处理所有未被上述处理器捕获的未知异常
     *
     * <p>这是最底层的兜底处理。记录完整堆栈信息到日志便于排查，
     * 但返回给前端的 message 中不暴露内部实现细节（安全考虑）。
     *
     * @param ex 未知异常
     * @return 500 错误响应
     */
    @ExceptionHandler(Exception.class)
    public ResponseEntity<ApiResponse<Void>> handleGenericException(Exception ex) {
        // 嵌套的断开类异常也不要按 500 JSON 回写 SSE
        if (ex instanceof AsyncRequestNotUsableException
                || (ex.getCause() instanceof AsyncRequestNotUsableException)
                || (ex.getMessage() != null && ex.getMessage().contains("Broken pipe"))) {
            log.info("忽略客户端断开类异常: type={}, message={}",
                    ex.getClass().getSimpleName(), ex.getMessage());
            return ResponseEntity.status(HttpStatus.NO_CONTENT).build();
        }
        log.error("未捕获的服务内部异常: type={}, message={}",
                ex.getClass().getSimpleName(), ex.getMessage(), ex);
        return ResponseEntity
                .status(HttpStatus.INTERNAL_SERVER_ERROR)
                .body(ApiResponse.error(500, "服务器内部错误，请稍后重试"));
    }
}
