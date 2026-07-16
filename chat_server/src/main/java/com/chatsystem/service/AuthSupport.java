package com.chatsystem.service;

import com.chatsystem.model.User;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * 认证辅助 —— 从 Authorization 头或 token 参数解析当前登录用户
 */
@Component
public class AuthSupport {

    private static final Logger log = LoggerFactory.getLogger(AuthSupport.class);
    private final AuthService authService;

    public AuthSupport(AuthService authService) {
        this.authService = authService;
    }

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
