"""
小红书 API 示例服务层。
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from src.scrape_service.xhs.client import XhsApiClient
from src.scrape_service.xhs.cookies import storage_state_to_cookies, validate_xhs_auth
from src.scrape_service.xhs.exceptions import XhsApiError, XhsAuthError

logger = logging.getLogger(__name__)

_xhshow_available: bool | None = None


def _check_xhshow() -> bool:
    global _xhshow_available
    if _xhshow_available is None:
        try:
            import xhshow  # noqa: F401

            _xhshow_available = True
        except ImportError:
            _xhshow_available = False
    return _xhshow_available


def get_xhs_status() -> dict[str, Any]:
    available = _check_xhshow()
    version = None
    if available:
        try:
            import importlib.metadata

            version = importlib.metadata.version("xhshow")
        except Exception:
            version = "unknown"
    return {
        "available": available,
        "xhshow_version": version,
        "api_host": "https://edith.xiaohongshu.com",
        "login_url": "https://www.xiaohongshu.com/",
    }


def _normalize_note_card(note: dict[str, Any], *, keyword: str = "") -> dict[str, Any]:
    user = note.get("user") or {}
    interact = note.get("interact_info") or {}
    images = note.get("image_list") or []
    tags = note.get("tag_list") or []
    note_id = note.get("note_id") or note.get("id") or ""
    title = note.get("title") or note.get("display_title") or ""
    desc = note.get("desc") or note.get("display_title") or ""
    return {
        "note_id": note_id,
        "type": note.get("type"),
        "title": title or desc[:80],
        "desc": desc,
        "time": note.get("time"),
        "liked_count": interact.get("liked_count"),
        "collected_count": interact.get("collected_count"),
        "comment_count": interact.get("comment_count"),
        "share_count": interact.get("share_count") or interact.get("shared_count"),
        "ip_location": note.get("ip_location") or "",
        "user_id": user.get("user_id"),
        "nickname": user.get("nickname"),
        "avatar": user.get("avatar"),
        "image_list": [
            img.get("url_default") or img.get("url") or ""
            for img in images
            if isinstance(img, dict)
        ],
        "tag_list": [
            tag.get("name")
            for tag in tags
            if isinstance(tag, dict) and tag.get("type") == "topic"
        ],
        "note_url": (
            f"https://www.xiaohongshu.com/explore/{note_id}"
            f"?xsec_token={note.get('xsec_token', '')}&xsec_source=pc_search"
        ),
        "xsec_token": note.get("xsec_token", ""),
        "xsec_source": note.get("xsec_source", "pc_search"),
        "source_keyword": keyword,
    }


def _normalize_search_item(item: dict[str, Any], *, keyword: str) -> dict[str, Any] | None:
    model_type = item.get("model_type")
    if model_type in ("rec_query", "hot_query"):
        return None
    note_card = item.get("note_card") or item
    note_id = item.get("id") or note_card.get("note_id") or note_card.get("id")
    if not note_id:
        return None
    merged = {
        **note_card,
        "note_id": note_id,
        "xsec_token": item.get("xsec_token") or note_card.get("xsec_token") or "",
        "xsec_source": item.get("xsec_source") or note_card.get("xsec_source") or "pc_search",
    }
    return _normalize_note_card(merged, keyword=keyword)


def _normalize_comment(comment: dict[str, Any], note_id: str) -> dict[str, Any]:
    user = comment.get("user_info") or {}
    target = comment.get("target_comment") or {}
    pictures = comment.get("pictures") or []
    return {
        "comment_id": comment.get("id"),
        "note_id": note_id,
        "content": comment.get("content") or "",
        "create_time": comment.get("create_time"),
        "like_count": comment.get("like_count"),
        "sub_comment_count": comment.get("sub_comment_count", 0),
        "ip_location": comment.get("ip_location") or "",
        "user_id": user.get("user_id"),
        "nickname": user.get("nickname"),
        "avatar": user.get("image") or user.get("avatar"),
        "parent_comment_id": target.get("id") or "",
        "pictures": [
            pic.get("url_default") or pic.get("url") or ""
            for pic in pictures
            if isinstance(pic, dict)
        ],
    }


def _build_client(storage_state: dict[str, Any]) -> XhsApiClient:
    logger.info("[xhs.service] 步骤 1/3: 构建 API 客户端（解析 Cookie + xhshow 签名准备）")
    if not _check_xhshow():
        raise RuntimeError('xhshow 未安装，请在 chat_bot_agent 执行: pip install "xhshow>=0.1.9"')
    cookie_str, cookie_dict = storage_state_to_cookies(storage_state)
    validate_xhs_auth(cookie_dict)
    return XhsApiClient(cookie_str)


def _search_notes_sync(
    storage_state: dict[str, Any],
    *,
    keyword: str,
    page: int,
    page_size: int,
    sort: str,
) -> dict[str, Any]:
    start = time.time()
    logger.info(
        "[xhs.service] 开始搜索: keyword=%r page=%s sort=%s (page_size 固定 20)",
        keyword,
        page,
        sort,
    )
    client = _build_client(storage_state)
    logger.info("[xhs.service] 步骤 2/3: 调用搜索 API")
    raw = client.search_notes(keyword, page=page, page_size=20, sort=sort)
    notes: list[dict[str, Any]] = []
    raw_items = raw.get("items") or []
    skipped = 0
    for item in raw_items:
        if not isinstance(item, dict):
            skipped += 1
            continue
        normalized = _normalize_search_item(item, keyword=keyword)
        if normalized:
            notes.append(normalized)
        else:
            skipped += 1
    elapsed_ms = int((time.time() - start) * 1000)
    logger.info(
        "[xhs.service] 步骤 3/3: 搜索完成 raw_items=%d normalized=%d skipped=%d has_more=%s elapsed=%dms",
        len(raw_items),
        len(notes),
        skipped,
        bool(raw.get("has_more")),
        elapsed_ms,
    )
    if raw_items and not notes:
        logger.warning(
            "[xhs.service] API 返回 %d 条原始数据但标准化后为 0，请检查字段映射",
            len(raw_items),
        )
    elif not raw_items:
        logger.warning(
            "[xhs.service] API 返回空列表，请确认登录态有效且 page_size=20（当前已强制）",
        )
    return {
        "keyword": keyword,
        "page": page,
        "page_size": 20,
        "has_more": bool(raw.get("has_more")),
        "raw_item_count": len(raw_items),
        "notes": notes,
        "elapsed_ms": elapsed_ms,
    }


def _get_note_detail_sync(
    storage_state: dict[str, Any],
    *,
    note_id: str,
    xsec_token: str,
    xsec_source: str,
) -> dict[str, Any]:
    start = time.time()
    logger.info("[xhs.service] 开始获取笔记详情: note_id=%s", note_id)
    client = _build_client(storage_state)
    raw = client.get_note_detail(note_id, xsec_token=xsec_token, xsec_source=xsec_source)
    if not raw:
        logger.warning("[xhs.service] 笔记详情为空: note_id=%s", note_id)
        raise XhsApiError(f"未获取到笔记详情: {note_id}")
    note = _normalize_note_card({
        **raw,
        "note_id": note_id,
        "xsec_token": xsec_token,
        "xsec_source": xsec_source,
    })
    elapsed_ms = int((time.time() - start) * 1000)
    logger.info(
        "[xhs.service] 笔记详情完成: note_id=%s title=%r elapsed=%dms",
        note_id,
        (note.get("title") or "")[:40],
        elapsed_ms,
    )
    return {"note": note, "elapsed_ms": elapsed_ms}


def _get_note_comments_sync(
    storage_state: dict[str, Any],
    *,
    note_id: str,
    xsec_token: str,
    max_count: int,
) -> dict[str, Any]:
    start = time.time()
    logger.info("[xhs.service] 开始获取评论: note_id=%s max_count=%s", note_id, max_count)
    client = _build_client(storage_state)
    comments: list[dict[str, Any]] = []
    cursor = ""
    has_more = True
    page_num = 0
    while has_more and len(comments) < max_count:
        page_num += 1
        raw = client.get_note_comments(note_id, xsec_token=xsec_token, cursor=cursor)
        batch = raw.get("comments") or []
        has_more = bool(raw.get("has_more"))
        cursor = raw.get("cursor") or ""
        logger.info(
            "[xhs.service] 评论分页 page=%s batch=%d accumulated=%d has_more=%s",
            page_num,
            len(batch),
            len(comments) + len(batch),
            has_more,
        )
        for item in batch:
            if not isinstance(item, dict):
                continue
            comments.append(_normalize_comment(item, note_id))
            if len(comments) >= max_count:
                break
        if not batch:
            break
    elapsed_ms = int((time.time() - start) * 1000)
    logger.info(
        "[xhs.service] 评论获取完成: note_id=%s count=%d elapsed=%dms",
        note_id,
        len(comments[:max_count]),
        elapsed_ms,
    )
    return {
        "note_id": note_id,
        "comments": comments[:max_count],
        "count": len(comments[:max_count]),
        "elapsed_ms": elapsed_ms,
    }


async def search_notes(
    storage_state: dict[str, Any],
    *,
    keyword: str,
    page: int = 1,
    page_size: int = 20,
    sort: str = "general",
) -> dict[str, Any]:
    keyword = (keyword or "").strip()
    if not keyword:
        raise ValueError("keyword 不能为空")
    page = max(1, page)
    # 小红书搜索接口 page_size 固定为 20，其他值会返回空列表
    page_size = 20
    return await asyncio.to_thread(
        _search_notes_sync,
        storage_state,
        keyword=keyword,
        page=page,
        page_size=page_size,
        sort=sort,
    )


async def get_note_detail(
    storage_state: dict[str, Any],
    *,
    note_id: str,
    xsec_token: str,
    xsec_source: str = "pc_search",
) -> dict[str, Any]:
    note_id = (note_id or "").strip()
    if not note_id:
        raise ValueError("note_id 不能为空")
    if not (xsec_token or "").strip():
        raise ValueError("xsec_token 不能为空（请从搜索结果中获取）")
    return await asyncio.to_thread(
        _get_note_detail_sync,
        storage_state,
        note_id=note_id,
        xsec_token=xsec_token.strip(),
        xsec_source=(xsec_source or "pc_search").strip(),
    )


async def get_note_comments(
    storage_state: dict[str, Any],
    *,
    note_id: str,
    xsec_token: str,
    max_count: int = 20,
) -> dict[str, Any]:
    note_id = (note_id or "").strip()
    if not note_id:
        raise ValueError("note_id 不能为空")
    if not (xsec_token or "").strip():
        raise ValueError("xsec_token 不能为空")
    max_count = max(1, min(50, max_count))
    return await asyncio.to_thread(
        _get_note_comments_sync,
        storage_state,
        note_id=note_id,
        xsec_token=xsec_token.strip(),
        max_count=max_count,
    )
