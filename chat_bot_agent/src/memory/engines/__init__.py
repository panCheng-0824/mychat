"""
记忆检索引擎模块

包含两大类 RAG 引擎，互补使用：
  - GrepRAG（关键词精确检索）：基于 SQLite FTS5 + jieba 分词 + LLM 关键词提取
  - LightRAG（语义+图谱检索）：基于 Neo4j（图）+ Milvus（向量）+ Redis（KV）

导出：
  引擎类：
    - GrepRAGEngine    — 关键词精确检索引擎
    - LightRAGEngine   — 语义+图谱检索引擎

  辅助类/类型：
    - AnchorIndexer     — 锚点索引写入器（FTS5 封装）
    - LightRAGAdapter   — 记忆 ↔ LightRAG 文档格式适配器
    - LightRAGDocument  — LightRAG 内部文档类型定义
    - FTS5SearchResult  — FTS5 搜索结果类型定义
    - FTS5_TABLE        — FTS5 表名常量
"""

from src.memory.engines.greprag_engine import GrepRAGEngine
from src.memory.engines.anchor_indexer import AnchorIndexer
from src.memory.engines.greprag_schema import FTS5SearchResult, FTS5_TABLE
from src.memory.engines.lightrag_engine import LightRAGEngine
from src.memory.engines.lightrag_adapter import LightRAGAdapter, LightRAGDocument

__all__ = [
    "GrepRAGEngine",
    "AnchorIndexer",
    "FTS5SearchResult",
    "FTS5_TABLE",
    "LightRAGEngine",
    "LightRAGAdapter",
    "LightRAGDocument",
]
