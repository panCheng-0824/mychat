package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.model.User;
import com.chatsystem.service.AuthService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.util.Map;

/** 用户认证 API */
@RestController
@RequestMapping("/api/auth")
public class AuthController {
    private static final Logger log = LoggerFactory.getLogger(AuthController.class);
    private final AuthService authService;

    public AuthController(AuthService authService) { this.authService = authService; }

    @PostMapping("/register")
    public ApiResponse<Map<String, String>> register(@RequestBody Map<String, Object> body) {
        String username = str(body, "username");
        String password = str(body, "password");
        try {
            User user = authService.register(username, password);
            return ApiResponse.success("注册成功", Map.of("token", user.getToken(), "username", user.getUsername()));
        } catch (IllegalArgumentException e) {
            return ApiResponse.error(400, e.getMessage());
        }
    }

    @PostMapping("/login")
    public ApiResponse<Map<String, String>> login(@RequestBody Map<String, Object> body) {
        String username = str(body, "username");
        String password = str(body, "password");
        try {
            User user = authService.login(username, password);
            return ApiResponse.success("登录成功", Map.of("token", user.getToken(), "username", user.getUsername()));
        } catch (IllegalArgumentException e) {
            return ApiResponse.error(401, e.getMessage());
        }
    }

    private String str(Map<String, Object> m, String k) {
        Object v = m.get(k);
        return v != null ? v.toString() : "";
    }
}
