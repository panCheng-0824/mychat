"""
生命周期管理器（LifecycleManager）

记忆生命周期的统一入口，封装了所有生命周期事件处理：

    on_search_hit   — 搜索命中时更新计数并重算重要性
    on_citation     — 被引用时更新计数、重算重要性并写审计日志
    on_ingest       — 新记忆入库时初始化 stats 和 meta
    get_memory_stats — 获取完整统计信息
    get_memory_meta  — 获取元数据
    update_meta      — 更新元数据字段

所有操作异步执行，不阻塞主流程。Redis 不可用时降级跳过，不抛异常。
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger(__name__)

# audit_log 建表 DDL（与 citation.py 保持一致）
_AUDIT_LOG_CREATE_SQL = """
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

_AUDIT_LOG_INSERT_SQL = """
INSERT INTO audit_log (tenant_id, event_type, memory_id, session_id, timestamp, detail)
VALUES (?, ?, ?, ?, ?, ?)
"""

# 默认记忆类型
_DEFAULT_MEMORY_TYPE = "knowledge"


class LifecycleManager:
    """
    生命周期管理器

    统一入口，负责记忆生命周期的所有事件处理：搜索命中、
    引用、入库、统计查询、元数据管理。

    Attributes:
        importance_calc: 重要性计算器
        expiry_manager: 过期策略执行器
        redis_client: Redis 异步客户端
        tenant_id: 租户标识
        sqlite_client: SQLite 客户端（可选，用于写 audit_log）
    """

    def __init__(
        self,
        importance_calc: Any,
        expiry_manager: Any,
        redis_client: Any,
        tenant_id: str,
        sqlite_client: Any = None,
    ) -> None:
        """
        初始化生命周期管理器。

        Args:
            importance_calc: ImportanceCalculator 实例
            expiry_manager: ExpiryManager 实例
            redis_client: RedisClient 实例
            tenant_id: 租户标识
            sqlite_client: SQLiteClient 实例（可选，用于写 audit_log）

        Raises:
            ValueError: 关键参数为 None 或空时抛出
        """
        if importance_calc is None:
            raise ValueError("importance_calc 不能为 None")
        if expiry_manager is None:
            raise ValueError("expiry_manager 不能为 None")
        if redis_client is None:
            raise ValueError("redis_client 不能为 None")
        if not tenant_id:
            raise ValueError("tenant_id 不能为空")

        self.importance_calc = importance_calc
        self.expiry_manager = expiry_manager
        self.redis_client = redis_client
        self.tenant_id = tenant_id
        self.sqlite_client = sqlite_client

        # 确保 audit_log 表存在
        if self.sqlite_client is not None and self.sqlite_client.is_connected:
            self._init_audit_log()

        logger.info(
            "LifecycleManager 初始化完成，租户: %s，audit_log: %s",
            tenant_id,
            "已启用" if sqlite_client else "未启用",
        )

    # ================================================================
    # 公开接口 —— 生命周期事件
    # ================================================================

    async def on_search_hit(self, memory_id: str) -> None:
        """
        搜索命中时调用：search_hit_count +1 并重算重要性。

        在 Redis 中更新 stats 的 search_hit_count 和 last_searched_at，
        然后异步重算重要性。

        Args:
            memory_id: 记忆唯一标识
        """
        if not memory_id:
            logger.warning("on_search_hit: memory_id 为空")
            return

        if not self._redis_available():
            logger.warning("on_search_hit: Redis 未连接，跳过")
            return

        logger.debug("搜索命中事件，memory_id: %s", memory_id)

        try:
            stats_key = self._make_key("memory", memory_id, "stats")
            now = time.time()

            # 更新搜索命中计数
            await self.redis_client.redis.hincrby(stats_key, "search_hit_count", 1)
            await self.redis_client.redis.hset(stats_key, "last_searched_at", str(now))

            # 异步重算重要性（不阻塞）
            await self.importance_calc.calculate(memory_id)

            logger.debug("搜索命中处理完成，memory_id: %s", memory_id)
        except Exception as e:
            logger.error("搜索命中处理失败，memory_id: %s，错误: %s", memory_id, e)
            # 不抛出异常，搜索命中事件不应阻断主流程

    async def on_citation(self, memory_id: str, session_id: str = "") -> None:
        """
        被引用时调用：citation_count +1、重算 importance、写入审计日志。

        在 Redis 中更新 stats 的 citation_count 和 last_cited_at，
        重算重要性，并将引用事件写入 SQLite audit_log。

        Args:
            memory_id: 记忆唯一标识
            session_id: 引用发生的会话标识
        """
        if not memory_id:
            logger.warning("on_citation: memory_id 为空")
            return

        if not self._redis_available():
            logger.warning("on_citation: Redis 未连接，跳过")
            return

        logger.info(
            "引用事件，memory_id: %s，session: %s",
            memory_id, session_id or "(无)",
        )

        try:
            stats_key = self._make_key("memory", memory_id, "stats")
            now = time.time()

            # 更新引用计数
            await self.redis_client.redis.hincrby(stats_key, "citation_count", 1)
            await self.redis_client.redis.hset(stats_key, "last_cited_at", str(now))

            # 重算重要性
            await self.importance_calc.calculate(memory_id)

            # 写入审计日志
            self._write_audit_log(
                event_type="CITED",
                memory_id=memory_id,
                session_id=session_id,
                detail=f"CITED by {session_id}" if session_id else "CITED",
            )

            logger.info("引用处理完成，memory_id: %s", memory_id)
        except Exception as e:
            logger.error("引用处理失败，memory_id: %s，错误: %s", memory_id, e)
            # 不抛出异常，引用事件不应阻断主流程

    async def on_ingest(self, memory_id: str, session_id: str = "") -> None:
        """
        新记忆入库时调用：初始化 stats 和 meta 到 Redis。

        初始化 stats Hash：
            search_hit_count=0, citation_count=0, ingest_count=1,
            last_searched_at="", last_cited_at=""

        初始化 meta Hash（仅当 created_at 不存在时设为首次入库）：
            status=active, type=knowledge, importance=0.0,
            created_at=now, updated_at=now,
            expired_at=now + default_ttl_days

        写入 audit_log：INGESTED

        Args:
            memory_id: 记忆唯一标识
            session_id: 入库的会话标识
        """
        if not memory_id:
            logger.warning("on_ingest: memory_id 为空")
            return

        if not self._redis_available():
            logger.warning("on_ingest: Redis 未连接，跳过")
            return

        logger.info(
            "入库事件，memory_id: %s，session: %s",
            memory_id, session_id or "(无)",
        )

        try:
            now = datetime.now(timezone.utc)
            now_iso = now.isoformat()
            default_ttl_days = self.expiry_manager.config.default_ttl_days
            expired_at = now + timedelta(days=default_ttl_days)

            stats_key = self._make_key("memory", memory_id, "stats")
            meta_key = self._make_key("memory", memory_id, "meta")

            # ---- 初始化 stats ----
            # 使用映射批量设置初始统计值
            await self.redis_client.redis.hset(stats_key, mapping={
                "search_hit_count": "0",
                "citation_count": "0",
                "ingest_count": "0",  # 先设 0，然后 HINCRBY
                "last_searched_at": "",
                "last_cited_at": "",
            })
            # ingest_count 使用增量（支持重复入库场景）
            await self.redis_client.redis.hincrby(stats_key, "ingest_count", 1)

            # ---- 初始化 meta ----
            # 仅在首次入库时设置 created_at 和 type
            existing_created = await self.redis_client.redis.hget(meta_key, "created_at")
            existing_type = await self.redis_client.redis.hget(meta_key, "type")

            mapping: dict[str, str] = {
                "status": "active",
                "importance": "0.0",
                "updated_at": now_iso,
                "expired_at": expired_at.isoformat(),
            }

            if not existing_created:
                mapping["created_at"] = now_iso
            if not existing_type:
                mapping["type"] = _DEFAULT_MEMORY_TYPE

            await self.redis_client.redis.hset(meta_key, mapping=mapping)

            # 写入审计日志
            self._write_audit_log(
                event_type="INGESTED",
                memory_id=memory_id,
                session_id=session_id,
                detail=f"INGESTED by session {session_id}" if session_id else "INGESTED",
            )

            logger.info(
                "入库处理完成，memory_id: %s，过期时间: %s",
                memory_id, expired_at.isoformat(),
            )
        except Exception as e:
            logger.error("入库处理失败，memory_id: %s，错误: %s", memory_id, e)
            # 不抛出异常，入库事件不应阻断主流程

    # ================================================================
    # 公开接口 —— 数据查询
    # ================================================================

    async def get_memory_stats(self, memory_id: str) -> dict[str, Any]:
        """
        获取记忆的完整统计信息。

        从 Redis stats Hash 读取所有字段：
            search_hit_count, citation_count, ingest_count,
            last_searched_at, last_cited_at, importance

        Args:
            memory_id: 记忆唯一标识

        Returns:
            dict: 统计信息字典，无数据时返回空字典 {}
        """
        if not memory_id:
            logger.warning("get_memory_stats: memory_id 为空")
            return {}

        if not self._redis_available():
            logger.warning("get_memory_stats: Redis 未连接")
            return {}

        try:
            stats_key = self._make_key("memory", memory_id, "stats")
            raw = await self.redis_client.redis.hgetall(stats_key)

            if not raw:
                logger.debug("get_memory_stats: 无统计数据，memory_id: %s", memory_id)
                return {}

            result: dict[str, Any] = {}
            numeric_fields = (
                "search_hit_count", "citation_count", "ingest_count", "importance",
            )
            for field in ("search_hit_count", "citation_count", "ingest_count",
                          "last_searched_at", "last_cited_at", "importance"):
                val = self._decode_field(raw, field)
                if val is not None:
                    if field in numeric_fields:
                        try:
                            result[field] = float(val)
                        except (ValueError, TypeError):
                            result[field] = val
                    else:
                        result[field] = val

            return result
        except Exception as e:
            logger.error("获取统计信息失败，memory_id: %s，错误: %s", memory_id, e)
            return {}

    async def get_memory_meta(self, memory_id: str) -> dict[str, Any]:
        """
        获取记忆的元数据。

        从 Redis meta Hash 读取所有字段：
            status, type, importance, created_at, updated_at, expired_at

        Args:
            memory_id: 记忆唯一标识

        Returns:
            dict: 元数据字典，无数据时返回空字典 {}
        """
        if not memory_id:
            logger.warning("get_memory_meta: memory_id 为空")
            return {}

        if not self._redis_available():
            logger.warning("get_memory_meta: Redis 未连接")
            return {}

        try:
            meta_key = self._make_key("memory", memory_id, "meta")
            raw = await self.redis_client.redis.hgetall(meta_key)

            if not raw:
                logger.debug("get_memory_meta: 无元数据，memory_id: %s", memory_id)
                return {}

            result: dict[str, Any] = {}
            for field in ("status", "type", "importance", "created_at", "updated_at", "expired_at"):
                val = self._decode_field(raw, field)
                if val is not None:
                    result[field] = val

            return result
        except Exception as e:
            logger.error("获取元数据失败，memory_id: %s，错误: %s", memory_id, e)
            return {}

    # ================================================================
    # 公开接口 —— 元数据更新
    # ================================================================

    async def update_meta(self, memory_id: str, updates: dict[str, Any]) -> None:
        """
        更新记忆的元数据字段。

        将 updates 中的字段写入 Redis meta Hash，自动追加 updated_at 时间戳。
        同时写入 audit_log 记录更新事件。

        Args:
            memory_id: 记忆唯一标识
            updates: 要更新的字段键值对（如 {"type": "persona", "importance": 0.8}）
        """
        if not memory_id:
            logger.warning("update_meta: memory_id 为空")
            return

        if not updates:
            logger.debug("update_meta: 无更新字段，跳过")
            return

        if not self._redis_available():
            logger.warning("update_meta: Redis 未连接，跳过")
            return

        logger.info("更新元数据，memory_id: %s，字段: %s", memory_id, list(updates.keys()))

        try:
            meta_key = self._make_key("memory", memory_id, "meta")
            now = datetime.now(timezone.utc)

            # 将所有值转为字符串（Redis Hash 只接受字符串）
            mapping: dict[str, str] = {}
            for k, v in updates.items():
                if isinstance(v, bool):
                    mapping[k] = str(v).lower()
                else:
                    mapping[k] = str(v)

            # 自动追加更新时间
            mapping["updated_at"] = now.isoformat()

            await self.redis_client.redis.hset(meta_key, mapping=mapping)

            # 写入审计日志
            detail_parts = ", ".join(f"{k}={v}" for k, v in updates.items())
            self._write_audit_log(
                event_type="META_UPDATED",
                memory_id=memory_id,
                detail=f"元数据更新: {detail_parts}",
            )

            logger.info("元数据更新完成，memory_id: %s", memory_id)
        except Exception as e:
            logger.error("元数据更新失败，memory_id: %s，错误: %s", memory_id, e)
            # 不抛出异常，元数据更新不应阻断主流程

    # ================================================================
    # 公开接口 —— 批量操作
    # ================================================================

    async def on_search_hits_batch(self, memory_ids: list[str]) -> None:
        """
        批量处理搜索命中事件，并发执行。

        Args:
            memory_ids: 被搜索命中的记忆 ID 列表
        """
        if not memory_ids:
            logger.debug("on_search_hits_batch: 空列表，跳过")
            return

        logger.info("批量搜索命中，数量: %d", len(memory_ids))

        tasks = [asyncio.create_task(self.on_search_hit(mid)) for mid in memory_ids]
        await asyncio.gather(*tasks, return_exceptions=True)

        logger.debug("批量搜索命中处理完成")

    # ================================================================
    # 内部方法
    # ================================================================

    def _redis_available(self) -> bool:
        """检查 Redis 是否可用。"""
        return self.redis_client is not None and self.redis_client.redis is not None

    def _make_key(self, *parts: str) -> str:
        """生成带租户前缀的 Redis Key。"""
        return self.redis_client._make_key(*parts)

    @staticmethod
    def _decode_field(
        mapping: dict[Any, Any],
        key: str,
        default: Any = None,
    ) -> Any:
        """
        从 Redis hgetall 返回的字典中解码字段值。

        兼容 bytes 和 str 类型的 key/value。

        Args:
            mapping: hgetall 返回的字典
            key: 目标字段名
            default: 字段缺失时的默认值

        Returns:
            解码后的值
        """
        val = mapping.get(key)
        if val is None:
            val = mapping.get(key.encode("utf-8") if isinstance(key, str) else key)
        if val is None:
            return default
        if isinstance(val, bytes):
            return val.decode("utf-8")
        return val

    # ================================================================
    # 内部方法 —— audit_log
    # ================================================================

    def _init_audit_log(self) -> None:
        """在 SQLite 中初始化 audit_log 表（如不存在则创建）。"""
        if self.sqlite_client is None or self.sqlite_client._conn is None:
            return

        try:
            self.sqlite_client._conn.execute(_AUDIT_LOG_CREATE_SQL)
            self.sqlite_client._conn.commit()
            logger.info("LifecycleManager: audit_log 表初始化完成")
        except Exception as e:
            logger.error("LifecycleManager: audit_log 表初始化失败: %s", e)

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
            event_type: 事件类型（如 "CITED", "INGESTED", "META_UPDATED"）
            memory_id: 相关记忆 ID
            session_id: 会话标识
            detail: 详细信息
        """
        if self.sqlite_client is None or self.sqlite_client._conn is None:
            return

        try:
            self.sqlite_client._conn.execute(
                _AUDIT_LOG_INSERT_SQL,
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
                "LifecycleManager audit_log 写入: %s memory_id=%s session=%s",
                event_type, memory_id, session_id or "(无)",
            )
        except Exception as e:
            logger.error(
                "LifecycleManager audit_log 写入失败: %s，类型: %s，memory_id: %s",
                e, event_type, memory_id,
            )
            # 不抛出异常，审计日志写入失败不应阻断主流程
