"""
增强能力辅助模块 —— 人物记忆 / 按需联网 / 聊天触发采集

设计原则（见 Obsidian「四层分工与增强优先级」）：
  - chat_agent 决策「要不要用」；chat_bot_agent 执行
  - 任何增强失败只打日志，不阻断主回复
  - 同步短任务走 MCP；长采集走 chat_server 异步任务回灌
"""

from __future__ import annotations

import logging
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)

# 用户话术命中 → 需要联网检索
_SEARCH_INTENT_RE = re.compile(
    r"(帮我查|查一下|搜索一下|搜一下|联网|最新消息|今天.*新闻|查查)",
    re.IGNORECASE,
)

# 用户话术命中 → 触发后台采集（A2A/Scrapling 长任务）
_SCRAPE_INTENT_RE = re.compile(
    r"(去小红书|小红书搜|采集一下|帮我采集|抓取一下|整理.*热帖|搜一下小红书)",
    re.IGNORECASE,
)

# 角色 tags 中允许联网的标记（逗号分隔标签里任意命中即可）
_SEARCH_TAG_MARKERS = ("search", "web_search", "联网", "检索")


def agent_allows_web_search(agent_def: dict) -> bool:
    """根据角色 tags 判断是否允许联网。失败时默认不允许。"""
    tags = agent_def.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    lowered = {str(t).strip().lower() for t in tags}
    for marker in _SEARCH_TAG_MARKERS:
        if marker.lower() in lowered:
            return True
    return False


def needs_web_search(user_message: str, agent_def: dict) -> bool:
    """
    是否应对本轮调用 web_search。

    条件（满足其一即可）：
      1. 用户话术含检索意图，且角色允许联网
      2. 角色允许联网，且消息非空（保守：仅话术命中时强制；角色有联网标签时也要求意图）
    """
    msg = (user_message or "").strip()
    if not msg:
        return False
    if not agent_allows_web_search(agent_def):
        logger.debug("[enhance] 角色不允许联网: agent=%s tags=%s",
                     agent_def.get("name"), agent_def.get("tags"))
        return False
    if _SEARCH_INTENT_RE.search(msg):
        logger.info("[enhance] 命中联网意图: agent=%s, msg='%s'",
                    agent_def.get("name"), msg[:80])
        return True
    logger.debug("[enhance] 角色可联网但未命中意图，跳过搜索: agent=%s", agent_def.get("name"))
    return False


def extract_search_query(user_message: str) -> str:
    """从用户消息提取搜索词；兜底用整句（截断）。"""
    msg = (user_message or "").strip()
    # 去掉常见前缀
    cleaned = _SEARCH_INTENT_RE.sub("", msg).strip(" ，,。.!！?？")
    return (cleaned or msg)[:120]


def needs_scrape_job(user_message: str) -> bool:
    """是否应创建后台采集任务。"""
    msg = (user_message or "").strip()
    if not msg:
        return False
    hit = bool(_SCRAPE_INTENT_RE.search(msg))
    if hit:
        logger.info("[enhance] 命中采集意图: msg='%s'", msg[:80])
    return hit


def extract_scrape_keyword(user_message: str) -> str:
    """从采集意图消息中提取关键词。"""
    msg = (user_message or "").strip()
    # 优先取引号内
    m = re.search(r"[「『\"“](.+?)[」』\"”]", msg)
    if m:
        return m.group(1).strip()[:80]
    cleaned = _SCRAPE_INTENT_RE.sub("", msg)
    cleaned = re.sub(r"[@＠]\S+", "", cleaned)
    cleaned = cleaned.strip(" ，,。.!！?？：:")
    return (cleaned or msg)[:80]


def build_memory_inject_context(
    *,
    chat_type: str,
    topic: str,
    scenario: str,
    agents: list[dict],
    user_message: str,
    run_id: str = "",
) -> str:
    """
    构造 memory_inject 的 context 文本。
    私聊强调人物偏好；群聊带上角色标签，便于检索相关记忆。
    """
    agent_lines: list[str] = []
    for a in agents or []:
        name = a.get("name") or ""
        if not name:
            continue
        tags = a.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        tag_str = "/".join(tags) if tags else "-"
        agent_lines.append(f"{name}[{tag_str}]")

    mode = "一对一私聊" if chat_type == "private" else "多角色群聊"
    parts = [
        f"会话类型：{mode}",
        f"话题：{topic or '未命名'}",
        f"场景：{scenario or '无'}",
        f"参与角色：{', '.join(agent_lines) if agent_lines else '无'}",
        f"当前用户消息：{(user_message or '')[:200]}",
    ]
    if run_id:
        parts.append(f"run_id：{run_id}")
    ctx = "\n".join(parts)
    logger.info(
        "[enhance] 构造 memory inject context | chat_type=%s, agents=%d, context_len=%d, run_id=%s",
        chat_type, len(agent_lines), len(ctx), run_id or "-",
    )
    return ctx


def trim_injected_text(text: str, budget_chars: int = 3000) -> str:
    """按字符预算裁剪注入文本（近似 token 预算）。"""
    if not text:
        return ""
    if len(text) <= budget_chars:
        return text
    trimmed = text[: budget_chars - 20] + "\n…(已按预算截断)"
    logger.info("[enhance] memory 注入文本超预算，已截断: %d → %d", len(text), len(trimmed))
    return trimmed
