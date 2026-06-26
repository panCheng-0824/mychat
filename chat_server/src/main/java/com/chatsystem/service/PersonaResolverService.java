package com.chatsystem.service;

import com.chatsystem.model.Agent;
import com.chatsystem.model.GroupPersona;
import com.chatsystem.repository.AgentRepository;
import com.chatsystem.repository.GroupPersonaRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * 用户人设解析 —— 确定发言时使用的显示名称
 */
@Service
public class PersonaResolverService {

    private static final Logger log = LoggerFactory.getLogger(PersonaResolverService.class);

    private final AgentRepository agentRepository;
    private final GroupPersonaRepository groupPersonaRepository;

    public PersonaResolverService(AgentRepository agentRepository,
                                  GroupPersonaRepository groupPersonaRepository) {
        this.agentRepository = agentRepository;
        this.groupPersonaRepository = groupPersonaRepository;
    }

    /**
     * 解析用户在群聊中的发言显示名
     * 优先级：本群激活人设 &gt; 默认用户人设 &gt; "用户"
     */
    public String resolveSenderName(String groupId, String sessionId) {
        if (groupId != null && sessionId != null) {
            GroupPersona active = groupPersonaRepository.findActive(groupId, sessionId);
            if (active != null && active.getAgentId() != null) {
                String name = agentRepository.findById(active.getAgentId())
                        .map(this::displayName)
                        .orElse(null);
                if (name != null) {
                    log.debug("发言身份（群内激活）: group={}, name={}", groupId, name);
                    return name;
                }
            }
        }
        return agentRepository.findDefaultUserPersona(sessionId)
                .map(this::displayName)
                .orElse("用户");
    }

    /** 获取当前生效的用户 Agent（私聊或无群上下文时使用默认人设） */
    public Agent resolveActiveUserAgent(String groupId, String sessionId) {
        if (groupId != null && sessionId != null) {
            GroupPersona active = groupPersonaRepository.findActive(groupId, sessionId);
            if (active != null && active.getAgentId() != null) {
                return agentRepository.findById(active.getAgentId()).orElse(null);
            }
        }
        return agentRepository.findDefaultUserPersona(sessionId).orElse(null);
    }

    private String displayName(Agent agent) {
        if (agent.getNickname() != null && !agent.getNickname().isBlank()) {
            return agent.getNickname();
        }
        return agent.getName();
    }
}
