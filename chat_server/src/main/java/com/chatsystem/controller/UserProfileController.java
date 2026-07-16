package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.model.UserProfile;
import com.chatsystem.repository.UserProfileRepository;
import com.chatsystem.service.AuthSupport;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.time.ZonedDateTime;
import java.util.Map;

/** 用户身份管理（按登录用户隔离） */
@RestController
@RequestMapping("/api/user")
public class UserProfileController {
    private static final Logger log = LoggerFactory.getLogger(UserProfileController.class);
    private final UserProfileRepository repo;
    private final AuthSupport authSupport;

    public UserProfileController(UserProfileRepository repo, AuthSupport authSupport) {
        this.repo = repo;
        this.authSupport = authSupport;
    }

    @GetMapping("/profile")
    public ApiResponse<Map<String, String>> getProfile(
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        var p = repo.findBySessionId(username);
        String name = p.map(UserProfile::getDisplayName).orElse("用户");
        return ApiResponse.success(Map.of("username", username, "display_name", name));
    }

    @PutMapping("/profile")
    public ApiResponse<Void> setProfile(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        String name = getString(body, "display_name");
        repo.upsert(username, name, ZonedDateTime.now().toString());
        return ApiResponse.success(null);
    }

    @GetMapping("/groups/{groupId}/my-profile")
    public ApiResponse<Map<String, String>> getGroupProfile(
            @PathVariable String groupId,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        String groupName = repo.getGroupDisplayName(groupId, username);
        String defaultName = repo.findBySessionId(username).map(UserProfile::getDisplayName).orElse("用户");
        return ApiResponse.success(Map.of(
            "group_name", groupName != null ? groupName : defaultName,
            "default_name", defaultName,
            "username", username
        ));
    }

    @PutMapping("/groups/{groupId}/my-profile")
    public ApiResponse<Void> setGroupProfile(
            @PathVariable String groupId,
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        String name = getString(body, "display_name");
        repo.setGroupDisplayName(groupId, username, name, ZonedDateTime.now().toString());
        return ApiResponse.success(null);
    }

    private String getString(Map<String, Object> m, String k) {
        Object v = m.get(k);
        return v != null ? v.toString() : null;
    }
}
