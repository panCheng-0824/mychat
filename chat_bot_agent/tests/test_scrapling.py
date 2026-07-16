"""
Scrapling 模块单元测试

使用 mock 隔离 Scrapling 外部依赖，验证参数校验、格式化与 API 路由。
"""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from src.main import app
from src.scrape_service.service import (
    _build_fetcher_auth_kwargs,
    _is_xpath_selector,
    _normalize_browser_cookies,
    _normalize_http_cookies,
    _normalize_mode,
    _normalize_url,
    _parse_storage_state,
    _query_page,
    _truncate,
    format_fetch_result,
    format_select_result,
    get_scrapling_status,
)


class TestScraplingHelpers:
    def test_normalize_url_valid(self):
        assert _normalize_url("https://example.com") == "https://example.com"

    def test_normalize_url_invalid_scheme(self):
        with pytest.raises(ValueError, match="http"):
            _normalize_url("ftp://example.com")

    def test_normalize_url_empty(self):
        with pytest.raises(ValueError, match="不能为空"):
            _normalize_url("   ")

    def test_normalize_mode_default_and_invalid(self):
        assert _normalize_mode(None) == "http"
        with pytest.raises(ValueError, match="不支持的抓取模式"):
            _normalize_mode("invalid")

    def test_truncate(self):
        text, truncated = _truncate("hello world", max_length=5)
        assert truncated is True
        assert text.startswith("hello")

    def test_truncate_unlimited_when_zero_or_negative(self):
        long_text = "x" * 200_000
        for limit in (0, -1):
            text, truncated = _truncate(long_text, max_length=limit)
            assert truncated is False
            assert text == long_text

    def test_normalize_http_cookies_from_dict(self):
        cookies = _normalize_http_cookies({"sid": "abc123"})
        assert cookies == {"sid": "abc123"}

    def test_normalize_browser_cookies_from_storage_state(self):
        state = {
            "cookies": [
                {"name": "QCCSESSID", "value": "token", "domain": ".qcc.com", "path": "/"},
            ],
            "origins": [],
        }
        cookies = _normalize_browser_cookies(None, state, target_url="https://www.qcc.com/firm/a.html")
        assert cookies == [{"name": "QCCSESSID", "value": "token", "domain": ".qcc.com", "path": "/"}]

    def test_normalize_browser_cookies_simple_dict_gets_domain_from_target_url(self):
        cookies = _normalize_browser_cookies(
            {"QCCSESSID": "token"},
            target_url="https://www.qcc.com/firm/a.html",
        )
        assert cookies == [
            {"name": "QCCSESSID", "value": "token", "path": "/", "domain": ".qcc.com"},
        ]

    def test_normalize_browser_cookies_dedupes_storage_state_and_simple_dict(self):
        state = {
            "cookies": [
                {"name": "QCCSESSID", "value": "from-state", "domain": ".qcc.com", "path": "/"},
            ],
            "origins": [],
        }
        cookies = _normalize_browser_cookies(
            {"QCCSESSID": "from-dict"},
            state,
            target_url="https://www.qcc.com/firm/a.html",
        )
        assert len(cookies) == 1
        assert cookies[0]["value"] == "from-state"

    def test_build_fetcher_auth_kwargs_stealthy_uses_cookies_not_storage_arg(self):
        state = {
            "cookies": [
                {"name": "QCCSESSID", "value": "token", "domain": ".qcc.com", "path": "/"},
            ],
            "origins": [],
        }
        kwargs = _build_fetcher_auth_kwargs(
            "stealthy",
            storage_state=state,
            target_url="https://www.qcc.com/firm/a.html",
        )
        assert "additional_args" not in kwargs
        assert kwargs["cookies"][0]["name"] == "QCCSESSID"

    def test_parse_storage_state_from_json_string(self):
        state = _parse_storage_state('{"cookies": [], "origins": []}')
        assert state == {"cookies": [], "origins": []}

    def test_is_xpath_selector(self):
        assert _is_xpath_selector('//*[@id="cominfo"]/div[2]')
        assert _is_xpath_selector("/html/body/div")
        assert _is_xpath_selector("xpath=//div")
        assert not _is_xpath_selector(".quote .text::text")
        assert not _is_xpath_selector("#cominfo")

    def test_query_page_xpath(self):
        from scrapling.parser import Selector

        page = Selector(content='<div id="cominfo"><div><div>a</div><div>b</div></div></div>')
        matched = _query_page(page, '//*[@id="cominfo"]/div/div[2]')
        assert "b" in (matched.get() or "")

    def test_simplify_qcc_cookies(self):
        from src.scrape_service.auth_session import simplify_qcc_cookies

        state = {
            "cookies": [
                {"name": "QCCSESSID", "value": "abc", "domain": ".qcc.com", "path": "/"},
                {"name": "other", "value": "x", "domain": ".example.com", "path": "/"},
            ]
        }
        assert simplify_qcc_cookies(state) == {"QCCSESSID": "abc"}

    def test_format_fetch_result(self):
        text = format_fetch_result(
            {
                "url": "https://example.com",
                "mode": "http",
                "output": "text",
                "content": "hello",
                "truncated": False,
                "elapsed_ms": 100,
            }
        )
        assert "https://example.com" in text
        assert "hello" in text

    def test_format_select_result(self):
        text = format_select_result(
            {
                "url": "https://example.com",
                "mode": "http",
                "data": {"title": "Example"},
                "elapsed_ms": 50,
            }
        )
        assert "title: Example" in text

    def test_get_scrapling_status_shape(self):
        status = get_scrapling_status()
        assert "enabled" in status
        assert "parser_available" in status
        assert "fetchers_available" in status


