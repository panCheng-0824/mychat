"""
按需联网检索 —— 经 MCP 调用 chat_bot_agent.web_search

设计：
  - 仅当角色 tags 允许 + 用户话术含检索意图时调用（见 helpers.needs_web_search）
  - 失败只记日志，返回空，不阻断主回复
  - 解析结果中的 URL，供前端展示来源卡片
"""

from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

_URL_RE = re.compile(r"URL:\s*(https?://\S+)", re.IGNORECASE)
_TITLE_RE = re.compile(r"^\s*\d+\.\s*\*\*(.+?)\*\*", re.MULTILINE)


async def run_web_search(query: str, max_results: int = 5) -> dict[str, Any]:
    """
    调用 MCP web_search，返回结构化结果。

    Returns:
        {
          "ok": bool,
          "text": str,          # 注入 LLM 的原文
          "sources": list[{title, url}],
          "error": str | None,
        }
    """
    q = (query or "").strip()
    if not q:
        logger.warning("[enhance.web_search] 空 query，跳过")
        return {"ok": False, "text": "", "sources": [], "error": "empty_query"}

    logger.info(
        "[enhance.web_search] 开始检索 | query='%s', max_results=%d",
        q[:120], max_results,
    )
    try:
        from src.config import BOT_AGENT_URL
        from src.mcp_client.client import MCPClient

        mcp = MCPClient(base_url=BOT_AGENT_URL, timeout=20.0)
        text = await mcp.call_tool(
            "web_search",
            {"query": q, "max_results": max_results},
        )
        if not text or text.startswith("搜索失败") or '"error"' in text[:80]:
            logger.warning("[enhance.web_search] 检索失败或空结果: %s", (text or "")[:200])
            return {"ok": False, "text": text or "", "sources": [], "error": "search_failed"}

        sources = parse_search_sources(text)
        logger.info(
            "[enhance.web_search] 检索完成 | text_len=%d, sources=%d",
            len(text), len(sources),
        )
        return {"ok": True, "text": text, "sources": sources, "error": None}
    except Exception as e:
        logger.error("[enhance.web_search] 异常（已降级）: %s", e, exc_info=True)
        return {"ok": False, "text": "", "sources": [], "error": str(e)}


def parse_search_sources(text: str) -> list[dict[str, str]]:
    """从 web_search 格式化文本中提取 title + url。"""
    if not text:
        return []
    titles = _TITLE_RE.findall(text)
    urls = _URL_RE.findall(text)
    sources: list[dict[str, str]] = []
    for i, url in enumerate(urls):
        title = titles[i].strip() if i < len(titles) else url
        sources.append({"title": title[:120], "url": url.rstrip(").,，。")})
    if not sources and urls:
        for u in urls:
            sources.append({"title": u, "url": u})
    logger.debug("[enhance.web_search] 解析来源 %d 条", len(sources))
    return sources[:10]
