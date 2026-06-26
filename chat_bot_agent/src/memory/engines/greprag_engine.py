"""
GrepRAG 核心检索引擎

基于 SQLite FTS5 的锚点精确检索引擎，采用双通道架构：

  写入双通道：
    1. LLM 通道：调用 LLM 从 (title + summary + content) 提取技术关键词（函数名、类名、
       技术术语、文件名等），返回锚点列表
    2. jieba 通道：用 jieba 分词 (title + summary)，过滤停用词，提取中文关键词
    → 两通道合并去重 → 空格连接 → 写入 FTS5

  搜索双通道：
    1. jieba 通道：jieba 分词 query → 关键词 OR 连接 → FTS5 全文搜索
    2. LLM 通道：LLM 理解查询意图 → 展开为关键词列表（同义词、中英对应等）→ FTS5 搜索
    → 两通道结果按 memory_id 合并去重，按 rank 排序，标注来源通道

LLM 调用使用传入的 AsyncOpenAI 兼容客户端，遵循配置中的 model 名称。
LLM 调用失败时不抛异常：记录日志，返回空列表或降级为单通道结果。
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from src.memory.storage.sqlite_client import SQLiteClient
from src.memory.engines.greprag_schema import GrepRAGSearchResult

logger = logging.getLogger(__name__)

# ---------- 中文停用词表 ----------

_JIEBA_STOPWORDS: set[str] = {
    "的", "了", "在", "是", "我", "有", "和", "就", "不", "人", "都", "一",
    "一个", "上", "也", "很", "到", "说", "要", "去", "你", "会", "着",
    "没有", "看", "好", "自己", "这", "他", "她", "它", "们", "那", "些",
    "所", "为", "所以", "因为", "但是", "然而", "而且", "虽然", "如果",
    "可以", "这个", "那个", "什么", "怎么", "哪", "吗", "啊", "吧", "呢",
    "哦", "嗯", "呀", "哈", "哇", "嘛", "啦", "哟", "用", "被", "把",
    "从", "以", "对", "向", "与", "跟", "同", "及", "等", "其", "之",
    "或", "但", "而", "且", "并", "与", "若", "则", "已", "于", "将",
    "应", "能", "可", "各", "过", "做", "让", "还", "比", "又", "再",
    "更", "最", "只", "每", "哪", "怎", "何", "吗", "谁", "啥", "咋",
    "嘛", "呗", "罢了", "而已", "的话", "结果", "然后", "接着", "之后",
    "之前", "以前", "以后", "时候", "里面", "外面", "这里", "那里",
    "哪里", "怎么", "怎样", "怎么样", "如何", "为何", "什么", "为什么",
    "大家", "咱们", "你们", "我们", "他们", "她们", "它们", "各位",
    "任何", "所有", "有些", "一点", "有点", "一些", "条", "个", "位",
    "种", "次", "回", "遍", "下", "中", "前", "后", "左", "右", "里", "外",
    "来", "去", "进", "出", "走", "跑", "说", "讲", "谈", "写", "读", "看",
    "听", "想", "知道", "觉得", "认为", "以为", "可能", "可以", "应该",
    "需要", "能够", "必须", "一定", "已经", "正在", "将会", "曾经",
}

# 最小关键词长度（单字关键词无意义，过滤掉）
_MIN_KEYWORD_LEN = 2

# LLM 响应最长截断（字符数，防止超长内容导致 LLM 响应过大）
_MAX_CONTENT_FOR_LLM = 3000


# ---------- LLM Prompt 模板（内置于代码中，不使用 Jinja2） ----------

ANCHOR_EXTRACTION_PROMPT = """你是一个技术关键词提取专家。请从以下文本中提取所有重要的关键词和锚点，用于全文检索。
关键词应包括：函数名、类名、技术术语、文件名、协议名、工具名、人名、项目名。
请用 JSON 数组格式返回，只返回数组，不要其他内容。例如：["关键词1", "关键词2"]

