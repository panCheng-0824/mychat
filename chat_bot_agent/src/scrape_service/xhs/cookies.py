"""从 Playwright storage_state 提取小红书 Cookie。"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def storage_state_to_cookies(storage_state: dict[str, Any]) -> tuple[str, dict[str, str]]:
    cookies = storage_state.get("cookies") or []
    selected: list[dict[str, Any]] = []
    for item in cookies:
        if not isinstance(item, dict):
            continue
        domain = (item.get("domain") or "").lower()
        if "xiaohongshu" in domain or "xhscdn" in domain or "xhs" in domain:
            selected.append(item)
    if not selected:
        selected = [item for item in cookies if isinstance(item, dict)]

    cookie_dict: dict[str, str] = {}
    for item in selected:
        name = item.get("name")
        value = item.get("value")
        if name and value is not None:
            cookie_dict[str(name)] = str(value)

    cookie_str = "; ".join(f"{k}={v}" for k, v in cookie_dict.items())
    a1 = cookie_dict.get("a1", "")
    logger.info(
        "[xhs.cookies] 解析 storage_state: 总 cookie=%d, 小红书相关=%d, 字段数=%d, "
        "has_a1=%s, has_web_session=%s, a1_len=%d",
        len(cookies),
        len(selected),
        len(cookie_dict),
        bool(a1),
        bool(cookie_dict.get("web_session")),
        len(a1),
    )
    return cookie_str, cookie_dict


def validate_xhs_auth(cookie_dict: dict[str, str]) -> None:
    if not cookie_dict:
        logger.warning("[xhs.cookies] 登录态校验失败: storage_state 中无 Cookie")
        raise ValueError("storage_state 中未找到 Cookie，请先在「登录配置」完成小红书登录")
    if not cookie_dict.get("a1"):
        logger.warning("[xhs.cookies] 登录态校验失败: 缺少 a1")
        raise ValueError("Cookie 中缺少 a1 字段，请重新登录小红书并保存登录配置")
    logger.info("[xhs.cookies] 登录态校验通过")
