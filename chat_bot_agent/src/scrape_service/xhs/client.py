"""
小红书 Web API 客户端（同步 httpx + xhshow 签名）。
"""

from __future__ import annotations

import json
import logging
import random
import time
from typing import Any, Literal
from urllib.parse import quote

import httpx

from src.scrape_service.xhs.exceptions import XhsApiError, XhsAuthError
from src.scrape_service.xhs.sign import sign_with_xhshow

logger = logging.getLogger(__name__)

_HOST = "https://edith.xiaohongshu.com"
_DOMAIN = "https://www.xiaohongshu.com"


def _get_search_id() -> str:
    alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

    def base36encode(number: int) -> str:
        if number == 0:
            return alphabet[0]
        chars: list[str] = []
        while number:
            number, i = divmod(number, 36)
            chars.append(alphabet[i])
        return "".join(reversed(chars))

    e = int(time.time() * 1000) << 64
    t = int(random.uniform(0, 2147483646))
    return base36encode(e + t)


class XhsApiClient:
    def __init__(self, cookie_str: str, *, timeout: float = 60.0):
        self.cookie_str = cookie_str
        self.timeout = timeout
        self.headers = {
            "accept": "application/json, text/plain, */*",
            "accept-language": "zh-CN,zh;q=0.9",
            "content-type": "application/json;charset=UTF-8",
            "origin": _DOMAIN,
            "referer": f"{_DOMAIN}/",
            "user-agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36"
            ),
            "Cookie": cookie_str,
        }

    def _build_query_string(self, params: dict[str, Any]) -> str:
        parts = []
        for key, value in params.items():
            value_str = str(value) if value is not None else ""
            parts.append(f"{key}={quote(value_str, safe=',')}")
        return "&".join(parts)

    def _parse_api_response(self, response: httpx.Response, *, uri: str = "") -> Any:
        if response.status_code in (461, 471):
            logger.warning("[xhs.client] 触发验证码: uri=%s status=%s", uri, response.status_code)
            raise XhsAuthError("触发小红书验证码，请在浏览器中完成验证后重新保存登录配置")
        if response.status_code == 406:
            logger.warning("[xhs.client] 签名被拒绝: uri=%s status=406", uri)
            raise XhsApiError("小红书 API 拒绝签名（406），请检查 xhshow 版本或登录态")

        try:
            data = response.json()
        except Exception as e:
            logger.error("[xhs.client] 响应非 JSON: uri=%s body=%s", uri, response.text[:200])
            raise XhsApiError(f"小红书 API 返回非 JSON: {response.text[:200]}") from e

        if data.get("success"):
            payload = data.get("data", data.get("success", {}))
            item_count = len(payload.get("items") or []) if isinstance(payload, dict) else None
            comment_count = len(payload.get("comments") or []) if isinstance(payload, dict) else None
            logger.info(
                "[xhs.client] API 成功: uri=%s http=%s items=%s comments=%s has_more=%s",
                uri,
                response.status_code,
                item_count,
                comment_count,
                payload.get("has_more") if isinstance(payload, dict) else None,
            )
            return payload

        code = data.get("code")
        msg = (data.get("msg") or response.text or "未知错误").strip()
        logger.warning("[xhs.client] API 业务失败: uri=%s code=%s msg=%s", uri, code, msg)
        # -100: 登录已过期；300012: IP/网络类（MediaCrawler 同款）
        if code in (-100, -101, 300012) or "登录" in msg or "过期" in msg or "未登录" in msg:
            raise XhsAuthError(f"小红书登录态无效：{msg}（code={code}）。请在「登录配置」重新扫码登录并保存", code=code)
        raise XhsApiError(f"小红书 API 错误：{msg}（code={code}）", code=code)

    def _request(self, method: str, url: str, *, headers: dict[str, str], uri: str = "") -> Any:
        logger.info("[xhs.client] 请求: %s %s", method, uri or url)
        with httpx.Client(timeout=self.timeout) as client:
            response = client.request(method, url, headers=headers)
        return self._parse_api_response(response, uri=uri or url)

    def _merge_sign_headers(self, signs: dict[str, Any]) -> dict[str, str]:
        headers = self.headers.copy()
        optional = (
            ("x-s", "X-S"),
            ("x-t", "X-T"),
            ("x-s-common", "x-s-common"),
            ("x-b3-traceid", "x-b3-traceid"),
            ("x-xray-traceid", "x-xray-traceid"),
            ("x-mns", "x-mns"),
            ("xy-direction", "xy-direction"),
            ("x-rap-param", "x-rap-param"),
        )
        for src, dst in optional:
            value = signs.get(src)
            if value:
                headers[dst] = str(value)
        return headers

    def get(
        self,
        uri: str,
        params: dict[str, Any] | None = None,
        *,
        sign_format: Literal["xys", "xyw"] = "xys",
    ) -> Any:
        signs = sign_with_xhshow(
            uri, params, self.cookie_str, method="GET", sign_format=sign_format
        )
        headers = self._merge_sign_headers(signs)
        if params:
            url = f"{_HOST}{uri}?{self._build_query_string(params)}"
        else:
            url = f"{_HOST}{uri}"
        logger.info("[xhs.client] GET 签名完成: uri=%s params_keys=%s", uri, list((params or {}).keys()))
        return self._request("GET", url, headers=headers, uri=uri)

    def post(
        self,
        uri: str,
        payload: dict[str, Any],
        *,
        x_rap: bool = False,
        sign_format: Literal["xys", "xyw"] = "xys",
    ) -> Any:
        signs = sign_with_xhshow(
            uri,
            payload,
            self.cookie_str,
            method="POST",
            x_rap=x_rap,
            sign_format=sign_format,
        )
        headers = self._merge_sign_headers(signs)
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        url = f"{_HOST}{uri}"
        logger.info(
            "[xhs.client] POST 签名完成: uri=%s x_rap=%s payload_keys=%s",
            uri,
            x_rap,
            list(payload.keys()),
        )
        with httpx.Client(timeout=self.timeout) as client:
            response = client.post(url, content=body, headers=headers)
        return self._parse_api_response(response, uri=uri)

    def search_notes(
        self,
        keyword: str,
        *,
        page: int = 1,
        page_size: int = 20,
        sort: str = "general",
    ) -> dict[str, Any]:
        uri = "/api/sns/web/v1/search/notes"
        payload = {
            "keyword": keyword,
            "page": page,
            "page_size": page_size,
            "search_id": _get_search_id(),
            "sort": sort,
            "note_type": 0,
        }
        logger.info(
            "[xhs.client] 搜索笔记: keyword=%r page=%s page_size=%s sort=%s",
            keyword,
            page,
            page_size,
            sort,
        )
        return self.post(uri, payload)

    def get_note_detail(
        self,
        note_id: str,
        *,
        xsec_token: str,
        xsec_source: str = "pc_search",
    ) -> dict[str, Any]:
        uri = "/api/sns/web/v1/feed"
        payload = {
            "source_note_id": note_id,
            "image_formats": ["jpg", "webp", "avif"],
            "extra": {"need_body_topic": 1},
            "xsec_source": xsec_source or "pc_search",
            "xsec_token": xsec_token,
        }
        logger.info("[xhs.client] 获取笔记详情: note_id=%s xsec_source=%s", note_id, xsec_source)
        res = self.post(uri, payload, x_rap=True)
        items = res.get("items") if isinstance(res, dict) else None
        if items:
            return items[0].get("note_card") or {}
        return {}

    def get_note_comments(
        self,
        note_id: str,
        *,
        xsec_token: str,
        cursor: str = "",
    ) -> dict[str, Any]:
        uri = "/api/sns/web/v2/comment/page"
        params = {
            "note_id": note_id,
            "cursor": cursor,
            "top_comment_id": "",
            "image_formats": "jpg,webp,avif",
            "xsec_token": xsec_token,
        }
        logger.info(
            "[xhs.client] 获取评论: note_id=%s cursor=%s",
            note_id,
            cursor[:20] + "..." if len(cursor) > 20 else cursor or "(首页)",
        )
        return self.get(uri, params)
