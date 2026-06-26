package com.chatsystem.repository;

import com.chatsystem.model.Summary;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.util.Collections;
import java.util.List;

/**
 * 摘要数据访问层 —— 负责 summaries 表的 CRUD 操作（FP11 新增）
 *
 * <p>摘要表存储三级摘要信息：
 * <ul>
 *   <li>Level 1（轮次笔记）：每轮讨论结束后生成的即时笔记</li>
 *   <li>Level 2（话题摘要）：当话题切换时，将多个 L1 合并为话题级摘要</li>
 *   <li>Level 3（全局综述）：整个群聊对话的全局总结</li>
 * </ul>
 *
 * <p>核心查询：
 * <ul>
 *   <li>按 group_id + level 查询特定级别摘要</li>
 *   <li>按 group_id + topic 查询特定话题的摘要</li>
 *   <li>统计某群聊某级别的摘要数量（用于 L3 触发判断）</li>
 * </ul>
 *
 * @author chat_server
 * @see com.chatsystem.service.SummaryService
 */
@Repository
public class SummaryRepository {

    private static final Logger log = LoggerFactory.getLogger(SummaryRepository.class);

    private final JdbcTemplate jdbcTemplate;

    /**
     * 构造器注入 JdbcTemplate
     *
     * @param jdbcTemplate Spring 自动配置的 JdbcTemplate（基于 SQLite DataSource）
     */
    public SummaryRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    /**
     * 摘要行映射器 —— 将 SQL 查询结果集映射为 Summary 对象
     */
    private static final class SummaryRowMapper implements RowMapper<Summary> {
        @Override
        public Summary mapRow(ResultSet rs, int rowNum) throws SQLException {
            Summary summary = new Summary();
            summary.setId(rs.getLong("id"));
            summary.setGroupId(rs.getString("group_id"));
            summary.setLevel(rs.getInt("level"));
            summary.setTopic(rs.getString("topic"));
            summary.setRoundRange(rs.getString("round_range"));
            summary.setSummaryJson(rs.getString("summary_json"));
            summary.setChatMessageId(rs.getString("chat_message_id"));
            summary.setAgentName(rs.getString("agent_name"));
            summary.setCreatedAt(rs.getString("created_at"));
            return summary;
        }
    }

    /**
     * 插入一条摘要记录
     *
     * <p>根据 L1/L2/L3 级别将摘要写入 SQLite summaries 表。
     * 创建时间使用 ISO 8601 格式的当前时间。
     * 插入成功后数据库自动回填 id 字段（AUTOINCREMENT）。
     *
     * @param summary 待插入的摘要对象（id 字段会被自动填充）
     * @return 受影响的行数（正常为 1）
     */
    public int insert(Summary summary) {
        // 如果未指定创建时间，使用当前 ISO 8601 时间
        if (summary.getCreatedAt() == null || summary.getCreatedAt().isEmpty()) {
            summary.setCreatedAt(ZonedDateTime.now().format(DateTimeFormatter.ISO_OFFSET_DATE_TIME));
        }

        String sql = """
            INSERT INTO summaries (group_id, level, topic, round_range, summary_json, chat_message_id, agent_name, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """;
        int rows = jdbcTemplate.update(sql,
                summary.getGroupId(),
                summary.getLevel(),
                summary.getTopic(),
                summary.getRoundRange(),
                summary.getSummaryJson(),
                summary.getChatMessageId() != null ? summary.getChatMessageId() : "",
                summary.getAgentName() != null ? summary.getAgentName() : "",
                summary.getCreatedAt()
        );
        log.debug("摘要写入成功: group_id={}, level={}, topic={}, rows={}",
                summary.getGroupId(), summary.getLevel(), summary.getTopic(), rows);
        return rows;
    }

