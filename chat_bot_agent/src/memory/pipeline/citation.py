"""
引用追踪器（CitationTracker）

负责记忆搜索命中与显式引用的统计追踪，包括：
  - 搜索命中计数（每次搜索返回后自动 +1）
  - 显式引用计数（Agent 通过 cite 工具显式引用后 +1）
  - 重要性分数重算（基于引用 + 搜索 + 时间衰减）
  - 记忆 ID 生成

所有操作异步执行，不阻塞搜索主流程。
Redis 存储格式：
  Key:   {tenant_id}:memory:{memory_id}:stats
  Type:  Hash
  Fields: search_hit_count, last_searched_at, citation_count, last_cited_at, importance
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

# 重要性计算公式权重
_CITATION_WEIGHT = 0.7
_SEARCH_HIT_WEIGHT = 0.2
_TIME_DECAY_WEIGHT = 0.1

# 时间衰减参考天数
_TIME_DECAY_REFERENCE_DAYS = 365

# audit_log 建表 DDL
AUDIT_LOG_CREATE_SQL = """
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    memory_id TEXT NOT NULL,
    session_id TEXT DEFAULT '',
    timestamp REAL NOT NULL,
    detail TEXT DEFAULT ''
)
"""

AUDIT_LOG_INSERT_SQL = """
INSERT INTO audit_log (tenant_id, event_type, memory_id, session_id, timestamp, detail)
VALUES (?, ?, ?, ?, ?, ?)
"""


class CitationTracker:
    """
    引用追踪器

    负责记忆引用统计的写入与查询，所有 Redis 写入操作均为异步，
    不阻塞搜索主流程返回。

    Attributes:
        redis_client: Redis 异步客户端（需已连接）
        tenant_id: 租户标识
        sqlite_client: SQLite 客户端（可选，用于写入 audit_log）
    """

    def __init__(
        self,
        redis_client: Any,
        tenant_id: str,
        sqlite_client: Any = None,
    ) -> None:
        """
        初始化引用追踪器。

        Args:
            redis_client: RedisClient 实例（需已连接）
            tenant_id: 租户标识
            sqlite_client: SQLiteClient 实例（可选，提供 audit_log 写入能力）

        Raises:
            ValueError: redis_client 为 None 或 tenant_id 为空时抛出
        """
        if redis_client is None:
            raise ValueError("redis_client 不能为 None")
        if not tenant_id:
            raise ValueError("tenant_id 不能为空")

        self.redis_client = redis_client
        self.tenant_id = tenant_id
        self.sqlite_client = sqlite_client

        # 确保 audit_log 表存在
        if self.sqlite_client is not None and self.sqlite_client.is_connected:
            self._init_audit_log()

        logger.info(
            "CitationTracker 初始化完成，租户: %s，audit_log: %s",
            tenant_id,
            "已启用" if sqlite_client else "未启用",
        )

    # ============================================================
    # 公开接口 —— 搜索命中记录
    # ============================================================

    async def record_search_hits(self, memory_ids: list[str]) -> None:
        """
        记录搜索命中（异步，不阻塞搜索返回）。

        对每个 memory_id，在 Redis 中执行：
          HINCRBY {tenant_id}:memory:{memory_id}:stats search_hit_count 1
          HSET {tenant_id}:memory:{memory_id}:stats last_searched_at {now}

        Args:
            memory_ids: 被搜索命中的记忆 ID 列表
        """
        if not memory_ids:
            logger.debug("record_search_hits: 空列表，跳过")
            return

        if self.redis_client.redis is None:
            logger.warning("record_search_hits: Redis 未连接，跳过")
            return

        now = time.time()
        logger.info("记录搜索命中，memory_ids 数量: %d", len(memory_ids))

        try:
            for mid in memory_ids:
                if not mid:
                    continue
                stats_key = self._stats_key(mid)
                try:
                    await self.redis_client.redis.hincrby(stats_key, "search_hit_count", 1)
                    await self.redis_client.redis.hset(stats_key, "last_searched_at", str(now))
                except Exception as e:
                    logger.error(
                        "记录搜索命中失败，memory_id: %s，错误: %s",
                        mid,
                        e,
                    )
                    # 单条失败不阻塞其他
                    continue

            logger.info("搜索命中记录完成，共 %d 条", len(memory_ids))

        except Exception as e:
            logger.error("批量记录搜索命中异常: %s", e)

    # ============================================================
    # 公开接口 —— 显式引用记录
    # ============================================================

    async def record_citation(
        self,
        memory_ids: list[str],
        session_id: str = "",
    ) -> None:
        """
        记录显式引用（Agent 通过 cite 工具调用）。

        对每个 memory_id，在 Redis 中执行：
          HINCRBY {tenant_id}:memory:{memory_id}:stats citation_count 1
          HSET {tenant_id}:memory:{memory_id}:stats last_cited_at {now}
        同时写入 audit_log（如果 sqlite_client 可用）：CITED by {session_id}

        Args:
            memory_ids: 被引用的记忆 ID 列表
            session_id: 引用发生的会话标识
        """
        if not memory_ids:
            logger.debug("record_citation: 空列表，跳过")
            return

        if self.redis_client.redis is None:
            logger.warning("record_citation: Redis 未连接，跳过")
            return

        now = time.time()
        now_iso = datetime.fromtimestamp(now, tz=timezone.utc).isoformat()

        logger.info(
            "记录显式引用，memory_ids 数量: %d，session: %s",
            len(memory_ids),
            session_id or "(无)",
        )

        for mid in memory_ids:
            if not mid:
                continue

            # 1. Redis 更新
            try:
                stats_key = self._stats_key(mid)
                await self.redis_client.redis.hincrby(stats_key, "citation_count", 1)
                await self.redis_client.redis.hset(stats_key, "last_cited_at", str(now))
            except Exception as e:
                logger.error(
                    "记录引用 Redis 更新失败，memory_id: %s，错误: %s",
                    mid,
                    e,
                )

            # 2. SQLite audit_log 写入
            if self.sqlite_client is not None and self.sqlite_client.is_connected:
                try:
                    self._write_audit_log(
                        event_type="CITED",
                        memory_id=mid,
                        session_id=session_id,
                        detail=f"CITED by {session_id}" if session_id else "CITED",
                    )
                except Exception as e:
                    logger.error(
                        "audit_log 写入失败，memory_id: %s，错误: %s",
                        mid,
                        e,
                    )

        logger.info("显式引用记录完成，共 %d 条", len(memory_ids))

    # ============================================================
    # 公开接口 —— 重要性重算
    # ============================================================

    async def recalculate_importance(self, memory_id: str) -> float:
        """
        重新计算记忆的重要性分数。

        公式：
          importance = citation_count × 0.7 + search_hit_count × 0.2 + 时间衰减 × 0.1

        时间衰减 = max(0, 1 - days_since_last_cited / 365)

        计算结果写回 Redis：
          HSET {tenant_id}:memory:{memory_id}:stats importance {value}

        Args:
            memory_id: 记忆唯一标识

        Returns:
            float: 计算后的重要性分数（0-1），读取失败时返回 0.0
        """
        if not memory_id:
            logger.warning("recalculate_importance: memory_id 为空")
            return 0.0

        if self.redis_client.redis is None:
            logger.warning("recalculate_importance: Redis 未连接")
            return 0.0

        try:
            stats_key = self._stats_key(memory_id)
            stats = await self.redis_client.redis.hgetall(stats_key)

            if not stats:
                logger.debug("recalculate_importance: 无统计数据，memory_id: %s", memory_id)
                return 0.0

            # 读取字段（Redis hgetall 返回 bytes key/values 需要解码）
            def _decode(val: bytes | str | None, default: Any = 0) -> Any:
                if val is None:
                    return default
                if isinstance(val, bytes):
                    return val.decode("utf-8")
                return val

            citation_count = float(_decode(stats.get(b"citation_count", stats.get("citation_count")), 0))
            search_hit_count = float(_decode(stats.get(b"search_hit_count", stats.get("search_hit_count")), 0))
            last_cited_str = _decode(stats.get(b"last_cited_at", stats.get("last_cited_at")), None)

            # 计算时间衰减
            days_since_cited = _TIME_DECAY_REFERENCE_DAYS  # 默认最大
            if last_cited_str:
                try:
                    last_cited_ts = float(last_cited_str)
                    last_cited_dt = datetime.fromtimestamp(last_cited_ts, tz=timezone.utc)
                    now = datetime.now(timezone.utc)
                    days_since_cited = max(0, (now - last_cited_dt).days)
                except (ValueError, TypeError):
                    pass

            time_decay = max(0.0, 1.0 - days_since_cited / _TIME_DECAY_REFERENCE_DAYS)

            # 计算重要性
            importance = (
                citation_count * _CITATION_WEIGHT
                + search_hit_count * _SEARCH_HIT_WEIGHT
                + time_decay * _TIME_DECAY_WEIGHT
            )
            importance = min(1.0, max(0.0, importance))

            # 写回 Redis
            await self.redis_client.redis.hset(stats_key, "importance", str(importance))

            logger.info(
                "重要性重算完成，memory_id: %s，importance: %.4f "
                "（引用: %.0f，搜索命中: %.0f，时间衰减: %.2f）",
                memory_id,
                importance,
                citation_count,
                search_hit_count,
                time_decay,
            )
            return importance

        except Exception as e:
            logger.error("重要性重算失败，memory_id: %s，错误: %s", memory_id, e)
            return 0.0

    # ============================================================
    # 公开接口 —— 批量读取统计数据
    # ============================================================

    async def get_stats(self, memory_id: str) -> dict[str, Any]:
        """
        获取单条记忆的统计信息。

        Args:
            memory_id: 记忆唯一标识

        Returns:
            统计数据字典，含 search_hit_count / citation_count / last_searched_at /
            last_cited_at / importance；无数据时返回空字典
        """
        if not memory_id:
            return {}

        if self.redis_client.redis is None:
            return {}

        try:
            stats_key = self._stats_key(memory_id)
            raw = await self.redis_client.redis.hgetall(stats_key)

            if not raw:
                return {}

            def _decode(val: bytes | str | None, default: Any = None) -> Any:
                if val is None:
                    return default
                if isinstance(val, bytes):
                    return val.decode("utf-8")
                return val

            result: dict[str, Any] = {}
            for key in (b"search_hit_count", b"citation_count", b"importance",
                         b"last_searched_at", b"last_cited_at"):
                str_key = key.decode("utf-8")
                value = _decode(raw.get(key, raw.get(str_key)))
                if value is not None:
                    try:
                        result[str_key] = float(value)
                    except (ValueError, TypeError):
                        result[str_key] = value

            return result

        except Exception as e:
            logger.error("获取统计信息失败，memory_id: %s，错误: %s", memory_id, e)
            return {}

    async def get_stats_batch(self, memory_ids: list[str]) -> dict[str, dict[str, Any]]:
        """
        批量获取多条记忆的统计信息。

        Args:
            memory_ids: 记忆 ID 列表

        Returns:
            {memory_id: stats_dict} 映射，无数据的记忆返回空字典
        """
        if not memory_ids:
            return {}

        # 并发获取各条统计
        tasks = [asyncio.create_task(self.get_stats(mid)) for mid in memory_ids]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        stats_map: dict[str, dict[str, Any]] = {}
        for mid, result in zip(memory_ids, results):
            if isinstance(result, Exception):
                logger.error("批量获取统计失败，memory_id: %s，错误: %s", mid, result)
                stats_map[mid] = {}
            else:
                stats_map[mid] = result

        return stats_map

    # ============================================================
    # 静态方法 —— 记忆 ID 生成
    # ============================================================

    @staticmethod
    def generate_memory_id(
        tenant_id: str = "",
        content_snippet: str = "",
        timestamp: str = "",
    ) -> str:
        """
        生成唯一的记忆 ID。

        格式：mem_{timestamp}_{random_hex}

        如果提供了 content_snippet，会混入内容的哈希以增加确定性（相同内容
        在不同时间生成相同前缀），但 random_hex 确保最终唯一性。

        Args:
            tenant_id: 租户标识（当前未使用，保留接口兼容性）
            content_snippet: 记忆内容片段（可选，用于生成确定性前缀）
            timestamp: Unix 时间戳字符串（可选，不传则使用当前时间）

        Returns:
            生成的 memory_id 字符串，如 "mem_1719999999123_a1b2c3d4"
        """
        ts = timestamp or str(int(time.time() * 1000))
        short_uuid = uuid.uuid4().hex[:8]

        # 如果提供了内容片段，在随机部分混入内容哈希的前 4 字符
        if content_snippet:
            content_hash = hashlib.sha256(
                content_snippet.encode("utf-8")
            ).hexdigest()[:4]
            return f"mem_{ts}_{content_hash}_{short_uuid}"

        return f"mem_{ts}_{short_uuid}"

    # ============================================================
    # 内部方法
    # ============================================================

    def _stats_key(self, memory_id: str) -> str:
        """
        生成记忆统计信息的 Redis Key。

        格式：{tenant_id}:memory:{memory_id}:stats

        Args:
            memory_id: 记忆唯一标识

        Returns:
            完整的 Redis Key
        """
        return self.redis_client._make_key("memory", memory_id, "stats")

    def _init_audit_log(self) -> None:
        """在 SQLite 中初始化 audit_log 表（如不存在则创建）。"""
        if self.sqlite_client is None or self.sqlite_client._conn is None:
            return

        try:
            self.sqlite_client._conn.execute(AUDIT_LOG_CREATE_SQL)
            self.sqlite_client._conn.commit()
            logger.info("audit_log 表初始化完成")
        except Exception as e:
            logger.error("audit_log 表初始化失败: %s", e)

    def _write_audit_log(
        self,
        event_type: str,
        memory_id: str,
        session_id: str = "",
        detail: str = "",
    ) -> None:
        """
        写入一条审计日志到 SQLite。

        Args:
            event_type: 事件类型（如 "CITED", "SEARCHED"）
            memory_id: 相关记忆 ID
            session_id: 会话标识
            detail: 详细信息
        """
        if self.sqlite_client is None or self.sqlite_client._conn is None:
            return

        try:
            self.sqlite_client._conn.execute(
                AUDIT_LOG_INSERT_SQL,
                (
                    self.tenant_id,
                    event_type,
                    memory_id,
                    session_id,
                    time.time(),
                    detail,
                ),
            )
            self.sqlite_client._conn.commit()
            logger.debug(
                "audit_log 写入: %s %s session=%s",
                event_type,
                memory_id,
                session_id or "(无)",
            )
        except Exception as e:
            logger.error(
                "audit_log 写入失败: %s，类型: %s，memory_id: %s",
                e,
                event_type,
                memory_id,
            )
