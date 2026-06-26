package com.chatsystem.service;

import com.chatsystem.model.Agent;
import com.chatsystem.model.Group;
import com.chatsystem.model.ModelConfig;
import com.chatsystem.repository.AgentRepository;
import com.chatsystem.repository.GroupRepository;
import com.chatsystem.repository.ModelConfigRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.ZonedDateTime;
import java.util.*;

/**
 * 群聊业务逻辑层 —— 群聊 CRUD + 成员管理
 *
 * <p>核心职责：
 * <ul>
 *   <li>创建群聊时生成 UUID 作为对外暴露的 group_id</li>
 *   <li>管理群聊成员（添加角色入群、查询成员列表）</li>
 *   <li>业务校验：群名非空、成员不为空、角色必须存在等</li>
 * </ul>
 *
 * @author chat_server
 */
@Service
public class GroupService {

    private static final Logger log = LoggerFactory.getLogger(GroupService.class);

    private final GroupRepository groupRepository;
    private final AgentRepository agentRepository;
    private final RedisService redisService;
    private final JdbcTemplate jdbcTemplate;
    private final ModelConfigRepository modelConfigRepository;

    public GroupService(GroupRepository groupRepository, AgentRepository agentRepository,
                        RedisService redisService, JdbcTemplate jdbcTemplate,
                        ModelConfigRepository modelConfigRepository) {
        this.groupRepository = groupRepository;
        this.agentRepository = agentRepository;
        this.redisService = redisService;
        this.jdbcTemplate = jdbcTemplate;
        this.modelConfigRepository = modelConfigRepository;
    }

    /**
     * 创建群聊
     *
     * <p>处理流程：
     * <ol>
     *   <li>校验群名不能为空</li>
     *   <li>校验成员列表不为空（至少需要一个角色）</li>
     *   <li>校验所有成员角色在数据库中存在</li>
     *   <li>生成 UUID 作为对外暴露的 group_id</li>
     *   <li>在事务中同时写入 groups 表和 group_members 表</li>
     * </ol>
     *
     * @param group    群聊基本定义（名称、主题、场景）
     * @param agentIds 初始成员角色 ID 列表（至少一个）
     * @return 创建成功的群聊对象（含生成的 group_id UUID 和自增 id）
     * @throws IllegalArgumentException 群名/成员验证不通过
     */
    @Transactional
    public Group createGroup(Group group, List<Long> agentIds) {
        // 校验群名不能为空
        if (group.getName() == null || group.getName().trim().isEmpty()) {
            log.error("群聊创建失败: 群聊名称不能为空");
            throw new IllegalArgumentException("群聊名称不能为空");
        }
        // 校验 session_id 不能为空
        if (group.getSessionId() == null || group.getSessionId().trim().isEmpty()) {
            log.error("群聊创建失败: session_id 不能为空");
            throw new IllegalArgumentException("会话 ID（session_id）不能为空");
        }
        // 校验成员列表不为空
        if (agentIds == null || agentIds.isEmpty()) {
            log.error("群聊创建失败: 成员列表不能为空, name={}", group.getName());
            throw new IllegalArgumentException("群聊成员列表不能为空，至少需要一个角色");
        }

        // 校验所有成员角色存在
        List<Agent> validAgents = agentRepository.findByIds(agentIds);
        if (validAgents.size() != agentIds.size()) {
            log.error("群聊创建失败: 部分角色 ID 不存在, 请求={}, 找到={}", agentIds, validAgents.size());
            throw new IllegalArgumentException("部分成员角色不存在，请检查角色列表");
        }

        // 校验所有成员为 AI 角色
        for (Agent a : validAgents) {
            if (!"AI".equals(a.getCharType())) {
                log.error("群聊创建失败: 成员必须是 AI 角色, name={}, charType={}", a.getName(), a.getCharType());
                throw new IllegalArgumentException("群聊成员只能是 AI 角色，用户人设请在「我的」页面管理");
            }
        }

        // 生成 UUID 作为业务群聊 ID
        String groupUuid = UUID.randomUUID().toString();
        group.setGroupId(groupUuid);
        group.setName(group.getName().trim());
        // 如果 topic 为空，设置默认值
        if (group.getTopic() == null || group.getTopic().trim().isEmpty()) {
            group.setTopic("未指定主题");
        }
        // 生成创建时间
        group.setCreatedAt(ZonedDateTime.now().toString());
        // FP17：设置默认配置值
        if (group.getMaxParallelResponders() == null) {
            group.setMaxParallelResponders(3);
        }
        if (group.getHistoryMessageLimit() == null) {
            group.setHistoryMessageLimit(10);
        }

        // 写入 groups 表
        groupRepository.insert(group);
        log.info("群聊记录写入成功: group_id={}, name={}", groupUuid, group.getName());

        // 写入 group_members 表：第一个成员设为主持人
        for (int i = 0; i < agentIds.size(); i++) {
            Long agentId = agentIds.get(i);
            boolean isHost = (i == 0); // 第一个成员默认为主持人
            groupRepository.addMember(groupUuid, agentId, isHost);
        }

        // 返回群聊信息（附带成员）
        log.info("群聊创建成功: group_id={}, name={}, 成员数={}, session={}",
                groupUuid, group.getName(), agentIds.size(), group.getSessionId());
        return group;
    }

