package com.chatsystem.service;

import com.chatsystem.model.Agent;
import com.chatsystem.model.ModelConfig;
import com.chatsystem.repository.AgentRepository;
import com.chatsystem.repository.DigitalHumanRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.time.ZonedDateTime;
import java.util.List;
import java.util.Optional;

/**
 * 角色业务逻辑层
 *
 * <p>AI 角色全局共享；USER 角色按登录用户隔离（session_id 列存 username）。
 */
@Service
public class AgentService {

    private static final Logger log = LoggerFactory.getLogger(AgentService.class);

    private final AgentRepository agentRepository;
    private final ModelConfigService modelConfigService;
    private final DigitalHumanRepository digitalHumanRepository;

    public AgentService(AgentRepository agentRepository, ModelConfigService modelConfigService,
                        DigitalHumanRepository digitalHumanRepository) {
        this.agentRepository = agentRepository;
        this.modelConfigService = modelConfigService;
        this.digitalHumanRepository = digitalHumanRepository;
    }

    /**
     * 创建角色：AI 全局共享，USER 绑定当前用户
     */
    public Agent createAgent(Agent agent, String username) {
        if (agent.getName() == null || agent.getName().trim().isEmpty()) {
            throw new IllegalArgumentException("角色名称不能为空");
        }
        boolean isUser = "USER".equals(agent.getCharType());
        if (!isUser &&
            (agent.getSystemPrompt() == null || agent.getSystemPrompt().trim().isEmpty())) {
            throw new IllegalArgumentException("角色系统提示词（system_prompt）不能为空");
        }

        String trimmedName = agent.getName().trim();
        if (isUser) {
            if (username == null || username.isBlank()) {
                throw new IllegalArgumentException("创建用户人设需要登录");
            }
            agent.setSessionId(username);
            Optional<Agent> existing = agentRepository.findByNameAndSession(trimmedName, username);
            if (existing.isPresent()) {
                throw new IllegalArgumentException("角色名称 \"" + trimmedName + "\" 已存在，请使用其他名称");
            }
        } else {
            agent.setCharType("AI");
            agent.setSessionId("");
            Optional<Agent> existing = agentRepository.findAiByName(trimmedName);
            if (existing.isPresent()) {
                throw new IllegalArgumentException("角色名称 \"" + trimmedName + "\" 已存在，请使用其他名称");
            }
        }

        agent.setName(trimmedName);
        agent.setCreatedAt(ZonedDateTime.now().toString());
        validateModelBindings(agent);
        validateAvatarBindings(agent);

        if (isUser) {
            if (agent.getSystemPrompt() == null) agent.setSystemPrompt("");
            long userCount = agentRepository.countBySessionAndType(username, "USER");
            if (userCount == 0) {
                agent.setIsDefault(1);
            } else if (agent.getIsDefault() == null) {
                agent.setIsDefault(0);
            }
        } else {
            agent.setIsDefault(0);
        }

        agentRepository.insert(agent);
        log.info("角色创建成功: id={}, name={}, type={}", agent.getId(), agent.getName(), agent.getCharType());
        return agent;
    }

    public List<Agent> getAllAgents(String charType, String username) {
        log.info("查询角色列表: charType={}, user={}", charType, username);
        if (charType != null && !charType.isBlank()) {
            String type = charType.trim().toUpperCase();
            if ("AI".equals(type)) {
                return agentRepository.findAiAgents();
            }
            return agentRepository.findUserAgents(username);
        }
        return agentRepository.findAiAgents();
    }

    public List<Agent> getAiAgents() {
        return agentRepository.findAiAgents();
    }

    public List<Agent> getUserPersonas(String username) {
        return agentRepository.findUserAgents(username);
    }

    public Agent getAgentById(Long id) {
        return agentRepository.findById(id)
                .orElseThrow(() -> new IllegalArgumentException("角色不存在，id=" + id));
    }

    public Agent updateAgent(Long id, Agent newAgent) {
        Agent existing = getAgentById(id);

        if (newAgent.getName() == null || newAgent.getName().trim().isEmpty()) {
            throw new IllegalArgumentException("角色名称不能为空");
        }
        if (!"USER".equals(newAgent.getCharType()) && !"USER".equals(existing.getCharType()) &&
            (newAgent.getSystemPrompt() == null || newAgent.getSystemPrompt().trim().isEmpty())) {
            throw new IllegalArgumentException("角色系统提示词（system_prompt）不能为空");
        }

        String newName = newAgent.getName().trim();
        if (!newName.equals(existing.getName())) {
            if ("USER".equals(existing.getCharType())) {
                Optional<Agent> duplicate = agentRepository.findByNameAndSession(newName, existing.getSessionId());
                if (duplicate.isPresent() && !duplicate.get().getId().equals(id)) {
                    throw new IllegalArgumentException("角色名称 \"" + newName + "\" 已被其他角色使用");
                }
            } else {
                Optional<Agent> duplicate = agentRepository.findAiByName(newName);
                if (duplicate.isPresent() && !duplicate.get().getId().equals(id)) {
                    throw new IllegalArgumentException("角色名称 \"" + newName + "\" 已被其他角色使用");
                }
            }
        }

        newAgent.setId(id);
        newAgent.setSessionId(existing.getSessionId());
        newAgent.setCreatedAt(existing.getCreatedAt());
        newAgent.setName(newName);
        if (newAgent.getIsDefault() == null) {
            newAgent.setIsDefault(existing.getIsDefault());
        }
        if (newAgent.getCharType() == null || newAgent.getCharType().isBlank()) {
            newAgent.setCharType(existing.getCharType());
        }
        validateModelBindings(newAgent);
        validateAvatarBindings(newAgent);

        int rows = agentRepository.update(newAgent);
        if (rows == 0) {
            throw new RuntimeException("角色更新失败，请重试");
        }

        log.info("角色更新成功: id={}, name={}", id, newName);
        return newAgent;
    }

