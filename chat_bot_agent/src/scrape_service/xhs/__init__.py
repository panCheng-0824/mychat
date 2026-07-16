"""小红书 API 示例模块（Playwright 登录态 + xhshow 签名 + 官方 Web API）。"""

from src.scrape_service.xhs.service import (
    get_note_comments,
    get_note_detail,
    get_xhs_status,
    search_notes,
)

__all__ = [
    "get_xhs_status",
    "search_notes",
    "get_note_detail",
    "get_note_comments",
]