    /**
     * 查询群聊列表
     *
     * @param sessionId 用户会话 ID（可选，传 null 返回所有群聊）
     * @return 群聊列表
     */
    public List<Group> getAllGroups(String sessionId) {
        log.info("查询群聊列表: session={}", sessionId != null ? sessionId : "全部");
        return groupRepository.findAll(sessionId);
    }

    /**
     * 按业务 ID 查询群聊详情
     *
     * @param groupId 群聊业务 ID（UUID 格式）
     * @return 群聊对象
     * @throws IllegalArgumentException 群聊不存在
     */
    public Group getGroupById(String groupId) {
        log.info("查询群聊详情: group_id={}", groupId);
        return groupRepository.findById(groupId)
                .orElseThrow(() -> {
                    log.error("群聊查询失败: group_id={} 不存在", groupId);
                    return new IllegalArgumentException("群聊不存在，group_id=" + groupId);
                });
    }

    /**
     * 向群聊添加成员（拉角色入群）
     *
     * <p>校验规则：
     * <ul>
     *   <li>群聊必须存在</li>
     *   <li>所有角色必须存在于 agents 表中</li>
     *   <li>已在群中的角色不会重复添加（静默跳过）</li>
     * </ul>
     *
     * @param groupId  群聊业务 ID
     * @param agentIds 待添加的角色 ID 列表
     * @return 实际新添加的角色数量
     */
    @Transactional
    public int addMembers(String groupId, List<Long> agentIds) {
        // 校验群聊存在
        Group group = getGroupById(groupId);

        if (agentIds == null || agentIds.isEmpty()) {
            log.error("添加成员失败: agent_ids 不能为空, group_id={}", groupId);
            throw new IllegalArgumentException("角色 ID 列表不能为空");
        }

        // 校验所有角色存在
        List<Agent> validAgents = agentRepository.findByIds(agentIds);
        if (validAgents.size() != agentIds.size()) {
            log.error("添加成员失败: 部分角色 ID 不存在, 请求={}, 找到={}", agentIds, validAgents.size());
            throw new IllegalArgumentException("部分角色不存在，请检查角色列表");
        }

        int addedCount = 0;
        for (Long agentId : agentIds) {
            // 跳过已在群中的角色（addMember 内部已做去重检查）
            int result = groupRepository.addMember(groupId, agentId, false);
            if (result > 0) {
                addedCount++;
            }
        }

        log.info("成员添加完成: group_id={}, 请求数={}, 实际新增={}",
                groupId, agentIds.size(), addedCount);
        return addedCount;
    }

