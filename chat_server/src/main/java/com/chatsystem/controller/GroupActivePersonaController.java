package com.chatsystem.controller;

import com.chatsystem.model.Agent;
import com.chatsystem.model.ApiResponse;
import com.chatsystem.model.GroupPersona;
import com.chatsystem.repository.GroupPersonaRepository;
import com.chatsystem.service.AgentService;
import com.chatsystem.service.AuthSupport;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 群内用户人设 —— 从「我的角色」列表中选择本群代表身份
 */
@RestController
@RequestMapping("/api/groups/{groupId}/my-persona")
public class GroupActivePersonaController {

    private static final Logger log = LoggerFactory.getLogger(GroupActivePersonaController.class);

    private final AgentService agentService;
    private final GroupPersonaRepository groupPersonaRepository;
    private final AuthSupport authSupport;

    public GroupActivePersonaController(AgentService agentService,
                                        GroupPersonaRepository groupPersonaRepository,
                                        AuthSupport authSupport) {
        this.agentService = agentService;
        this.groupPersonaRepository = groupPersonaRepository;
        this.authSupport = authSupport;
    }

    @GetMapping
    public ApiResponse<Map<String, Object>> get(
            @PathVariable String groupId,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        List<Agent> personas = agentService.getUserPersonas(username);
        GroupPersona active = groupPersonaRepository.findActive(groupId, username);
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("personas", personas);
        data.put("active_agent_id", active != null ? active.getAgentId() : null);
        return ApiResponse.success(data);
    }

    @PutMapping
    public ApiResponse<Map<String, Object>> activate(
            @PathVariable String groupId,
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        Long agentId = parseLong(body.get("agent_id"));
        if (agentId == null) {
            throw new IllegalArgumentException("agent_id 不能为空");
        }
        Agent agent = agentService.getAgentById(agentId);
        if (!"USER".equals(agent.getCharType())) {
            throw new IllegalArgumentException("只能绑定用户人设，不能绑定 AI 角色");
        }
        if (!username.equals(agent.getSessionId())) {
            throw new IllegalArgumentException("无权使用此人设");
        }
        log.info("切换群内人设: group={}, agentId={}, user={}", groupId, agentId, username);
        groupPersonaRepository.setActiveByAgentId(groupId, username, agent);
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("agent_id", agentId);
        result.put("display_name", agent.getNickname() != null && !agent.getNickname().isBlank()
                ? agent.getNickname() : agent.getName());
        return ApiResponse.success("已切换本群身份", result);
    }

    private Long parseLong(Object v) {
        if (v == null) return null;
        if (v instanceof Number n) return n.longValue();
        try { return Long.parseLong(v.toString()); } catch (NumberFormatException e) { return null; }
    }
}
