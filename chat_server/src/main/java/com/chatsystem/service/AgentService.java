package com.chatsystem.service;

import com.chatsystem.model.Agent;
import com.chatsystem.repository.AgentRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.time.ZonedDateTime;
import java.util.List;
import java.util.Optional;

/**
 * 角色业务逻辑层 —— 角色 CRUD + 业务校验
 *
 * <p>核心校验规则：
 * <ul>
 *   <li>角色名称不能为空</li>
 *   <li>角色名称在同一 session 下必须唯一</li>
 *   <li>system_prompt 不能为空</li>
 *   <li>更新/删除前检查角色是否存在</li>
 * </ul>
 *
 * @author chat_server
 */
@Service
public class AgentService {

    private static final Logger log = LoggerFactory.getLogger(AgentService.class);

    private final AgentRepository agentRepository;

    public AgentService(AgentRepository agentRepository) {
        this.agentRepository = agentRepository;
    }

    /**
     * 创建新角色
     *
     * <p>校验流程：
     * <ol>
     *   <li>校验名称不能为空</li>
     *   <li>校验 system_prompt 不能为空</li>
     *   <li>校验同一 session 下名称唯一性</li>
     *   <li>生成创建时间戳，写入数据库</li>
     * </ol>
     *
     * @param agent 待创建的角色对象（id 字段会被自动填充）
     * @return 创建成功后的角色（含数据库生成的自增 id）
     * @throws IllegalArgumentException 名称/提示词为空、名称重复
     */
    public Agent createAgent(Agent agent) {
        // 校验：名称不能为空
        if (agent.getName() == null || agent.getName().trim().isEmpty()) {
            log.error("角色创建失败: 角色名称不能为空");
            throw new IllegalArgumentException("角色名称不能为空");
        }
        // 校验：system_prompt 不能为空（USER 类型可跳过）
        if (!"USER".equals(agent.getCharType()) &&
            (agent.getSystemPrompt() == null || agent.getSystemPrompt().trim().isEmpty())) {
            log.error("角色创建失败: system_prompt 不能为空, name={}", agent.getName());
            throw new IllegalArgumentException("角色系统提示词（system_prompt）不能为空");
        }
        // 校验：session_id 不能为空
        if (agent.getSessionId() == null || agent.getSessionId().trim().isEmpty()) {
            log.error("角色创建失败: session_id 不能为空, name={}", agent.getName());
            throw new IllegalArgumentException("会话 ID（session_id）不能为空");
        }

        // 名称唯一性校验：同一 session 下角色名不得重复
        String trimmedName = agent.getName().trim();
        Optional<Agent> existing = agentRepository.findByNameAndSession(trimmedName, agent.getSessionId());
        if (existing.isPresent()) {
            log.error("角色创建失败: 同一 session 下已存在同名角色, name={}, session={}",
                    trimmedName, agent.getSessionId());
            throw new IllegalArgumentException(
                    "角色名称 \"" + trimmedName + "\" 已存在，请使用其他名称");
        }

        // 去除名称首尾空白
        agent.setName(trimmedName);
        // 生成创建时间
        agent.setCreatedAt(ZonedDateTime.now().toString());

        // 用户人设：首个自动设为默认
        if ("USER".equals(agent.getCharType())) {
            if (agent.getSystemPrompt() == null) agent.setSystemPrompt("");
            long userCount = agentRepository.countBySessionAndType(agent.getSessionId(), "USER");
            if (userCount == 0) {
                agent.setIsDefault(1);
            } else if (agent.getIsDefault() == null) {
                agent.setIsDefault(0);
            }
        } else {
            agent.setCharType("AI");
            agent.setIsDefault(0);
        }

        agentRepository.insert(agent);
        log.info("角色创建成功: id={}, name={}, session={}", agent.getId(), agent.getName(), agent.getSessionId());
        return agent;
    }

    /**
     * 获取角色列表
     *
     * @param sessionId 用户会话 ID（可选）
     * @param charType  可选，AI / USER 过滤
     */
    public List<Agent> getAllAgents(String sessionId, String charType) {
        log.info("查询角色列表: session={}, charType={}", sessionId != null ? sessionId : "全部", charType);
        if (charType != null && !charType.isBlank()) {
            return agentRepository.findBySessionAndType(sessionId, charType.trim().toUpperCase());
        }
        return agentRepository.findAll(sessionId);
    }

    /** 仅 AI 角色 */
    public List<Agent> getAiAgents(String sessionId) {
        return getAllAgents(sessionId, "AI");
    }

