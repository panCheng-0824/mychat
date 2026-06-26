package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.model.UserProfile;
import com.chatsystem.repository.UserProfileRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.time.ZonedDateTime;
import java.util.Map;

/** 用户身份管理 */
@RestController
@RequestMapping("/api/user")
public class UserProfileController {
    private static final Logger log = LoggerFactory.getLogger(UserProfileController.class);
    private final UserProfileRepository repo;

    public UserProfileController(UserProfileRepository repo) { this.repo = repo; }

    /** 获取默认身份 */
    @GetMapping("/profile")
    public ApiResponse<Map<String, String>> getProfile(@RequestParam("session_id") String sessionId) {
        var p = repo.findBySessionId(sessionId);
        String name = p.map(UserProfile::getDisplayName).orElse("用户");
        return ApiResponse.success(Map.of("session_id", sessionId, "display_name", name));
    }

    /** 设置默认身份 */
    @PutMapping("/profile")
    public ApiResponse<Void> setProfile(@RequestBody Map<String, Object> body) {
        String sid = getString(body, "session_id");
        String name = getString(body, "display_name");
        repo.upsert(sid, name, ZonedDateTime.now().toString());
        return ApiResponse.success(null);
    }

    /** 获取群内身份 */
    @GetMapping("/groups/{groupId}/my-profile")
    public ApiResponse<Map<String, String>> getGroupProfile(
            @PathVariable String groupId, @RequestParam("session_id") String sessionId) {
        String groupName = repo.getGroupDisplayName(groupId, sessionId);
        String defaultName = repo.findBySessionId(sessionId).map(UserProfile::getDisplayName).orElse("用户");
        return ApiResponse.success(Map.of(
            "group_name", groupName != null ? groupName : defaultName,
            "default_name", defaultName,
            "session_id", sessionId
        ));
    }

    /** 设置群内身份 */
    @PutMapping("/groups/{groupId}/my-profile")
    public ApiResponse<Void> setGroupProfile(@PathVariable String groupId, @RequestBody Map<String, Object> body) {
        String sid = getString(body, "session_id");
        String name = getString(body, "display_name");
        repo.setGroupDisplayName(groupId, sid, name, ZonedDateTime.now().toString());
        return ApiResponse.success(null);
    }

    private String getString(Map<String, Object> m, String k) {
        Object v = m.get(k);
        return v != null ? v.toString() : null;
    }
}
