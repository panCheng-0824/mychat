"""OpenAvatarChat 外部控制面 API 注册。"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from loguru import logger
from pydantic import BaseModel, Field

from handlers.external_injector.avatar_download_manager import (
    AVATAR_NAME_RE,
    get_active_avatar,
    get_download_status,
    job_to_dict,
    resource_exists,
    set_active_avatar,
    start_download,
)
from handlers.external_injector.external_injector_handler import (
    get_registered_session_ids,
    inject_pcm_to_session,
)
from handlers.external_injector.session_registry import inject_status

_STATIC_DIR = Path(__file__).resolve().parent / "static"
_DISPLAY_HTML = _STATIC_DIR / "display.html"


class InjectAudioRequest(BaseModel):
    audio_base64: str = Field(..., description="16-bit PCM Base64")
    sample_rate: int = Field(default=24000)
    session_id: Optional[str] = None
    text: str = ""
    finish: bool = True
    avatar_name: Optional[str] = None
    agent_name: Optional[str] = None


class AvatarNameRequest(BaseModel):
    avatar_name: str = Field(..., description="如 20250408/P1Rr_dybRx_5f4FvVWsSG1hQ")


def _validate_avatar_name(avatar_name: str) -> str:
    name = (avatar_name or "").strip()
    if not AVATAR_NAME_RE.match(name):
        raise HTTPException(
            status_code=400,
            detail="avatar_name 格式无效，示例：20250408/P1Rr_dybRx_5f4FvVWsSG1hQ",
        )
    return name


def register_external_control_apis(app: FastAPI) -> None:
    """注册外部音频注入、资源下载、上线控制接口。"""

    @app.get("/display")
    @app.get("/display.html")
    async def display_page() -> FileResponse:
        """仅展示数字人画面的精简页（无摄像头/麦克风/聊天 UI）。"""
        if not _DISPLAY_HTML.is_file():
            raise HTTPException(status_code=404, detail="display.html 未找到")
        return FileResponse(
            _DISPLAY_HTML,
            media_type="text/html; charset=utf-8",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/control/health")
    async def control_health() -> Dict[str, Any]:
        status = inject_status()
        return {
            "ok": True,
            "service": "openavatarchat-control",
            "active_avatar": get_active_avatar(),
            "sessions": status["sessions"],
            "injector_loaded": status["injector_loaded"],
            "session_count": status["session_count"],
            "inject_state": status["inject_state"],
            "inject_hint": status["inject_hint"],
        }

    @app.post("/control/download-avatar")
    async def download_avatar(body: AvatarNameRequest) -> Dict[str, Any]:
        avatar_name = _validate_avatar_name(body.avatar_name)
        try:
            job = start_download(avatar_name)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        except Exception as e:
            logger.exception("start download failed: {}", avatar_name)
            raise HTTPException(status_code=500, detail=f"启动下载失败: {e}") from e

        logger.info("download-avatar accepted: {} status={}", avatar_name, job.status)
        return {
            "ok": True,
            "accepted": True,
            "async": True,
            **job_to_dict(job),
        }

    @app.get("/control/download-avatar/{date_dir}/{avatar_id}")
    async def download_avatar_status(date_dir: str, avatar_id: str) -> Dict[str, Any]:
        avatar_name = _validate_avatar_name(f"{date_dir}/{avatar_id}")
        return get_download_status(avatar_name)

    @app.post("/control/avatar/online")
    async def avatar_online(body: AvatarNameRequest) -> Dict[str, Any]:
        """上线：要求资源已就绪，登记活跃 avatar，并热切换 LiteAvatar 渲染形象。"""
        avatar_name = _validate_avatar_name(body.avatar_name)
        if not resource_exists(avatar_name):
            status = get_download_status(avatar_name)
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "资源未就绪，请先下载",
                    "download_status": status,
                },
            )
        set_active_avatar(avatar_name)

        switched = False
        switch_error = None
        try:
            import asyncio
            from handlers.avatar.liteavatar.avatar_switch import switch_runtime_avatar
            switched = await asyncio.to_thread(switch_runtime_avatar, avatar_name)
        except Exception as e:
            switch_error = str(e)
            logger.exception("avatar online switch failed: {}", avatar_name)

        if switch_error:
            raise HTTPException(
                status_code=500,
                detail={
                    "message": f"已登记活跃数字人，但切换渲染形象失败: {switch_error}",
                    "avatar_name": avatar_name,
                    "active_avatar": get_active_avatar(),
                },
            )

        return {
            "ok": True,
            "online": True,
            "avatar_name": avatar_name,
            "resource_exists": True,
            "active_avatar": get_active_avatar(),
            "switched": switched,
            "message": "已上线并切换数字人形象" if switched else "已上线（登记成功，渲染进程尚未就绪）",
        }

    @app.post("/control/avatar/offline")
    async def avatar_offline(body: AvatarNameRequest) -> Dict[str, Any]:
        avatar_name = _validate_avatar_name(body.avatar_name)
        current = get_active_avatar()
        if current == avatar_name:
            set_active_avatar(None)
        return {
            "ok": True,
            "online": False,
            "avatar_name": avatar_name,
            "active_avatar": get_active_avatar(),
            "message": "已下线",
        }

    @app.post("/control/inject-audio")
    async def inject_audio(body: InjectAudioRequest) -> Dict[str, Any]:
        try:
            pcm = base64.b64decode(body.audio_base64)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"audio_base64 解码失败: {e}") from e

        try:
            ok = inject_pcm_to_session(
                session_id=body.session_id,
                pcm_bytes=pcm,
                sample_rate=body.sample_rate,
                text=body.text,
                finish=body.finish,
            )
        except Exception as e:
            logger.exception("control/inject-audio 异常: {}", e)
            raise HTTPException(
                status_code=500,
                detail={
                    "message": f"注入异常: {e}",
                    "active_sessions": get_registered_session_ids(),
                    **inject_status(),
                },
            ) from e

        if not ok:
            status = inject_status()
            raise HTTPException(
                status_code=503,
                detail={
                    "message": status.get("inject_hint")
                    or "无可用 OAC 会话或注入失败，请先建立 WebRTC 连接",
                    "active_sessions": status.get("sessions") or [],
                    "inject_state": status.get("inject_state"),
                    "injector_loaded": status.get("injector_loaded"),
                },
            )

        logger.info(
            "control/inject-audio OK: agent={}, avatar={}, sample_rate={}, bytes={}",
            body.agent_name,
            body.avatar_name,
            body.sample_rate,
            len(pcm),
        )
        return {"ok": True, "sample_rate": body.sample_rate, "bytes": len(pcm)}

    @app.get("/control/sessions")
    async def list_sessions() -> Dict[str, Any]:
        status = inject_status()
        return {
            "sessions": status["sessions"],
            "active_avatar": get_active_avatar(),
            "injector_loaded": status["injector_loaded"],
            "session_count": status["session_count"],
            "inject_state": status["inject_state"],
            "inject_hint": status["inject_hint"],
        }

    logger.info(
        "External control APIs registered: "
        "/display, /control/health, /control/download-avatar, "
        "/control/avatar/online|offline, /control/inject-audio, /control/sessions"
    )
