"""
企查查等站点的交互式浏览器登录会话。

供 Web 端「登录 → 结束并保存」流程使用：启动本机 Chrome，用户手动登录后导出 storage_state。
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_LOGIN_URL = "https://www.qcc.com/"
SESSION_TTL_SECONDS = 30 * 60
_SECRETS_DIR = Path(__file__).resolve().parents[2] / ".secrets"
_DEFAULT_SAVE_PATH = _SECRETS_DIR / "qcc-storage-state.json"

_lock = threading.Lock()
_sessions: dict[str, LoginBrowserSession] = {}


@dataclass
class LoginBrowserSession:
    session_id: str
    url: str
    playwright: Any
    browser: Any
    context: Any
    page: Any
    created_at: float = field(default_factory=time.time)


def _cleanup_expired_sessions() -> None:
    now = time.time()
    expired = [sid for sid, s in _sessions.items() if now - s.created_at > SESSION_TTL_SECONDS]
    for sid in expired:
        _close_session(sid, reason="expired")


def _close_session(session_id: str, *, reason: str = "closed") -> None:
    session = _sessions.pop(session_id, None)
    if not session:
        return
    try:
        session.browser.close()
    except Exception as e:
        logger.warning("关闭登录浏览器失败 session=%s: %s", session_id, e)
    try:
        session.playwright.stop()
    except Exception as e:
        logger.warning("停止 Playwright 失败 session=%s: %s", session_id, e)
    logger.info("登录会话已关闭 session=%s reason=%s", session_id, reason)


def simplify_qcc_cookies(storage_state: dict[str, Any]) -> dict[str, str]:
    cookies = storage_state.get("cookies") or []
    result: dict[str, str] = {}
    for item in cookies:
        if not isinstance(item, dict):
            continue
        domain = (item.get("domain") or "").lower()
        name = item.get("name")
        value = item.get("value")
        if name and value is not None and "qcc" in domain:
            result[str(name)] = str(value)
    if not result:
        for item in cookies:
            if isinstance(item, dict) and item.get("name") and item.get("value") is not None:
                result[str(item["name"])] = str(item["value"])
    return result


def start_login_session(url: str = DEFAULT_LOGIN_URL) -> dict[str, Any]:
    """打开本机 Chrome，供用户手动登录。"""
    normalized_url = (url or DEFAULT_LOGIN_URL).strip()
    if not normalized_url.startswith(("http://", "https://")):
        raise ValueError("url 必须以 http:// 或 https:// 开头")

    _cleanup_expired_sessions()

    with _lock:
        if _sessions:
            active_id = next(iter(_sessions))
            raise RuntimeError(f"已有进行中的登录会话（{active_id}），请先点击「登录结束」或「取消」")

        try:
            from playwright.sync_api import sync_playwright
        except ImportError as e:
            raise RuntimeError(
                'Playwright 未安装，请执行: pip install "scrapling[fetchers]" && playwright install chromium'
            ) from e

        playwright = sync_playwright().start()
        try:
            browser = playwright.chromium.launch(headless=False, channel="chrome")
            context = browser.new_context(
                locale="zh-CN",
                timezone_id="Asia/Shanghai",
                viewport={"width": 1440, "height": 900},
            )
            page = context.new_page()
            page.goto(normalized_url, wait_until="domcontentloaded", timeout=120_000)
        except Exception:
            try:
                playwright.stop()
            except Exception:
                pass
            raise

        session_id = uuid.uuid4().hex[:12]
        _sessions[session_id] = LoginBrowserSession(
            session_id=session_id,
            url=normalized_url,
            playwright=playwright,
            browser=browser,
            context=context,
            page=page,
        )
        logger.info("登录会话已启动 session=%s url=%s", session_id, normalized_url)

    return {
        "ok": True,
        "session_id": session_id,
        "url": normalized_url,
        "message": "请在弹出的 Chrome 窗口中完成站点登录，完成后点击「登录结束」",
    }


def finish_login_session(
    session_id: str,
    *,
    verify_url: str | None = None,
    save_to_file: bool = True,
) -> dict[str, Any]:
    """收集 storage_state 并关闭浏览器。"""
    session_id = (session_id or "").strip()
    if not session_id:
        raise ValueError("session_id 不能为空")

    with _lock:
        session = _sessions.get(session_id)
        if not session:
            raise ValueError(f"登录会话不存在或已过期: {session_id}")

        page = session.page
        context = session.context

        if verify_url and verify_url.strip():
            page.goto(verify_url.strip(), wait_until="domcontentloaded", timeout=120_000)

        storage_state = context.storage_state()
        saved_path: str | None = None
        if save_to_file:
            _SECRETS_DIR.mkdir(parents=True, exist_ok=True)
            _DEFAULT_SAVE_PATH.write_text(
                __import__("json").dumps(storage_state, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            saved_path = str(_DEFAULT_SAVE_PATH)

        cookies_simple = simplify_qcc_cookies(storage_state)
        result = {
            "ok": True,
            "session_id": session_id,
            "storage_state": storage_state,
            "cookies_simple": cookies_simple,
            "cookie_count": len(storage_state.get("cookies") or []),
            "origin_count": len(storage_state.get("origins") or []),
            "saved_path": saved_path,
        }

    _close_session(session_id, reason="finished")
    logger.info(
        "登录会话已完成 session=%s cookies=%d origins=%d",
        session_id,
        result["cookie_count"],
        result["origin_count"],
    )
    return result


def cancel_login_session(session_id: str) -> dict[str, Any]:
    session_id = (session_id or "").strip()
    if not session_id:
        raise ValueError("session_id 不能为空")
    with _lock:
        if session_id not in _sessions:
            raise ValueError(f"登录会话不存在或已过期: {session_id}")
    _close_session(session_id, reason="cancelled")
    return {"ok": True, "session_id": session_id, "message": "登录已取消"}


def get_login_session_status(session_id: str) -> dict[str, Any]:
    session_id = (session_id or "").strip()
    with _lock:
        session = _sessions.get(session_id)
        if not session:
            return {"ok": False, "active": False, "session_id": session_id}
        return {
            "ok": True,
            "active": True,
            "session_id": session_id,
            "url": session.url,
            "elapsed_seconds": int(time.time() - session.created_at),
        }
