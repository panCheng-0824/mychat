"""
内部过程追踪 —— 向前端 SSE 推送 process 事件，供角色舞台「内部动态」滚屏。

与 chunk / 回复正文分离，不入库为聊天气泡；推送失败只打日志。
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


async def emit_process(
    stream_queue: Any = None,
    *,
    phase: str,
    content: str,
    level: str = "info",
    agent_name: str = "system",
    round_index: int = 0,
    extra: Optional[Dict[str, Any]] = None,
) -> None:
    """
    phase：entry / memory / scrape / decision / search / llm / tts / oac / error / done …
    level：info | warn | error
    """
    if stream_queue is None:
        return
    event: Dict[str, Any] = {
        "type": "process",
        "agent_name": agent_name or "system",
        "phase": phase or "misc",
        "level": level if level in ("info", "warn", "error") else "info",
        "content": (content or "")[:500],
        "round": round_index,
    }
    if extra:
        event["extra"] = extra
    try:
        await stream_queue.put(event)
        logger.debug(
            "[process] %s/%s %s | %s",
            agent_name, phase, level, (content or "")[:100],
        )
    except Exception as e:
        logger.warning("[process] 推送失败（已忽略）: %s", e)
