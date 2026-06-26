package com.chatsystem.service;

import com.chatsystem.model.Message;
import com.chatsystem.repository.MessageRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.util.List;

/**
 * 消息业务逻辑层 —— 消息持久化、历史查询
 *
 * <p>职责：
 * <ul>
 *   <li>消息写入前的基本校验（内容非空、群聊 ID 非空）</li>
 *   <li>自动计算轮次编号</li>
 *   <li>历史消息分页查询</li>
 *   <li>按轮次查询消息</li>
 * </ul>
 *
 * @author chat_server
 */
@Service
public class MessageService {

    private static final Logger log = LoggerFactory.getLogger(MessageService.class);

    private final MessageRepository messageRepository;

    public MessageService(MessageRepository messageRepository) {
        this.messageRepository = messageRepository;
    }

    /**
     * 保存一条消息
     *
     * <p>处理流程：
     * <ol>
     *   <li>校验消息内容不能为空</li>
     *   <li>校验 group_id 不能为空</li>
     *   <li>如果未指定轮次，自动计算下一轮次编号（当前最大轮次 + 1）</li>
     *   <li>写入数据库</li>
     * </ol>
     *
     * @param message 待保存的消息对象
     * @return 保存后的消息（含数据库回填的 id）
     * @throws IllegalArgumentException 如果消息内容为空或 groupId 为空
     */
    public Message saveMessage(Message message) {
        // 校验：内容不能为空
        if (message.getContent() == null || message.getContent().trim().isEmpty()) {
            log.error("消息保存失败: 消息内容不能为空");
            throw new IllegalArgumentException("消息内容不能为空");
        }
        // 校验：群聊 ID 不能为空
        if (message.getGroupId() == null || message.getGroupId().trim().isEmpty()) {
            log.error("消息保存失败: 群聊 ID 不能为空");
            throw new IllegalArgumentException("群聊 ID 不能为空");
        }
        // 校验：发送者名称不能为空
        if (message.getSenderName() == null || message.getSenderName().trim().isEmpty()) {
            log.error("消息保存失败: 发送者名称不能为空");
            throw new IllegalArgumentException("发送者名称不能为空");
        }

        // 如果未指定轮次，自动计算下一轮
        if (message.getRound() == null || message.getRound() <= 0) {
            int maxRound = messageRepository.getMaxRound(message.getGroupId());
            message.setRound(maxRound + 1);
            log.info("自动计算轮次: group_id={}, 新轮次={}", message.getGroupId(), message.getRound());
        }

        // 如果未指定发送者类型，默认为 USER
        if (message.getSenderType() == null || message.getSenderType().trim().isEmpty()) {
            message.setSenderType("USER");
        }

        // 如果未指定创建时间，使用当前时间
        if (message.getCreatedAt() == null || message.getCreatedAt().trim().isEmpty()) {
            message.setCreatedAt(java.time.ZonedDateTime.now().toString());
        }

        messageRepository.insert(message);
        log.info("消息保存成功: id={}, group_id={}, sender={}, round={}, content前20字={}",
                message.getId(), message.getGroupId(), message.getSenderName(),
                message.getRound(), truncate(message.getContent(), 20));
        return message;
    }

    /**
     * 查询群聊历史消息（分页）
     *
     * @param groupId 群聊业务 ID
     * @param limit   每页条数（默认 50，最大 200）
     * @param offset  偏移量（默认 0）
     * @return 消息列表（按时间倒序，最新的在前）
     */
    public List<Message> getHistory(String groupId, int limit, int offset) {
        if (groupId == null || groupId.trim().isEmpty()) {
            log.error("历史消息查询失败: 群聊 ID 不能为空");
            throw new IllegalArgumentException("群聊 ID 不能为空");
        }
        // 默认值处理
        if (limit <= 0) {
            limit = 50;
        }
        if (offset < 0) {
            offset = 0;
        }
        log.info("查询历史消息: group_id={}, limit={}, offset={}", groupId, limit, offset);
        return messageRepository.findByGroupId(groupId, limit, offset);
    }

    /**
     * 按轮次查询消息
     *
     * @param groupId 群聊业务 ID
     * @param round   轮次编号
     * @return 该轮次的所有消息列表
     */
    public List<Message> getMessagesByRound(String groupId, int round) {
        log.info("按轮次查询消息: group_id={}, round={}", groupId, round);
        return messageRepository.findByGroupIdAndRound(groupId, round);
    }

    /**
     * 截断字符串到指定长度（用于日志输出，避免超长消息撑爆日志）
     */
    private String truncate(String str, int maxLen) {
        if (str == null) {
            return "null";
        }
        return str.length() <= maxLen ? str : str.substring(0, maxLen) + "...";
    }

    /** 删除单条消息 */
    public void deleteMessage(Long messageId) {
        messageRepository.deleteById(messageId);
    }

    /** 清除群聊消息 */
    public void clearMessages(String groupId) {
        messageRepository.deleteByGroupId(groupId);
    }
}
