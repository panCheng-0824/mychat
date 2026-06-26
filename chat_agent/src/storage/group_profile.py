"""
群档案（Group Profile）Redis 读取工具

从 Redis 中读取 chat_server 同步的群档案（群基本信息 + 成员详细列表），
供智能体在群聊工作流中查询群的基础素材。

Key 格式：chat:group:{groupId}:profile
与 Java 端 RedisService.GROUP_PROFILE_KEY 保持一致。
"""

import json
import logging
from typing import Optional

logger = logging.getLogger(__name__)

GROUP_PROFILE_KEY = "chat:group:{}:profile"


async def get_group_profile(redis_client, group_id: str) -> Optional[dict]:
    """
    从 Redis 读取群档案。

    Args:
        redis_client: redis.asyncio.Redis 客户端实例
        group_id: 群聊业务 ID（UUID 格式）

    Returns:
        群档案字典，包含：
          - group_id: 群ID
          - name: 群名称
          - topic: 讨论主题
          - scenario: 场景描述
          - session_id: 归属会话
          - max_parallel_responders: 最大并行回复数
          - history_message_limit: 历史消息上限
          - created_at: 创建时间
          - members: 成员列表（含 agent_id, name, nickname, personality,
                     system_prompt, tags, hobbies, model_config 等）
          - synced_at: 同步时间
        Redis 未命中或解析失败返回 None。
    """
    key = GROUP_PROFILE_KEY.format(group_id)
    try:
        raw = await redis_client.get(key)
        if raw is None:
            logger.debug("群档案 Redis 未命中: group_id=%s", group_id)
            return None

        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")

        profile = json.loads(raw)
        logger.debug("群档案读取成功: group_id=%s, 成员数=%d",
                     group_id, len(profile.get("members", [])))
        return profile

    except json.JSONDecodeError as e:
        logger.warning("群档案 JSON 解析失败: group_id=%s, error=%s", group_id, str(e))
        return None
    except Exception as e:
        logger.warning("群档案 Redis 读取异常: group_id=%s, error=%s", group_id, str(e))
        return None
