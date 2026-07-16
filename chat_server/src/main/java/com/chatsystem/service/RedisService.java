package com.chatsystem.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.core.RedisTemplate;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;

/**
 * Redis 操作服务 —— 封装群聊上下文、私聊上下文、流式缓冲区、会话元数据的 Redis 读写。
 *
 * <p><b>Key 设计：</b>
 * <ul>
 *   <li>chat:group:{groupId}:messages —— 群聊消息（List）</li>
 *   <li>chat:private:{userId}:{agentId}:messages —— 私聊消息（List）</li>
 *   <li>stream:{messageId}:chunks —— 流式 chunk 缓冲区（List）</li>
 *   <li>stream:{messageId}:status —— 流式状态（String: generating/done/failed）</li>
 *   <li>session:{sessionId} —— 会话元数据（Hash）</li>
 * </ul>
 */
@Service
public class RedisService {

    private static final Logger log = LoggerFactory.getLogger(RedisService.class);

    /** 群聊消息 TTL：24 小时 */
    private static final Duration GROUP_CHAT_TTL = Duration.ofHours(24);

    /** 私聊消息 TTL：24 小时 */
    private static final Duration PRIVATE_CHAT_TTL = Duration.ofHours(24);

    /** 流式缓冲区 TTL：10 分钟 */
    private static final Duration STREAM_TTL = Duration.ofMinutes(10);

    /** 会话元数据 TTL：24 小时 */
    private static final Duration SESSION_TTL = Duration.ofHours(24);

    /** Redis Key 前缀 */
    private static final String GROUP_CHAT_KEY = "chat:group:%s:messages";
    private static final String GROUP_PROFILE_KEY = "chat:group:%s:profile";
    private static final String PRIVATE_CHAT_KEY = "chat:private:%s:%s:messages";
    private static final String STREAM_CHUNKS_KEY = "stream:%s:chunks";
    private static final String STREAM_STATUS_KEY = "stream:%s:status";
    /** ChatRun 元数据：一条用户消息对应一次 Agent 执行，key 用 run_id */
    private static final String CHAT_RUN_KEY = "chat:run:%s";
    private static final String SESSION_KEY = "session:%s";

    /** 群档案 TTL：24 小时 */
    private static final Duration GROUP_PROFILE_TTL = Duration.ofHours(24);
    /** ChatRun 元数据 TTL：与流式缓冲区对齐，便于断线恢复 */
    private static final Duration CHAT_RUN_TTL = Duration.ofMinutes(30);

    private final RedisTemplate<String, Object> redisTemplate;
    private final ObjectMapper objectMapper = new ObjectMapper();

    public RedisService(RedisTemplate<String, Object> redisTemplate) {
        this.redisTemplate = redisTemplate;
    }

    // ================================================================
    // 群聊消息
    // ================================================================

    /**
     * 向群聊消息列表追加一条消息（RPUSH + TTL 刷新）
     */
    public void appendGroupMessage(String groupId, Map<String, Object> msg) {
        String key = GROUP_CHAT_KEY.formatted(groupId);
        try {
            redisTemplate.opsForList().rightPush(key, msg);
            redisTemplate.expire(key, GROUP_CHAT_TTL);
            log.debug("Redis 群聊消息追加: key={}", key);
        } catch (Exception e) {
            log.error("Redis 群聊消息追加失败: groupId={}, error={}", groupId, e.getMessage());
        }
    }

    /**
     * 获取群聊最近 N 条消息（从 List 尾部取）
     */
    @SuppressWarnings("unchecked")
    public List<Map<String, Object>> getGroupMessages(String groupId, int limit) {
        String key = GROUP_CHAT_KEY.formatted(groupId);
        try {
            Long size = redisTemplate.opsForList().size(key);
            if (size == null || size == 0) return List.of();

            long start = Math.max(0, size - limit);
            List<Object> items = redisTemplate.opsForList().range(key, start, size - 1);
            if (items == null) return List.of();

            List<Map<String, Object>> result = new ArrayList<>();
            for (Object item : items) {
                if (item instanceof Map) {
                    result.add((Map<String, Object>) item);
                }
            }
            log.debug("Redis 群聊消息查询: key={}, limit={}, found={}", key, limit, result.size());
            return result;
        } catch (Exception e) {
            log.error("Redis 群聊消息查询失败: groupId={}, error={}", groupId, e.getMessage());
            return List.of();
        }
    }

    /** 清除群聊消息缓存 */
    public void clearGroupMessages(String groupId) {
        String key = GROUP_CHAT_KEY.formatted(groupId);
        try {
            redisTemplate.delete(key);
            log.info("Redis 群聊消息已清除: groupId={}", groupId);
        } catch (Exception e) {
            log.error("Redis 群聊消息清除失败: groupId={}, error={}", groupId, e.getMessage());
        }
    }

    // ================================================================
    // 私聊消息
    // ================================================================

