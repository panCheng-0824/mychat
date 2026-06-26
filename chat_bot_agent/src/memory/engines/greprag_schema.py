"""
GrepRAG 引擎的共享常量与类型定义

包含 FTS5 表名、建表 DDL、以及搜索结果的 TypedDict 类型。
建表 DDL 与 storage/sqlite_client.py 保持一致，此处仅作为引用常量。
"""

from typing import TypedDict


# ---------- FTS5 表名 ----------

FTS5_TABLE = "memories_fts"


# ---------- FTS5 建表 DDL（与 storage/sqlite_client.py 保持一致） ----------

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


# ---------- 搜索结果 TypedDict ----------

class FTS5SearchResult(TypedDict, total=False):
    """
    FTS5 全文搜索返回的单条结果类型。

    字段：
      memory_id: 记忆唯一标识
      title:     记忆标题
      summary:   记忆摘要
      snippet:   FTS5 高亮片段（来自 snippet() 函数）
      rank:      FTS5 相关性评分（越小越相关）
    """

    memory_id: str
    title: str
    summary: str
    snippet: str
    rank: float


# ---------- GrepRAG 搜索结果（含通道来源标记） ----------

class GrepRAGSearchResult(TypedDict, total=False):
    """
    GrepRAG 双通道搜索的合并结果类型。

    相比 FTS5SearchResult 增加了 source 字段，标记来自哪个检索通道：
      - "jieba"：仅 jieba 分词通道命中
      - "llm"：仅 LLM 查询展开通道命中
      - "both"：双通道均命中
    """

    memory_id: str
    title: str
    summary: str
    snippet: str
    rank: float
    source: str  # "jieba" / "llm" / "both"
