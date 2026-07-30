"""OpenAvatarChat 外部控制面 API 注册。"""

from __future__ import annotations

import base64
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from loguru import logger
from pydantic import BaseModel, Field

# 同一 digital_human_id 的预热串行化，避免重复 online 并发 clear switch ack
_WARM_INFLIGHT_LOCK = threading.Lock()
_WARM_INFLIGHT: Dict[str, threading.Event] = {}
_WARM_INFLIGHT_RESULT: Dict[str, Any] = {}

from handlers.external_injector.avatar_download_manager import (
    AVATAR_NAME_RE,
    get_download_status,
    job_to_dict,
    resource_exists,
    start_download,
)
from handlers.external_injector.avatar_instance_registry import (
    bind_session,
    get_active_avatars,
    get_instance,
    get_max_instances,
    instance_inject_status,
    is_online,
    list_instances,
    normalize_dh_id,
    register_instance,
    set_warm_worker,
    unregister_instance,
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
    digital_human_id: Optional[str] = None
    text: str = ""
    finish: bool = True
    avatar_name: Optional[str] = None
    agent_name: Optional[str] = None


class AvatarOnlineRequest(BaseModel):
    avatar_name: str = Field(..., description="如 20250408/P1Rr_dybRx_5f4FvVWsSG1hQ")
    digital_human_id: Optional[str] = Field(
        default=None,
        description="数字人编号；上线=注册实例。缺省时回退用 avatar_name 作为 key（兼容旧客户端）",
    )
    cache_in_memory: bool = Field(
        default=False,
        description="上线后预热 LiteAvatar worker，形象常驻该 worker",
    )


class AvatarOfflineRequest(BaseModel):
    avatar_name: Optional[str] = None
    digital_human_id: Optional[str] = None


class BindSessionRequest(BaseModel):
    digital_human_id: str
    session_id: str


def _validate_avatar_name(avatar_name: str) -> str:
    name = (avatar_name or "").strip()
    if not AVATAR_NAME_RE.match(name):
        raise HTTPException(
            status_code=400,
            detail="avatar_name 格式无效，示例：20250408/P1Rr_dybRx_5f4FvVWsSG1hQ",
        )
    return name


def _resolve_dh_id(digital_human_id: Optional[str], avatar_name: Optional[str]) -> str:
    dh = normalize_dh_id(digital_human_id)
    if dh:
        return dh
    name = (avatar_name or "").strip()
    if name:
        return name
    raise HTTPException(status_code=400, detail="digital_human_id 或 avatar_name 至少提供一个")


def _warm_avatar_serialized(
    dh_id: str,
    avatar_name: str,
    preferred_index: Optional[int],
) -> int:
    """
    同一 dh 的预热只跑一份；后来的 online 等待先行结果，避免并发 switch 互相 clear ack。
    """
    from handlers.avatar.liteavatar.avatar_switch import warm_runtime_avatar

    leader = False
    wait_event: Optional[threading.Event] = None
    with _WARM_INFLIGHT_LOCK:
        existing = _WARM_INFLIGHT.get(dh_id)
        if existing is not None:
            wait_event = existing
        else:
            wait_event = threading.Event()
            _WARM_INFLIGHT[dh_id] = wait_event
            _WARM_INFLIGHT_RESULT.pop(dh_id, None)
            leader = True

    if not leader:
        logger.info("avatar warm join in-flight: dh={} avatar={}", dh_id, avatar_name)
        if not wait_event.wait(timeout=200):
            raise TimeoutError(f"等待预热超时: {avatar_name}")
        result = _WARM_INFLIGHT_RESULT.get(dh_id)
        if isinstance(result, Exception):
            raise result
        if not isinstance(result, int):
            raise RuntimeError(f"预热无结果: {avatar_name}")
        return result

    try:
        index = warm_runtime_avatar(avatar_name, preferred_index=preferred_index)
        with _WARM_INFLIGHT_LOCK:
            _WARM_INFLIGHT_RESULT[dh_id] = index
        return index
    except Exception as e:
        with _WARM_INFLIGHT_LOCK:
            _WARM_INFLIGHT_RESULT[dh_id] = e
        raise
    finally:
        with _WARM_INFLIGHT_LOCK:
            ev = _WARM_INFLIGHT.pop(dh_id, None)
            # 结果短暂保留供 join 方读取；下一轮 online 会覆盖
        if ev is not None:
            ev.set()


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
        instances = list_instances()
        active = get_active_avatars()
        return {
            "ok": True,
            "service": "openavatarchat-control",
            # 兼容旧字段：多实例时返回第一个；完整列表见 instances / active_avatars
            "active_avatar": active[0] if active else None,
            "active_avatars": active,
            "instances": instances,
            "instance_count": len(instances),
            "max_instances": get_max_instances(),
            "sessions": status["sessions"],
            "injector_loaded": status["injector_loaded"],
            "session_count": status["session_count"],
            "inject_state": status["inject_state"],
            "inject_hint": status["inject_hint"],
        }

    @app.get("/control/avatar/instances")
    async def list_avatar_instances() -> Dict[str, Any]:
        instances = list_instances()
        return {
            "ok": True,
            "instances": instances,
            "instance_count": len(instances),
            "max_instances": get_max_instances(),
        }

    @app.get("/control/avatar/instance/{digital_human_id}")
    async def get_avatar_instance(digital_human_id: str) -> Dict[str, Any]:
        status = instance_inject_status(digital_human_id)
        status["ok"] = True
        status["max_instances"] = get_max_instances()
        return status

    @app.post("/control/download-avatar")
    async def download_avatar(body: AvatarOnlineRequest) -> Dict[str, Any]:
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
    async def avatar_online(body: AvatarOnlineRequest) -> Dict[str, Any]:
        """上线：在实例表注册 digital_human_id → 实例；可选预热 worker。"""
        avatar_name = _validate_avatar_name(body.avatar_name)
        dh_id = _resolve_dh_id(body.digital_human_id, avatar_name)
        if not resource_exists(avatar_name):
            status = get_download_status(avatar_name)
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "资源未就绪，请先下载",
                    "download_status": status,
                },
            )

        try:
            inst = register_instance(
                dh_id,
                avatar_name,
                cache_in_memory=bool(body.cache_in_memory),
            )
        except ValueError as e:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": str(e),
                    "instances": list_instances(),
                    "max_instances": get_max_instances(),
                },
            ) from e

        warmed = False
        warm_pending = False
        warm_error = None
        warm_index = inst.warm_worker_index
        if body.cache_in_memory:
            # 已预热过同形象：直接复用
            if (
                inst.warm_worker_index is not None
                and inst.avatar_name == avatar_name
            ):
                warm_index = inst.warm_worker_index
                warmed = True
                logger.info(
                    "avatar online warm skipped(already warm): dh={} avatar={} worker_index={}",
                    dh_id, avatar_name, warm_index,
                )
            else:
                # 后台预热：online 立刻返回，避免 Mac CPU 加载模型把 HTTP 拖到 180s 超时
                import asyncio

                async def _bg_warm() -> None:
                    try:
                        idx = await asyncio.to_thread(
                            _warm_avatar_serialized, dh_id, avatar_name, inst.warm_worker_index
                        )
                        set_warm_worker(dh_id, idx)
                        logger.info(
                            "avatar online bg warm ok: dh={} avatar={} worker_index={}",
                            dh_id, avatar_name, idx,
                        )
                    except Exception:
                        logger.exception(
                            "avatar online bg warm failed: dh={} avatar={}",
                            dh_id, avatar_name,
                        )

                asyncio.create_task(_bg_warm())
                warm_pending = True
                logger.info(
                    "avatar online accepted, warm started in background: dh={} avatar={}",
                    dh_id, avatar_name,
                )

        message = "已上线：实例已注册"
        if body.cache_in_memory:
            if warmed:
                message = f"已上线并预热 worker[{warm_index}]"
            elif warm_pending:
                message = "已上线，正在后台预热常驻 worker（可先打开展示页）"
            else:
                message = f"已上线（实例已注册，预热失败: {warm_error}）"

        return {
            "ok": True,
            "online": True,
            "digital_human_id": dh_id,
            "avatar_name": avatar_name,
            "resource_exists": True,
            "instance": inst.to_dict() if hasattr(inst, "to_dict") else get_instance(dh_id).to_dict(),
            "instances": list_instances(),
            "max_instances": get_max_instances(),
            "cache_in_memory": bool(body.cache_in_memory),
            "warmed": warmed,
            "warm_pending": warm_pending,
            "warm_worker_index": warm_index,
            "warm_error": warm_error,
            "active_avatar": avatar_name,
            "active_avatars": get_active_avatars(),
            "switched": warmed,
            "message": message,
        }

    @app.post("/control/avatar/offline")
    async def avatar_offline(body: AvatarOfflineRequest) -> Dict[str, Any]:
        """下线：从实例表注销对应数字人编号。"""
        dh_id = _resolve_dh_id(body.digital_human_id, body.avatar_name)
        removed = unregister_instance(dh_id)
        return {
            "ok": True,
            "online": False,
            "digital_human_id": dh_id,
            "avatar_name": (removed.avatar_name if removed else (body.avatar_name or None)),
            "removed": removed is not None,
            "instances": list_instances(),
            "active_avatars": get_active_avatars(),
            "active_avatar": (get_active_avatars() or [None])[0],
            "message": "已下线：实例已注销" if removed else "实例本不在线，已确认注销",
        }

    @app.post("/control/avatar/bind-session")
    async def avatar_bind_session(body: BindSessionRequest) -> Dict[str, Any]:
        """展示页 WebRTC 连上后，把 session 挂到数字人实例。"""
        dh_id = normalize_dh_id(body.digital_human_id)
        sid = (body.session_id or "").strip()
        if not dh_id or not sid:
            raise HTTPException(status_code=400, detail="digital_human_id 与 session_id 必填")
        if not is_online(dh_id):
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "数字人未上线，无法绑定会话",
                    "digital_human_id": dh_id,
                },
            )
        inst = bind_session(dh_id, sid)
        return {
            "ok": True,
            "digital_human_id": dh_id,
            "session_id": sid,
            "instance": inst.to_dict() if inst else None,
        }

    @app.post("/control/inject-audio")
    async def inject_audio(body: InjectAudioRequest) -> Dict[str, Any]:
        try:
            pcm = base64.b64decode(body.audio_base64)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"audio_base64 解码失败: {e}") from e

        dh_id = normalize_dh_id(body.digital_human_id)
        if dh_id and not is_online(dh_id):
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "数字人未上线，请先上线再注入",
                    "digital_human_id": dh_id,
                    "inject_state": "offline",
                },
            )

        try:
            ok = inject_pcm_to_session(
                pcm_bytes=pcm,
                sample_rate=body.sample_rate,
                session_id=body.session_id,
                digital_human_id=dh_id or None,
                avatar_name=body.avatar_name,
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
                    "digital_human_id": dh_id or None,
                    **inject_status(),
                },
            ) from e

        if not ok:
            per = instance_inject_status(dh_id) if dh_id else inject_status()
            raise HTTPException(
                status_code=503,
                detail={
                    "message": per.get("inject_hint")
                    or "无可用 OAC 会话或注入失败，请先建立 WebRTC 连接",
                    "active_sessions": get_registered_session_ids(),
                    "digital_human_id": dh_id or None,
                    "inject_state": per.get("inject_state"),
                    "injector_loaded": inject_status().get("injector_loaded"),
                    "instance": get_instance(dh_id).to_dict() if dh_id and get_instance(dh_id) else None,
                },
            )

        logger.info(
            "control/inject-audio OK: dh={}, agent={}, avatar={}, sample_rate={}, bytes={}",
            dh_id,
            body.agent_name,
            body.avatar_name,
            body.sample_rate,
            len(pcm),
        )
        return {
            "ok": True,
            "sample_rate": body.sample_rate,
            "bytes": len(pcm),
            "digital_human_id": dh_id or None,
        }

    @app.get("/control/sessions")
    async def list_sessions() -> Dict[str, Any]:
        status = inject_status()
        return {
            "sessions": status["sessions"],
            "instances": list_instances(),
            "active_avatars": get_active_avatars(),
            "active_avatar": (get_active_avatars() or [None])[0],
            "injector_loaded": status["injector_loaded"],
            "session_count": status["session_count"],
            "inject_state": status["inject_state"],
            "inject_hint": status["inject_hint"],
        }

    logger.info(
        "External control APIs registered: "
        "/display, /control/health, /control/download-avatar, "
        "/control/avatar/online|offline|bind-session|instances, "
        "/control/inject-audio, /control/sessions"
    )