    /**
     * 向私聊消息列表追加一条消息
     */
    public void appendPrivateMessage(String userId, String agentId, Map<String, Object> msg) {
        String key = PRIVATE_CHAT_KEY.formatted(userId, agentId);
        try {
            redisTemplate.opsForList().rightPush(key, msg);
            redisTemplate.expire(key, PRIVATE_CHAT_TTL);
            log.debug("Redis 私聊消息追加: key={}", key);
        } catch (Exception e) {
            log.error("Redis 私聊消息追加失败: userId={}, agentId={}, error={}", userId, agentId, e.getMessage());
        }
    }

    /**
     * 获取私聊最近 N 条消息
     */
    @SuppressWarnings("unchecked")
    public List<Map<String, Object>> getPrivateMessages(String userId, String agentId, int limit) {
        String key = PRIVATE_CHAT_KEY.formatted(userId, agentId);
        try {
            Long size = redisTemplate.opsForList().size(key);
            if (size == null || size == 0) return List.of();

            long start = Math.max(0, size - limit);
            List<Object> items = redisTemplate.opsForList().range(key, start, size - 1);
            if (items == null) return List.of();

            List<Map<String, Object>> result = new ArrayList<>();
            for (Object item : items) {
                if (item instanceof Map) {
                    result.add((Map<String, Object>) item);
                }
            }
            return result;
        } catch (Exception e) {
            log.error("Redis 私聊消息查询失败: userId={}, agentId={}, error={}", userId, agentId, e.getMessage());
            return List.of();
        }
    }

    // ================================================================
    // 流式缓冲区
    // ================================================================

    /**
     * 追加流式 chunk 到缓冲区
     */
    public void appendStreamChunk(String messageId, String chunkJson) {
        String key = STREAM_CHUNKS_KEY.formatted(messageId);
        try {
            redisTemplate.opsForList().rightPush(key, chunkJson);
            redisTemplate.expire(key, STREAM_TTL);
        } catch (Exception e) {
            log.error("Redis 流式 chunk 追加失败: messageId={}, error={}", messageId, e.getMessage());
        }
    }

    /**
     * 获取从指定位置开始的流式 chunks
     */
    public List<String> getStreamChunksFrom(String messageId, long fromSeq) {
        String key = STREAM_CHUNKS_KEY.formatted(messageId);
        try {
            List<Object> items = redisTemplate.opsForList().range(key, fromSeq - 1, -1);
            if (items == null) return List.of();
            return items.stream()
                    .map(Object::toString)
                    .toList();
        } catch (Exception e) {
            log.error("Redis 流式 chunk 查询失败: messageId={}, error={}", messageId, e.getMessage());
            return List.of();
        }
    }

    /**
     * 设置流式状态
     */
    public void setStreamStatus(String messageId, String status) {
        String key = STREAM_STATUS_KEY.formatted(messageId);
        try {
            redisTemplate.opsForValue().set(key, status, STREAM_TTL);
            log.debug("Redis 流式状态更新: messageId={}, status={}", messageId, status);
        } catch (Exception e) {
            log.error("Redis 流式状态设置失败: messageId={}, error={}", messageId, e.getMessage());
        }
    }

    /**
     * 获取流式 chunk 总数（1-based 下一条序号 = count + 1）
     */
    public long getStreamChunkCount(String messageId) {
        String key = STREAM_CHUNKS_KEY.formatted(messageId);
        try {
            Long size = redisTemplate.opsForList().size(key);
            return size != null ? size : 0L;
        } catch (Exception e) {
            log.error("Redis 流式 chunk 计数失败: messageId={}, error={}", messageId, e.getMessage());
            return 0L;
        }
    }

    /**
     * 获取流式状态
     */
    public String getStreamStatus(String messageId) {
        String key = STREAM_STATUS_KEY.formatted(messageId);
        try {
            Object val = redisTemplate.opsForValue().get(key);
            return val != null ? val.toString() : null;
        } catch (Exception e) {
            log.error("Redis 流式状态查询失败: messageId={}, error={}", messageId, e.getMessage());
            return null;
        }
    }

    // ================================================================
    // ChatRun 元数据（run_id 幂等 / 恢复）
    // ================================================================

    /**
     * 保存一次聊天执行元数据。
     * run_id 与 stream message_id 对齐：SSE 重连只恢复已有 run，不重新触发 Agent。
     */
    public void saveChatRun(String runId, Map<String, String> meta) {
        String key = CHAT_RUN_KEY.formatted(runId);
        try {
            Map<String, Object> objMeta = new HashMap<>(meta);
            redisTemplate.opsForHash().putAll(key, objMeta);
            redisTemplate.expire(key, CHAT_RUN_TTL);
            log.info("Redis ChatRun 已保存: run_id={}, keys={}", runId, meta.keySet());
        } catch (Exception e) {
            log.error("Redis ChatRun 保存失败: run_id={}, error={}", runId, e.getMessage());
        }
    }

