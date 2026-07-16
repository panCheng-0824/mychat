package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.model.GroupPersona;
import com.chatsystem.repository.GroupPersonaRepository;
import com.chatsystem.service.AuthSupport;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.time.ZonedDateTime;
import java.util.List;
import java.util.Map;

/**
 * 群内人设面具控制器
 */
@RestController
@RequestMapping("/api/groups/{groupId}/personas")
public class GroupPersonaController {

    private static final Logger log = LoggerFactory.getLogger(GroupPersonaController.class);
    private final GroupPersonaRepository repo;
    private final AuthSupport authSupport;

    public GroupPersonaController(GroupPersonaRepository repo, AuthSupport authSupport) {
        this.repo = repo;
        this.authSupport = authSupport;
    }

    @GetMapping
    public ApiResponse<List<GroupPersona>> list(
            @PathVariable String groupId,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        return ApiResponse.success(repo.findByGroupAndSession(groupId, username));
    }

    @GetMapping("/active")
    public ApiResponse<GroupPersona> active(
            @PathVariable String groupId,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        GroupPersona p = repo.findActive(groupId, username);
        return ApiResponse.success(p);
    }

    @PostMapping
    public ApiResponse<GroupPersona> create(
            @PathVariable String groupId,
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        GroupPersona p = new GroupPersona();
        p.setGroupId(groupId);
        p.setSessionId(username);
        p.setNickname(getString(body, "nickname") != null ? getString(body, "nickname") : "新身份");
        p.setAvatar(getString(body, "avatar"));
        p.setPersonality(getString(body, "personality"));
        p.setIsActive(1);
        p.setCreatedAt(ZonedDateTime.now().toString());

        repo.deactivateAll(groupId, username);
        repo.insert(p);
        return ApiResponse.success("人设创建成功", p);
    }

    @PutMapping("/{personaId}/activate")
    public ApiResponse<Void> activate(
            @PathVariable String groupId,
            @PathVariable Long personaId,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        repo.deactivateAll(groupId, username);
        repo.activate(personaId);
        return ApiResponse.success("已切换人设", null);
    }

    @DeleteMapping("/{personaId}")
    public ApiResponse<Void> delete(
            @PathVariable String groupId,
            @PathVariable Long personaId,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        repo.delete(personaId, username);
        return ApiResponse.success(null);
    }

    private String getString(Map<String, Object> m, String k) {
        Object v = m.get(k);
        return v != null ? v.toString() : null;
    }
}
