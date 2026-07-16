"""
TTS 合成服务 —— 调用 OpenAI 兼容 /audio/speech 接口，为 LiteAvatar 口型同步生成音频。
"""

from __future__ import annotations

import base64
import io
import logging
import wave
from typing import Any, Dict, Optional, Tuple

import httpx

logger = logging.getLogger(__name__)

DEFAULT_SAMPLE_RATE = 24000


def _normalize_base_url(base_url: str) -> str:
    url = (base_url or "").strip().rstrip("/")
    if not url:
        raise ValueError("TTS base_url 不能为空")
    return url


def _resolve_tts_endpoint(base_url: str) -> str:
    base = _normalize_base_url(base_url)
    if base.endswith("/audio/speech"):
        return base
    if base.endswith("/v1"):
        return f"{base}/audio/speech"
    return f"{base}/v1/audio/speech"


def _pcm16_from_wav(wav_bytes: bytes, target_rate: int = DEFAULT_SAMPLE_RATE) -> bytes:
    """将 WAV 转为 16-bit PCM；采样率不一致时做简单线性重采样。"""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        channels = wf.getnchannels()
        sample_width = wf.getsampwidth()
        sample_rate = wf.getframerate()
        frames = wf.readframes(wf.getnframes())

    if sample_width != 2:
        raise ValueError(f"不支持的 WAV 位深: {sample_width}")

    import array

    samples = array.array("h")
    samples.frombytes(frames)
    if channels > 1:
        mono = array.array("h")
        for i in range(0, len(samples), channels):
            mono.append(samples[i])
        samples = mono

    if sample_rate != target_rate and len(samples) > 0:
        ratio = target_rate / sample_rate
        new_len = max(1, int(len(samples) * ratio))
        resampled = array.array("h")
        for i in range(new_len):
            src_idx = min(int(i / ratio), len(samples) - 1)
            resampled.append(samples[src_idx])
        samples = resampled

    return samples.tobytes()


async def synthesize_tts(
    text: str,
    *,
    model: str,
    base_url: str,
    api_key: str,
    speaker: str,
    provider: str = "openai",
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    timeout: float | None = None,
) -> Tuple[bytes, int]:
    """
    合成语音并返回 (pcm16_bytes, sample_rate)。
    """
    from src.config import TTS_HTTP_TIMEOUT

    content = (text or "").strip()
    if not content:
        raise ValueError("TTS 文本不能为空")
    if not model:
        raise ValueError("TTS 模型不能为空")
    if not speaker:
        raise ValueError("TTS Speaker 不能为空")

    timeout = float(timeout if timeout is not None else TTS_HTTP_TIMEOUT)

    endpoint = _resolve_tts_endpoint(base_url)
    body: Dict[str, Any] = {
        "model": model,
        "input": content,
        "voice": speaker,
        "speaker": speaker,
        "response_format": "wav",
    }

    headers = {"Content-Type": "application/json"}
    if provider == "anthropic":
        headers["x-api-key"] = api_key
        headers["anthropic-version"] = "2023-06-01"
    else:
        headers["Authorization"] = f"Bearer {api_key}"

    logger.info(
        "TTS 合成开始: model=%s, speaker=%s, endpoint=%s, text_len=%d, timeout=%.0fs",
        model, speaker, endpoint, len(content), timeout,
    )

    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(endpoint, json=body, headers=headers)
        if resp.status_code >= 400:
            snippet = resp.text[:300] if resp.text else ""
            raise RuntimeError(f"TTS 请求失败: HTTP {resp.status_code}, {snippet}")

        audio_bytes = resp.content
        if not audio_bytes:
            raise RuntimeError("TTS 返回空音频")

    pcm = _pcm16_from_wav(audio_bytes, target_rate=sample_rate)
    logger.info("TTS 合成完成: pcm_bytes=%d, sample_rate=%d", len(pcm), sample_rate)
    return pcm, sample_rate


async def synthesize_tts_segmented(
    text: str,
    *,
    model: str,
    base_url: str,
    api_key: str,
    speaker: str,
    provider: str = "openai",
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    max_chars: int | None = None,
    on_segment=None,
) -> Tuple[bytes, int, list[str]]:
    """
    按句分段合成并拼接 PCM。

    on_segment: 可选回调 async (index, total, segment_text, pcm, sample_rate, is_last) -> None
                用于边合成边注入 OAC。
    Returns:
        (concat_pcm, sample_rate, segments)
    """
    from src.config import TTS_SEGMENT_MAX_CHARS
    from src.services.tts_segment import split_tts_segments

    segments = split_tts_segments(text, max_chars=max_chars or TTS_SEGMENT_MAX_CHARS)
    if not segments:
        raise ValueError("TTS 文本不能为空")

    logger.info("TTS 分段合成: segments=%d, max_chars=%s", len(segments), max_chars or TTS_SEGMENT_MAX_CHARS)
    pcm_parts: list[bytes] = []
    out_rate = sample_rate
    for i, seg in enumerate(segments):
        pcm, out_rate = await synthesize_tts(
            seg,
            model=model,
            base_url=base_url,
            api_key=api_key,
            speaker=speaker,
            provider=provider,
            sample_rate=sample_rate,
        )
        pcm_parts.append(pcm)
        if on_segment is not None:
            await on_segment(i, len(segments), seg, pcm, out_rate, i == len(segments) - 1)

    return b"".join(pcm_parts), out_rate, segments


def pcm_to_base64(pcm: bytes) -> str:
    return base64.b64encode(pcm).decode("ascii")
