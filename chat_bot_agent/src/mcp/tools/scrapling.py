"""
Scrapling MCP 工具实现

供 MCP server 调用的异步封装，内部委托 src.scrape_service.service。
"""

from __future__ import annotations

import logging
from typing import Any

from src.scrape_service.service import (
    fetch_page,
    format_fetch_result,
    format_select_result,
    select_elements,
)

logger = logging.getLogger(__name__)


async def scrapling_fetch(
    url: str,
    mode: str | None = None,
    output: str = "text",
    css_selector: str | None = None,
    headless: bool = True,
    solve_cloudflare: bool = False,
    network_idle: bool = True,
    timeout: int | None = None,
    max_length: int | None = None,
    cookies: dict[str, str] | list[dict[str, Any]] | None = None,
    storage_state: dict[str, Any] | None = None,
    real_chrome: bool | None = None,
) -> str:
    """MCP 工具：抓取网页内容并返回格式化文本。"""
    logger.info("MCP scrapling_fetch: url=%s mode=%s", url, mode)
    result = await fetch_page(
        url,
        mode=mode,
        output=output,  # type: ignore[arg-type]
        css_selector=css_selector,
        headless=headless,
        solve_cloudflare=solve_cloudflare,
        network_idle=network_idle,
        timeout=timeout,
        max_length=max_length,
        cookies=cookies,
        storage_state=storage_state,
        real_chrome=real_chrome,
    )
    return format_fetch_result(result)


async def scrapling_select(
    url: str,
    selectors: dict[str, str],
    mode: str | None = None,
    multiple: bool = False,
    headless: bool = True,
    solve_cloudflare: bool = False,
    network_idle: bool = True,
    timeout: int | None = None,
    cookies: dict[str, str] | list[dict[str, Any]] | None = None,
    storage_state: dict[str, Any] | None = None,
    real_chrome: bool | None = None,
) -> str:
    """MCP 工具：按 CSS 选择器提取结构化数据。"""
    logger.info("MCP scrapling_select: url=%s fields=%s", url, list(selectors.keys()))
    result = await select_elements(
        url,
        selectors,
        mode=mode,
        multiple=multiple,
        headless=headless,
        solve_cloudflare=solve_cloudflare,
        network_idle=network_idle,
        timeout=timeout,
        cookies=cookies,
        storage_state=storage_state,
        real_chrome=real_chrome,
    )
    return format_select_result(result)