文本内容：
标题：{title}
摘要：{summary}
内容：{content}"""


QUERY_EXPANSION_PROMPT = """请将以下查询意图展开为一组精确的搜索关键词列表。关键词应包括：
- 查询中的核心术语
- 可能的同义词或别名
- 英文/中文对应词（如查询"后处理"→"post-processing"）
请用 JSON 数组格式返回，只返回数组。例如：["关键词1", "关键词2"]

查询：{query}"""


# ---------- 工具函数 ----------

def _normalize_keywords(keywords: list[str]) -> list[str]:
    """
    关键词列表规范化：去重（不区分大小写）、去空白、过滤过短词。

    Args:
        keywords: 原始关键词列表

    Returns:
        规范化后的去重关键词列表
    """
    seen: set[str] = set()
    result: list[str] = []
    for kw in keywords:
        if not isinstance(kw, str):
            continue
        cleaned = kw.strip()
        if len(cleaned) < _MIN_KEYWORD_LEN:
            continue
        # 去重不区分大小写
        lower = cleaned.lower()
        if lower in seen:
            continue
        seen.add(lower)
        result.append(cleaned)
    return result


def _build_fts5_or_query(keywords: list[str]) -> str:
    """
    将关键词列表构建为 FTS5 OR 查询表达式。

    FTS5 查询中，每个词默认以 AND 连接；用 OR 显式连接可实现"任一命中"。
    对包含空格的多字词用双引号包裹。

    Args:
        keywords: 关键词列表

    Returns:
        FTS5 兼容的 OR 查询字符串，例如: 'python OR "machine learning" OR jieba'
    """
    if not keywords:
        return ""

    parts: list[str] = []
    for kw in keywords:
        # 转义双引号
        safe = kw.replace('"', '""')
        if " " in safe:
            parts.append(f'"{safe}"')
        else:
            parts.append(safe)

    return " OR ".join(parts)


def _jieba_tokenize(text: str) -> list[str]:
    """
    使用 jieba 对中文文本进行分词，并过滤停用词和过短词。

    Args:
        text: 待分词的文本

    Returns:
        过滤后的关键词列表（已去重，不区分大小写）
    """
    if not text or not text.strip():
        return []

    try:
        import jieba

        words = jieba.cut(text.strip())
        keywords = [
            w.strip()
            for w in words
            if w.strip()
            and len(w.strip()) >= _MIN_KEYWORD_LEN
            and w.strip() not in _JIEBA_STOPWORDS
        ]
        return _normalize_keywords(keywords)
    except ImportError:
        logger.error("jieba 未安装，无法进行中文分词。请执行: pip install jieba")
        return []
    except Exception as e:
        logger.error("jieba 分词异常: %s", e)
        return []


def _parse_llm_json_array(response_text: str) -> list[str]:
    """
    从 LLM 响应文本中解析 JSON 数组。

    兼容 LLM 可能返回的非纯 JSON 格式（如前后有多余文本、markdown 代码块等）。

    Args:
        response_text: LLM 原始响应文本

    Returns:
        解析出的关键词列表；解析失败返回空列表
    """
    if not response_text:
        return []

    text = response_text.strip()

    # 尝试直接解析整个文本
    try:
        result = json.loads(text)
        if isinstance(result, list):
            return [str(item) for item in result]
    except json.JSONDecodeError:
        pass

    # 尝试匹配 JSON 数组（处理 LLM 返回多余文本的情况）
    array_pattern = re.compile(r"\[.*?\]", re.DOTALL)
    match = array_pattern.search(text)
    if match:
        try:
            result = json.loads(match.group(0))
            if isinstance(result, list):
                return [str(item) for item in result]
        except json.JSONDecodeError:
            pass

    logger.warning("无法从 LLM 响应中解析 JSON 数组，原始响应前 200 字符: %s", text[:200])
    return []


# ============================================================
# GrepRAG 核心引擎
# ============================================================


class GrepRAGEngine:
    """
    GrepRAG 核心检索引擎

    基于 SQLite FTS5 的双通道锚点精确检索引擎：
      - LLM 通道：用 LLM 提取/展开技术关键词
      - jieba 通道：用 jieba 分词提取中文关键词

    关闭 LLM 通道（enable_llm_channel=False）时，写入和搜索均只走 jieba 通道。

    Attributes:
        sqlite_client: SQLite FTS5 客户端
        llm_client:  AsyncOpenAI 兼容的 LLM 客户端（enable_llm_channel=False 时可为 None）
        model:       LLM 调用使用的模型名称
        enable_llm_channel: 是否启用 LLM 通道
        tenant_id:   租户标识
        indexer:     AnchorIndexer 实例（内部使用）
    """

    def __init__(
        self,
        sqlite_client: SQLiteClient,
        llm_client: Any = None,
        model: str = "claude-haiku-4-5",
        enable_llm_channel: bool = True,
        tenant_id: str = "",
    ) -> None:
        """
        初始化 GrepRAG 引擎

        Args:
            sqlite_client:     已连接的 SQLite FTS5 客户端
            llm_client:        AsyncOpenAI 兼容客户端（有 chat.completions.create 接口）
            model:             LLM 调用使用的模型名称（从 TenantConfig.llm.tasks.summarize.model 读取）
            enable_llm_channel: 是否启用 LLM 通道
            tenant_id:         租户标识

        Raises:
            ValueError: sqlite_client 为 None 时抛出
        """
        if sqlite_client is None:
            raise ValueError("GrepRAGEngine 的 sqlite_client 不能为 None")

        self.sqlite_client: SQLiteClient = sqlite_client
        self.llm_client: Any = llm_client
        self.model: str = model
        self.enable_llm_channel: bool = enable_llm_channel
        self.tenant_id: str = tenant_id

        # 延迟导入，避免循环依赖
        from src.memory.engines.anchor_indexer import AnchorIndexer

        self.indexer: AnchorIndexer = AnchorIndexer(sqlite_client)

        if enable_llm_channel and llm_client is None:
            logger.warning(
                "LLM 通道已启用但 llm_client 为 None，"
                "LLM 通道将不可用，自动降级为纯 jieba 模式"
            )
            self.enable_llm_channel = False

        logger.info(
            "GrepRAGEngine 初始化完成，"
            "租户: %s，LLM 通道: %s，模型: %s",
            tenant_id or "默认",
            "启用" if self.enable_llm_channel else "关闭",
            model,
        )

    # ================================================================
    # LLM 通道：锚点提取
    # ================================================================

    async def _llm_extract_anchors(
        self,
        title: str,
        summary: str,
        content: str,
    ) -> list[str]:
        """
        调用 LLM 从记忆中提取技术锚点关键词。

        组装 prompt → 调用 LLM → 解析 JSON 数组 → 规范化去重。

        LLM 调用失败时记录日志，返回空列表（不抛异常）。

        Args:
            title:   记忆标题
            summary: 记忆摘要
            content: 记忆完整内容

        Returns:
            提取到的关键词列表；失败时返回空列表
        """
        if self.llm_client is None:
            logger.warning("LLM 客户端不可用，跳过锚点提取")
            return []

        # 截断过长内容，避免 LLM 上下文溢出
        truncated_content = (content or "")[:_MAX_CONTENT_FOR_LLM]
        if len(content or "") > _MAX_CONTENT_FOR_LLM:
            truncated_content += "..."

        prompt = ANCHOR_EXTRACTION_PROMPT.format(
            title=title or "",
            summary=summary or "",
            content=truncated_content or "",
        )

        try:
            logger.info("LLM 锚点提取开始，标题: %s", (title or "")[:80])

            response = await self.llm_client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=1024,
                temperature=0.1,
                stream=False,
            )

            response_text = response.choices[0].message.content or ""
            logger.debug("LLM 锚点提取原始响应: %s", response_text[:300])

            keywords = _parse_llm_json_array(response_text)
            normalized = _normalize_keywords(keywords)

            logger.info(
                "LLM 锚点提取完成，原始: %d 个，规范化后: %d 个",
                len(keywords),
                len(normalized),
            )
            return normalized

        except Exception as e:
            logger.error("LLM 锚点提取失败: %s，降级返回空列表", e)
            return []

    # ================================================================
    # jieba 通道：锚点提取
    # ================================================================

    def _jieba_extract_anchors(
        self,
        title: str,
        summary: str,
    ) -> list[str]:
        """
        使用 jieba 从 (title + summary) 中提取中文关键词。

        Args:
            title:   记忆标题
            summary: 记忆摘要

        Returns:
            jieba 分词并过滤停用词后的关键词列表
        """
        text = f"{title or ''} {summary or ''}".strip()
        if not text:
            return []

        keywords = _jieba_tokenize(text)
        logger.debug(
            "jieba 锚点提取完成，文本长度: %d，关键词: %d 个",
            len(text),
            len(keywords),
        )
        return keywords

    # ================================================================
    # 双通道写入
    # ================================================================

    async def _extract_all_anchors(
        self,
        title: str,
        summary: str,
        content: str,
    ) -> str:
        """
        双通道锚点提取：LLM + jieba，合并去重后返回空格连接的锚点字符串。

        Args:
            title:   记忆标题
            summary: 记忆摘要
            content: 记忆内容

        Returns:
            空格连接的去重锚点字符串
        """
        all_keywords: list[str] = []

        # jieba 通道：始终执行
        jieba_keywords = self._jieba_extract_anchors(title, summary)
        all_keywords.extend(jieba_keywords)
        logger.debug("jieba 通道提取 %d 个关键词", len(jieba_keywords))

        # LLM 通道：仅在启用且客户端可用时执行
        if self.enable_llm_channel and self.llm_client is not None:
            llm_keywords = await self._llm_extract_anchors(title, summary, content)
            all_keywords.extend(llm_keywords)
            logger.debug("LLM 通道提取 %d 个关键词", len(llm_keywords))

        # 合并去重（不区分大小写）
        merged = _normalize_keywords(all_keywords)
        anchors_str = " ".join(merged)

        logger.info(
            "双通道锚点提取完成，总计: %d 个锚点（jieba: %d, llm: %d），"
            "合并去重后: %d 个",
            len(all_keywords),
            len(jieba_keywords),
            len(all_keywords) - len(jieba_keywords),
            len(merged),
        )

        return anchors_str

    # ================================================================
    # 公开 API：index
    # ================================================================

    async def index(
        self,
        memory_id: str,
        title: str = "",
        summary: str = "",
        content: str = "",
    ) -> None:
        """
        双通道锚点提取后写入 FTS5 索引

        1. jieba 通道 + LLM 通道提取锚点关键词
        2. 合并去重
        3. 调用 indexer 写入 FTS5

        Args:
            memory_id: 记忆唯一标识
            title:     记忆标题
            summary:   记忆摘要
            content:   记忆完整文本
        """
        logger.info("GrepRAG 开始索引: memory_id=%s", memory_id)

        # 双通道提取锚点
        anchors = await self._extract_all_anchors(title, summary, content)

        # 写入 FTS5
        self.indexer.index(
            memory_id=memory_id,
            title=title,
            summary=summary,
            anchors=anchors,
            content=content,
        )

        logger.info("GrepRAG 索引完成: memory_id=%s, 锚点数=%d", memory_id, len(anchors.split()) if anchors else 0)

    # ================================================================
    # 搜索：jieba 通道
    # ================================================================

    def _jieba_search(
        self,
        query: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """
        jieba 通道搜索：分词 query → OR 连接 → FTS5 搜索

        Args:
            query: 用户查询文本
            limit: 返回结果上限

        Returns:
            FTS5 搜索结果列表
        """
        if not query or not query.strip():
            return []

        keywords = _jieba_tokenize(query)
        if not keywords:
            logger.warning("jieba 分词后无有效关键词，query: %s", query)
            return []

        fts5_query = _build_fts5_or_query(keywords)
        logger.debug("jieba 通道 FTS5 查询: %s", fts5_query)

        try:
            results = self.sqlite_client.search(fts5_query, limit)
            logger.info("jieba 通道搜索返回 %d 条结果", len(results))
            return results
        except Exception as e:
            logger.error("jieba 通道搜索失败: %s", e)
            return []

    # ================================================================
    # 搜索：LLM 通道
    # ================================================================

    async def _llm_expand_query(self, query: str) -> list[str]:
        """
        调用 LLM 将用户查询意图展开为搜索关键词列表。

        Args:
            query: 用户原始查询

        Returns:
            LLM 展开的关键词列表；失败时返回空列表
        """
        if self.llm_client is None:
            return []

        prompt = QUERY_EXPANSION_PROMPT.format(query=query)

        try:
            logger.info("LLM 查询展开开始: %s", query[:80])

            response = await self.llm_client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=512,
                temperature=0.1,
                stream=False,
            )

            response_text = response.choices[0].message.content or ""
            logger.debug("LLM 查询展开原始响应: %s", response_text[:300])

            keywords = _parse_llm_json_array(response_text)
            normalized = _normalize_keywords(keywords)

            # 确保原始 query 中的关键词也被包含（LLM 可能遗漏）
            jieba_orig = _jieba_tokenize(query)
            for kw in jieba_orig:
                if kw.lower() not in {k.lower() for k in normalized}:
                    normalized.append(kw)

            logger.info(
                "LLM 查询展开完成，展开为 %d 个关键词（含原始 query 分词补充）",
                len(normalized),
            )
            return normalized

        except Exception as e:
            logger.error("LLM 查询展开失败: %s，降级返回空列表", e)
            return []

    async def _llm_search(
        self,
        query: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """
        LLM 通道搜索：LLM 展开 query → OR 连接关键词 → FTS5 搜索

        Args:
            query: 用户查询文本
            limit: 返回结果上限

        Returns:
            FTS5 搜索结果列表
        """
        keywords = await self._llm_expand_query(query)
        if not keywords:
            logger.warning("LLM 查询展开无结果，LLM 通道返回空列表")
            return []

        fts5_query = _build_fts5_or_query(keywords)
        logger.debug("LLM 通道 FTS5 查询: %s", fts5_query)

        try:
            results = self.sqlite_client.search(fts5_query, limit)
            logger.info("LLM 通道搜索返回 %d 条结果", len(results))
            return results
        except Exception as e:
            logger.error("LLM 通道搜索失败: %s", e)
            return []

    # ================================================================
    # 公开 API：search
    # ================================================================

    async def search(
        self,
        query: str,
        top_k: int = 20,
    ) -> list[GrepRAGSearchResult]:
        """
        双通道搜索：jieba + LLM，合并去重，按 rank 排序

        搜索流程：
        1. jieba 通道：jieba 分词 → OR 连接 → FTS5 搜索
        2. LLM 通道：LLM 展开查询 → OR 连接 → FTS5 搜索（仅在启用时执行）
        3. 两通道结果按 memory_id 合并去重（保留较高 rank）
        4. 按 FTS5 rank 升序排序（rank 越小越相关）
        5. 标记每条结果的来源通道（jieba / llm / both）

        LLM 调用失败时降级：仅返回 jieba 通道结果。

        Args:
            query: 用户查询文本
            top_k: 返回结果数量上限

        Returns:
            GrepRAGSearchResult 列表，每条包含 source 字段标注来源通道
        """
        if not query or not query.strip():
            logger.warning("搜索 query 为空，返回空列表")
            return []

        logger.info("GrepRAG 双通道搜索开始: %s, top_k=%d", query[:80], top_k)

        # 1) jieba 通道搜索
        jieba_results = self._jieba_search(query, top_k)

        # 2) LLM 通道搜索（仅在启用时执行）
        llm_results: list[dict[str, Any]] = []
        if self.enable_llm_channel and self.llm_client is not None:
            llm_results = await self._llm_search(query, top_k)

        # 3) 按 memory_id 合并去重，记录来源通道
        merged: dict[str, dict[str, Any]] = {}

        for r in jieba_results:
            mid = r.get("memory_id", "")
            if not mid:
                continue
            merged[mid] = {**r, "source": "jieba"}

        for r in llm_results:
            mid = r.get("memory_id", "")
            if not mid:
                continue
            if mid in merged:
                # 双通道命中：保留较高 rank（rank 值越小越相关）
                existing_rank = merged[mid].get("rank", float("inf"))
                new_rank = r.get("rank", float("inf"))
                if new_rank < existing_rank:
                    merged[mid] = {**r, "source": "both"}
                else:
                    merged[mid]["source"] = "both"
            else:
                merged[mid] = {**r, "source": "llm"}

        # 4) 按 rank 升序排序
        sorted_results = sorted(
            merged.values(),
            key=lambda x: x.get("rank", float("inf")),
        )

        # 5) 截断到 top_k
        final_results = sorted_results[:top_k]

        # 转换为 GrepRAGSearchResult 类型
        typed_results: list[GrepRAGSearchResult] = [
            GrepRAGSearchResult(
                memory_id=r.get("memory_id", ""),
                title=r.get("title", ""),
                summary=r.get("summary", ""),
                snippet=r.get("snippet", ""),
                rank=r.get("rank", 0.0),
                source=r.get("source", "jieba"),
            )
            for r in final_results
        ]

        # 统计各通道命中数
        jieba_count = sum(1 for r in typed_results if r.get("source") in ("jieba", "both"))
        llm_count = sum(1 for r in typed_results if r.get("source") in ("llm", "both"))
        both_count = sum(1 for r in typed_results if r.get("source") == "both")

        logger.info(
            "GrepRAG 双通道搜索完成，结果数: %d（jieba 命中: %d, llm 命中: %d, 双通道: %d）",
            len(typed_results),
            jieba_count,
            llm_count,
            both_count,
        )

        return typed_results

    # ================================================================
    # 公开 API：update
    # ================================================================

    async def update(
        self,
        memory_id: str,
        title: str = "",
        summary: str = "",
        content: str = "",
    ) -> None:
        """
        更新记忆索引：先删除旧索引，再重新提取锚点并写入。

        本质上等价于 delete + index。

        Args:
            memory_id: 记忆唯一标识
            title:     新的记忆标题
            summary:   新的记忆摘要
            content:   新的记忆完整文本
        """
        logger.info("GrepRAG 开始更新索引: memory_id=%s", memory_id)

        # 先删除旧索引（忽略删除失败，可能之前不存在）
        try:
            self.indexer.remove(memory_id)
        except Exception as e:
            logger.warning("更新前删除旧索引失败（可能不存在）: %s", e)

        # 重新索引
        await self.index(memory_id, title, summary, content)

        logger.info("GrepRAG 更新索引完成: memory_id=%s", memory_id)

    # ================================================================
    # 公开 API：delete
    # ================================================================

    async def delete(self, memory_id: str) -> None:
        """
        从 FTS5 索引中删除一条记忆

        Args:
            memory_id: 记忆唯一标识
        """
        logger.info("GrepRAG 开始删除索引: memory_id=%s", memory_id)
        self.indexer.remove(memory_id)
        logger.info("GrepRAG 删除索引完成: memory_id=%s", memory_id)