    /**
     * 获取群聊成员列表
     *
     * @param groupId 群聊业务 ID（UUID 格式）
     * @return 该群聊所有角色成员列表
     */
    public List<Agent> getMembers(String groupId) {
        // 先校验群聊存在
        getGroupById(groupId);
        log.info("查询群聊成员: group_id={}", groupId);
        return groupRepository.getMembers(groupId);
    }

    /**
     * 删除群聊及其关联数据（消息、成员关系、摘要）
     *
     * @param groupId 群聊业务 ID（UUID 格式）
     * @throws IllegalArgumentException 群聊不存在
     */
    @Transactional
    public void deleteGroup(String groupId) {
        getGroupById(groupId);
        int rows = groupRepository.delete(groupId);
        log.info("群聊删除完成: group_id={}, 影响行数={}", groupId, rows);
    }

    /**
     * 更新群聊基本信息（名称、主题、场景）
     *
     * @param groupId 群聊业务 ID
     * @param name    新名称
     * @param topic   新主题
     * @param scenario 新场景描述
     * @return 更新后的群聊对象
     */
    @Transactional
    public Group updateGroup(String groupId, String name, String topic, String scenario,
                              Integer maxParallelResponders, Integer historyMessageLimit) {
        Group group = getGroupById(groupId);
        group.setName(name != null ? name.trim() : group.getName());
        group.setTopic(topic != null ? topic.trim() : group.getTopic());
        group.setScenario(scenario != null ? scenario.trim() : group.getScenario());
        if (maxParallelResponders != null && maxParallelResponders >= 1 && maxParallelResponders <= 10) {
            group.setMaxParallelResponders(maxParallelResponders);
        }
        if (historyMessageLimit != null && historyMessageLimit >= 1 && historyMessageLimit <= 50) {
            group.setHistoryMessageLimit(historyMessageLimit);
        }
        groupRepository.update(group);
        log.info("群聊更新完成: group_id={}, name={}", groupId, group.getName());
        return group;
    }

    /**
     * 从群聊中移除指定成员
     *
     * @param groupId 群聊业务 ID
     * @param agentId 角色 ID
     */
    @Transactional
    public void removeMember(String groupId, Long agentId) {
        getGroupById(groupId);
        String sql = "DELETE FROM group_members WHERE group_id = ? AND agent_id = ?";
        // 通过 repository 执行删除，这里直接操作即可
        groupRepository.deleteMember(groupId, agentId);
        log.info("成员移除: group_id={}, agent_id={}", groupId, agentId);
    }

    // ================================================================
    // 群档案（Group Profile）—— 供智能体查询的群基础素材
    // ================================================================

    /**
     * 组装群档案：群基本信息 + 成员详细列表（含模型配置）。
     *
     * @param groupId 群聊业务 ID
     * @return 群档案 Map
     */
    public Map<String, Object> buildGroupProfile(String groupId) {
        Group group = getGroupById(groupId);
        Map<String, Object> profile = new LinkedHashMap<>();

        // 群基本信息
        profile.put("group_id", group.getGroupId());
        profile.put("name", group.getName());
        profile.put("topic", group.getTopic());
        profile.put("scenario", group.getScenario() != null ? group.getScenario() : "");
        profile.put("session_id", group.getSessionId() != null ? group.getSessionId() : "");
        profile.put("max_parallel_responders", group.getMaxParallelResponders() != null ? group.getMaxParallelResponders() : 3);
        profile.put("history_message_limit", group.getHistoryMessageLimit() != null ? group.getHistoryMessageLimit() : 10);
        profile.put("created_at", group.getCreatedAt() != null ? group.getCreatedAt() : "");

        // 成员列表（含 is_host + 模型配置）
        List<Map<String, Object>> members = queryMembersWithHost(groupId);
        profile.put("members", members);

        profile.put("synced_at", ZonedDateTime.now().toString());
        log.info("群档案组装完成: groupId={}, 成员数={}", groupId, members.size());
        return profile;
    }

