package com.chatsystem.controller;

import com.chatsystem.model.Agent;
import com.chatsystem.model.ApiResponse;
import com.chatsystem.model.GroupPersona;
import com.chatsystem.repository.GroupPersonaRepository;
import com.chatsystem.service.AgentService;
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

    public GroupActivePersonaController(AgentService agentService,
                                        GroupPersonaRepository groupPersonaRepository) {
        this.agentService = agentService;
        this.groupPersonaRepository = groupPersonaRepository;
    }

    /** 获取可选人设列表 + 当前群激活人设 */
    @GetMapping
    public ApiResponse<Map<String, Object>> get(@PathVariable String groupId,
                                                 @RequestParam("session_id") String sessionId) {
        List<Agent> personas = agentService.getUserPersonas(sessionId);
        GroupPersona active = groupPersonaRepository.findActive(groupId, sessionId);
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("personas", personas);
        data.put("active_agent_id", active != null ? active.getAgentId() : null);
        return ApiResponse.success(data);
    }

    /** 切换本群使用的用户人设 */
    @PutMapping
    public ApiResponse<Map<String, Object>> activate(@PathVariable String groupId,
                                                     @RequestBody Map<String, Object> body) {
        String sessionId = getString(body, "session_id");
        Long agentId = parseLong(body.get("agent_id"));
        if (sessionId == null || sessionId.isBlank()) {
            throw new IllegalArgumentException("session_id 不能为空");
        }
        if (agentId == null) {
            throw new IllegalArgumentException("agent_id 不能为空");
        }
        Agent agent = agentService.getAgentById(agentId);
        if (!"USER".equals(agent.getCharType())) {
            throw new IllegalArgumentException("只能绑定用户人设，不能绑定 AI 角色");
        }
        if (!sessionId.equals(agent.getSessionId())) {
            throw new IllegalArgumentException("无权使用此人设");
        }
        log.info("切换群内人设: group={}, agentId={}, name={}", groupId, agentId, agent.getName());
        groupPersonaRepository.setActiveByAgentId(groupId, sessionId, agent);
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("agent_id", agentId);
        result.put("display_name", agent.getNickname() != null && !agent.getNickname().isBlank()
                ? agent.getNickname() : agent.getName());
        return ApiResponse.success("已切换本群身份", result);
    }

    private String getString(Map<String, Object> m, String k) {
        Object v = m.get(k);
        return v != null ? v.toString() : null;
    }

    private Long parseLong(Object v) {
        if (v == null) return null;
        if (v instanceof Number n) return n.longValue();
        try { return Long.parseLong(v.toString()); } catch (NumberFormatException e) { return null; }
    }
}
