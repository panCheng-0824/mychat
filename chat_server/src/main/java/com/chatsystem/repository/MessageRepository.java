package com.chatsystem.repository;

import com.chatsystem.model.Message;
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
import java.util.List;

/**
 * 消息数据访问层 —— 负责 messages 表的增删查操作
 *
 * <p>使用 Spring JdbcTemplate 进行数据库操作，避免引入 ORM 框架的复杂度。
 * 所有 SQL 均为参数化查询，防止 SQL 注入。
 *
 * <p>核心查询：
 * <ul>
 *   <li>按 group_id 分页查询历史消息（上下文窗口用）</li>
 *   <li>按 group_id + round 查询特定轮次消息</li>
 * </ul>
 *
 * @author chat_server
 */
@Repository
public class MessageRepository {

    private static final Logger log = LoggerFactory.getLogger(MessageRepository.class);

    private final JdbcTemplate jdbcTemplate;

    /**
     * 构造器注入 JdbcTemplate
     *
     * @param jdbcTemplate Spring 自动配置的 JdbcTemplate（基于 SQLite DataSource）
     */
    public MessageRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    /**
     * 消息行映射器 —— 将 SQL 查询结果集映射为 Message 对象
     */
    private static final class MessageRowMapper implements RowMapper<Message> {
        @Override
        public Message mapRow(ResultSet rs, int rowNum) throws SQLException {
            Message msg = new Message();
            msg.setId(rs.getLong("id"));
            msg.setSessionId(rs.getString("session_id"));
            msg.setGroupId(rs.getString("group_id"));
            msg.setSenderType(rs.getString("sender_type"));
            msg.setSenderName(rs.getString("sender_name"));
            msg.setContent(rs.getString("content"));
            msg.setMentionTarget(rs.getString("mention_target"));
            msg.setRound(rs.getInt("round"));
            try {
                msg.setChatMessageId(rs.getString("chat_message_id"));
            } catch (SQLException ignored) {
                msg.setChatMessageId("");
            }
            msg.setCreatedAt(rs.getString("created_at"));
            return msg;
        }
    }

    /**
     * 插入一条消息记录
     *
     * <p>消息写入是系统最频繁的操作之一，每次用户发言和 AI 角色回复都会调用此方法。
     * 插入成功后，数据库会自动回填 id 字段（AUTOINCREMENT）。
     *
     * @param message 待插入的消息对象（id 字段会被自动填充）
     * @return 受影响的行数（正常为 1）
     */
    /**
     * 插入一条消息记录，并通过 GeneratedKeyHolder 回填自增 id。
     * 前端乐观消息需要用该 id 替换临时 Date.now()，否则刷新/删除会对不齐。
     */
    public int insert(Message message) {
        String sql = """
            INSERT INTO messages (session_id, group_id, sender_type, sender_name,
                                  content, mention_target, round, chat_message_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """;
        KeyHolder keyHolder = new GeneratedKeyHolder();
        int rows = jdbcTemplate.update(connection -> {
            PreparedStatement ps = connection.prepareStatement(sql, Statement.RETURN_GENERATED_KEYS);
            ps.setString(1, message.getSessionId());
            ps.setString(2, message.getGroupId());
            ps.setString(3, message.getSenderType());
            ps.setString(4, message.getSenderName());
            ps.setString(5, message.getContent());
            ps.setString(6, message.getMentionTarget());
            ps.setObject(7, message.getRound());
            ps.setString(8, message.getChatMessageId() != null ? message.getChatMessageId() : "");
            ps.setString(9, message.getCreatedAt());
            return ps;
        }, keyHolder);
        if (keyHolder.getKey() != null) {
            message.setId(keyHolder.getKey().longValue());
        }
        log.info("消息写入成功: id={}, chat_message_id={}, group_id={}, sender={}, round={}, rows={}",
                message.getId(), message.getChatMessageId(), message.getGroupId(),
                message.getSenderName(), message.getRound(), rows);
        return rows;
    }

    /**
     * 按群聊 ID 分页查询历史消息（按时间倒序，最新的在前）
     *
     * <p>查询场景：前端加载历史消息、上下文窗口组装。
     * 使用 LIMIT/OFFSET 实现分页，配合 idx_messages_group_time 索引加速查询。
     *
     * @param groupId 群聊业务 ID（UUID 格式）
     * @param limit   每页条数（最大 200，超出自动截断）
     * @param offset  偏移量（从 0 开始）
     * @return 消息列表（按 created_at 倒序），无数据时返回空列表
     */
    public List<Message> findByGroupId(String groupId, int limit, int offset) {
        // 安全截断：单次最多返回 200 条，防止内存溢出
        int safeLimit = Math.min(limit, 200);
        String sql = """
            SELECT id, session_id, group_id, sender_type, sender_name,
                   content, mention_target, round, created_at
            FROM messages
            WHERE group_id = ?
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?
            """;
        List<Message> result = jdbcTemplate.query(sql, new MessageRowMapper(),
                groupId, safeLimit, offset);
        log.debug("历史消息查询: group_id={}, limit={}, offset={}, 结果数={}",
                groupId, safeLimit, offset, result.size());
        return result;
    }

    /**
     * 按群聊 ID + 轮次编号查询指定轮次的所有消息
     *
     * <p>查询场景：查看某一轮完整讨论对话（含用户发言和所有角色回复）。
     *
     * @param groupId 群聊业务 ID
     * @param round   轮次编号（从 1 开始）
     * @return 该轮次的所有消息列表（按 created_at 正序），无数据时返回空列表
     */
    public List<Message> findByGroupIdAndRound(String groupId, int round) {
        String sql = """
            SELECT id, session_id, group_id, sender_type, sender_name,
                   content, mention_target, round, created_at
            FROM messages
            WHERE group_id = ? AND round = ?
            ORDER BY created_at ASC
            """;
        List<Message> result = jdbcTemplate.query(sql, new MessageRowMapper(), groupId, round);
        log.debug("按轮次查询消息: group_id={}, round={}, 结果数={}",
                groupId, round, result.size());
        return result;
    }

    /**
     * 查询指定群聊的最大轮次编号
     *
     * <p>用于新消息发送时自动计算轮次。如果没有历史消息，返回 0，
     * 表示下一轮从第 1 轮开始。
     *
     * @param groupId 群聊业务 ID
     * @return 当前最大轮次编号（无消息时返回 0）
     */
    public int getMaxRound(String groupId) {
        String sql = "SELECT COALESCE(MAX(round), 0) FROM messages WHERE group_id = ?";
        Integer maxRound = jdbcTemplate.queryForObject(sql, Integer.class, groupId);
        int result = (maxRound != null) ? maxRound : 0;
        log.debug("当前最大轮次: group_id={}, maxRound={}", groupId, result);
        return result;
    }

    /** 删除单条消息 */
    public int deleteById(Long messageId) {
        int rows = jdbcTemplate.update("DELETE FROM messages WHERE id = ?", messageId);
        log.info("消息删除: id={}, rows={}", messageId, rows);
        return rows;
    }

    /** 清除群聊所有消息 */
    public int deleteByGroupId(String groupId) {
        int rows = jdbcTemplate.update("DELETE FROM messages WHERE group_id = ?", groupId);
        log.info("群聊消息清除: group_id={}, rows={}", groupId, rows);
        return rows;
    }
}
