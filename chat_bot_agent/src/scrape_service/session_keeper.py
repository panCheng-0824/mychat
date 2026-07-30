"""
Scrapling 登录态探活与续期。

最小闭环：
1. 使用现有 storage_state / cookies 打开受管页面
2. 导出刷新后的 storage_state
3. 用启发式规则判断登录态大概率仍有效
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any
from urllib.parse import urlparse

from src.config import SCRAPLING_DEFAULT_TIMEOUT, SCRAPLING_REAL_CHROME
from src.scrape_service.auth_session import simplify_qcc_cookies
from src.scrape_service.service import _normalize_browser_cookies, _parse_storage_state

logger = logging.getLogger(__name__)


def _same_origin(url1: str | None, url2: str | None) -> bool:
    if not url1 or not url2:
        return False
    p1 = urlparse(url1)
    p2 = urlparse(url2)
    return (p1.scheme, p1.netloc) == (p2.scheme, p2.netloc)


def _looks_like_login_url(url: str | None) -> bool:
    if not url:
        return False
    path = (urlparse(url).path or "").lower()
    return any(token in path for token in ("/login", "/signin", "/sign-in", "/passport", "/auth"))


def _text_matches(text: str, pattern: str | None) -> bool:
    pattern = (pattern or "").strip()
    return bool(pattern and pattern.lower() in text.lower())


def _launch_browser(playwright: Any, *, headless: bool, real_chrome: bool):
    if real_chrome:
        try:
            return playwright.chromium.launch(headless=headless, channel="chrome")
        except Exception as e:
            logger.warning("SessionKeeper 启动本机 Chrome 失败，回退默认 Chromium: %s", e)
    return playwright.chromium.launch(headless=headless)


def probe_login_state(
    *,
    login_url: str,
    probe_url: str | None = None,
    storage_state: dict[str, Any] | str | None = None,
    cookies: dict[str, Any] | list[dict[str, Any]] | None = None,
    timeout: int | None = None,
    success_pattern: str | None = None,
    failure_pattern: str | None = None,
    headless: bool = True,
    real_chrome: bool | None = None,
) -> dict[str, Any]:
    login_url = (login_url or "").strip()
    if not login_url.startswith(("http://", "https://")):
        raise ValueError("login_url 必须以 http:// 或 https:// 开头")

    probe_url = (probe_url or login_url).strip()
    if not probe_url.startswith(("http://", "https://")):
        raise ValueError("probe_url 必须以 http:// 或 https:// 开头")

    parsed_storage_state = _parse_storage_state(storage_state)
    timeout_sec = max(5, min(120, int(timeout or SCRAPLING_DEFAULT_TIMEOUT)))
    timeout_ms = timeout_sec * 1000
    real_chrome = SCRAPLING_REAL_CHROME if real_chrome is None else real_chrome

    started_at = time.perf_counter()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise RuntimeError(
            'Playwright 未安装，请执行: pip install "scrapling[fetchers]" && playwright install chromium'
        ) from e

    browser = None
    context = None
    playwright = None
    try:
        playwright = sync_playwright().start()
        browser = _launch_browser(playwright, headless=headless, real_chrome=real_chrome)
        context_kwargs: dict[str, Any] = {
            "locale": "zh-CN",
            "timezone_id": "Asia/Shanghai",
            "viewport": {"width": 1440, "height": 900},
        }
        if parsed_storage_state:
            context_kwargs["storage_state"] = parsed_storage_state
        context = browser.new_context(**context_kwargs)

        extra_cookies = _normalize_browser_cookies(cookies, parsed_storage_state, target_url=probe_url)
        if extra_cookies:
            context.add_cookies(extra_cookies)

        page = context.new_page()
        response = page.goto(probe_url, wait_until="domcontentloaded", timeout=timeout_ms)
        try:
            page.wait_for_load_state("networkidle", timeout=min(timeout_ms, 5000))
        except Exception:
            pass

        final_url = page.url
        title = page.title().strip()
        page_text = ""
        need_page_text = bool(success_pattern or failure_pattern or _looks_like_login_url(final_url))
        if need_page_text:
            try:
                page_text = page.locator("body").inner_text(timeout=3000)[:4000]
            except Exception:
                page_text = ""

        refreshed_storage_state = context.storage_state()
        refreshed_json = json.dumps(refreshed_storage_state, ensure_ascii=False, sort_keys=True)
        original_json = json.dumps(parsed_storage_state, ensure_ascii=False, sort_keys=True) if parsed_storage_state else ""
        refreshed = refreshed_json != original_json

        cookie_count = len(refreshed_storage_state.get("cookies") or [])
        page_sample = "\n".join(
            part for part in [title[:200], page_text[:1000]] if part
        )

        valid = cookie_count > 0
        reason = "cookies 有效"
        if _text_matches(page_sample, failure_pattern):
            valid = False
            reason = "命中失效特征"
        elif _text_matches(page_sample, success_pattern):
            valid = True
            reason = "命中成功特征"
        elif probe_url != login_url and _same_origin(final_url, login_url) and _looks_like_login_url(final_url):
            valid = False
            reason = "探活时跳回登录页"
        elif cookie_count <= 0:
            valid = False
            reason = "未导出到可用 cookies"

        elapsed_ms = int((time.perf_counter() - started_at) * 1000)
        result = {
            "ok": True,
            "valid": valid,
            "status": "valid" if valid else "expired",
            "message": reason,
            "login_url": login_url,
            "probe_url": probe_url,
            "final_url": final_url,
            "title": title,
            "http_status": response.status if response else None,
            "cookie_count": cookie_count,
            "origin_count": len(refreshed_storage_state.get("origins") or []),
            "elapsed_ms": elapsed_ms,
            "refreshed": refreshed,
            "storage_state": refreshed_storage_state,
            "cookies_simple": simplify_qcc_cookies(refreshed_storage_state),
        }
        logger.info(
            "SessionKeeper 探活完成: valid=%s refreshed=%s probe_url=%s final_url=%s cookies=%d elapsed_ms=%d",
            valid,
            refreshed,
            probe_url,
            final_url,
            cookie_count,
            elapsed_ms,
        )
        return result
    except Exception as e:
        elapsed_ms = int((time.perf_counter() - started_at) * 1000)
        logger.error("SessionKeeper 探活失败: probe_url=%s error=%s", probe_url, e, exc_info=True)
        return {
            "ok": False,
            "valid": False,
            "status": "error",
            "message": str(e),
            "login_url": login_url,
            "probe_url": probe_url,
            "elapsed_ms": elapsed_ms,
        }
    finally:
        try:
            if context is not None:
                context.close()
        except Exception:
            pass
        try:
            if browser is not None:
                browser.close()
        except Exception:
            pass
        try:
            if playwright is not None:
                playwright.stop()
        except Exception:
            pass
