"""
Scrapling 抓取服务

统一封装 Scrapling 的 Fetcher / DynamicFetcher / StealthyFetcher，
对外提供异步接口（内部通过 asyncio.to_thread 调用同步 API）。

支持三种抓取模式：
  - http：curl_cffi 模拟浏览器 TLS，适合静态页
  - dynamic：Playwright 渲染 JS 页面
  - stealthy：Patchright 反检测，适合 Cloudflare 等反爬页
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from typing import Any, Literal
from urllib.parse import urlparse

from src.config import (
    SCRAPLING_ENABLED,
    SCRAPLING_DEFAULT_MODE,
    SCRAPLING_DEFAULT_TIMEOUT,
    SCRAPLING_MAX_CONTENT_LENGTH,
    SCRAPLING_REAL_CHROME,
)

logger = logging.getLogger(__name__)

FetchMode = Literal["http", "dynamic", "stealthy"]
OutputFormat = Literal["text", "markdown", "html"]

_scrapling_available: bool | None = None
_fetchers_available: bool | None = None


def check_scrapling_available() -> bool:
    """检查 Scrapling 解析器是否已安装。"""
    global _scrapling_available
    if _scrapling_available is None:
        try:
            import scrapling  # noqa: F401
            from scrapling.parser import Selector  # noqa: F401

            _scrapling_available = True
            logger.info("Scrapling 解析器可用")
        except ImportError as e:
            _scrapling_available = False
            logger.warning("Scrapling 未安装: %s", e)
    return _scrapling_available


def check_fetchers_available() -> bool:
    """检查 Scrapling fetchers（含 Playwright）是否已安装。"""
    global _fetchers_available
    if _fetchers_available is None:
        try:
            from scrapling.fetchers import Fetcher  # noqa: F401

            _fetchers_available = True
            logger.info("Scrapling fetchers 可用")
        except ImportError as e:
            _fetchers_available = False
            logger.warning("Scrapling fetchers 未安装: %s", e)
    return _fetchers_available


def get_scrapling_status() -> dict[str, Any]:
    """返回 Scrapling 模块可用性状态，供 health / status 端点使用。"""
    parser_ok = check_scrapling_available()
    fetchers_ok = check_fetchers_available()
    modes = ["http"] if fetchers_ok else []
    if fetchers_ok:
        modes.extend(["dynamic", "stealthy"])
    return {
        "enabled": SCRAPLING_ENABLED,
        "parser_available": parser_ok,
        "fetchers_available": fetchers_ok,
        "available_modes": modes if SCRAPLING_ENABLED and fetchers_ok else ([] if not SCRAPLING_ENABLED else modes),
        "default_mode": SCRAPLING_DEFAULT_MODE,
        "default_timeout": SCRAPLING_DEFAULT_TIMEOUT,
        "max_content_length": SCRAPLING_MAX_CONTENT_LENGTH,
        "real_chrome_default": SCRAPLING_REAL_CHROME,
        "python_executable": sys.executable,
        "python_version": sys.version.split()[0],
    }


def _ensure_enabled() -> None:
    if not SCRAPLING_ENABLED:
        raise RuntimeError("Scrapling 功能已通过 SCRAPLING_ENABLED=false 禁用")
    if not check_fetchers_available():
        raise RuntimeError(
            "Scrapling fetchers 未安装，请执行: pip install \"scrapling[fetchers]\" && scrapling install"
        )


def _normalize_mode(mode: str | None) -> FetchMode:
    normalized = (mode or SCRAPLING_DEFAULT_MODE).lower().strip()
    if normalized not in ("http", "dynamic", "stealthy"):
        raise ValueError(f"不支持的抓取模式: {mode}，可选: http, dynamic, stealthy")
    return normalized  # type: ignore[return-value]


def _normalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        raise ValueError("url 不能为空")
    if not url.startswith(("http://", "https://")):
        raise ValueError("url 必须以 http:// 或 https:// 开头")
    return url


CookieInput = dict[str, Any] | list[dict[str, Any]] | list[list[str]] | dict[str, str]
StorageStateInput = dict[str, Any]


def _parse_storage_state(storage_state: StorageStateInput | str | None) -> dict[str, Any] | None:
    if storage_state is None:
        return None
    if isinstance(storage_state, str):
        raw = storage_state.strip()
        if not raw:
            return None
        try:
            storage_state = json.loads(raw)
        except json.JSONDecodeError as e:
            raise ValueError(f"storage_state 不是合法 JSON: {e}") from e
    if not isinstance(storage_state, dict):
        raise ValueError("storage_state 必须是 JSON 对象（Playwright storage_state 格式）")
    return storage_state


def _normalize_cookie_item(item: Any) -> dict[str, Any]:
    if isinstance(item, dict):
        name = item.get("name")
        value = item.get("value")
        if not name or value is None:
            raise ValueError("Cookie 对象必须包含 name 和 value 字段")
        normalized: dict[str, Any] = {"name": str(name), "value": str(value)}
        for key in ("url", "domain", "path", "expires", "httpOnly", "secure", "sameSite", "partitionKey"):
            if key in item and item[key] is not None:
                normalized[key] = item[key]
        if "path" not in normalized:
            normalized["path"] = "/"
        return normalized
    if isinstance(item, (list, tuple)) and len(item) >= 2:
        return {"name": str(item[0]), "value": str(item[1]), "path": "/"}
    raise ValueError("Cookie 格式无效，需为 {name,value,...} 或 [name,value]")


def _target_origin(url: str) -> str:
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return url.rstrip("/") + "/"
    return f"{parsed.scheme}://{parsed.netloc}/"


def _default_cookie_domain(url: str) -> str:
    """从目标 URL 推断 Playwright Cookie domain（优先 registrable domain）。"""
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return ""
    if host.startswith("."):
        return host
    parts = host.split(".")
    if len(parts) >= 2:
        return "." + ".".join(parts[-2:])
    return host


def _ensure_playwright_cookie(cookie: dict[str, Any], target_url: str | None = None) -> dict[str, Any] | None:
    """Playwright add_cookies 要求 Cookie 带 url，或 domain + path。"""
    result = dict(cookie)
    if not result.get("name") or result.get("value") is None:
        return None

    result["path"] = result.get("path") or "/"

    if result.get("url"):
        return result
    if result.get("domain"):
        return result

    if not target_url:
        logger.warning("跳过无效 Cookie（缺少 url 或 domain/path）: name=%s", result.get("name"))
        return None

    domain = _default_cookie_domain(target_url)
    if domain:
        result["domain"] = domain
        return result

    origin = _target_origin(target_url)
    if origin:
        result["url"] = origin
        return result

    logger.warning("跳过无效 Cookie（无法从目标 URL 推断 domain）: name=%s", result.get("name"))
    return None


def _dedupe_playwright_cookies(cookies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str]] = set()
    result: list[dict[str, Any]] = []
    for item in cookies:
        key = (
            str(item.get("name", "")),
            str(item.get("domain") or item.get("url") or ""),
            str(item.get("path") or "/"),
        )
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def _normalize_browser_cookies(
    cookies: CookieInput | None,
    storage_state: dict[str, Any] | None = None,
    *,
    target_url: str | None = None,
) -> list[dict[str, Any]] | None:
    """转为 Playwright add_cookies / Scrapling browser cookies 格式。"""
    normalized: list[dict[str, Any]] = []

    if storage_state and isinstance(storage_state.get("cookies"), list):
        for item in storage_state["cookies"]:
            normalized.append(_normalize_cookie_item(item))

    if cookies is not None:
        if isinstance(cookies, dict):
            for name, value in cookies.items():
                normalized.append({"name": str(name), "value": str(value), "path": "/"})
        elif isinstance(cookies, list):
            for item in cookies:
                normalized.append(_normalize_cookie_item(item))
        else:
            raise ValueError("cookies 必须是对象或数组")

    finalized: list[dict[str, Any]] = []
    for item in normalized:
        fixed = _ensure_playwright_cookie(item, target_url)
        if fixed:
            finalized.append(fixed)

    finalized = _dedupe_playwright_cookies(finalized)
    return finalized or None


def _normalize_http_cookies(
    cookies: CookieInput | None,
    storage_state: dict[str, Any] | None = None,
) -> dict[str, str] | None:
    """转为 curl Fetcher 可用的 name -> value 字典。"""
    browser_cookies = _normalize_browser_cookies(cookies, storage_state)
    if not browser_cookies:
        return None
    return {item["name"]: str(item["value"]) for item in browser_cookies}


# --- localStorage → 请求头自动提取 ---

# localStorage 键 → 请求头名称映射。值直接作为 header value。
# 对于值为 JSON 对象的（如 user），会递归查找内部同名 token 字段。
_LOCALSTORAGE_AUTH_HEADER_KEYS: dict[str, str] = {
    "utoken": "utoken",
    "token": "Authorization",
    "access_token": "Authorization",
    "auth_token": "Authorization",
    "accessToken": "Authorization",
    "x-auth-token": "x-auth-token",
    "api_key": "x-api-key",
}

# localStorage JSON 值内部需提取的 token 字段 → 请求头名称
_JSON_TOKEN_KEYS: dict[str, str] = {
    "utoken": "utoken",
    "token": "Authorization",
    "access_token": "Authorization",
    "accessToken": "Authorization",
    "auth_token": "Authorization",
}


def _extract_auth_headers_from_storage_state(
    storage_state: dict[str, Any] | None,
) -> dict[str, str]:
    """
    从 Playwright storage_state 的 localStorage 中自动提取认证 token，转为请求头。

    覆盖场景：中拓等系统把 utoken / token 存在 localStorage 中，API 请求需通过 Header 传递。
    """
    if not storage_state:
        return {}

    origins = storage_state.get("origins") or []
    if not isinstance(origins, list):
        return {}

    headers: dict[str, str] = {}

    for origin_data in origins:
        if not isinstance(origin_data, dict):
            continue
        local_storage = origin_data.get("localStorage") or []
        if not isinstance(local_storage, list):
            continue

        for item in local_storage:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            value = item.get("value")
            if not name or value is None:
                continue

            # 1) localStorage 顶层 key 就是认证字段
            if name in _LOCALSTORAGE_AUTH_HEADER_KEYS:
                header_name = _LOCALSTORAGE_AUTH_HEADER_KEYS[name]
                val = str(value)
                # Authorization 类型的加 Bearer 前缀（原值没有 Bearer 时才加）
                if header_name == "Authorization" and not val.lower().startswith("bearer "):
                    val = f"Bearer {val}"
                headers[header_name] = val
                continue

            # 2) 值可能是 JSON，尝试解析后查找内部 token 字段
            if isinstance(value, str):
                stripped = value.strip()
                if stripped.startswith("{") and stripped.endswith("}"):
                    try:
                        inner = json.loads(stripped)
                    except (json.JSONDecodeError, TypeError):
                        continue
                    if isinstance(inner, dict):
                        for json_key, header_name in _JSON_TOKEN_KEYS.items():
                            inner_val = inner.get(json_key)
                            if inner_val is not None and inner_val != "":
                                val = str(inner_val)
                                if header_name == "Authorization" and not val.lower().startswith("bearer "):
                                    val = f"Bearer {val}"
                                headers[header_name] = val

    if headers:
        logger.info(
            "从 storage_state localStorage 提取认证 header: keys=%s",
            list(headers.keys()),
        )
    return headers


def _build_storage_state_page_setup(storage_state: dict[str, Any]):
    """Scrapling 使用 launch_persistent_context，不能传 storage_state；用 page_setup 注入 localStorage。"""
    origins = storage_state.get("origins") or []
    injectable = [
        item for item in origins
        if item.get("origin") and item.get("localStorage")
    ]
    if not injectable:
        return None

    def page_setup(page: Any) -> None:
        for origin_data in injectable:
            origin = origin_data["origin"]
            local_storage = origin_data.get("localStorage") or []
            try:
                page.goto(origin, wait_until="domcontentloaded", timeout=60_000)
                page.evaluate(
                    """(items) => {
                        for (const item of items) {
                            localStorage.setItem(item.name, item.value);
                        }
                    }""",
                    local_storage,
                )
                logger.info("storage_state localStorage 已注入: origin=%s items=%d", origin, len(local_storage))
            except Exception as e:
                logger.warning("storage_state localStorage 注入失败: origin=%s err=%s", origin, e)

    return page_setup


def _build_fetcher_auth_kwargs(
    mode: FetchMode,
    *,
    cookies: CookieInput | None = None,
    storage_state: dict[str, Any] | None = None,
    target_url: str | None = None,
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    if mode == "http":
        http_cookies = _normalize_http_cookies(cookies, storage_state)
        if http_cookies:
            kwargs["cookies"] = http_cookies
        return kwargs

    browser_cookies = _normalize_browser_cookies(
        cookies,
        storage_state,
        target_url=target_url,
    )
    if browser_cookies:
        kwargs["cookies"] = browser_cookies

    if storage_state:
        page_setup = _build_storage_state_page_setup(storage_state)
        if page_setup:
            kwargs["page_setup"] = page_setup

    return kwargs


def _resolve_real_chrome(real_chrome: bool | None) -> bool:
    return SCRAPLING_REAL_CHROME if real_chrome is None else real_chrome


def _is_missing_browser_error(exc: BaseException) -> bool:
    message = str(exc).lower()
    return (
        "executable doesn't exist" in message
        or "patchright install" in message
        or "playwright install" in message
        or "browser_type.launch" in message
    )


def _browser_install_hint() -> str:
    return (
        "浏览器未安装。加速方案（任选其一）：\n"
        "1. 勾选「使用本机 Chrome / real_chrome=true」（推荐，无需下载，macOS 默认已开启）\n"
        "2. 走代理安装内置浏览器：\n"
        "   cd chat_bot_agent && source .venv/bin/activate\n"
        "   HTTPS_PROXY=http://127.0.0.1:7897 patchright install chromium\n"
        "   playwright install chromium"
    )


def _truncate(content: str, max_length: int | None = None) -> tuple[str, bool]:
    if max_length is not None and max_length <= 0:
        return content, False
    limit = max_length or SCRAPLING_MAX_CONTENT_LENGTH
    if len(content) <= limit:
        return content, False
    return content[:limit] + f"\n\n...[内容已截断，原文共 {len(content)} 字符]", True


def _is_xpath_selector(selector: str) -> bool:
    """判断是否为 XPath（Playwright/Scrapling 的 css() 仅支持 CSS）。"""
    s = selector.strip()
    if not s:
        return False
    if s.lower().startswith("xpath="):
        return True
    if s.startswith("//") or s.startswith("(//"):
        return True
    # 绝对路径 XPath，如 /html/body/div
    if s.startswith("/"):
        return True
    return False


def _normalize_xpath_selector(selector: str) -> str:
    s = selector.strip()
    if s.lower().startswith("xpath="):
        return s.split("=", 1)[1].strip()
    return s


def _query_page(page: Any, selector: str) -> Any:
    """按 CSS 或 XPath 查询页面节点（Scrapling Selector）。"""
    if _is_xpath_selector(selector):
        return page.xpath(_normalize_xpath_selector(selector))
    return page.css(selector)


def _select_field_value(page: Any, selector: str, *, multiple: bool) -> Any:
    """提取单个字段，兼容 CSS（含 ::text）与 XPath。"""
    sel = selector.strip()
    if not sel:
        return [] if multiple else None

    if sel.endswith("::text") and _is_xpath_selector(sel[:-6].rstrip()):
        base = _normalize_xpath_selector(sel[:-6].rstrip())
        nodes = page.xpath(base)
        if multiple:
            return [" ".join(n.css("::text").getall()).strip() for n in nodes]
        node = nodes
        if hasattr(nodes, "get"):
            html = nodes.get()
            if html is None:
                return None
            from scrapling.parser import Selector

            return " ".join(Selector(content=html).css("::text").getall()).strip()
        return " ".join(nodes.css("::text").getall()).strip()

    matched = _query_page(page, sel)
    if multiple:
        return matched.getall()
    return matched.get()


def _extract_body_text(page: Any) -> str:
    parts = page.css("body ::text").getall()
    lines = [part.strip() for part in parts if part and part.strip()]
    return "\n".join(lines)


def _render_page_content(
    page: Any,
    output: OutputFormat,
    css_selector: str | None = None,
    max_length: int | None = None,
) -> str:
    if css_selector:
        elements = _query_page(page, css_selector)
        if output == "html":
            chunks = [el.get() or "" for el in elements]
            content = "\n---\n".join(chunk for chunk in chunks if chunk)
        else:
            chunks = []
            for el in elements:
                texts = el.css("::text").getall()
                text = " ".join(t.strip() for t in texts if t and t.strip())
                if text:
                    chunks.append(text)
            content = "\n".join(chunks)
    else:
        if output == "html":
            content = page.css("body").get() or ""
        elif output == "markdown":
            html = page.css("body").get() or ""
            try:
                from markdownify import markdownify as md_convert

                content = md_convert(html, heading_style="ATX")
            except ImportError:
                logger.warning("markdownify 未安装，markdown 输出降级为纯文本")
                content = _extract_body_text(page)
        else:
            content = _extract_body_text(page)

    if not content:
        content = "(未提取到内容)"
    return _truncate(content, max_length)[0]


def _normalize_timeout_input(timeout: int | None) -> int | None:
    """API 对外为秒；兼容误传毫秒（如 30000）。"""
    if timeout is None:
        return None
    sec = int(timeout)
    if sec > 120:
        sec = round(sec / 1000)
    if sec < 5:
        return None
    return min(120, sec)


def _resolve_timeout_sec(timeout: int | None) -> int:
    return _normalize_timeout_input(timeout) or SCRAPLING_DEFAULT_TIMEOUT


def _browser_timeout_ms(timeout_sec: int | None) -> int:
    """Dynamic/Stealthy Fetcher 的 timeout 单位为毫秒；API 对外统一为秒。"""
    return _resolve_timeout_sec(timeout_sec) * 1000


def _fetch_page_sync(
    url: str,
    mode: FetchMode,
    *,
    headless: bool = True,
    solve_cloudflare: bool = False,
    network_idle: bool = True,
    timeout: int | None = None,
    cookies: CookieInput | None = None,
    storage_state: dict[str, Any] | None = None,
    real_chrome: bool | None = None,
) -> Any:
    timeout_sec = _resolve_timeout_sec(timeout)
    browser_timeout_ms = _browser_timeout_ms(timeout)
    auth_kwargs = _build_fetcher_auth_kwargs(
        mode,
        cookies=cookies,
        storage_state=storage_state,
        target_url=url,
    )
    use_real_chrome = _resolve_real_chrome(real_chrome)

    logger.info(
        "Scrapling 同步抓取开始: url=%s mode=%s headless=%s real_chrome=%s timeout=%ss browser_timeout_ms=%d cookies=%s storage_state=%s",
        url,
        mode,
        headless,
        use_real_chrome,
        timeout_sec,
        browser_timeout_ms,
        bool(auth_kwargs.get("cookies")),
        bool(storage_state),
    )

    def run_fetch(use_real_chrome: bool) -> Any:
        if mode == "http":
            from scrapling.fetchers import Fetcher

            return Fetcher.get(url, stealthy_headers=True, timeout=timeout_sec, **auth_kwargs)

        browser_kwargs = {
            "headless": headless,
            "network_idle": network_idle,
            "timeout": browser_timeout_ms,
            "real_chrome": use_real_chrome,
            **auth_kwargs,
        }

        if mode == "dynamic":
            from scrapling.fetchers import DynamicFetcher

            return DynamicFetcher.fetch(url, **browser_kwargs)

        from scrapling.fetchers import StealthyFetcher

        return StealthyFetcher.fetch(
            url,
            solve_cloudflare=solve_cloudflare,
            **browser_kwargs,
        )

    try:
        return run_fetch(use_real_chrome)
    except Exception as first_error:
        if not use_real_chrome and _is_missing_browser_error(first_error):
            logger.warning("内置浏览器未安装，自动改用本机 Chrome: %s", first_error)
            try:
                return run_fetch(True)
            except Exception as retry_error:
                if _is_missing_browser_error(retry_error):
                    raise RuntimeError(_browser_install_hint()) from retry_error
                raise
        if _is_missing_browser_error(first_error):
            raise RuntimeError(_browser_install_hint()) from first_error
        raise


async def fetch_page(
    url: str,
    *,
    mode: str | None = None,
    output: OutputFormat = "text",
    css_selector: str | None = None,
    headless: bool = True,
    solve_cloudflare: bool = False,
    network_idle: bool = True,
    timeout: int | None = None,
    max_length: int | None = None,
    cookies: CookieInput | None = None,
    storage_state: StorageStateInput | str | None = None,
    real_chrome: bool | None = None,
) -> dict[str, Any]:
    """
    抓取网页并返回结构化结果。

    Returns:
        dict: url, mode, output, content, truncated, elapsed_ms
    """
    _ensure_enabled()
    normalized_url = _normalize_url(url)
    normalized_mode = _normalize_mode(mode)
    parsed_storage_state = _parse_storage_state(storage_state)
    start = time.time()

    try:
        page = await asyncio.to_thread(
            _fetch_page_sync,
            normalized_url,
            normalized_mode,
            headless=headless,
            solve_cloudflare=solve_cloudflare,
            network_idle=network_idle,
            timeout=timeout,
            cookies=cookies,
            storage_state=parsed_storage_state,
            real_chrome=real_chrome,
        )
        raw_content = _render_page_content(page, output, css_selector, max_length=max_length)
        content, truncated = _truncate(raw_content, max_length)
        elapsed_ms = int((time.time() - start) * 1000)

        logger.info(
            "Scrapling 抓取完成: url=%s mode=%s 字符数=%d 截断=%s 耗时=%dms",
            normalized_url,
            normalized_mode,
            len(content),
            truncated,
            elapsed_ms,
        )

        return {
            "url": normalized_url,
            "mode": normalized_mode,
            "output": output,
            "css_selector": css_selector,
            "content": content,
            "truncated": truncated,
            "elapsed_ms": elapsed_ms,
        }
    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error(
            "Scrapling 抓取失败: url=%s mode=%s 耗时=%dms 错误=%s",
            normalized_url,
            normalized_mode,
            elapsed_ms,
            e,
            exc_info=True,
        )
        raise


def _select_elements_sync(
    page: Any,
    selectors: dict[str, str],
    *,
    multiple: bool = False,
) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for field, selector in selectors.items():
        if not selector:
            results[field] = [] if multiple else None
            continue
        results[field] = _select_field_value(page, selector, multiple=multiple)
    return results


async def select_elements(
    url: str,
    selectors: dict[str, str],
    *,
    mode: str | None = None,
    multiple: bool = False,
    headless: bool = True,
    solve_cloudflare: bool = False,
    network_idle: bool = True,
    timeout: int | None = None,
    cookies: CookieInput | None = None,
    storage_state: StorageStateInput | str | None = None,
    real_chrome: bool | None = None,
) -> dict[str, Any]:
    """
    抓取网页并按 CSS 选择器提取结构化字段。

    selectors 示例: {"title": "h1::text", "price": ".price::text"}
    """
    _ensure_enabled()
    if not selectors:
        raise ValueError("selectors 不能为空")

    normalized_url = _normalize_url(url)
    normalized_mode = _normalize_mode(mode)
    parsed_storage_state = _parse_storage_state(storage_state)
    start = time.time()

    try:
        page = await asyncio.to_thread(
            _fetch_page_sync,
            normalized_url,
            normalized_mode,
            headless=headless,
            solve_cloudflare=solve_cloudflare,
            network_idle=network_idle,
            timeout=timeout,
            cookies=cookies,
            storage_state=parsed_storage_state,
            real_chrome=real_chrome,
        )
        data = await asyncio.to_thread(
            _select_elements_sync,
            page,
            selectors,
            multiple=multiple,
        )
        elapsed_ms = int((time.time() - start) * 1000)

        logger.info(
            "Scrapling 结构化提取完成: url=%s 字段数=%d 耗时=%dms",
            normalized_url,
            len(data),
            elapsed_ms,
        )

        return {
            "url": normalized_url,
            "mode": normalized_mode,
            "selectors": selectors,
            "data": data,
            "elapsed_ms": elapsed_ms,
        }
    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error(
            "Scrapling 结构化提取失败: url=%s 耗时=%dms 错误=%s",
            normalized_url,
            elapsed_ms,
            e,
            exc_info=True,
        )
        raise


def format_fetch_result(result: dict[str, Any]) -> str:
    """将 fetch 结果格式化为 MCP 可读文本。"""
    lines = [
        f"抓取成功: {result['url']}",
        f"模式: {result['mode']} | 输出: {result['output']}",
    ]
    if result.get("css_selector"):
        lines.append(f"CSS 选择器: {result['css_selector']}")
    if result.get("truncated"):
        lines.append(f"(内容已截断至 {SCRAPLING_MAX_CONTENT_LENGTH} 字符)")
    lines.append(f"耗时: {result.get('elapsed_ms', 0)}ms")
    lines.append("")
    lines.append(result.get("content", ""))
    return "\n".join(lines)


def format_select_result(result: dict[str, Any]) -> str:
    """将 select 结果格式化为 MCP 可读文本。"""
    lines = [
        f"提取成功: {result['url']}",
        f"模式: {result['mode']}",
        f"耗时: {result.get('elapsed_ms', 0)}ms",
        "",
        "提取结果:",
    ]
    for key, value in result.get("data", {}).items():
        lines.append(f"- {key}: {value}")
    return "\n".join(lines)


ApiHttpMethod = Literal["GET", "POST"]
ApiBodyType = Literal["none", "json", "form", "raw"]


def _normalize_api_method(method: str | None) -> ApiHttpMethod:
    normalized = (method or "GET").upper().strip()
    if normalized not in ("GET", "POST"):
        raise ValueError(f"不支持的 HTTP 方法: {method}，可选: GET, POST")
    return normalized  # type: ignore[return-value]


def _normalize_api_headers(headers: dict[str, Any] | None) -> dict[str, str]:
    if not headers:
        return {}
    if not isinstance(headers, dict):
        raise ValueError("headers 必须是对象")
    result: dict[str, str] = {}
    for key, value in headers.items():
        name = str(key).strip()
        if not name:
            continue
        result[name] = "" if value is None else str(value)
    return result


def _normalize_api_params(params: dict[str, Any] | None) -> dict[str, Any] | None:
    if params is None:
        return None
    if not isinstance(params, dict):
        raise ValueError("params 必须是对象")
    return params


def _normalize_api_body_type(body_type: str | None, *, has_body: bool, method: ApiHttpMethod) -> ApiBodyType:
    raw = (body_type or "").strip().lower()
    if not raw:
        if method == "GET" or not has_body:
            return "none"
        return "json"
    if raw not in ("none", "json", "form", "raw"):
        raise ValueError(f"不支持的 body_type: {body_type}，可选: none, json, form, raw")
    return raw  # type: ignore[return-value]


def _build_api_request_kwargs(
    *,
    method: ApiHttpMethod,
    body: Any,
    body_type: ApiBodyType,
    headers: dict[str, str],
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {"headers": headers}
    if method == "GET" or body_type == "none" or body is None:
        return kwargs

    if body_type == "json":
        if isinstance(body, (dict, list)):
            kwargs["json"] = body
        elif isinstance(body, str):
            text = body.strip()
            if not text:
                return kwargs
            try:
                kwargs["json"] = json.loads(text)
            except json.JSONDecodeError as e:
                raise ValueError(f"body 不是合法 JSON: {e}") from e
        else:
            kwargs["json"] = body
        return kwargs

    if body_type == "form":
        if isinstance(body, dict):
            kwargs["data"] = {str(k): "" if v is None else str(v) for k, v in body.items()}
        elif isinstance(body, str):
            text = body.strip()
            if not text:
                return kwargs
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError as e:
                raise ValueError(f"form body 需为 JSON 对象: {e}") from e
            if not isinstance(parsed, dict):
                raise ValueError("form body 需为 JSON 对象")
            kwargs["data"] = {str(k): "" if v is None else str(v) for k, v in parsed.items()}
        else:
            raise ValueError("form body 需为对象")
        return kwargs

    # raw
    if isinstance(body, (dict, list)):
        kwargs["content"] = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers.setdefault("Content-Type", "application/json")
    else:
        kwargs["content"] = ("" if body is None else str(body)).encode("utf-8")
    return kwargs


def _decode_api_response_content(response: Any, max_length: int | None) -> tuple[str, Any, bool]:
    content_type = (response.headers.get("content-type") or "").lower()
    text = response.text or ""
    data: Any = None
    if "application/json" in content_type or text.lstrip().startswith(("{", "[")):
        try:
            data = response.json()
            text = json.dumps(data, ensure_ascii=False, indent=2)
        except Exception:
            data = None
    truncated_text, truncated = _truncate(text, max_length)
    return truncated_text, data, truncated


async def request_api(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    body: Any = None,
    body_type: str | None = None,
    timeout: int | None = None,
    max_length: int | None = None,
    cookies: CookieInput | None = None,
    storage_state: StorageStateInput | str | None = None,
) -> dict[str, Any]:
    """
    直接请求 HTTP 接口（GET/POST），可附带登录配置中的 cookies。

    用于明确的 API 爬取，不走浏览器页面渲染。
    """
    import httpx

    normalized_url = _normalize_url(url)
    normalized_method = _normalize_api_method(method)
    request_headers = _normalize_api_headers(headers)
    request_params = _normalize_api_params(params)
    parsed_storage_state = _parse_storage_state(storage_state)
    request_cookies = _normalize_http_cookies(cookies, parsed_storage_state)

    # 从 storage_state localStorage 中自动提取认证 header（如 utoken）
    auth_headers = _extract_auth_headers_from_storage_state(parsed_storage_state)
    # 用户显式传的 headers 优先级更高，不被自动提取覆盖
    for key, value in auth_headers.items():
        if key not in request_headers:
            request_headers[key] = value

    normalized_body_type = _normalize_api_body_type(
        body_type,
        has_body=body is not None and body != "",
        method=normalized_method,
    )
    timeout_sec = _resolve_timeout_sec(timeout)
    request_kwargs = _build_api_request_kwargs(
        method=normalized_method,
        body=body,
        body_type=normalized_body_type,
        headers=request_headers,
    )

    start = time.time()
    logger.info(
        "API 请求开始: method=%s url=%s body_type=%s cookies=%s params=%s",
        normalized_method,
        normalized_url,
        normalized_body_type,
        bool(request_cookies),
        bool(request_params),
    )

    try:
        async with httpx.AsyncClient(
            timeout=timeout_sec,
            follow_redirects=True,
            cookies=request_cookies,
        ) as client:
            response = await client.request(
                normalized_method,
                normalized_url,
                params=request_params,
                **request_kwargs,
            )

        content, data, truncated = _decode_api_response_content(response, max_length)
        elapsed_ms = int((time.time() - start) * 1000)
        response_headers = {str(k): str(v) for k, v in response.headers.items()}

        logger.info(
            "API 请求完成: method=%s url=%s status=%s 耗时=%dms truncated=%s",
            normalized_method,
            str(response.url),
            response.status_code,
            elapsed_ms,
            truncated,
        )
        return {
            "url": str(response.url),
            "method": normalized_method,
            "status_code": response.status_code,
            "ok": 200 <= response.status_code < 400,
            "headers": response_headers,
            "content_type": response.headers.get("content-type"),
            "body_type": normalized_body_type,
            "content": content,
            "data": data,
            "truncated": truncated,
            "elapsed_ms": elapsed_ms,
            "cookie_count": len(request_cookies or {}),
        }
    except httpx.TimeoutException as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error("API 请求超时: url=%s 耗时=%dms", normalized_url, elapsed_ms)
        raise TimeoutError(f"API 请求超时（{timeout_sec}s）: {normalized_url}") from e
    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error(
            "API 请求失败: method=%s url=%s 耗时=%dms 错误=%s",
            normalized_method,
            normalized_url,
            elapsed_ms,
            e,
            exc_info=True,
        )
        raise


def format_api_result(result: dict[str, Any]) -> str:
    """将 API 请求结果格式化为可读文本。"""
    lines = [
        f"接口请求完成: {result.get('method')} {result.get('url')}",
        f"状态码: {result.get('status_code')} | 耗时: {result.get('elapsed_ms', 0)}ms",
    ]
    if result.get("content_type"):
        lines.append(f"Content-Type: {result['content_type']}")
    if result.get("truncated"):
        lines.append("(响应内容已截断)")
    lines.append("")
    lines.append(result.get("content", ""))
    return "\n".join(lines)
