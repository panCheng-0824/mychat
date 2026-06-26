package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;
import java.util.UUID;

/**
 * 会话控制器 —— 生成并返回 session_id
 *
 * <p>前端在首次访问时调用此端点获取一个 UUID 格式的 session_id，
 * 后续所有请求都携带此 session_id 以实现多用户数据隔离。
 *
 * <p>设计思路：
 * <ul>
 *   <li>每次调用生成一个新的 UUID（无状态，不依赖数据库）</li>
 *   <li>前端负责存储 session_id（如 localStorage），并在后续请求中传递</li>
 *   <li>不设置过期时间——前端在合适的时机（如用户主动"新建会话"）重新调用此端点</li>
 * </ul>
 *
 * @author chat_server
 */
@RestController
@RequestMapping("/api/session")
public class SessionController {

    private static final Logger log = LoggerFactory.getLogger(SessionController.class);

    /**
     * 生成新的会话 ID
     *
     * <p>返回一个随机 UUID v4 作为 session_id。
     * 此端点无状态，不记录到数据库，前端负责保管。
     *
     * @return session_id（UUID 格式字符串）
     */
    @PostMapping
    public ApiResponse<Map<String, String>> createSession() {
        log.info("POST /api/session - 生成新会话 ID");
        String sessionId = UUID.randomUUID().toString();
        log.info("新会话 ID 已生成: session_id={}", sessionId);
        return ApiResponse.success("会话创建成功", Map.of("session_id", sessionId));
    }
}
