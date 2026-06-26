package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.model.GroupPersona;
import com.chatsystem.repository.GroupPersonaRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.time.ZonedDateTime;
import java.util.List;
import java.util.Map;

/**
 * 群内人设面具控制器
 *
 * <p>用户在群内可创建多个人设面具，切换使用不同身份发言。
 */
@RestController
@RequestMapping("/api/groups/{groupId}/personas")
public class GroupPersonaController {

    private static final Logger log = LoggerFactory.getLogger(GroupPersonaController.class);
    private final GroupPersonaRepository repo;

    public GroupPersonaController(GroupPersonaRepository repo) { this.repo = repo; }

    /** 获取群内所有人设 */
    @GetMapping
    public ApiResponse<List<GroupPersona>> list(@PathVariable String groupId,
                                                @RequestParam("session_id") String sessionId) {
        return ApiResponse.success(repo.findByGroupAndSession(groupId, sessionId));
    }

    /** 获取当前激活人设 */
    @GetMapping("/active")
    public ApiResponse<GroupPersona> active(@PathVariable String groupId,
                                            @RequestParam("session_id") String sessionId) {
        GroupPersona p = repo.findActive(groupId, sessionId);
        return ApiResponse.success(p);
    }

    /** 创建新人设面具 */
    @PostMapping
    public ApiResponse<GroupPersona> create(@PathVariable String groupId,
                                            @RequestBody Map<String, Object> body) {
        String sessionId = getString(body, "session_id");
        GroupPersona p = new GroupPersona();
        p.setGroupId(groupId);
        p.setSessionId(sessionId);
        p.setNickname(getString(body, "nickname") != null ? getString(body, "nickname") : "新身份");
        p.setAvatar(getString(body, "avatar"));
        p.setPersonality(getString(body, "personality"));
        p.setIsActive(1); // 创建时默认激活
        p.setCreatedAt(ZonedDateTime.now().toString());

        // 停用其他人设 + 新增
        repo.deactivateAll(groupId, sessionId);
        repo.insert(p);
        return ApiResponse.success("人设创建成功", p);
    }

    /** 切换激活人设 */
    @PutMapping("/{personaId}/activate")
    public ApiResponse<Void> activate(@PathVariable String groupId,
                                      @PathVariable Long personaId,
                                      @RequestParam("session_id") String sessionId) {
        repo.deactivateAll(groupId, sessionId);
        repo.activate(personaId);
        return ApiResponse.success("已切换人设", null);
    }

    /** 删除人设 */
    @DeleteMapping("/{personaId}")
    public ApiResponse<Void> delete(@PathVariable String groupId,
                                    @PathVariable Long personaId,
                                    @RequestParam("session_id") String sessionId) {
        repo.delete(personaId, sessionId);
        return ApiResponse.success(null);
    }

    private String getString(Map<String, Object> m, String k) {
        Object v = m.get(k);
        return v != null ? v.toString() : null;
    }
}
