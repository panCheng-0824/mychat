package com.chatsystem.repository;

import com.chatsystem.model.Agent;
import com.chatsystem.model.Group;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Repository;

import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;

/**
 * 群聊数据访问层 —— 负责 groups 表和 group_members 表的 CRUD 操作
 *
 * <p>群聊操作涉及两张表：
 * <ul>
 *   <li>groups：群聊基本定义（名称、主题、场景）</li>
 *   <li>group_members：群聊与角色的多对多关系（成员 + 主持人标识）</li>
 * </ul>
 *
 * @author chat_server
 */
@Repository
public class GroupRepository {

    private static final Logger log = LoggerFactory.getLogger(GroupRepository.class);

    private final JdbcTemplate jdbcTemplate;

    public GroupRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    /**
     * 群聊行映射器
     */
    private static final class GroupRowMapper implements RowMapper<Group> {
        @Override
        public Group mapRow(ResultSet rs, int rowNum) throws SQLException {
            Group group = new Group();
            group.setId(rs.getLong("id"));
            group.setGroupId(rs.getString("group_id"));
            group.setSessionId(rs.getString("session_id"));
            group.setName(rs.getString("name"));
            group.setTopic(rs.getString("topic"));
            group.setScenario(rs.getString("scenario"));
            group.setMaxParallelResponders(rs.getInt("max_parallel_responders"));
            group.setHistoryMessageLimit(rs.getInt("history_message_limit"));
            group.setCreatedAt(rs.getString("created_at"));
            return group;
        }
    }

    /**
     * 加入成员信息行映射器 —— 仅映射 agent_id 和 is_host 两列
     */
    private static final class MemberInfo {
        final Long agentId;
        final boolean isHost;

        MemberInfo(Long agentId, boolean isHost) {
            this.agentId = agentId;
            this.isHost = isHost;
        }
    }

    /**
     * 插入一个新群聊，数据库自动回填自增主键 id
     *
     * @param group 待插入的群聊对象（group_id 应为预生成的 UUID）
     * @return 受影响的行数（正常为 1）
     */
    public int insert(Group group) {
        String sql = """
            INSERT INTO groups (group_id, session_id, name, topic, scenario, max_parallel_responders, history_message_limit, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """;

        KeyHolder keyHolder = new GeneratedKeyHolder();
        int rows = jdbcTemplate.update(connection -> {
            PreparedStatement ps = connection.prepareStatement(sql, Statement.RETURN_GENERATED_KEYS);
            ps.setString(1, group.getGroupId());
            ps.setString(2, group.getSessionId());
            ps.setString(3, group.getName());
            ps.setString(4, group.getTopic());
            ps.setString(5, group.getScenario());
            ps.setObject(6, group.getMaxParallelResponders() != null ? group.getMaxParallelResponders() : 3);
            ps.setObject(7, group.getHistoryMessageLimit() != null ? group.getHistoryMessageLimit() : 10);
            ps.setString(8, group.getCreatedAt());
            return ps;
        }, keyHolder);

        if (keyHolder.getKey() != null) {
            group.setId(keyHolder.getKey().longValue());
        }
        log.info("群聊创建成功: group_id={}, name={}, session={}",
                group.getGroupId(), group.getName(), group.getSessionId());
        return rows;
    }

    /**
     * 查询所有群聊（按创建时间倒序）
     *
     * @param sessionId 用户会话 ID（传 null 表示不按 session 过滤）
     * @return 群聊列表，无数据时返回空列表
     */
    public List<Group> findAll(String sessionId) {
        if (sessionId != null && !sessionId.isEmpty()) {
            String sql = """
                SELECT id, group_id, session_id, name, topic, scenario, max_parallel_responders, history_message_limit, created_at
                FROM groups WHERE session_id = ? ORDER BY created_at DESC
                """;
            return jdbcTemplate.query(sql, new GroupRowMapper(), sessionId);
        }
        String sql = """
            SELECT id, group_id, session_id, name, topic, scenario, max_parallel_responders, history_message_limit, created_at
            FROM groups ORDER BY created_at DESC
            """;
        return jdbcTemplate.query(sql, new GroupRowMapper());
    }