    /**
     * 按群聊 ID 和摘要级别查询摘要列表（按创建时间倒序）
     *
     * <p>查询场景：
     * <ul>
     *   <li>ContextBuilder 查询 L1/L2/L3 摘要用于上下文组装</li>
     *   <li>SummaryService 收集所有 L1 用于生成 L2</li>
     *   <li>SummaryService 统计 L2 数量用于触发 L3</li>
     * </ul>
     *
     * @param groupId 群聊业务 ID（UUID 格式）
     * @param level   摘要级别（1/2/3）
     * @return 摘要列表（按 created_at 倒序），无数据时返回空列表
     */
    public List<Summary> findByGroupIdAndLevel(String groupId, int level) {
        String sql = """
            SELECT id, group_id, level, topic, round_range, summary_json, chat_message_id, agent_name, created_at
            FROM summaries
            WHERE group_id = ? AND level = ?
            ORDER BY created_at DESC
            """;
        try {
            List<Summary> result = jdbcTemplate.query(sql, new SummaryRowMapper(), groupId, level);
            log.debug("摘要查询: group_id={}, level={}, 结果数={}", groupId, level, result.size());
            return result;
        } catch (Exception e) {
            log.error("摘要查询失败: group_id={}, level={}, error={}", groupId, level, e.getMessage(), e);
            return Collections.emptyList();
        }
    }

    /**
     * 按群聊 ID、话题标签和摘要级别查询摘要列表
     *
     * <p>查询场景：SummaryService 收集特定话题下的所有 L1 笔记用于生成 L2。
     *
     * @param groupId 群聊业务 ID
     * @param topic   话题标签（如"量子隧穿基本原理"）
     * @param level   摘要级别（1/2/3）
     * @return 摘要列表，无数据时返回空列表
     */
    public List<Summary> findByGroupIdAndTopic(String groupId, String topic, int level) {
        String sql = """
            SELECT id, group_id, level, topic, round_range, summary_json, chat_message_id, agent_name, created_at
            FROM summaries
            WHERE group_id = ? AND topic = ? AND level = ?
            ORDER BY created_at ASC
            """;
        try {
            List<Summary> result = jdbcTemplate.query(sql, new SummaryRowMapper(), groupId, topic, level);
            log.debug("按话题查询摘要: group_id={}, topic={}, level={}, 结果数={}",
                    groupId, topic, level, result.size());
            return result;
        } catch (Exception e) {
            log.error("按话题查询摘要失败: group_id={}, topic={}, level={}, error={}",
                    groupId, topic, level, e.getMessage(), e);
            return Collections.emptyList();
        }
    }

    /**
     * 统计某群聊某级别的摘要数量
     *
     * <p>查询场景：SummaryService.maybeTriggerL3() 统计 L2 数量。
     * 当 L2 数量 >= 3 时触发异步 L3 全局综述生成。
     *
     * @param groupId 群聊业务 ID
     * @param level   摘要级别（通常传入 2 用于检查 L2 数量）
     * @return 该级别摘要的总条数（无数据时返回 0）
     */
    public int countByGroupIdAndLevel(String groupId, int level) {
        String sql = "SELECT COUNT(*) FROM summaries WHERE group_id = ? AND level = ?";
        try {
            Integer count = jdbcTemplate.queryForObject(sql, Integer.class, groupId, level);
            int result = (count != null) ? count : 0;
            log.debug("摘要数量统计: group_id={}, level={}, count={}", groupId, level, result);
            return result;
        } catch (Exception e) {
            log.error("摘要数量统计失败: group_id={}, level={}, error={}",
                    groupId, level, e.getMessage(), e);
            return 0;
        }
    }

