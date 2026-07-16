package com.chatsystem.controller;

import com.chatsystem.model.Agent;
import com.chatsystem.model.ApiResponse;
import com.chatsystem.service.AgentService;
import com.chatsystem.service.AuthSupport;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

/**
 * 角色 REST API
 *
 * <p>AI 角色全局共享；USER 角色按登录用户隔离。
 */
@RestController
@RequestMapping("/api/agents")
public class AgentController {

    private static final Logger log = LoggerFactory.getLogger(AgentController.class);

    private final AgentService agentService;
    private final AuthSupport authSupport;

    public AgentController(AgentService agentService, AuthSupport authSupport) {
        this.agentService = agentService;
        this.authSupport = authSupport;
    }

    @PostMapping
    public ApiResponse<Agent> createAgent(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        log.info("POST /api/agents - 创建角色");
        String charType = getString(body, "char_type") != null ? getString(body, "char_type") : "AI";
        String username = "USER".equalsIgnoreCase(charType)
                ? authSupport.requireUsername(authorization) : null;

        Agent agent = mapAgent(body, charType);
        Agent created = agentService.createAgent(agent, username);
        return ApiResponse.success("角色创建成功", created);
    }

    @GetMapping
    public ApiResponse<List<Agent>> getAllAgents(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestParam(value = "char_type", required = false) String charType) {
        String username = null;
        if (charType != null && "USER".equalsIgnoreCase(charType)) {
            username = authSupport.requireUsername(authorization);
        }
        log.info("GET /api/agents - char_type={}, user={}", charType, username);
        List<Agent> agents = agentService.getAllAgents(charType, username);
        return ApiResponse.success(agents);
    }

    @PutMapping("/{id}/default")
    public ApiResponse<Void> setDefault(
            @PathVariable Long id,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        log.info("PUT /api/agents/{}/default - user={}", id, username);
        agentService.setDefaultPersona(id, username);
        return ApiResponse.success("已设为默认人设", null);
    }

    @PutMapping("/{id}")
    public ApiResponse<Agent> updateAgent(@PathVariable Long id, @RequestBody Map<String, Object> body) {
        log.info("PUT /api/agents/{} - 更新角色", id);
        Agent agent = mapAgent(body, getString(body, "char_type"));
        Agent updated = agentService.updateAgent(id, agent);
        return ApiResponse.success("角色更新成功", updated);
    }

    @DeleteMapping("/{id}")
    public ApiResponse<Void> deleteAgent(@PathVariable Long id) {
        log.info("DELETE /api/agents/{} - 删除角色", id);
        agentService.deleteAgent(id);
        return ApiResponse.success("角色删除成功", null);
    }

    private Agent mapAgent(Map<String, Object> body, String charType) {
        Agent agent = new Agent();
        agent.setName(getString(body, "name"));
        agent.setSystemPrompt(getString(body, "system_prompt"));
        agent.setTags(getString(body, "tags"));
        agent.setAvatar(getString(body, "avatar"));
        agent.setNickname(getString(body, "nickname"));
        agent.setGender(getString(body, "gender"));
        agent.setBirthDate(getString(body, "birth_date"));
        agent.setHobbies(getString(body, "hobbies"));
        agent.setPersonality(getString(body, "personality"));
        agent.setCharType(charType != null ? charType : "AI");
        agent.setModelConfigId(parseLong(body.get("model_config_id")));
        agent.setAsrModelConfigId(parseLong(body.get("asr_model_config_id")));
        agent.setTtsModelConfigId(parseLong(body.get("tts_model_config_id")));
        agent.setTtsSpeaker(getString(body, "tts_speaker"));
        agent.setLive2dModel(getString(body, "live2d_model"));
        agent.setAvatarEngine(getString(body, "avatar_engine"));
        agent.setDigitalHumanId(getString(body, "digital_human_id"));
        return agent;
    }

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
