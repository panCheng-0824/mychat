"""
小红书请求签名（xhshow 纯算法，参考 MediaCrawler / Cloxl xhshow）。

xhshow >= 0.2.0 已内置 GET a3_hash 修复，无需 monkey-patch。
"""

from __future__ import annotations

import random
from typing import Any, Literal


def get_trace_id() -> str:
    return "".join(random.choice("abcdef0123456789") for _ in range(16))


def sign_with_xhshow(
    uri: str,
    data: dict | str | None = None,
    cookie_str: str = "",
    method: str = "POST",
    *,
    x_rap: bool = False,
    sign_format: Literal["xys", "xyw"] = "xys",
) -> dict[str, Any]:
    """
    使用 xhshow 生成完整签名请求头。

    Args:
        uri: API path，如 /api/sns/web/v1/search/notes
        data: GET params 或 POST payload
        cookie_str: Cookie 字符串
        method: GET 或 POST
        x_rap: 部分 POST 接口（如 feed）需要 x-rap-param
        sign_format: xys（默认）或 xyw（部分数据接口）
    """
    from xhshow import Xhshow

    client = Xhshow()
    payload = data if isinstance(data, dict) else ({} if data is None else {})

    if method.upper() == "POST":
        headers = client.sign_headers_post(
            uri=uri,
            cookies=cookie_str,
            payload=payload,
            x_rap=x_rap,
            sign_format=sign_format,
        )
    else:
        headers = client.sign_headers_get(
            uri=uri,
            cookies=cookie_str,
            params=payload,
            x_rap=x_rap,
            sign_format=sign_format,
        )

    return {
        "x-s": headers.get("x-s", ""),
        "x-t": headers.get("x-t", ""),
        "x-s-common": headers.get("x-s-common", ""),
        "x-b3-traceid": headers.get("x-b3-traceid", get_trace_id()),
        "x-xray-traceid": headers.get("x-xray-traceid", ""),
        "x-mns": headers.get("x-mns", ""),
        "xy-direction": headers.get("xy-direction", ""),
        "x-rap-param": headers.get("x-rap-param", ""),
    }