    /**
     * 获取某群聊某级别的最新一条摘要
     *
     * <p>查询场景：ContextBuilder 获取最新的 L3 全局综述或 L1 轮次笔记。
     *
     * @param groupId 群聊业务 ID
     * @param level   摘要级别（1/2/3）
     * @return 最新的一条摘要，无数据时返回 null
     */
    public Summary getLatestByGroupIdAndLevel(String groupId, int level) {
        String sql = """
            SELECT id, group_id, level, topic, round_range, summary_json, chat_message_id, agent_name, created_at
            FROM summaries
            WHERE group_id = ? AND level = ?
            ORDER BY created_at DESC
            LIMIT 1
            """;
        try {
            List<Summary> result = jdbcTemplate.query(sql, new SummaryRowMapper(), groupId, level);
            if (result.isEmpty()) {
                log.debug("最新摘要查询无结果: group_id={}, level={}", groupId, level);
                return null;
            }
            Summary latest = result.get(0);
            log.debug("最新摘要查询: group_id={}, level={}, topic={}",
                    groupId, level, latest.getTopic());
            return latest;
        } catch (Exception e) {
            log.error("最新摘要查询失败: group_id={}, level={}, error={}",
                    groupId, level, e.getMessage(), e);
            return null;
        }
    }

    /**
     * 按群聊 ID 查询所有摘要（所有级别），按创建时间倒序
     *
     * <p>查询场景：调试或管理界面查看完整摘要历史。
     *
     * @param groupId 群聊业务 ID
     * @return 所有摘要列表，无数据时返回空列表
     */
    public List<Summary> findAllByGroupId(String groupId) {
        String sql = """
            SELECT id, group_id, level, topic, round_range, summary_json, chat_message_id, agent_name, created_at
            FROM summaries
            WHERE group_id = ?
            ORDER BY created_at DESC
            """;
        try {
            List<Summary> result = jdbcTemplate.query(sql, new SummaryRowMapper(), groupId);
            log.debug("全部摘要查询: group_id={}, 结果数={}", groupId, result.size());
            return result;
        } catch (Exception e) {
            log.error("全部摘要查询失败: group_id={}, error={}", groupId, e.getMessage(), e);
            return Collections.emptyList();
        }
    }

    /**
     * 按群聊 ID 和轮次查询 L1 轮次笔记
     *
     * <p>L1 摘要的 round_range 字段存储单个轮次编号（如 "3"），
     * 因此直接按 round_range 精确匹配。
     *
     * @param groupId 群聊业务 ID
     * @param round   轮次编号
     * @return L1 摘要，无数据时返回 null
     */
    public Summary findByGroupIdAndRound(String groupId, int round) {
        String sql = """
            SELECT id, group_id, level, topic, round_range, summary_json, chat_message_id, agent_name, created_at
            FROM summaries
            WHERE group_id = ? AND level = 1 AND round_range = ?
            ORDER BY created_at DESC
            LIMIT 1
            """;
        try {
            List<Summary> result = jdbcTemplate.query(sql, new SummaryRowMapper(), groupId, String.valueOf(round));
            return result.isEmpty() ? null : result.get(0);
        } catch (Exception e) {
            log.error("按轮次查询 L1 笔记失败: group_id={}, round={}, error={}", groupId, round, e.getMessage(), e);
            return null;
        }
    }

    /**
     * 按群聊 ID、轮次和发言人查询 L1 轮次笔记
     */
    public Summary findByGroupIdAndRoundAndAgent(String groupId, int round, String agentName) {
        String sql = """
            SELECT id, group_id, level, topic, round_range, summary_json, chat_message_id, agent_name, created_at
            FROM summaries
            WHERE group_id = ? AND level = 1 AND round_range = ? AND agent_name = ?
            LIMIT 1
            """;
        try {
            List<Summary> result = jdbcTemplate.query(sql, new SummaryRowMapper(),
                    groupId, String.valueOf(round), agentName);
            return result.isEmpty() ? null : result.get(0);
        } catch (Exception e) {
            log.error("按角色+轮次查询 L1 笔记失败: group_id={}, round={}, agent={}, error={}",
                    groupId, round, agentName, e.getMessage(), e);
            return null;
        }
    }

    /** 删除群聊下所有摘要 */
    public int deleteByGroupId(String groupId) {
        int rows = jdbcTemplate.update("DELETE FROM summaries WHERE group_id = ?", groupId);
        log.info("摘要已清除: group_id={}, rows={}", groupId, rows);
        return rows;
    }
}
