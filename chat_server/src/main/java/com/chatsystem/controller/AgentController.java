package com.chatsystem.controller;

import com.chatsystem.model.Agent;
import com.chatsystem.model.ApiResponse;
import com.chatsystem.service.AgentService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

/**
 * 角色 REST API 控制器
 *
 * <p>提供角色的 CRUD 接口，供前端角色管理页面调用。
 *
 * <p>端点列表：
 * <ul>
 *   <li>POST /api/agents —— 创建角色</li>
 *   <li>GET /api/agents —— 角色列表（可选 ?session_id=xxx 过滤）</li>
 *   <li>PUT /api/agents/{id} —— 更新角色</li>
 *   <li>DELETE /api/agents/{id} —— 删除角色</li>
 * </ul>
 *
 * @author chat_server
 */
@RestController
@RequestMapping("/api/agents")
public class AgentController {

    private static final Logger log = LoggerFactory.getLogger(AgentController.class);

    private final AgentService agentService;

    public AgentController(AgentService agentService) {
        this.agentService = agentService;
    }

    /**
     * 创建角色
     *
     * <p>请求体示例：
     * <pre>
     * {
     *   "session_id": "uuid",
     *   "name": "物理学教授",
     *   "system_prompt": "你是一位资深的物理学教授...",
     *   "tags": "物理,量子力学,相对论"
     * }
     * </pre>
     *
     * @param body 请求体（包含 name, system_prompt, tags, session_id）
     * @return 创建成功的角色对象
     */
    @PostMapping
    public ApiResponse<Agent> createAgent(@RequestBody Map<String, Object> body) {
        log.info("POST /api/agents - 创建角色, 请求体: {}", body);

        Agent agent = new Agent();
        agent.setSessionId(getString(body, "session_id"));
        agent.setName(getString(body, "name"));
        agent.setSystemPrompt(getString(body, "system_prompt"));
        agent.setTags(getString(body, "tags"));
        // 新增字段
        agent.setAvatar(getString(body, "avatar"));
        agent.setNickname(getString(body, "nickname"));
        agent.setGender(getString(body, "gender"));
        agent.setBirthDate(getString(body, "birth_date"));
        agent.setHobbies(getString(body, "hobbies"));
        agent.setPersonality(getString(body, "personality"));
        agent.setCharType(getString(body, "char_type") != null ? getString(body, "char_type") : "AI");
        agent.setModelConfigId(parseLong(body.get("model_config_id")));

        Agent created = agentService.createAgent(agent);
        return ApiResponse.success("角色创建成功", created);
    }

    /**
     * 获取角色列表
     *
     * @param sessionId 可选，按 session 过滤
     * @return 角色列表
     */
    @GetMapping
    public ApiResponse<List<Agent>> getAllAgents(
            @RequestParam(value = "session_id", required = false) String sessionId,
            @RequestParam(value = "char_type", required = false) String charType) {
        log.info("GET /api/agents - session_id={}, char_type={}", sessionId, charType);
        List<Agent> agents = agentService.getAllAgents(sessionId, charType);
        return ApiResponse.success(agents);
    }

    /** 设为默认用户人设 */
    @PutMapping("/{id}/default")
    public ApiResponse<Void> setDefault(@PathVariable Long id,
                                        @RequestParam("session_id") String sessionId) {
        log.info("PUT /api/agents/{}/default - session_id={}", id, sessionId);
        agentService.setDefaultPersona(id, sessionId);
        return ApiResponse.success("已设为默认人设", null);
    }

    /**
     * 更新角色
     *
     * @param id   角色主键 ID
     * @param body 请求体（包含 name, system_prompt, tags）
     * @return 更新后的角色对象
     */
    @PutMapping("/{id}")
    public ApiResponse<Agent> updateAgent(@PathVariable Long id, @RequestBody Map<String, Object> body) {
        log.info("PUT /api/agents/{} - 更新角色, 请求体: {}", id, body);

        Agent agent = new Agent();
        agent.setName(getString(body, "name"));
        agent.setSystemPrompt(getString(body, "system_prompt"));
        agent.setTags(getString(body, "tags"));
        // 新增字段
        agent.setAvatar(getString(body, "avatar"));
        agent.setNickname(getString(body, "nickname"));
        agent.setGender(getString(body, "gender"));
        agent.setBirthDate(getString(body, "birth_date"));
        agent.setHobbies(getString(body, "hobbies"));
        agent.setPersonality(getString(body, "personality"));
        agent.setCharType(getString(body, "char_type") != null ? getString(body, "char_type") : "AI");
        agent.setModelConfigId(parseLong(body.get("model_config_id")));

        Agent updated = agentService.updateAgent(id, agent);
        return ApiResponse.success("角色更新成功", updated);
    }

    /**
     * 删除角色
     *
     * @param id 角色主键 ID
     * @return 删除结果
     */
    @DeleteMapping("/{id}")
    public ApiResponse<Void> deleteAgent(@PathVariable Long id) {
        log.info("DELETE /api/agents/{} - 删除角色", id);
        agentService.deleteAgent(id);
        return ApiResponse.success("角色删除成功", null);
    }

    /**
     * 从 Map 中安全获取字符串值
     *
     * @param map 请求体 Map
     * @param key 键名
     * @return 字符串值（不存在或为 null 时返回 null）
     */
    private String getString(Map<String, Object> map, String key) {
        Object value = map.get(key);
        return value != null ? value.toString() : null;
    }

    private Long parseLong(Object value) {
        if (value == null || value.toString().isBlank()) {
            return null;
        }
        if (value instanceof Number n) {
            return n.longValue();
        }
        try {
            return Long.parseLong(value.toString());
        } catch (NumberFormatException e) {
            return null;
        }
    }
}
