"""
双写执行器 (Writer) —— Ingest Pipeline Step 4

负责根据合并判断结果执行实际的写入操作：LightRAG + GrepRAG 双写 + 审计日志。

四种操作：
  - MERGE  : 更新已有记忆（LightRAG aupdate + GrepRAG update）
  - INSERT : 创建新记忆（LightRAG ainsert + GrepRAG index）
  - EXPIRE : 标记旧记忆为 superseded + 创建新记忆
  - SKIP   : 不操作

每条写入的记忆附带完整元数据：
  - lifecycle:  created_at, updated_at, status
  - provenance: source_session, source_rounds, source_ingest
  - stats:      search_hit_count=0, citation_count=0
  - scoring:    importance, confidence

双写并发执行（asyncio.gather），单引擎失败不阻塞另一个（标记 dirty 并记录日志）。
审计日志写入 SQLite audit_log 表。
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 审计日志表 DDL
# ---------------------------------------------------------------------------
AUDIT_LOG_DDL = """
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    memory_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    action TEXT NOT NULL,
    operator TEXT NOT NULL,
    detail TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
)
"""

# ---------------------------------------------------------------------------
# 审计日志插入 SQL
# ---------------------------------------------------------------------------
AUDIT_LOG_INSERT = """
INSERT INTO audit_log (memory_id, tenant_id, action, operator, detail, created_at)
VALUES (?, ?, ?, ?, ?, ?)
"""


class Writer:
    """
    双写执行器。

    负责将合并判断的结果写入 LightRAG（三层存储）和 GrepRAG（FTS5 索引），
    并记录审计日志到 SQLite。

    Attributes:
        lightrag_engine: LightRAGEngine 实例
        greprag_engine:  GrepRAGEngine 实例（内含 SQLiteClient 用于审计日志）
        redis_client:    RedisClient 实例（用于缓存操作）
        tenant_id:       租户标识
        _audit_log_ready: 审计日志表是否已初始化
    """

    def __init__(
        self,
        lightrag_engine: Any,  # LightRAGEngine 实例
        greprag_engine: Any,  # GrepRAGEngine 实例
        redis_client: Any,  # RedisClient 实例
        tenant_id: str,
    ) -> None:
        """
        初始化双写执行器。

        Args:
            lightrag_engine: LightRAGEngine 实例
            greprag_engine: GrepRAGEngine 实例
            redis_client: RedisClient 实例
            tenant_id: 租户标识
        """
        if lightrag_engine is None:
            raise ValueError("Writer 的 lightrag_engine 不能为 None")
        if greprag_engine is None:
            raise ValueError("Writer 的 greprag_engine 不能为 None")
        if redis_client is None:
            raise ValueError("Writer 的 redis_client 不能为 None")
        if not tenant_id:
            raise ValueError("Writer 的 tenant_id 不能为空")

        self.lightrag_engine = lightrag_engine
        self.greprag_engine = greprag_engine
        self.redis_client = redis_client
        self.tenant_id = tenant_id
        self._audit_log_ready = False

        logger.info(
            "Writer 初始化完成，租户: %s",
            tenant_id,
        )

    async def execute(
        self,
        decisions: list[dict],
        new_memories: list[dict],
        source_session: str,
        source_rounds: list[int],
        ingest_id: str,
    ) -> list[str]:
        """
        根据合并判断结果执行写入操作。

        处理逻辑：
          - decisions 中每条：MERGE → 更新 / EXPIRE → 标记过期 / SKIP → 跳过
          - new_memories 中每条：INSERT → 创建新记忆
          - 所有写入操作并发执行（asyncio.gather）
          - 单引擎失败标记 dirty 不阻塞另一个
          - 每条操作写入审计日志

        Args:
            decisions: 合并判断结果，格式见 MergeJudge.judge() 返回值
            new_memories: 需要新增的记忆列表
            source_session: 来源会话 ID
            source_rounds: 来源对话轮数列表
            ingest_id: 本次 ingest 的唯一标识

        Returns:
            list[str]: 所有涉及的 memory_id 列表（新建的 + 更新的）
        """
        logger.info(
            "Writer 开始执行写入，decisions: %d 条，new_memories: %d 条，ingest_id: %s",
            len(decisions),
            len(new_memories),
            ingest_id,
        )

        # 确保审计日志表存在
        self._ensure_audit_log_table()

        # 收集所有写入任务
        tasks: list[asyncio.Task] = []
        # 跟踪每个任务的元数据（用于结果汇总）
        task_meta: list[dict] = []

        # ------------------------------------------------------------------
        # 处理 decisions（MERGE / EXPIRE / SKIP）
        # ------------------------------------------------------------------
        for decision in decisions:
            action = decision.get("action", "").upper()
            memory_id = decision.get("memory_id", "")

            if not memory_id:
                logger.warning("Writer 跳过空 memory_id 的 decision: %s", decision)
                continue

            if action == "MERGE":
                merged_content = decision.get("merged_content", "")
                reason = decision.get("reason", "")
                task = asyncio.create_task(
                    self._execute_merge(memory_id, merged_content, source_session, source_rounds, ingest_id)
                )
                tasks.append(task)
                task_meta.append({
                    "memory_id": memory_id,
                    "action": "MERGE",
                    "reason": reason,
                })

            elif action == "EXPIRE":
                reason = decision.get("reason", "")
                task = asyncio.create_task(
                    self._execute_expire(memory_id, source_session, source_rounds, ingest_id)
                )
                tasks.append(task)
                task_meta.append({
                    "memory_id": memory_id,
                    "action": "EXPIRE",
                    "reason": reason,
                })

            elif action == "SKIP":
                reason = decision.get("reason", "")
                logger.info("Writer SKIP memory_id: %s，原因: %s", memory_id, reason)
                # SKIP 也记录审计日志（但不做写入）
                self._write_audit_log_sync(
                    memory_id, self.tenant_id, "SKIPPED",
                    f"ingest:{ingest_id}", reason,
                )

        # ------------------------------------------------------------------
        # 处理 new_memories（INSERT）
        # ------------------------------------------------------------------
        for i, new_mem in enumerate(new_memories):
            mem_type = new_mem.get("type", "knowledge")
            title = new_mem.get("title", "")
            content = new_mem.get("content", "")
            importance = float(new_mem.get("importance", 0.5))
            reason = new_mem.get("reason", "")

            if not content.strip():
                logger.warning("Writer 跳过空 content 的 new_memory 第 %d 条", i)
                continue

            task = asyncio.create_task(
                self._execute_insert(
                    mem_type, title, content, importance,
                    source_session, source_rounds, ingest_id,
                )
            )
            tasks.append(task)
            task_meta.append({
                "memory_id": None,  # INSERT 时 memory_id 由引擎生成
                "action": "INSERT",
                "reason": reason,
                "title": title,
            })

        if not tasks:
            logger.info("Writer 无写入任务，返回空列表")
            return []

        # ------------------------------------------------------------------
        # 并发执行所有任务
        # ------------------------------------------------------------------
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # 汇总结果
        all_memory_ids: list[str] = []
        dirty_count = 0
        success_count = 0

        for i, result in enumerate(results):
            meta = task_meta[i] if i < len(task_meta) else {}
            action = meta.get("action", "?")
            mid = meta.get("memory_id", "?")

            if isinstance(result, Exception):
                logger.error(
                    "Writer 写入任务 [%s] 失败，action: %s，memory_id: %s，错误: %s",
                    i, action, mid, result,
                )
                dirty_count += 1
            elif isinstance(result, list):
                all_memory_ids.extend(result)
                success_count += len(result)
            elif isinstance(result, str) and result:
                all_memory_ids.append(result)
                success_count += 1

        # 去重
        unique_ids = list(dict.fromkeys(all_memory_ids))

        logger.info(
            "Writer 写入完成，成功: %d 条，dirty: %d 条，memory_ids: %s",
            success_count,
            dirty_count,
            unique_ids,
        )

        return unique_ids

    # ------------------------------------------------------------------
    # 内部方法 —— 具体写入操作
    # ------------------------------------------------------------------

    async def _execute_merge(
        self,
        memory_id: str,
        merged_content: str,
        source_session: str,
        source_rounds: list[int],
        ingest_id: str,
    ) -> list[str]:
        """
        执行 MERGE 操作：更新已有记忆的内容。

        双写 LightRAG + GrepRAG 并发执行，单引擎失败不阻塞另一个。

        Args:
            memory_id: 已有记忆 ID
            merged_content: LLM 合并后的完整文本
            source_session: 来源会话 ID
            source_rounds: 来源对话轮数
            ingest_id: ingest 标识

        Returns:
            [memory_id] — 涉及的记忆 ID 列表
        """
        logger.info("Writer MERGE 开始，memory_id: %s", memory_id)

        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        # 从 merged_content 提取标题和摘要
        title = self._extract_title(merged_content)
        summary = self._extract_summary(merged_content)

        # 构建更新数据
        updates = {
            "content": merged_content,
            "summary": summary,
            "title": title,
            "status": "active",
            "updated_at": now,
            "metadata": {
                "last_source_session": source_session,
                "last_source_rounds": source_rounds,
                "last_source_ingest": ingest_id,
                "last_updated_at": now,
            },
        }

        # 双写并发执行
        lightrag_task = asyncio.create_task(
            self._safe_lightrag_update(memory_id, updates)
        )
        greprag_task = asyncio.create_task(
            self._safe_greprag_update(memory_id, title, summary, merged_content)
        )

        results = await asyncio.gather(lightrag_task, greprag_task, return_exceptions=True)

        # 检查各引擎结果
        dirty = False
        for i, (engine_name, result) in enumerate([
            ("LightRAG", results[0]),
            ("GrepRAG", results[1]),
        ]):
            if isinstance(result, Exception):
                logger.error(
                    "Writer MERGE [%s] 失败: %s，memory_id: %s",
                    engine_name, result, memory_id,
                )
                dirty = True

        # 记录审计日志
        detail = json.dumps({
            "action": "MERGE",
            "ingest_id": ingest_id,
            "source_session": source_session,
            "dirty": dirty,
        }, ensure_ascii=False)
        self._write_audit_log_sync(
            memory_id, self.tenant_id, "MERGED",
            f"ingest:{ingest_id}", detail,
        )

        logger.info(
            "Writer MERGE 完成，memory_id: %s，dirty: %s",
            memory_id, dirty,
        )
        return [memory_id]

    async def _execute_expire(
        self,
        memory_id: str,
        source_session: str,
        source_rounds: list[int],
        ingest_id: str,
    ) -> list[str]:
        """
        执行 EXPIRE 操作：将旧记忆标记为 superseded。

        Args:
            memory_id: 要标记过期的记忆 ID
            source_session: 来源会话 ID
            source_rounds: 来源对话轮数
            ingest_id: ingest 标识

        Returns:
            [memory_id]
        """
        logger.info("Writer EXPIRE 开始，memory_id: %s", memory_id)

        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        # 更新状态为 superseded
        updates = {
            "status": "superseded",
            "updated_at": now,
            "expired_at": now,
            "metadata": {
                "expired_by_ingest": ingest_id,
                "expired_source_session": source_session,
                "expired_at": now,
            },
        }

        try:
            await self.lightrag_engine.aupdate(memory_id, updates)
            logger.info("Writer EXPIRE LightRAG 更新完成，memory_id: %s", memory_id)
        except Exception as e:
            logger.error(
                "Writer EXPIRE LightRAG 更新失败: %s，memory_id: %s",
                e, memory_id,
            )

        # 从 GrepRAG 索引中删除（已过期的记忆不应再被关键词检索到）
        try:
            await self.greprag_engine.delete(memory_id)
            logger.info("Writer EXPIRE GrepRAG 删除完成，memory_id: %s", memory_id)
        except Exception as e:
            logger.error(
                "Writer EXPIRE GrepRAG 删除失败: %s，memory_id: %s",
                e, memory_id,
            )

        # 记录审计日志
        detail = json.dumps({
            "action": "EXPIRE",
            "ingest_id": ingest_id,
            "source_session": source_session,
        }, ensure_ascii=False)
        self._write_audit_log_sync(
            memory_id, self.tenant_id, "EXPIRED",
            f"ingest:{ingest_id}", detail,
        )

        logger.info("Writer EXPIRE 完成，memory_id: %s", memory_id)
        return [memory_id]

    async def _execute_insert(
        self,
        mem_type: str,
        title: str,
        content: str,
        importance: float,
        source_session: str,
        source_rounds: list[int],
        ingest_id: str,
    ) -> list[str]:
        """
        执行 INSERT 操作：创建新记忆并双写。

        流程：
          1. 构建完整记忆字典（含元数据）
          2. 并发写入 LightRAG + GrepRAG
          3. 记录审计日志

        Args:
            mem_type: 记忆类型（persona / project_knowledge / fact）
            title: 记忆标题
            content: 记忆完整内容
            importance: 重要性评分 0~1
            source_session: 来源会话 ID
            source_rounds: 来源对话轮数
            ingest_id: ingest 标识

        Returns:
            [memory_id] — 新创建的记忆 ID
        """
        logger.info("Writer INSERT 开始，类型: %s，标题: %s", mem_type, title[:80])

        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        summary = self._extract_summary(content)

        # 预先生成 memory_id，确保双写并发时两个引擎使用相同的 ID
        memory_id = self._generate_memory_id()

        # 构建完整记忆字典
        memory: dict = {
            "memory_id": memory_id,
            "type": mem_type,
            "title": title,
            "summary": summary,
            "content": content,
            "tenant_id": self.tenant_id,
            "status": "active",
            "importance": importance,
            "confidence": 0.8,  # 默认置信度
            "created_at": now,
            "updated_at": now,
            "source_session": source_session,
            "source_rounds": source_rounds,
            "source_ingest": ingest_id,
            "search_hit_count": 0,
            "citation_count": 0,
        }

        # 双写并发执行（memory_id 已预先生成，两个引擎使用相同 ID）
        lightrag_task = asyncio.create_task(
            self._safe_lightrag_insert(memory)
        )
        greprag_task = asyncio.create_task(
            self._safe_greprag_index(memory)
        )

        results = await asyncio.gather(lightrag_task, greprag_task, return_exceptions=True)

        lightrag_result = results[0]
        greprag_result = results[1]

        # 验证 memory_id（LightRAG ainsert 会返回 memory_id）
        if isinstance(lightrag_result, str) and lightrag_result:
            memory_id = lightrag_result
        elif isinstance(lightrag_result, Exception):
            logger.error("Writer INSERT LightRAG 失败: %s", lightrag_result)

        if isinstance(greprag_result, Exception):
            logger.error("Writer INSERT GrepRAG 失败: %s", greprag_result)

        dirty = isinstance(lightrag_result, Exception) or isinstance(greprag_result, Exception)

        # 记录审计日志
        detail = json.dumps({
            "action": "INSERT",
            "type": mem_type,
            "title": title,
            "ingest_id": ingest_id,
            "dirty": dirty,
        }, ensure_ascii=False)
        self._write_audit_log_sync(
            memory_id, self.tenant_id, "CREATED",
            f"ingest:{ingest_id}", detail,
        )

        logger.info(
            "Writer INSERT 完成，memory_id: %s，类型: %s，dirty: %s",
            memory_id, mem_type, dirty,
        )
        return [memory_id] if memory_id else []

    # ------------------------------------------------------------------
    # 安全封装 —— 单引擎失败不抛异常
    # ------------------------------------------------------------------

    async def _safe_lightrag_insert(self, memory: dict) -> str:
        """
        安全调用 LightRAG ainsert，失败时记录日志并抛出异常（由调用方 gather 捕获）。

        Args:
            memory: 完整记忆字典

        Returns:
            str: memory_id
        """
        return await self.lightrag_engine.ainsert(memory)

    async def _safe_lightrag_update(self, memory_id: str, updates: dict) -> None:
        """
        安全调用 LightRAG aupdate。

        Args:
            memory_id: 记忆 ID
            updates: 更新字段
        """
        await self.lightrag_engine.aupdate(memory_id, updates)

    async def _safe_greprag_index(self, memory: dict) -> None:
        """
        安全调用 GrepRAG index。

        Args:
            memory: 完整记忆字典（含 memory_id / title / summary / content）
        """
        memory_id = memory.get("memory_id", "")
        title = memory.get("title", "")
        summary = memory.get("summary", "")
        content = memory.get("content", "")
        await self.greprag_engine.index(memory_id, title, summary, content)

    async def _safe_greprag_update(
        self, memory_id: str, title: str, summary: str, content: str
    ) -> None:
        """
        安全调用 GrepRAG update。

        Args:
            memory_id: 记忆 ID
            title: 标题
            summary: 摘要
            content: 内容
        """
        await self.greprag_engine.update(memory_id, title, summary, content)

    # ------------------------------------------------------------------
    # 内部工具方法
    # ------------------------------------------------------------------

    @staticmethod
    def _generate_memory_id() -> str:
        """
        生成唯一的 memory_id。

        格式：mem_{timestamp_ms}_{uuid8}

        Returns:
            str: memory_id
        """
        import uuid
        ts = int(time.time() * 1000)
        short_uuid = uuid.uuid4().hex[:8]
        return f"mem_{ts}_{short_uuid}"

    @staticmethod
    def _extract_title(content: str, max_len: int = 100) -> str:
        """
        从内容中提取标题：取第一个非空行，截断到 max_len。

        Args:
            content: 原始内容
            max_len: 最大长度

        Returns:
            截断后的标题字符串
        """
        if not content:
            return ""
        lines = content.strip().split("\n")
        for line in lines:
            stripped = line.strip()
            if stripped:
                return stripped[:max_len]
        return content.strip()[:max_len]

    @staticmethod
    def _extract_summary(content: str, max_len: int = 300) -> str:
        """
        从内容中提取摘要：取前 max_len 字符。

        Args:
            content: 原始内容
            max_len: 最大长度

        Returns:
            截断后的摘要字符串
        """
        if not content:
            return ""
        return content.strip()[:max_len]

    # ------------------------------------------------------------------
    # 审计日志
    # ------------------------------------------------------------------

    def _ensure_audit_log_table(self) -> None:
        """
        确保 audit_log 表存在于 SQLite 中（惰性初始化，首次调用时创建）。

        使用 greprag_engine 内部的 SQLiteClient 连接。
        """
        if self._audit_log_ready:
            return

        try:
            sqlite_client = self.greprag_engine.sqlite_client
            if sqlite_client is None or not sqlite_client.is_connected:
                logger.warning("SQLite 客户端不可用，审计日志将无法写入")
                return

            conn: sqlite3.Connection = sqlite_client._conn
            with sqlite_client._lock:
                conn.execute(AUDIT_LOG_DDL)
                conn.commit()
            self._audit_log_ready = True
            logger.info("审计日志表 audit_log 已就绪，租户: %s", self.tenant_id)
        except Exception as e:
            logger.error("创建审计日志表失败: %s", e)
            # 不抛异常，审计日志失败不影响主流程

    def _write_audit_log_sync(
        self,
        memory_id: str,
        tenant_id: str,
        action: str,
        operator: str,
        detail: str,
    ) -> None:
        """
        同步写入审计日志（在调用方已处于异步上下文时使用）。

        审计日志写入失败不影响主流程（仅记录错误日志）。

        Args:
            memory_id: 记忆 ID
            tenant_id: 租户 ID
            action: 操作类型（CREATED / MERGED / EXPIRED / DELETED / CITED / SKIPPED）
            operator: 操作来源（session_id / auto-merge / auto-expiry / ingest:{id}）
            detail: 附加详情（JSON 字符串或自由文本）
        """
        if not self._audit_log_ready:
            logger.debug("审计日志表未就绪，跳过写入")
            return

        try:
            sqlite_client = self.greprag_engine.sqlite_client
            if sqlite_client is None or not sqlite_client.is_connected:
                return

            conn: sqlite3.Connection = sqlite_client._conn
            created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

            with sqlite_client._lock:
                conn.execute(
                    AUDIT_LOG_INSERT,
                    (memory_id, tenant_id, action, operator, detail, created_at),
                )
                conn.commit()

            logger.debug(
                "审计日志写入成功，memory_id: %s，action: %s",
                memory_id, action,
            )
        except Exception as e:
            logger.error(
                "审计日志写入失败: %s，memory_id: %s，action: %s",
                e, memory_id, action,
            )
            # 审计日志失败不阻塞主流程
