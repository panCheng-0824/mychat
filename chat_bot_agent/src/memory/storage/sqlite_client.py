"""
SQLite FTS5 全文搜索客户端

使用 Python 内置 sqlite3 模块，为每个租户创建独立 .db 文件，提供 FTS5 全文索引的
创建、写入与搜索能力，供 GrepRAG（关键词倒排检索）使用。

租户隔离策略：
  - 每租户独立 .db 文件：data/greprag/{tenant_id}.db
  - 使用 check_same_thread=False + threading.Lock 保证多线程安全

FTS5 表结构：
  memories_fts(memory_id, title, summary, anchors, content, tenant_id)
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# FTS5 建表 DDL
FTS5_CREATE_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    memory_id,
    title,
    summary,
    anchors,
    content,
    tenant_id,
    tokenize='unicode61'
)
"""

# FTS5 写入 SQL（insert or replace）
FTS5_INSERT_SQL = """
INSERT OR REPLACE INTO memories_fts
    (rowid, memory_id, title, summary, anchors, content, tenant_id)
VALUES
    ((SELECT rowid FROM memories_fts WHERE memory_id = ?), ?, ?, ?, ?, ?, ?)
"""

FTS5_SEARCH_SQL = """
SELECT memory_id, title, summary, snippet(memories_fts, 2, '<b>', '</b>', '...', 32) AS snippet, rank
FROM memories_fts
WHERE memories_fts MATCH ?
ORDER BY rank
LIMIT ?
"""