    public void deleteAgent(Long id) {
        getAgentById(id);
        int rows = agentRepository.delete(id);
        if (rows == 0) {
            throw new RuntimeException("角色删除失败，请重试");
        }
        log.info("角色删除成功: id={}", id);
    }

    public void setDefaultPersona(Long id, String username) {
        Agent agent = getAgentById(id);
        if (!"USER".equals(agent.getCharType())) {
            throw new IllegalArgumentException("只有用户人设可以设为默认");
        }
        if (!agent.getSessionId().equals(username)) {
            throw new IllegalArgumentException("无权操作此人设");
        }
        agentRepository.setDefaultUserPersona(username, id);
        log.info("默认用户人设: id={}, name={}", id, agent.getName());
    }

    /** 校验角色绑定的 text / asr / tts 模型配置类型正确 */
    private void validateModelBindings(Agent agent) {
        if (agent.getModelConfigId() != null) {
            modelConfigService.getTextModelById(agent.getModelConfigId());
        }
        if (agent.getAsrModelConfigId() != null) {
            modelConfigService.getAsrModelById(agent.getAsrModelConfigId());
        }
        if (agent.getTtsModelConfigId() != null) {
            modelConfigService.getTtsModelById(agent.getTtsModelConfigId());
            validateAgentTtsSpeaker(agent);
        } else {
            agent.setTtsSpeaker("");
        }
    }

    private void validateAgentTtsSpeaker(Agent agent) {
        String speaker = agent.getTtsSpeaker() != null ? agent.getTtsSpeaker().trim() : "";
        ModelConfig ttsModel = modelConfigService.getTtsModelById(agent.getTtsModelConfigId());
        java.util.List<String> options = ModelConfigService.parseSpeakerOptions(ttsModel.getTtsSpeakerOptions());
        if (options.isEmpty()) {
            // 尚无 Speaker / 克隆音色时允许先保存；LiteAvatar 合成前仍需补齐
            agent.setTtsSpeaker(speaker);
            return;
        }
        if (speaker.isBlank()) {
            throw new IllegalArgumentException("已绑定 TTS 模型，请选择音色 / Speaker");
        }
        if (!options.contains(speaker)) {
            throw new IllegalArgumentException("所选音色不在该 TTS 模型的选项列表中");
        }
        agent.setTtsSpeaker(speaker);
    }

    /** 校验数字人引擎绑定：需绑定已上线的数字人角色卡；liteavatar/liveact 需额外绑定 TTS */
    private void validateAvatarBindings(Agent agent) {
        String engine = agent.getAvatarEngine() != null ? agent.getAvatarEngine().trim().toLowerCase() : "";
        if (engine.isEmpty() || "none".equals(engine)) {
            // 不使用数字人（用户形象 或 AI 角色未选择数字人引擎）
            agent.setAvatarEngine(engine.isEmpty() ? "none" : "none");
            agent.setDigitalHumanId("");
            return;
        }
        if (!"live2d".equals(engine) && !"liteavatar".equals(engine) && !"liveact".equals(engine)) {
            throw new IllegalArgumentException("avatar_engine 仅支持 live2d、liteavatar 或 liveact");
        }
        agent.setAvatarEngine(engine);

        String dhId = agent.getDigitalHumanId() != null ? agent.getDigitalHumanId().trim() : "";
        if (dhId.isEmpty()) {
            throw new IllegalArgumentException("需选择数字人角色卡");
        }
        digitalHumanRepository.findById(dhId)
                .orElseThrow(() -> new IllegalArgumentException("数字人角色卡不存在: " + dhId));
        agent.setDigitalHumanId(dhId);

        // Live2D 从卡片推导模型名，不需要 TTS
        if ("live2d".equals(engine)) {
            return;
        }

        // LiteAvatar / LiveAct 需要 TTS
        if (agent.getTtsModelConfigId() == null) {
            throw new IllegalArgumentException("LiteAvatar / LiveAct 模式需绑定 TTS 模型");
        }
    }
}
