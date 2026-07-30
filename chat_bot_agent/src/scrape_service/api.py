"""
Scrapling REST API

对外暴露网页抓取 HTTP 接口，供 chat_server / 前端 / 外部系统直接调用。
MCP 工具与 REST API 共用 src.scrape_service.service 实现。
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from src.scrape_service.auth_session import (
    cancel_login_session,
    finish_login_session,
    get_login_session_status,
    start_login_session,
)
from src.scrape_service.session_keeper import probe_login_state
from src.scrape_service.service import (
    fetch_page,
    format_fetch_result,
    format_select_result,
    get_scrapling_status,
    request_api,
    select_elements,
)
from src.scrape_service.xhs import (
    get_note_comments,
    get_note_detail,
    get_xhs_status,
    search_notes,
)
from src.scrape_service.xhs.exceptions import XhsApiError, XhsAuthError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/scrapling", tags=["Scrapling"])


class FetchRequest(BaseModel):
    url: str = Field(..., description="目标 URL，必须以 http:// 或 https:// 开头")
    mode: Literal["http", "dynamic", "stealthy"] | None = Field(
        default=None,
        description="抓取模式：http=静态页，dynamic=JS 渲染，stealthy=反检测",
    )
    output: Literal["text", "markdown", "html"] = Field(default="text", description="输出格式")
    css_selector: str | None = Field(
        default=None,
        description="可选 CSS 或 XPath 选择器，仅提取匹配区域（XPath 以 // 或 / 开头）",
    )
    headless: bool = Field(default=True, description="浏览器模式是否 headless")
    solve_cloudflare: bool = Field(default=False, description="stealthy 模式是否尝试绕过 Cloudflare")
    network_idle: bool = Field(default=True, description="dynamic/stealthy 是否等待网络空闲")
    timeout: int | None = Field(default=None, ge=5, le=120, description="超时秒数")
    max_length: int | None = Field(default=None, le=100000, description="返回内容最大字符数；0 或负数表示不限制")

    @field_validator("timeout", mode="before")
    @classmethod
    def normalize_timeout(cls, value: Any) -> int | None:
        if value is None or value == "":
            return None
        sec = int(value)
        if sec > 120:
            sec = round(sec / 1000)
        return max(5, min(120, sec))

    @field_validator("max_length", mode="before")
    @classmethod
    def normalize_max_length(cls, value: Any) -> int | None:
        if value is None or value == "":
            return None
        n = int(value)
        if n <= 0:
            return n
        return max(500, min(100_000, n))
    cookies: dict[str, str] | list[dict[str, Any]] | None = Field(
        default=None,
        description='Cookie，支持 {"name":"value"} 或 [{"name":"...","value":"...","domain":"..."}]',
    )
    storage_state: dict[str, Any] | None = Field(
        default=None,
        description="Playwright storage_state JSON（含 cookies 与 localStorage）",
    )
    real_chrome: bool | None = Field(
        default=None,
        description="使用本机 Chrome（免下载 Patchright 浏览器）；macOS 默认 true",
    )

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        value = value.strip()
        if not value.startswith(("http://", "https://")):
            raise ValueError("url 必须以 http:// 或 https:// 开头")
        return value


class SelectRequest(BaseModel):
    url: str = Field(..., description="目标 URL")
    selectors: dict[str, str] = Field(..., description="字段名 -> CSS 或 XPath 选择器映射")
    mode: Literal["http", "dynamic", "stealthy"] | None = None
    multiple: bool = Field(default=False, description="每个选择器是否返回全部匹配项")
    headless: bool = True
    solve_cloudflare: bool = False
    network_idle: bool = True
    timeout: int | None = Field(default=None, ge=5, le=120)

    @field_validator("timeout", mode="before")
    @classmethod
    def normalize_timeout(cls, value: Any) -> int | None:
        if value is None or value == "":
            return None
        sec = int(value)
        if sec > 120:
            sec = round(sec / 1000)
        return max(5, min(120, sec))
    cookies: dict[str, str] | list[dict[str, Any]] | None = None
    storage_state: dict[str, Any] | None = None
    real_chrome: bool | None = None

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        value = value.strip()
        if not value.startswith(("http://", "https://")):
            raise ValueError("url 必须以 http:// 或 https:// 开头")
        return value

    @field_validator("selectors")
    @classmethod
    def validate_selectors(cls, value: dict[str, str]) -> dict[str, str]:
        if not value:
            raise ValueError("selectors 不能为空")
        return value


class ApiRequestBody(BaseModel):
    url: str = Field(..., description="接口 URL，必须以 http:// 或 https:// 开头")
    method: Literal["GET", "POST"] = Field(default="GET", description="HTTP 方法")
    headers: dict[str, Any] | None = Field(default=None, description="请求头")
    params: dict[str, Any] | None = Field(default=None, description="URL query 参数")
    body: Any = Field(default=None, description="请求体；json/form 可为对象，raw 为字符串")
    body_type: Literal["none", "json", "form", "raw"] | None = Field(
        default=None,
        description="请求体类型；GET 默认 none，POST 默认 json",
    )
    timeout: int | None = Field(default=None, ge=5, le=120, description="超时秒数")
    max_length: int | None = Field(default=None, le=100000, description="返回内容最大字符数；0 或负数表示不限制")
    cookies: dict[str, str] | list[dict[str, Any]] | None = Field(
        default=None,
        description='Cookie，支持 {"name":"value"} 或 Playwright cookie 列表',
    )
    storage_state: dict[str, Any] | None = Field(
        default=None,
        description="Playwright storage_state JSON；会从中提取 cookies 附带到请求",
    )

    @field_validator("timeout", mode="before")
    @classmethod
    def normalize_timeout(cls, value: Any) -> int | None:
        if value is None or value == "":
            return None
        sec = int(value)
        if sec > 120:
            sec = round(sec / 1000)
        return max(5, min(120, sec))

    @field_validator("max_length", mode="before")
    @classmethod
    def normalize_max_length(cls, value: Any) -> int | None:
        if value is None or value == "":
            return None
        n = int(value)
        if n <= 0:
            return n
        return max(500, min(100_000, n))

    @field_validator("method", mode="before")
    @classmethod
    def normalize_method(cls, value: Any) -> str:
        return str(value or "GET").upper().strip()

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        value = value.strip()
        if not value.startswith(("http://", "https://")):
            raise ValueError("url 必须以 http:// 或 https:// 开头")
        return value


class AuthStartRequest(BaseModel):
    url: str = Field(default="https://www.qcc.com/", description="登录起始 URL")


class AuthFinishRequest(BaseModel):
    session_id: str = Field(..., description="start 返回的 session_id")
    verify_url: str | None = Field(default=None, description="可选：登录后访问的验证页 URL")


class AuthCancelRequest(BaseModel):
    session_id: str = Field(..., description="start 返回的 session_id")


class AuthProbeRequest(BaseModel):
    login_url: str = Field(..., description="登录页 URL")
    probe_url: str | None = Field(default=None, description="探活 URL；为空时回退到 login_url")
    storage_state: dict[str, Any] | None = Field(default=None, description="Playwright storage_state")
    cookies: dict[str, str] | list[dict[str, Any]] | None = Field(
        default=None,
        description='可选 cookies，支持 {"name":"value"} 或 Playwright cookie 列表',
    )
    timeout: int | None = Field(default=None, ge=5, le=120, description="探活超时秒数")
    success_pattern: str | None = Field(default=None, description="页面命中该文本视为有效")
    failure_pattern: str | None = Field(default=None, description="页面命中该文本视为失效")
    headless: bool = Field(default=True, description="是否使用无头浏览器探活")
    real_chrome: bool | None = Field(default=None, description="是否优先使用本机 Chrome")


@router.get("/status")
async def scrapling_status() -> dict[str, Any]:
    """查询 Scrapling 模块安装与可用模式。"""
    status = get_scrapling_status()
    logger.info("Scrapling status 查询: enabled=%s fetchers=%s", status["enabled"], status["fetchers_available"])
    return status


@router.post("/fetch")
async def scrapling_fetch(body: FetchRequest) -> dict[str, Any]:
    """
    抓取网页内容。

    返回 JSON 结构化结果；若只需文本可读取 content 字段。
    """
    logger.info("REST scrapling/fetch: url=%s mode=%s output=%s", body.url, body.mode, body.output)
    try:
        result = await fetch_page(
            body.url,
            mode=body.mode,
            output=body.output,
            css_selector=body.css_selector,
            headless=body.headless,
            solve_cloudflare=body.solve_cloudflare,
            network_idle=body.network_idle,
            timeout=body.timeout,
            max_length=body.max_length,
            cookies=body.cookies,
            storage_state=body.storage_state,
            real_chrome=body.real_chrome,
        )
        return {"ok": True, **result}
    except ValueError as e:
        logger.warning("REST scrapling/fetch 参数错误: %s", e)
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        logger.error("REST scrapling/fetch 不可用: %s", e)
        raise HTTPException(status_code=503, detail=str(e)) from e
    except Exception as e:
        logger.error("REST scrapling/fetch 失败: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"抓取失败: {e}") from e


@router.post("/fetch/text")
async def scrapling_fetch_text(body: FetchRequest) -> dict[str, str]:
    """抓取网页并返回 MCP 风格的纯文本摘要（便于 Agent 直接消费）。"""
    logger.info("REST scrapling/fetch/text: url=%s", body.url)
    try:
        result = await fetch_page(
            body.url,
            mode=body.mode,
            output=body.output,
            css_selector=body.css_selector,
            headless=body.headless,
            solve_cloudflare=body.solve_cloudflare,
            network_idle=body.network_idle,
            timeout=body.timeout,
            max_length=body.max_length,
            cookies=body.cookies,
            storage_state=body.storage_state,
            real_chrome=body.real_chrome,
        )
        return {"text": format_fetch_result(result)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except Exception as e:
        logger.error("REST scrapling/fetch/text 失败: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"抓取失败: {e}") from e


@router.post("/select")
async def scrapling_select(body: SelectRequest) -> dict[str, Any]:
    """按 CSS 选择器从网页提取结构化字段。"""
    logger.info("REST scrapling/select: url=%s selectors=%s", body.url, list(body.selectors.keys()))
    try:
        result = await select_elements(
            body.url,
            body.selectors,
            mode=body.mode,
            multiple=body.multiple,
            headless=body.headless,
            solve_cloudflare=body.solve_cloudflare,
            network_idle=body.network_idle,
            timeout=body.timeout,
            cookies=body.cookies,
            storage_state=body.storage_state,
            real_chrome=body.real_chrome,
        )
        return {"ok": True, **result}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except Exception as e:
        logger.error("REST scrapling/select 失败: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"提取失败: {e}") from e


@router.post("/request")
async def scrapling_request(body: ApiRequestBody) -> dict[str, Any]:
    """直接请求 HTTP 接口（GET/POST），可附带登录配置中的 cookies。"""
    logger.info(
        "REST scrapling/request: method=%s url=%s body_type=%s",
        body.method,
        body.url,
        body.body_type,
    )
    try:
        result = await request_api(
            body.url,
            method=body.method,
            headers=body.headers,
            params=body.params,
            body=body.body,
            body_type=body.body_type,
            timeout=body.timeout,
            max_length=body.max_length,
            cookies=body.cookies,
            storage_state=body.storage_state,
        )
        return {"ok": True, **result}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except TimeoutError as e:
        raise HTTPException(status_code=504, detail=str(e)) from e
    except Exception as e:
        logger.error("REST scrapling/request 失败: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"接口请求失败: {e}") from e


@router.post("/auth/start")
async def scrapling_auth_start(body: AuthStartRequest) -> dict[str, Any]:
    """打开本机 Chrome，供用户手动登录企查查等站点。"""
    logger.info("REST scrapling/auth/start: url=%s", body.url)
    try:
        return await asyncio.to_thread(start_login_session, body.url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except Exception as e:
        logger.error("REST scrapling/auth/start 失败: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"启动登录失败: {e}") from e


@router.post("/auth/finish")
async def scrapling_auth_finish(body: AuthFinishRequest) -> dict[str, Any]:
    """结束登录并导出 storage_state。"""
    logger.info("REST scrapling/auth/finish: session_id=%s", body.session_id)
    try:
        return await asyncio.to_thread(
            finish_login_session,
            body.session_id,
            verify_url=body.verify_url,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("REST scrapling/auth/finish 失败: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"保存登录态失败: {e}") from e


@router.post("/auth/cancel")
async def scrapling_auth_cancel(body: AuthCancelRequest) -> dict[str, Any]:
    """取消进行中的登录会话并关闭浏览器。"""
    logger.info("REST scrapling/auth/cancel: session_id=%s", body.session_id)
    try:
        return await asyncio.to_thread(cancel_login_session, body.session_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("REST scrapling/auth/cancel 失败: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"取消登录失败: {e}") from e


@router.get("/auth/status/{session_id}")
async def scrapling_auth_status(session_id: str) -> dict[str, Any]:
    """查询登录会话是否仍在进行。"""
    return await asyncio.to_thread(get_login_session_status, session_id)


@router.post("/auth/probe")
async def scrapling_auth_probe(body: AuthProbeRequest) -> dict[str, Any]:
    """探活登录态，并尽量导出更新后的 storage_state。"""
    logger.info("REST scrapling/auth/probe: login_url=%s probe_url=%s", body.login_url, body.probe_url)
    try:
        result = await asyncio.to_thread(
            probe_login_state,
            login_url=body.login_url,
            probe_url=body.probe_url,
            storage_state=body.storage_state,
            cookies=body.cookies,
            timeout=body.timeout,
            success_pattern=body.success_pattern,
            failure_pattern=body.failure_pattern,
            headless=body.headless,
            real_chrome=body.real_chrome,
        )
        if result.get("ok") is False and result.get("status") == "error":
            raise HTTPException(status_code=503, detail=result.get("message") or "登录态探活失败")
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except HTTPException:
        raise
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except Exception as e:
        logger.error("REST scrapling/auth/probe 失败: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"登录态探活失败: {e}") from e


class XhsStorageRequest(BaseModel):
    storage_state: dict[str, Any] = Field(..., description="Playwright storage_state（来自登录配置）")


class XhsSearchRequest(XhsStorageRequest):
    keyword: str = Field(..., description="搜索关键词")
    page: int = Field(default=1, ge=1, le=50)
    page_size: int = Field(default=20, description="每页条数（小红书固定为 20）")
    sort: Literal["general", "popularity_descending", "time_descending"] = Field(
        default="general",
        description="排序：综合 / 最热 / 最新",
    )


class XhsNoteRequest(XhsStorageRequest):
    note_id: str = Field(..., description="笔记 ID")
    xsec_token: str = Field(..., description="搜索列表返回的 xsec_token")
    xsec_source: str = Field(default="pc_search", description="渠道来源")


class XhsCommentsRequest(XhsStorageRequest):
    note_id: str = Field(..., description="笔记 ID")
    xsec_token: str = Field(..., description="xsec_token")
    max_count: int = Field(default=20, ge=1, le=50, description="最多抓取评论数")


def _raise_xhs_http_error(exc: Exception, *, action: str) -> None:
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if isinstance(exc, XhsAuthError):
        logger.warning("REST xhs/%s 登录态无效: %s", action, exc)
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    if isinstance(exc, XhsApiError):
        logger.warning("REST xhs/%s API 错误: %s", action, exc)
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/xhs/status")
async def xhs_status() -> dict[str, Any]:
    """查询小红书 API 示例模块（xhshow）是否可用。"""
    status = get_xhs_status()
    logger.info("REST xhs/status: available=%s", status.get("available"))
    return {"ok": True, **status}


@router.post("/xhs/search")
async def xhs_search(body: XhsSearchRequest) -> dict[str, Any]:
    """关键词搜索小红书笔记（需登录配置 storage_state）。"""
    logger.info("REST xhs/search: keyword=%s page=%s", body.keyword, body.page)
    try:
        result = await search_notes(
            body.storage_state,
            keyword=body.keyword,
            page=body.page,
            page_size=body.page_size,
            sort=body.sort,
        )
        logger.info(
            "REST xhs/search 完成: keyword=%s notes=%d raw_items=%d elapsed_ms=%s",
            body.keyword,
            len(result.get("notes") or []),
            result.get("raw_item_count"),
            result.get("elapsed_ms"),
        )
        return {"ok": True, **result}
    except (ValueError, XhsAuthError, XhsApiError) as e:
        _raise_xhs_http_error(e, action="search")
    except Exception as e:
        logger.error("REST xhs/search 失败: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"搜索失败: {e}") from e


@router.post("/xhs/note")
async def xhs_note(body: XhsNoteRequest) -> dict[str, Any]:
    """获取笔记详情。"""
    logger.info("REST xhs/note: note_id=%s", body.note_id)
    try:
        result = await get_note_detail(
            body.storage_state,
            note_id=body.note_id,
            xsec_token=body.xsec_token,
            xsec_source=body.xsec_source,
        )
        note = result.get("note") or {}
        logger.info(
            "REST xhs/note 完成: note_id=%s title=%r elapsed_ms=%s",
            body.note_id,
            (note.get("title") or "")[:40],
            result.get("elapsed_ms"),
        )
        return {"ok": True, **result}
    except (ValueError, XhsAuthError, XhsApiError) as e:
        _raise_xhs_http_error(e, action="note")
    except Exception as e:
        logger.error("REST xhs/note 失败: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"获取笔记失败: {e}") from e


@router.post("/xhs/comments")
async def xhs_comments(body: XhsCommentsRequest) -> dict[str, Any]:
    """获取笔记评论。"""
    logger.info("REST xhs/comments: note_id=%s max_count=%s", body.note_id, body.max_count)
    try:
        result = await get_note_comments(
            body.storage_state,
            note_id=body.note_id,
            xsec_token=body.xsec_token,
            max_count=body.max_count,
        )
        logger.info(
            "REST xhs/comments 完成: note_id=%s count=%s elapsed_ms=%s",
            body.note_id,
            result.get("count"),
            result.get("elapsed_ms"),
        )
        return {"ok": True, **result}
    except (ValueError, XhsAuthError, XhsApiError) as e:
        _raise_xhs_http_error(e, action="comments")
    except Exception as e:
        logger.error("REST xhs/comments 失败: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"获取评论失败: {e}") from e