    /**
     * 按业务群聊 ID（group_id UUID）查询群聊
     *
     * @param groupId 业务群聊 ID（UUID 格式）
     * @return 包含群聊的 Optional，不存在时返回 Optional.empty()
     */
    public Optional<Group> findById(String groupId) {
        String sql = """
            SELECT id, group_id, session_id, name, topic, scenario, max_parallel_responders, history_message_limit, created_at
            FROM groups WHERE group_id = ?
            """;
        List<Group> result = jdbcTemplate.query(sql, new GroupRowMapper(), groupId);
        if (result.isEmpty()) {
            log.debug("群聊查询: group_id={} 不存在", groupId);
            return Optional.empty();
        }
        log.debug("群聊查询: group_id={}, name={}", groupId, result.get(0).getName());
        return Optional.of(result.get(0));
    }

    /**
     * 向群聊添加一个角色成员
     *
     * @param groupId 群聊业务 ID
     * @param agentId 角色主键 ID
     * @param isHost  是否为主持人（true=主持人，false=普通成员）
     * @return 受影响的行数（正常为 1）
     */
    public int addMember(String groupId, Long agentId, boolean isHost) {
        // 先检查是否已存在，避免重复添加
        String checkSql = "SELECT COUNT(*) FROM group_members WHERE group_id = ? AND agent_id = ?";
        Integer count = jdbcTemplate.queryForObject(checkSql, Integer.class, groupId, agentId);
        if (count != null && count > 0) {
            log.info("角色已在群聊中: group_id={}, agent_id={}, 跳过重复添加", groupId, agentId);
            return 0;
        }

        String sql = "INSERT INTO group_members (group_id, agent_id, is_host) VALUES (?, ?, ?)";
        int rows = jdbcTemplate.update(sql, groupId, agentId, isHost ? 1 : 0);
        log.info("成员添加成功: group_id={}, agent_id={}, isHost={}", groupId, agentId, isHost);
        return rows;
    }

    /**
     * 获取群聊的所有成员信息列表
     *
     * <p>返回成员的 agent_id 和 is_host 标识，业务层可据此查询 Agent 完整信息。
     *
     * @param groupId 群聊业务 ID
     * @return 成员信息列表（agentId + isHost），无成员时返回空列表
     */
    public List<MemberInfo> getMemberInfos(String groupId) {
        String sql = "SELECT agent_id, is_host FROM group_members WHERE group_id = ?";
        return jdbcTemplate.query(sql, (rs, rowNum) -> {
            Long agentId = rs.getLong("agent_id");
            boolean isHost = rs.getInt("is_host") == 1;
            return new MemberInfo(agentId, isHost);
        }, groupId);
    }

