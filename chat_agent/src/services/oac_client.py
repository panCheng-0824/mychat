"""
OpenAvatarChat 控制面客户端 —— 向 OAC 注入 TTS 音频驱动 LiteAvatar 口型。
"""

from __future__ import annotations

import base64
import logging
import os
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

OAC_BASE_URL = os.getenv("OAC_BASE_URL", "http://localhost:8282")
OAC_INJECT_PATH = os.getenv("OAC_INJECT_PATH", "/control/inject-audio")
OAC_VERIFY_SSL = os.getenv("OAC_VERIFY_SSL", "false").lower() in ("1", "true", "yes")


async def inject_avatar_audio(
    *,
    pcm_base64: str,
    sample_rate: int = 24000,
    text: str = "",
    session_id: Optional[str] = None,
    avatar_name: Optional[str] = None,
    agent_name: Optional[str] = None,
    finish: bool = True,
    timeout: float | None = None,
) -> bool:
    """
    将 PCM 音频注入 OpenAvatarChat，驱动 LiteAvatar 口型。

    注意：宿主动画声音由浏览器播放；此处注入主要用于口型，WebRTC 音轨在嵌入页会静音。

    Returns:
        True 注入成功；False 失败（已记录日志，不抛异常以免阻断主对话流）
    """
    from src.config import OAC_INJECT_TIMEOUT

    base = (OAC_BASE_URL or "").rstrip("/")
    if not base:
        logger.warning("OAC_BASE_URL 未配置，跳过音频注入")
        return False

    url = f"{base}{OAC_INJECT_PATH}"
    payload = {
        "audio_base64": pcm_base64,
        "sample_rate": sample_rate,
        "text": text or "",
        "finish": finish,
    }
    if session_id:
        payload["session_id"] = session_id
    if avatar_name:
        payload["avatar_name"] = avatar_name
    if agent_name:
        payload["agent_name"] = agent_name

    req_timeout = float(timeout if timeout is not None else OAC_INJECT_TIMEOUT)

    try:
        async with httpx.AsyncClient(timeout=req_timeout, verify=OAC_VERIFY_SSL) as client:
            resp = await client.post(url, json=payload)
        if resp.status_code >= 400:
            logger.error(
                "OAC 音频注入失败: status=%s, body=%s",
                resp.status_code,
                (resp.text or "")[:300],
            )
            return False
        logger.info(
            "OAC 音频注入成功: agent=%s, avatar=%s, sample_rate=%d",
            agent_name, avatar_name, sample_rate,
        )
        return True
    except Exception as e:
        logger.error("OAC 音频注入异常: %s", e, exc_info=True)
        return False


def encode_pcm_base64(pcm: bytes) -> str:
    return base64.b64encode(pcm).decode("ascii")