class SQLiteClient:
    """
    SQLite FTS5 全文搜索客户端

    每租户独立 .db 文件，提供 FTS5 建表、写入与全文搜索能力。

    Attributes:
        data_dir: 数据库文件存放目录
        tenant_id: 租户标识（决定数据库文件名）
        db_path: 当前租户的 .db 文件完整路径
        _conn: sqlite3 连接对象
        _lock: 线程锁，保证并发写入安全
    """

    def __init__(
        self,
        data_dir: str = "data/greprag",
        tenant_id: str = "default",
        base_dir: str | None = None,
    ) -> None:
        """
        初始化 SQLite 客户端

        Args:
            data_dir: 数据库文件存放目录（相对于 base_dir 或绝对路径）
            tenant_id: 租户标识
            base_dir: 项目根目录（用于拼接相对路径），默认为 chat_bot_agent 目录
        """
        if not tenant_id:
            raise ValueError("SQLite tenant_id 不能为空（每租户需要独立 .db 文件）")

        self.tenant_id: str = tenant_id
        self._conn: sqlite3.Connection | None = None
        self._lock: threading.Lock = threading.Lock()

        # 解析数据目录路径
        if base_dir:
            root = Path(base_dir)
        else:
            # 默认相对于 chat_bot_agent 目录
            root = Path(__file__).resolve().parents[3]  # src/memory/storage → chat_bot_agent/

        self.data_dir: Path = root / data_dir
        self.db_path: Path = self.data_dir / f"{tenant_id}.db"

        logger.info(
            "SQLiteClient 已创建，租户: %s，数据库路径: %s",
            tenant_id, self.db_path,
        )

    # ---------- 连接管理 ----------

    def connect(self) -> None:
        """
        打开（或创建）SQLite 数据库连接

        自动创建 data_dir 目录结构，并初始化 FTS5 表。

        Raises:
            OSError: 目录创建失败时抛出
            sqlite3.Error: 数据库连接失败时抛出
        """
        if self._conn is not None:
            logger.warning("SQLite 连接已存在（%s），跳过重复连接", self.db_path)
            return

        try:
            # 确保目录存在
            self.data_dir.mkdir(parents=True, exist_ok=True)

            # 建立连接（check_same_thread=False 允许跨线程使用，配合 Lock 保证安全）
            self._conn = sqlite3.connect(
                str(self.db_path),
                check_same_thread=False,
            )
            self._conn.row_factory = sqlite3.Row  # 结果按列名访问
            self._conn.execute("PRAGMA journal_mode=WAL")  # 写性能优化
            self._conn.execute("PRAGMA foreign_keys=ON")

            # 初始化 FTS5 表
            with self._lock:
                self._conn.execute(FTS5_CREATE_SQL)
                self._conn.commit()

            logger.info("SQLite 连接已建立，数据库: %s", self.db_path)
        except OSError as e:
            logger.error("SQLite 数据目录创建失败: %s", e)
            self._conn = None
            raise
        except sqlite3.Error as e:
            logger.error("SQLite 连接建立失败: %s", e)
            self._conn = None
            raise

    def close(self) -> None:
        """关闭 SQLite 数据库连接"""
        if self._conn is not None:
            try:
                self._conn.close()
                logger.info("SQLite 连接已关闭，数据库: %s", self.db_path)
            except sqlite3.Error as e:
                logger.error("SQLite 关闭连接时发生异常: %s", e)
            finally:
                self._conn = None

    @property
    def is_connected(self) -> bool:
        """检查是否已建立连接"""
        return self._conn is not None

    # ---------- FTS5 写入 ----------

    def insert(
        self,
        memory_id: str,
        title: str,
        summary: str,
        anchors: str = "",
        content: str = "",
    ) -> None:
        """
        写入或更新一条记忆到 FTS5 索引

        Args:
            memory_id: 记忆唯一标识
            title: 记忆标题
            summary: 记忆摘要（主要搜索对象）
            anchors: 锚点关键词（空格分隔，用于提高召回）
            content: 记忆完整文本内容

        Raises:
            RuntimeError: 数据库未连接时抛出
            sqlite3.Error: 写入失败时抛出
        """
        if self._conn is None:
            raise RuntimeError("SQLite 未连接，请先调用 connect()")

        try:
            with self._lock:
                self._conn.execute(
                    FTS5_INSERT_SQL,
                    (memory_id, memory_id, title, summary, anchors, content, self.tenant_id),
                )
                self._conn.commit()
            logger.debug("SQLite 写入 FTS5 记忆: %s", memory_id)
        except sqlite3.Error as e:
            logger.error("SQLite FTS5 写入失败（memory_id: %s）: %s", memory_id, e)
            raise

    def insert_batch(self, records: list[dict[str, str]]) -> None:
        """
        批量写入记忆到 FTS5 索引

        Args:
            records: 记录列表，每条包含 memory_id, title, summary, anchors, content

        Raises:
            sqlite3.Error: 批量写入失败时抛出
        """
        if self._conn is None:
            raise RuntimeError("SQLite 未连接，请先调用 connect()")

        try:
            with self._lock:
                cursor = self._conn.cursor()
                for r in records:
                    cursor.execute(
                        FTS5_INSERT_SQL,
                        (
                            r["memory_id"], r["memory_id"],
                            r.get("title", ""),
                            r.get("summary", ""),
                            r.get("anchors", ""),
                            r.get("content", ""),
                            self.tenant_id,
                        ),
                    )
                self._conn.commit()
            logger.info("SQLite 批量写入 FTS5，记录数: %d", len(records))
        except sqlite3.Error as e:
            logger.error("SQLite FTS5 批量写入失败: %s", e)
            raise

    def delete(self, memory_id: str) -> None:
        """
        从 FTS5 索引中删除一条记忆

        本表为常规（含内容）FTS5 表，直接使用标准 DELETE 即可正确移除索引项。
        （'delete' 特殊命令仅用于 contentless / external-content 表，且要求传入与
        插入时完全一致的列值，否则会残留 token，导致删除后仍能被搜到。）

        Args:
            memory_id: 记忆唯一标识
        """
        if self._conn is None:
            raise RuntimeError("SQLite 未连接，请先调用 connect()")

        try:
            with self._lock:
                self._conn.execute(
                    "DELETE FROM memories_fts WHERE memory_id = ?",
                    (memory_id,),
                )
                self._conn.commit()
            logger.debug("SQLite FTS5 删除记忆: %s", memory_id)
        except sqlite3.Error as e:
            logger.error("SQLite FTS5 删除失败（memory_id: %s）: %s", memory_id, e)
            raise

    # ---------- FTS5 搜索 ----------

    def search(
        self,
        query: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """
        全文搜索记忆

        支持 FTS5 标准查询语法：关键词、AND/OR、前缀匹配等。

        Args:
            query: 搜索查询字符串
            limit: 返回结果上限

        Returns:
            list[dict]: 搜索结果，每条包含 memory_id, title, summary, snippet, rank

        Raises:
            RuntimeError: 数据库未连接时抛出
        """
        if self._conn is None:
            raise RuntimeError("SQLite 未连接，请先调用 connect()")

        # 若查询为空，返回空列表
        if not query or not query.strip():
            return []

        # 简单对特殊字符做转义
        safe_query = query.replace('"', '""')
        # FTS5 要求用双引号包裹包含空格的查询
        if " " in safe_query and not safe_query.startswith('"'):
            safe_query = f'"{safe_query}"'

        try:
            with self._lock:
                cursor = self._conn.execute(FTS5_SEARCH_SQL, (safe_query, limit))
                rows = cursor.fetchall()
                results = [dict(row) for row in rows]

            logger.debug("SQLite FTS5 搜索 '%s'，返回 %d 条结果", query, len(results))
            return results
        except sqlite3.OperationalError as e:
            # FTS5 查询语法错误时降级为模糊匹配
            error_msg = str(e)
            logger.warning("SQLite FTS5 查询语法错误 ('%s'): %s，尝试降级搜索", query, error_msg)

            # 降级策略：用简单 OR 连接每个词
            try:
                words = [w for w in query.split() if len(w) > 1]
                if not words:
                    return []
                fallback_query = " OR ".join(f"{w}*" for w in words)
                with self._lock:
                    cursor = self._conn.execute(FTS5_SEARCH_SQL, (fallback_query, limit))
                    rows = cursor.fetchall()
                    results = [dict(row) for row in rows]
                logger.info("SQLite FTS5 降级搜索返回 %d 条结果", len(results))
                return results
            except sqlite3.Error as e2:
                logger.error("SQLite FTS5 降级搜索也失败: %s", e2)
                return []
        except sqlite3.Error as e:
            logger.error("SQLite FTS5 搜索失败: %s", e)
            raise
