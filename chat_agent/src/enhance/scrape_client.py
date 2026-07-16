"""
聊天触发采集 —— 异步通知 chat_server 创建长任务

设计：
  - SSE 图内绝不同步等待 Scrapling
  - fire-and-forget POST；失败只打日志
  - 结果由 chat_server 写回群消息，前端刷新/轮询可见
"""

from __future__ import annotations

import logging
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)


async def trigger_scrape_job(
    *,
    group_id: str,
    keyword: str,
    run_id: str = "",
    session_id: str = "",
    source: str = "xhs",
) -> dict[str, Any]:
    """
    向 chat_server 提交后台采集任务（不等待完成）。

    Returns:
        服务端立即返回的受理结果；网络失败时返回 {"accepted": False, "error": ...}
    """
    gid = (group_id or "").strip()
    kw = (keyword or "").strip()
    if not gid or not kw:
        logger.warning(
            "[enhance.scrape] 参数不足，跳过提交 | group_id=%s, keyword=%s",
            gid or "-", kw or "-",
        )
        return {"accepted": False, "error": "missing_group_or_keyword"}

    from src.config import CHAT_SERVER_URL, INTERNAL_SERVICE_TOKEN

    url = f"{CHAT_SERVER_URL.rstrip('/')}/api/groups/{gid}/enhance/scrape"
    payload = {
        "keyword": kw,
        "source": source or "xhs",
        "run_id": run_id or "",
        "session_id": session_id or "",
    }
    headers = {"Content-Type": "application/json"}
    if INTERNAL_SERVICE_TOKEN:
        headers["X-Internal-Token"] = INTERNAL_SERVICE_TOKEN

    logger.info(
        "[enhance.scrape] 提交采集任务 | url=%s, keyword='%s', run_id=%s",
        url, kw[:80], run_id or "-",
    )
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(url, json=payload, headers=headers)
            body: Any
            try:
                body = resp.json()
            except Exception:
                body = {"raw": resp.text[:300]}
            if resp.status_code >= 400:
                logger.error(
                    "[enhance.scrape] 提交失败 | status=%d, body=%s",
                    resp.status_code, str(body)[:300],
                )
                return {"accepted": False, "error": f"http_{resp.status_code}", "body": body}
            logger.info("[enhance.scrape] 任务已受理 | status=%d, body=%s", resp.status_code, str(body)[:300])
            return {"accepted": True, "body": body}
    except Exception as e:
        logger.error("[enhance.scrape] 提交异常（已降级）: %s", e, exc_info=True)
        return {"accepted": False, "error": str(e)}


def scrape_ack_text(keyword: str, accepted: bool, error: Optional[str] = None) -> str:
    """生成对用户的即时确认文案（由 agent 流式说出）。"""
    if accepted:
        return (
            f"收到，我已在后台启动「{keyword}」的采集任务。"
            f"完成后会把整理结果发到本对话里，你可以稍后再看。"
        )
    return (
        f"我想帮你采集「{keyword}」，但任务提交失败了"
        f"{('：' + error) if error else ''}。你可以稍后再试，或去采集页手动执行。"
    )