    /**
     * 将群档案同步到 Redis
     *
     * @param groupId 群聊业务 ID
     */
    public void syncGroupProfileToRedis(String groupId) {
        Map<String, Object> profile = buildGroupProfile(groupId);
        redisService.saveGroupProfile(groupId, profile);
    }

    /**
     * 查询群成员详细信息（含 is_host 标记和模型配置）
     */
    private List<Map<String, Object>> queryMembersWithHost(String groupId) {
        try {
            String sql = """
                SELECT a.id, a.name, a.system_prompt, a.tags,
                       a.nickname, a.avatar, a.gender, a.personality,
                       a.hobbies, a.birth_date, a.char_type, a.model_config_id,
                       gm.is_host
                FROM group_members gm
                JOIN agents a ON gm.agent_id = a.id
                WHERE gm.group_id = ?
                ORDER BY gm.is_host DESC, a.name ASC
                """;
            List<Map<String, Object>> rows = jdbcTemplate.queryForList(sql, groupId);
            List<Map<String, Object>> members = new ArrayList<>();
            for (Map<String, Object> row : rows) {
                Map<String, Object> member = new LinkedHashMap<>();
                Object agentIdObj = row.get("id");
                member.put("agent_id", agentIdObj instanceof Number n ? n.longValue() : null);
                member.put("name", row.getOrDefault("name", ""));
                member.put("nickname", row.getOrDefault("nickname", ""));
                member.put("avatar", row.getOrDefault("avatar", ""));
                member.put("gender", row.getOrDefault("gender", ""));
                member.put("personality", row.getOrDefault("personality", ""));
                member.put("system_prompt", row.getOrDefault("system_prompt", ""));

                // hobbies 拆分
                Object hobbiesObj = row.get("hobbies");
                List<String> hobbyList = new ArrayList<>();
                if (hobbiesObj != null) {
                    for (String h : hobbiesObj.toString().split(",")) {
                        String trimmed = h.trim();
                        if (!trimmed.isEmpty()) hobbyList.add(trimmed);
                    }
                }
                member.put("hobbies", hobbyList);

                // tags 拆分
                Object tagsObj = row.get("tags");
                List<String> tagList = new ArrayList<>();
                if (tagsObj != null) {
                    for (String t : tagsObj.toString().split(",")) {
                        String trimmed = t.trim();
                        if (!trimmed.isEmpty()) tagList.add(trimmed);
                    }
                }
                member.put("tags", tagList);

                member.put("birth_date", row.getOrDefault("birth_date", ""));
                String charType = row.get("char_type") != null ? row.get("char_type").toString() : "AI";
                member.put("char_type", charType.isEmpty() ? "AI" : charType);
                member.put("is_host", row.get("is_host") instanceof Number n && n.intValue() == 1);

                // 角色绑定的模型配置
                Object modelConfigIdObj = row.get("model_config_id");
                if (modelConfigIdObj != null && modelConfigIdObj instanceof Number n) {
                    try {
                        Optional<ModelConfig> mcOpt = modelConfigRepository.findById(n.longValue());
                        if (mcOpt.isPresent()) {
                            ModelConfig mc = mcOpt.get();
                            Map<String, Object> mcMap = new LinkedHashMap<>();
                            mcMap.put("provider", mc.getProvider() != null ? mc.getProvider() : "openai");
                            mcMap.put("model", mc.getModel());
                            mcMap.put("base_url", mc.getBaseUrl());
                            mcMap.put("api_key", mc.getApiKey());
                            member.put("model_config", mcMap);
                        }
                    } catch (Exception e) {
                        log.warn("读取成员 {} 的模型配置失败: {}", member.get("name"), e.getMessage());
                    }
                }

                members.add(member);
            }
            return members;
        } catch (Exception e) {
            log.error("查询群成员详情失败: groupId={}, error={}", groupId, e.getMessage(), e);
            return List.of();
        }
    }
}
