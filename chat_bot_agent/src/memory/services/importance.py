"""
重要性计算器（ImportanceCalculator）

根据记忆的搜索命中次数、引用次数和时间衰减计算重要性分数，
支持单条计算、批量并发计算和缓存读取。

公式：
    importance = citation_count × 0.7 + search_hit_count × 0.2 + time_decay × 0.1

时间衰减：
    time_decay = max(0.0, 1.0 - days_since_cited / 365)

计算结果缓存到 Redis stats Hash 的 importance 字段中。
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

# 重要性计算公式权重
_CITATION_WEIGHT = 0.7
_SEARCH_HIT_WEIGHT = 0.2
_TIME_DECAY_WEIGHT = 0.1

# 时间衰减参考天数
_TIME_DECAY_REFERENCE_DAYS = 365


class ImportanceCalculator:
    """
    重要性计算器

    从 Redis stats Hash 中读取引用计数和搜索命中计数，按加权公式
    计算记忆重要性（0.0 ~ 1.0），并将结果写回 Redis 缓存。

    Attributes:
        redis_client: Redis 异步客户端
        tenant_id: 租户标识
    """

    def __init__(self, redis_client: Any, tenant_id: str) -> None:
        """
        初始化重要性计算器。

        Args:
            redis_client: RedisClient 实例（需已连接）
            tenant_id: 租户标识

        Raises:
            ValueError: redis_client 为 None 或 tenant_id 为空时抛出
        """
        if redis_client is None:
            raise ValueError("redis_client 不能为 None")
        if not tenant_id:
            raise ValueError("tenant_id 不能为空")

        self.redis_client = redis_client
        self.tenant_id = tenant_id

        logger.info(
            "ImportanceCalculator 初始化完成，租户: %s", tenant_id
        )

    # ----------------------------------------------------------------
    # 公开接口
    # ----------------------------------------------------------------

    async def calculate(self, memory_id: str) -> float:
        """
        从 Redis 读取 stats 并计算重要性分数。

        读取字段：
            search_hit_count  — 搜索命中次数
            citation_count    — 引用次数
            last_cited_at     — 最近引用时间（Unix 时间戳或 ISO 8601）

        计算结果写入 Redis：
            HSET {tenant_id}:memory:{memory_id}:stats importance {value}

        Args:
            memory_id: 记忆唯一标识

        Returns:
            float: 重要性分数（0.0 ~ 1.0），读取失败时返回 0.0
        """
        if not memory_id:
            logger.warning("calculate: memory_id 为空")
            return 0.0

        if not self._redis_available():
            logger.warning("calculate: Redis 未连接，返回 0.0")
            return 0.0

        try:
            stats_key = self._make_key("memory", memory_id, "stats")
            stats = await self.redis_client.redis.hgetall(stats_key)

            if not stats:
                logger.debug("calculate: 无统计数据，memory_id: %s", memory_id)
                return 0.0

            # 读取统计字段（兼容 bytes 和 str）
            citation_count = float(self._decode(stats, "citation_count", 0))
            search_hit_count = float(self._decode(stats, "search_hit_count", 0))
            last_cited_raw = self._decode(stats, "last_cited_at", None)

            # 计算时间衰减
            days_since_cited = _TIME_DECAY_REFERENCE_DAYS  # 默认最大衰减
            if last_cited_raw:
                days_since_cited = self._parse_days_since(last_cited_raw)

            time_decay = max(0.0, 1.0 - days_since_cited / _TIME_DECAY_REFERENCE_DAYS)

            # 计算重要性并限制在 [0, 1] 区间
            importance = (
                citation_count * _CITATION_WEIGHT
                + search_hit_count * _SEARCH_HIT_WEIGHT
                + time_decay * _TIME_DECAY_WEIGHT
            )
            importance = min(1.0, max(0.0, importance))

            # 写回 Redis 缓存
            await self.redis_client.redis.hset(stats_key, "importance", str(importance))

            logger.info(
                "重要性计算完成，memory_id: %s，importance: %.4f "
                "（引用: %.0f，搜索命中: %.0f，时间衰减: %.2f）",
                memory_id,
                importance,
                citation_count,
                search_hit_count,
                time_decay,
            )
            return importance

        except Exception as e:
            logger.error("重要性计算失败，memory_id: %s，错误: %s", memory_id, e)
            return 0.0

    async def batch_calculate(self, memory_ids: list[str]) -> dict[str, float]:
        """
        批量计算多条记忆的重要性，并发执行。

        Args:
            memory_ids: 记忆 ID 列表

        Returns:
            dict[str, float]: {memory_id: importance} 映射
        """
        if not memory_ids:
            logger.debug("batch_calculate: 空列表，跳过")
            return {}

        logger.info("批量计算重要性，数量: %d", len(memory_ids))

        tasks = [asyncio.create_task(self.calculate(mid)) for mid in memory_ids]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        importance_map: dict[str, float] = {}
        for mid, result in zip(memory_ids, results):
            if isinstance(result, Exception):
                logger.error("批量计算重要性失败，memory_id: %s，错误: %s", mid, result)
                importance_map[mid] = 0.0
            else:
                importance_map[mid] = result

        logger.info("批量重要性计算完成，成功: %d 条", len(importance_map))
        return importance_map

    async def get_importance(self, memory_id: str) -> float:
        """
        直接从 Redis 读取缓存的重要性值，不重新计算。

        Args:
            memory_id: 记忆唯一标识

        Returns:
            float: 缓存的重要性分数，无缓存时返回 0.0
        """
        if not memory_id:
            logger.warning("get_importance: memory_id 为空")
            return 0.0

        if not self._redis_available():
            logger.warning("get_importance: Redis 未连接")
            return 0.0

        try:
            stats_key = self._make_key("memory", memory_id, "stats")
            raw = await self.redis_client.redis.hget(stats_key, "importance")

            if raw is None:
                logger.debug("get_importance: 无缓存值，memory_id: %s", memory_id)
                return 0.0

            return float(raw)
        except Exception as e:
            logger.error("获取缓存重要性失败，memory_id: %s，错误: %s", memory_id, e)
            return 0.0

    # ----------------------------------------------------------------
    # 内部方法
    # ----------------------------------------------------------------

    def _redis_available(self) -> bool:
        """检查 Redis 是否可用。"""
        return self.redis_client is not None and self.redis_client.redis is not None

    def _make_key(self, *parts: str) -> str:
        """使用 RedisClient 的 Key 前缀拼接方法生成完整 Key。"""
        return self.redis_client._make_key(*parts)

    @staticmethod
    def _decode(
        mapping: dict[Any, Any],
        key: str,
        default: Any = 0,
    ) -> Any:
        """
        从 Redis hgetall 返回的字典中解码字段值。

        兼容 bytes 和 str 类型的 key/value（取决于 Redis 连接的
        decode_responses 配置）。

        Args:
            mapping: hgetall 返回的字典
            key: 目标字段名
            default: 字段缺失时的默认值

        Returns:
            解码后的值（str 或 default）
        """
        # 先尝试 str key，再尝试 bytes key
        val = mapping.get(key)
        if val is None:
            val = mapping.get(key.encode("utf-8") if isinstance(key, str) else key)
        if val is None:
            return default
        if isinstance(val, bytes):
            return val.decode("utf-8")
        return val

    @staticmethod
    def _parse_days_since(timestamp_raw: str) -> int:
        """
        解析时间戳字符串，计算距今天数。

        支持两种格式：
            - Unix 时间戳（float 字符串，如 "1719999999.123"）
            - ISO 8601 字符串（如 "2024-07-01T12:00:00+00:00"）

        Args:
            timestamp_raw: 时间戳原始字符串

        Returns:
            int: 距今天数，解析失败时返回最大衰减天数
        """
        try:
            # 尝试 Unix 时间戳
            ts = float(timestamp_raw)
            last_dt = datetime.fromtimestamp(ts, tz=timezone.utc)
            now = datetime.now(timezone.utc)
            return max(0, (now - last_dt).days)
        except (ValueError, TypeError):
            pass

        try:
            # 尝试 ISO 8601 格式
            last_dt = datetime.fromisoformat(timestamp_raw)
            now = datetime.now(timezone.utc)
            return max(0, (now - last_dt).days)
        except (ValueError, TypeError):
            logger.warning("无法解析时间戳: %s，使用默认最大衰减天数", timestamp_raw)
            return _TIME_DECAY_REFERENCE_DAYS
