package com.chatsystem.service;

import com.chatsystem.model.User;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/**
 * 认证辅助 —— 从 Authorization 头或 token 参数解析当前登录用户
 */
@Component
public class AuthSupport {

    private static final Logger log = LoggerFactory.getLogger(AuthSupport.class);
    private final AuthService authService;

    /** 内部服务 Token — 与 chat_agent INTERNAL_SERVICE_TOKEN 对齐；为空则仅本地开发不校验 */
    @Value("${enhance.internal-token:}")
    private String internalServiceToken;

    public AuthSupport(AuthService authService) {
        this.authService = authService;
    }

    // ──── 内部服务 Token 白名单 ────────────────────────────

    /**
     * 内部服务调用专用认证：匹配 internalServiceToken 则放行（返回 "_internal_"），
     * 否则走普通用户认证。
     */
    public String requireUsernameOrInternal(String authorization) {
        String token = extractToken(authorization, null);
        if (isInternalToken(token)) return "_internal_";
        return requireUsername(authorization);
    }

    /**
     * 内部服务调用专用认证（支持 query token）。
     */
    public String requireUsernameOrInternal(String authorization, String queryToken) {
        String token = extractToken(authorization, queryToken);
        if (isInternalToken(token)) return "_internal_";
        return requireUsername(authorization, queryToken);
    }

    private boolean isInternalToken(String token) {
        // 未配置内部 Token → 本地开发模式，放行内部调用
        if (internalServiceToken == null || internalServiceToken.isBlank()) {
            return true;
        }
        if (token == null || token.isBlank()) return false;
        return token.equals(internalServiceToken);
    }

    // ──── 普通用户认证 ──────────────────────────────────────

    /**
     * 从 Bearer Token 解析用户名，未登录则抛异常
     */
    public String requireUsername(String authorization) {
        String token = extractToken(authorization, null);
        if (token == null || token.isBlank()) {
            throw new IllegalArgumentException("未登录或缺少认证信息");
        }
        return authService.validateToken(token)
                .map(User::getUsername)
                .orElseThrow(() -> {
                    log.warn("Token 无效或已过期");
                    return new IllegalArgumentException("登录已过期，请重新登录");
                });
    }

    /**
     * 支持 Authorization 头或 query token（SSE 等无法带头部的场景）
     */
    public String requireUsername(String authorization, String queryToken) {
        String token = extractToken(authorization, queryToken);
        if (token == null || token.isBlank()) {
            throw new IllegalArgumentException("未登录或缺少认证信息");
        }
        return authService.validateToken(token)
                .map(User::getUsername)
                .orElseThrow(() -> new IllegalArgumentException("登录已过期，请重新登录"));
    }

    private String extractToken(String authorization, String queryToken) {
        if (authorization != null && authorization.startsWith("Bearer ")) {
            return authorization.substring(7).trim();
        }
        if (queryToken != null && !queryToken.isBlank()) {
            return queryToken.trim();
        }
        return null;
    }
}