    /**
     * 读取 ChatRun 元数据；不存在返回空 Map（调用方做兜底）。
     */
    public Map<String, String> getChatRun(String runId) {
        String key = CHAT_RUN_KEY.formatted(runId);
        try {
            Map<Object, Object> raw = redisTemplate.opsForHash().entries(key);
            if (raw == null || raw.isEmpty()) {
                return Map.of();
            }
            Map<String, String> result = new HashMap<>();
            raw.forEach((k, v) -> {
                if (k != null && v != null) {
                    result.put(k.toString(), v.toString());
                }
            });
            return result;
        } catch (Exception e) {
            log.error("Redis ChatRun 读取失败: run_id={}, error={}", runId, e.getMessage());
            return Map.of();
        }
    }

    public void updateChatRunField(String runId, String field, String value) {
        String key = CHAT_RUN_KEY.formatted(runId);
        try {
            redisTemplate.opsForHash().put(key, field, value);
            redisTemplate.expire(key, CHAT_RUN_TTL);
        } catch (Exception e) {
            log.error("Redis ChatRun 字段更新失败: run_id={}, field={}, error={}",
                    runId, field, e.getMessage());
        }
    }

    // ================================================================
    // 会话元数据
    // ================================================================

    /**
     * 设置会话元数据
     */
    public void setSessionMeta(String sessionId, Map<String, String> meta) {
        String key = SESSION_KEY.formatted(sessionId);
        try {
            Map<String, Object> objMeta = new HashMap<>(meta);
            redisTemplate.opsForHash().putAll(key, objMeta);
            redisTemplate.expire(key, SESSION_TTL);
        } catch (Exception e) {
            log.error("Redis 会话元数据设置失败: sessionId={}, error={}", sessionId, e.getMessage());
        }
    }

    /**
     * 获取会话元数据
     */
    @SuppressWarnings("unchecked")
    public Map<String, String> getSessionMeta(String sessionId) {
        String key = SESSION_KEY.formatted(sessionId);
        try {
            Map<Object, Object> entries = redisTemplate.opsForHash().entries(key);
            Map<String, String> result = new HashMap<>();
            for (Map.Entry<Object, Object> entry : entries.entrySet()) {
                result.put(entry.getKey().toString(), entry.getValue() != null ? entry.getValue().toString() : "");
            }
            return result;
        } catch (Exception e) {
            log.error("Redis 会话元数据查询失败: sessionId={}, error={}", sessionId, e.getMessage());
            return Map.of();
        }
    }

    /**
     * 更新会话中的单个字段
     */
    public void setSessionMetaField(String sessionId, String field, String value) {
        String key = SESSION_KEY.formatted(sessionId);
        try {
            redisTemplate.opsForHash().put(key, field, value);
            redisTemplate.expire(key, SESSION_TTL);
        } catch (Exception e) {
            log.error("Redis 会话字段更新失败: sessionId={}, field={}, error={}", sessionId, e.getMessage());
        }
    }

    // ================================================================
    // 群档案（Group Profile）—— 群基本信息 + 成员详细信息打包
    // ================================================================

    /**
     * 保存群档案到 Redis（JSON 字符串，TTL 24h）
     *
     * @param groupId 群聊业务 ID
     * @param profile 群档案 Map（含 group info + members + model_configs）
     */
    public void saveGroupProfile(String groupId, Map<String, Object> profile) {
        String key = GROUP_PROFILE_KEY.formatted(groupId);
        try {
            String json = objectMapper.writeValueAsString(profile);
            redisTemplate.opsForValue().set(key, json, GROUP_PROFILE_TTL);
            log.info("群档案已同步到 Redis: groupId={}, 成员数={}", groupId,
                    profile.get("members") instanceof List<?> m ? m.size() : 0);
        } catch (JsonProcessingException e) {
            log.error("群档案 JSON 序列化失败: groupId={}, error={}", groupId, e.getMessage());
        } catch (Exception e) {
            log.error("群档案 Redis 写入失败: groupId={}, error={}", groupId, e.getMessage());
        }
    }

    /**
     * 从 Redis 读取群档案
     *
     * @param groupId 群聊业务 ID
     * @return 群档案 Map，不存在或读取失败返回 null
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> getGroupProfile(String groupId) {
        String key = GROUP_PROFILE_KEY.formatted(groupId);
        try {
            Object val = redisTemplate.opsForValue().get(key);
            if (val == null) {
                log.debug("群档案 Redis 缓存未命中: groupId={}", groupId);
                return null;
            }
            String json = val.toString();
            return objectMapper.readValue(json,
                    new com.fasterxml.jackson.core.type.TypeReference<Map<String, Object>>() {});
        } catch (Exception e) {
            log.warn("群档案 Redis 读取失败: groupId={}, error={}", groupId, e.getMessage());
            return null;
        }
    }

    /**
     * 删除群档案缓存
     *
     * @param groupId 群聊业务 ID
     */
    public void deleteGroupProfile(String groupId) {
        String key = GROUP_PROFILE_KEY.formatted(groupId);
        try {
            redisTemplate.delete(key);
            log.info("群档案 Redis 缓存已删除: groupId={}", groupId);
        } catch (Exception e) {
            log.error("群档案 Redis 删除失败: groupId={}, error={}", groupId, e.getMessage());
        }
    }
}