    /** 用户人设列表 */
    public List<Agent> getUserPersonas(String sessionId) {
        return getAllAgents(sessionId, "USER");
    }

    /**
     * 获取角色列表（兼容旧调用）
     */
    public List<Agent> getAllAgents(String sessionId) {
        return getAllAgents(sessionId, null);
    }

    /**
     * 按 ID 查询角色
     *
     * @param id 角色主键 ID
     * @return 角色对象
     * @throws IllegalArgumentException 角色不存在
     */
    public Agent getAgentById(Long id) {
        log.info("查询角色详情: id={}", id);
        return agentRepository.findById(id)
                .orElseThrow(() -> {
                    log.error("角色查询失败: id={} 不存在", id);
                    return new IllegalArgumentException("角色不存在，id=" + id);
                });
    }

    /**
     * 更新角色信息
     *
     * <p>更新前校验：
     * <ol>
     *   <li>角色必须存在</li>
     *   <li>新名称不能与同一 session 下的其他角色重名</li>
     *   <li>名称和 system_prompt 不能为空</li>
     * </ol>
     *
     * @param id         角色主键 ID
     * @param newAgent   包含更新值的角色对象（id 字段会被设置为传入的 id）
     * @return 更新后的角色对象
     * @throws IllegalArgumentException 角色不存在、名称重复、名称为空等
     */
    public Agent updateAgent(Long id, Agent newAgent) {
        // 校验角色是否存在
        Agent existing = getAgentById(id);

        // 校验名称不为空
        if (newAgent.getName() == null || newAgent.getName().trim().isEmpty()) {
            log.error("角色更新失败: 名称不能为空, id={}", id);
            throw new IllegalArgumentException("角色名称不能为空");
        }
        // 校验 system_prompt 不为空（USER 类型可跳过）
        if (!"USER".equals(newAgent.getCharType()) && !"USER".equals(existing.getCharType()) &&
            (newAgent.getSystemPrompt() == null || newAgent.getSystemPrompt().trim().isEmpty())) {
            log.error("角色更新失败: system_prompt 不能为空, id={}", id);
            throw new IllegalArgumentException("角色系统提示词（system_prompt）不能为空");
        }

        String newName = newAgent.getName().trim();
        // 名称唯一性校验：如果改了名字，检查新名字是否已被其他角色占用
        if (!newName.equals(existing.getName())) {
            Optional<Agent> duplicate = agentRepository.findByNameAndSession(newName, existing.getSessionId());
            if (duplicate.isPresent() && !duplicate.get().getId().equals(id)) {
                log.error("角色更新失败: 名称重复, id={}, newName={}, session={}",
                        id, newName, existing.getSessionId());
                throw new IllegalArgumentException(
                        "角色名称 \"" + newName + "\" 已被其他角色使用");
            }
        }

        // 设置更新值（保留原有的 session_id、created_at、isDefault）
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

        int rows = agentRepository.update(newAgent);
        if (rows == 0) {
            log.error("角色更新失败: 数据库更新返回 0 行, id={}", id);
            throw new RuntimeException("角色更新失败，请重试");
        }

        log.info("角色更新成功: id={}, 旧名称={}, 新名称={}", id, existing.getName(), newName);
        return newAgent;
    }

    /**
     * 删除角色
     *
     * <p>删除前校验角色是否存在。删除操作同时会清除 group_members 中该角色的成员记录。
     *
     * @param id 角色主键 ID
     * @throws IllegalArgumentException 角色不存在
     */
    public void deleteAgent(Long id) {
        // 先校验角色是否存在
        getAgentById(id);

        int rows = agentRepository.delete(id);
        if (rows == 0) {
            log.error("角色删除失败: 数据库删除返回 0 行, id={}", id);
            throw new RuntimeException("角色删除失败，请重试");
        }
        log.info("角色删除成功: id={}", id);
    }

    /** 设置默认用户人设 */
    public void setDefaultPersona(Long id, String sessionId) {
        Agent agent = getAgentById(id);
        if (!"USER".equals(agent.getCharType())) {
            throw new IllegalArgumentException("只有用户人设可以设为默认");
        }
        if (!agent.getSessionId().equals(sessionId)) {
            throw new IllegalArgumentException("无权操作此人设");
        }
        agentRepository.setDefaultUserPersona(sessionId, id);
        log.info("默认用户人设: id={}, name={}", id, agent.getName());
    }
}
