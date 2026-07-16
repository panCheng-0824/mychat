"""
网页抓取服务模块（Scrapling 集成）

封装 PyPI 包 scrapling 的 HTTP / 动态 / 隐身抓取能力，
供 MCP 工具与 REST API 共用。

注意：本包命名为 scrape_service，避免与 PyPI 的 scrapling 库同名冲突。
"""

from src.scrape_service.service import (
    check_scrapling_available,
    fetch_page,
    request_api,
    select_elements,
    get_scrapling_status,
)

__all__ = [
    "check_scrapling_available",
    "fetch_page",
    "request_api",
    "select_elements",
    "get_scrapling_status",
]