class TestScraplingApi:
    @pytest.fixture
    def client(self):
        return TestClient(app)

    def test_status_endpoint(self, client):
        resp = client.get("/api/scrapling/status")
        assert resp.status_code == 200
        body = resp.json()
        assert "enabled" in body

    @patch("src.scrape_service.api.fetch_page", new_callable=AsyncMock)
    def test_fetch_endpoint_success(self, mock_fetch, client):
        mock_fetch.return_value = {
            "url": "https://example.com",
            "mode": "http",
            "output": "text",
            "css_selector": None,
            "content": "page content",
            "truncated": False,
            "elapsed_ms": 120,
        }
        resp = client.post(
            "/api/scrapling/fetch",
            json={"url": "https://example.com", "mode": "http"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert body["content"] == "page content"

    def test_fetch_endpoint_invalid_url(self, client):
        resp = client.post(
            "/api/scrapling/fetch",
            json={"url": "not-a-url"},
        )
        assert resp.status_code == 422

    @patch("src.scrape_service.api.select_elements", new_callable=AsyncMock)
    def test_select_endpoint_success(self, mock_select, client):
        mock_select.return_value = {
            "url": "https://example.com",
            "mode": "http",
            "selectors": {"title": "h1::text"},
            "data": {"title": "Hello"},
            "elapsed_ms": 80,
        }
        resp = client.post(
            "/api/scrapling/select",
            json={
                "url": "https://example.com",
                "selectors": {"title": "h1::text"},
            },
        )
        assert resp.status_code == 200
        assert resp.json()["data"]["title"] == "Hello"

    @patch("src.scrape_service.api.request_api", new_callable=AsyncMock)
    def test_request_endpoint_success(self, mock_request, client):
        mock_request.return_value = {
            "url": "https://httpbin.org/post",
            "method": "POST",
            "status_code": 200,
            "ok": True,
            "content": '{"ok":true}',
            "data": {"ok": True},
            "elapsed_ms": 42,
            "cookie_count": 1,
        }
        resp = client.post(
            "/api/scrapling/request",
            json={
                "url": "https://httpbin.org/post",
                "method": "POST",
                "body_type": "json",
                "body": {"q": "1"},
                "cookies": {"sid": "abc"},
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert body["method"] == "POST"
        assert body["status_code"] == 200
        mock_request.assert_awaited_once()

    def test_health_includes_scrapling(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert "scrapling" in resp.json()
