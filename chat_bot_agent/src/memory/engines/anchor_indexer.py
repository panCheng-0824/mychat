"""
锚点索引写入器

对 SQLiteClient 的 FTS5 写入 / 删除操作做薄封装，加入：
  - 中文日志追踪关键写入路径
  - 输入参数的基本校验（memory_id 非空、content 非 None 等）
  - 单条写入与批量写入的统一入口
"""

from __future__ import annotations

import logging

from src.memory.storage.sqlite_client import SQLiteClient

logger = logging.getLogger(__name__)


class AnchorIndexer:
    """
    锚点索引写入器，负责管理 FTS5 索引的写入与删除。

    这是对 SQLiteClient 写入操作的薄封装：
      - 不做关键词提取（关键词由 GrepRAGEngine 提取后传入）
      - 只做校验 + 调用 sqlite_client.insert / insert_batch / delete
      - 每步关键操作都有中文日志

    Attributes:
        sqlite_client: 底层 SQLite FTS5 客户端
    """

    def __init__(self, sqlite_client: SQLiteClient) -> None:
        """
        初始化锚点索引写入器

        Args:
            sqlite_client: 已连接（connect() 已调用）的 SQLiteClient 实例
        """
        if sqlite_client is None:
            raise ValueError("AnchorIndexer 的 sqlite_client 不能为 None")
        if not sqlite_client.is_connected:
            logger.warning(
                "AnchorIndexer 收到未连接的 SQLiteClient，"
                "请在调用 index() 前先执行 sqlite_client.connect()"
            )

        self._client: SQLiteClient = sqlite_client
        logger.info("AnchorIndexer 初始化完成，租户: %s", sqlite_client.tenant_id)

    # ---------- 写入 ----------

    def index(
        self,
        memory_id: str,
        title: str,
        summary: str,
        anchors: str = "",
        content: str = "",
    ) -> None:
        """
        写入一条记忆的锚点到 FTS5 索引

        Args:
            memory_id: 记忆唯一标识（必填，非空）
            title:     记忆标题
            summary:   记忆摘要
            anchors:   锚点关键词（空格分隔，由 GrepRAGEngine 提取后传入）
            content:   记忆完整文本

        Raises:
            ValueError: memory_id 为空时抛出
            RuntimeError: SQLite 未连接时抛出
            sqlite3.Error: 写入失败时抛出
        """
        if not memory_id or not memory_id.strip():
            raise ValueError("memory_id 不能为空")

        # 确保各字段不为 None
        _title = title or ""
        _summary = summary or ""
        _anchors = anchors or ""
        _content = content or ""

        logger.info(
            "AnchorIndexer 开始写入索引，memory_id: %s，锚点数: %d",
            memory_id,
            len(_anchors.split()) if _anchors else 0,
        )

        try:
            self._client.insert(
                memory_id=memory_id,
                title=_title,
                summary=_summary,
                anchors=_anchors,
                content=_content,
            )
            logger.info("AnchorIndexer 写入成功，memory_id: %s", memory_id)
        except Exception:
            logger.error(
                "AnchorIndexer 写入失败，memory_id: %s",
                memory_id,
                exc_info=True,
            )
            raise

    # ---------- 批量写入 ----------

    def batch_index(self, records: list[dict]) -> None:
        """
        批量写入多条记忆的锚点到 FTS5 索引

        Args:
            records: 记录列表，每条包含:
                     memory_id (必填), title, summary, anchors, content

        Raises:
            ValueError: 列表为空或存在 memory_id 为空的记录时抛出
        """
        if not records:
            logger.warning("AnchorIndexer batch_index 收到空列表，跳过")
            return

        # 校验每条记录
        for i, r in enumerate(records):
            if not isinstance(r, dict):
                raise ValueError(f"batch_index 第 {i} 条记录不是 dict: {type(r)}")
            mid = r.get("memory_id", "")
            if not mid or not str(mid).strip():
                raise ValueError(f"batch_index 第 {i} 条记录的 memory_id 为空")

        logger.info("AnchorIndexer 开始批量写入，记录数: %d", len(records))

        try:
            self._client.insert_batch(records)
            logger.info("AnchorIndexer 批量写入成功，记录数: %d", len(records))
        except Exception:
            logger.error(
                "AnchorIndexer 批量写入失败，记录数: %d",
                len(records),
                exc_info=True,
            )
            raise

    # ---------- 删除 ----------

    def remove(self, memory_id: str) -> None:
        """
        从 FTS5 索引中删除一条记忆

        Args:
            memory_id: 记忆唯一标识

        Raises:
            ValueError: memory_id 为空时抛出
        """
        if not memory_id or not memory_id.strip():
            raise ValueError("memory_id 不能为空")

        logger.info("AnchorIndexer 开始删除索引，memory_id: %s", memory_id)

        try:
            self._client.delete(memory_id)
            logger.info("AnchorIndexer 删除成功，memory_id: %s", memory_id)
        except Exception:
            logger.error(
                "AnchorIndexer 删除失败，memory_id: %s",
                memory_id,
                exc_info=True,
            )
            raise