    /**
     * 获取群聊的所有角色成员（Agent 完整信息列表）
     *
     * <p>通过 JOIN 查询一次性获取成员的完整角色信息，避免 N+1 查询问题。
     *
     * @param groupId 群聊业务 ID
     * @return 该群聊所有角色成员的 Agent 列表
     */
    public List<Agent> getMembers(String groupId) {
        // 先查成员关系，再批量查角色信息
        List<MemberInfo> memberInfos = getMemberInfos(groupId);
        if (memberInfos.isEmpty()) {
            return List.of();
        }

        // 提取 agent_id 列表
        List<Long> agentIds = memberInfos.stream().map(m -> m.agentId).toList();

        // 批量查询角色信息
        String placeholders = String.join(",", agentIds.stream().map(id -> "?").toArray(String[]::new));
        String sql = """
            SELECT a.id, a.session_id, a.name, a.system_prompt, a.tags, a.created_at,
                   a.nickname, a.avatar, a.personality, a.char_type,
                   a.gender, a.hobbies, a.birth_date,
                   gm.is_host
            FROM agents a
            INNER JOIN group_members gm ON a.id = gm.agent_id AND gm.group_id = ?
            WHERE a.id IN (
            """ + placeholders + ") AND (a.char_type IS NULL OR a.char_type = 'AI' OR a.char_type = '')";

        // 构建参数：第一个是 groupId，后面是 agentIds
        List<Object> params = new ArrayList<>();
        params.add(groupId);
        params.addAll(agentIds);

        List<Agent> agents = jdbcTemplate.query(sql, (rs, rowNum) -> {
            Agent agent = new Agent();
            agent.setId(rs.getLong("id"));
            agent.setSessionId(rs.getString("session_id"));
            agent.setName(rs.getString("name"));
            agent.setSystemPrompt(rs.getString("system_prompt"));
            agent.setTags(rs.getString("tags"));
            agent.setNickname(rs.getString("nickname"));
            agent.setAvatar(rs.getString("avatar"));
            agent.setPersonality(rs.getString("personality"));
            agent.setGender(rs.getString("gender"));
            agent.setHobbies(rs.getString("hobbies"));
            agent.setBirthDate(rs.getString("birth_date"));
            agent.setCharType(rs.getString("char_type") != null ? rs.getString("char_type") : "AI");
            agent.setCreatedAt(rs.getString("created_at"));
            return agent;
        }, params.toArray());

        log.debug("群聊成员查询: group_id={}, 成员数={}", groupId, agents.size());
        return agents;
    }

    /**
     * 检查群聊中是否包含指定角色的成员
     *
     * @param groupId 群聊业务 ID
     * @param agentId 角色主键 ID
     * @return true 表示该角色已在群聊中
     */
    public boolean hasMember(String groupId, Long agentId) {
        String sql = "SELECT COUNT(*) FROM group_members WHERE group_id = ? AND agent_id = ?";
        Integer count = jdbcTemplate.queryForObject(sql, Integer.class, groupId, agentId);
        return count != null && count > 0;
    }

    /**
     * 删除群聊及其所有成员关系（先删成员再删群聊）
     *
     * @param groupId 群聊业务 ID（UUID 格式）
     * @return 受影响的行数
     */
    public int delete(String groupId) {
        jdbcTemplate.update("DELETE FROM group_members WHERE group_id = ?", groupId);
        jdbcTemplate.update("DELETE FROM messages WHERE group_id = ?", groupId);
        jdbcTemplate.update("DELETE FROM summaries WHERE group_id = ?", groupId);
        int rows = jdbcTemplate.update("DELETE FROM groups WHERE group_id = ?", groupId);
        log.info("群聊删除成功: group_id={}, 影响行数={}", groupId, rows);
        return rows;
    }

    /**
     * 更新群聊基本信息（名称、主题、场景）
     *
     * @param group 包含新值的群聊对象
     * @return 受影响的行数
     */
    public int update(Group group) {
        String sql = "UPDATE groups SET name = ?, topic = ?, scenario = ?, max_parallel_responders = ?, history_message_limit = ? WHERE group_id = ?";
        int rows = jdbcTemplate.update(sql,
                group.getName(), group.getTopic(), group.getScenario(), group.getMaxParallelResponders() != null ? group.getMaxParallelResponders() : 3, group.getHistoryMessageLimit() != null ? group.getHistoryMessageLimit() : 10, group.getGroupId());
        log.info("群聊更新成功: group_id={}, 影响行数={}", group.getGroupId(), rows);
        return rows;
    }

    /**
     * 从群聊中移除指定成员
     *
     * @param groupId 群聊业务 ID
     * @param agentId 角色 ID
     * @return 受影响的行数
     */
    public int deleteMember(String groupId, Long agentId) {
        int rows = jdbcTemplate.update(
                "DELETE FROM group_members WHERE group_id = ? AND agent_id = ?", groupId, agentId);
        log.info("成员移除: group_id={}, agent_id={}, 影响行数={}", groupId, agentId, rows);
        return rows;
    }
}
