"""
LightRAG 记忆格式适配器

将 Memory 模块的记忆格式（title/summary/content/metadata）转换为 LightRAG 引擎
可处理的 LightRAGDocument 格式，供 LightRAGEngine 写入与检索使用。

转换规则：
  - content = title + summary + content 拼接为全文
  - metadata 保留所有原始元数据字段（type/tenant_id/status/importance/created_at 等）
  - id 直接使用 memory_id
"""

from __future__ import annotations

import logging
from typing import TypedDict

logger = logging.getLogger(__name__)


class LightRAGDocument(TypedDict):
    """
    LightRAG 引擎内部文档格式。

    与原始记忆格式的映射关系：
      - id       → memory_id
      - title    → memory.get('title', '')
      - content  → title + summary + content 拼接的全文，兼顾实体抽取和 embedding
      - metadata → 保留所有原始元数据
    """

    id: str
    title: str
    content: str
    metadata: dict


# ---------------------------------------------------------------------------
# 记忆元数据字段列表 —— 在转换时会完整保留这些字段
# ---------------------------------------------------------------------------

_METADATA_FIELDS = (
    "type",
    "tenant_id",
    "status",
    "importance",
    "created_at",
    "updated_at",
    "source_session",
    "message_ids",
    "tags",
    "version",
    "confidence",
    "expires_at",
)


class LightRAGAdapter:
    """
    记忆格式适配器

    负责 Memory 记忆条目与 LightRAG 文档格式之间的双向转换。
    所有方法均为纯函数，不持有状态。
    """

    # ------------------------------------------------------------------
    # 记忆 → 文档（写入链路）
    # ------------------------------------------------------------------

    @staticmethod
    def memory_to_document(memory: dict) -> LightRAGDocument:
        """
        将单条 Memory 记忆转换为 LightRAG 文档格式。

        拼接策略：
          content = f"{title}\\n{summary}\\n{content}"
          确保抽取实体时能看到标题和摘要信息，同时 embedding 也能涵盖全文语义。

        Args:
            memory: 原始记忆字典，至少包含 memory_id；可选 title / summary / content / metadata 等

        Returns:
            LightRAGDocument: 标准化文档，可直接传给 LightRAGEngine
        """
        doc_id = memory.get("memory_id", memory.get("id", ""))
        title = str(memory.get("title", "") or "")
        summary = str(memory.get("summary", "") or "")
        body = str(memory.get("content", "") or "")

        # 拼接全文：标题 + 摘要 + 正文 合成一段完整文本
        content_parts = [p for p in (title, summary, body) if p]
        full_content = "\n".join(content_parts)

        # 提取元数据：只保留已知字段，同时透传租户等自定义字段
        metadata: dict = {}
        # 内置元数据字段，使用文档中定义的字段列表
        for field in _METADATA_FIELDS:
            if field in memory:
                metadata[field] = memory[field]
        # 透传 metadata 子字典（如果存在）
        if "metadata" in memory and isinstance(memory["metadata"], dict):
            for k, v in memory["metadata"].items():
                if k not in metadata:
                    metadata[k] = v
        # 确保 tenant_id 必定存在（从顶层或 metadata 中提取）
        if "tenant_id" not in metadata:
            metadata["tenant_id"] = memory.get("tenant_id", "")

        logger.debug(
            "记忆转 LightRAG 文档完成，id: %s，content 长度: %d",
            doc_id,
            len(full_content),
        )

        return LightRAGDocument(
            id=doc_id,
            title=title,
            content=full_content,
            metadata=metadata,
        )

    @staticmethod
    def batch_convert(memories: list[dict]) -> list[LightRAGDocument]:
        """
        批量将多条 Memory 记忆转换为 LightRAG 文档格式。

        Args:
            memories: 原始记忆字典列表

        Returns:
            list[LightRAGDocument]: 标准化文档列表
        """
        if not memories:
            logger.debug("批量转换：输入为空列表，返回空结果")
            return []

        docs = [LightRAGAdapter.memory_to_document(m) for m in memories]
        logger.info("批量转换完成，输入 %d 条 → 输出 %d 条文档", len(memories), len(docs))
        return docs

    # ------------------------------------------------------------------
    # 文档 → 记忆（检索回链）
    # ------------------------------------------------------------------

    @staticmethod
    def document_to_memory(doc: LightRAGDocument) -> dict:
        """
        将 LightRAG 文档反转为 Memory 记忆格式（用于检索结果回链）。

        Args:
            doc: LightRAG 内部文档

        Returns:
            dict: 与原始记忆格式兼容的字典
        """
        memory: dict = {
            "memory_id": doc["id"],
            "title": doc["title"],
            "content": doc["content"],
        }
        # 将 metadata 中的字段提升到顶层
        metadata = doc.get("metadata", {})
        for field in _METADATA_FIELDS:
            if field in metadata:
                memory[field] = metadata[field]
        # 剩余字段保留在 metadata 子字典中
        remaining = {k: v for k, v in metadata.items() if k not in _METADATA_FIELDS}
        if remaining:
            memory["metadata"] = remaining

        return memory
