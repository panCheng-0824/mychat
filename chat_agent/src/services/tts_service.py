"""
TTS 合成服务 —— 调用 OpenAI 兼容 /audio/speech 接口，为 LiteAvatar 口型同步生成音频。
支持 Qwen3-TTS Base 克隆：ref_audio (base64) + ref_text。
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


def _strip_data_url_b64(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("data:") and "," in text:
        return text.split(",", 1)[1]
    return text


async def _fetch_ref_audio_base64(ref_audio_url: str, timeout: float) -> str:
    url = (ref_audio_url or "").strip()
    if not url:
        raise ValueError("tts_ref_audio_url 为空")
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.get(url)
        if resp.status_code >= 400:
            raise RuntimeError(f"拉取参考音频失败: HTTP {resp.status_code}")
        raw = resp.content
        if not raw:
            raise RuntimeError("参考音频为空")
        wav = await _ensure_wav_bytes(raw)
        return base64.b64encode(wav).decode("ascii")


def _looks_like_wav(data: bytes) -> bool:
    return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"


async def _ensure_wav_bytes(data: bytes) -> bytes:
    """oMLX 将 ref_audio 落盘为 .wav；mp3 等内容会导致 could not open/decode file。"""
    if _looks_like_wav(data):
        return data
    import asyncio
    import tempfile
    from pathlib import Path

    suffix = ".mp3"
    if data[:3] == b"ID3" or (len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0):
        suffix = ".mp3"
    elif data[:4] == b"OggS":
        suffix = ".ogg"
    elif len(data) >= 4 and data[0:4] == b"\x1a\x45\xdf\xa3":
        suffix = ".webm"

    ffmpeg = _resolve_ffmpeg()
    with tempfile.TemporaryDirectory(prefix="tts-ref-") as td:
        in_path = Path(td) / f"in{suffix}"
        out_path = Path(td) / "out.wav"
        in_path.write_bytes(data)
        proc = await asyncio.create_subprocess_exec(
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(in_path),
            "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le",
            str(out_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await proc.communicate()
        if proc.returncode != 0 or not out_path.exists():
            msg = (out or b"").decode("utf-8", errors="ignore")[:200]
            raise RuntimeError(f"参考音频转 WAV 失败（需 ffmpeg）: {msg or proc.returncode}")
        wav = out_path.read_bytes()
        if not _looks_like_wav(wav):
            raise RuntimeError("转码结果不是有效 WAV")
        logger.info("参考音频已转 WAV: in=%d out=%d suffix=%s", len(data), len(wav), suffix)
        return wav


def _resolve_ffmpeg() -> str:
    import os
    import shutil
    from pathlib import Path

    env = (os.getenv("FFMPEG_PATH") or "").strip()
    if env:
        return env
    which = shutil.which("ffmpeg")
    if which:
        return which
    home = Path.home()
    for c in (
        "/opt/homebrew/bin/ffmpeg",
        "/usr/local/bin/ffmpeg",
        str(home / "miniconda3/bin/ffmpeg"),
        str(home / "anaconda3/bin/ffmpeg"),
    ):
        if Path(c).is_file():
            return c
    return "ffmpeg"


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
    ref_audio_base64: str | None = None,
    ref_text: str | None = None,
    ref_audio_url: str | None = None,
    tts_mode: str = "clone",
    tts_instruct: str | None = None,
    tts_language: str | None = None,
) -> Tuple[bytes, int]:
    """
    合成语音并返回 (pcm16_bytes, sample_rate)。

    - clone 模式：使用 ref_audio + ref_text 进行音色克隆
    - preset 模式：使用 speaker + instruct + language 调用预设音色（CustomVoice）
    """
    from src.config import TTS_HTTP_TIMEOUT

    content = (text or "").strip()
    if not content:
        raise ValueError("TTS 文本不能为空")
    if not model:
        raise ValueError("TTS 模型不能为空")

    timeout = float(timeout if timeout is not None else TTS_HTTP_TIMEOUT)
    tts_mode = (tts_mode or "clone").strip().lower()

    clone_b64 = _strip_data_url_b64(ref_audio_base64 or "")
    clone_text = (ref_text or "").strip()
    if tts_mode == "clone":
        if not clone_b64 and (ref_audio_url or "").strip():
            clone_b64 = await _fetch_ref_audio_base64(ref_audio_url, timeout)
        if clone_b64 and not clone_text:
            raise ValueError("提供参考音频时必须同时提供 ref_text")

    speaker = (speaker or "").strip()
    if not speaker and not clone_b64:
        raise ValueError("TTS Speaker 不能为空")

    endpoint = _resolve_tts_endpoint(base_url)
    body: Dict[str, Any] = {
        "model": model,
        "input": content,
        "response_format": "wav",
    }
    if speaker:
        body["voice"] = speaker
        body["speaker"] = speaker
    if tts_mode == "clone" and clone_b64:
        body["ref_audio"] = clone_b64
        body["ref_text"] = clone_text
    # preset 模式：传递 instruct 和 language 给上游模型服务
    if tts_mode == "preset":
        body["tts_mode"] = "preset"
        instruct = (tts_instruct or "").strip()
        if instruct:
            body["instruct"] = instruct
        language = (tts_language or "").strip()
        if language:
            body["language"] = language

    headers = {"Content-Type": "application/json"}
    if provider == "anthropic":
        headers["x-api-key"] = api_key
        headers["anthropic-version"] = "2023-06-01"
    else:
        headers["Authorization"] = f"Bearer {api_key}"

    logger.info(
        "TTS 合成开始: model=%s, mode=%s, speaker=%s, clone=%s, endpoint=%s, text_len=%d, timeout=%.0fs",
        model, tts_mode, speaker or "-", "yes" if clone_b64 else "no", endpoint, len(content), timeout,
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
    ref_audio_base64: str | None = None,
    ref_text: str | None = None,
    ref_audio_url: str | None = None,
    tts_mode: str = "clone",
    tts_instruct: str | None = None,
    tts_language: str | None = None,
) -> Tuple[bytes, int, list[str]]:
    """
    按句分段合成并拼接 PCM。
    克隆参考音只拉取一次，各段复用。
    """
    from src.config import TTS_HTTP_TIMEOUT, TTS_SEGMENT_MAX_CHARS
    from src.services.tts_segment import split_tts_segments

    segments = split_tts_segments(text, max_chars=max_chars or TTS_SEGMENT_MAX_CHARS)
    if not segments:
        raise ValueError("TTS 文本不能为空")

    tts_mode = (tts_mode or "clone").strip().lower()
    timeout = float(TTS_HTTP_TIMEOUT)
    clone_b64 = _strip_data_url_b64(ref_audio_base64 or "")
    clone_text = (ref_text or "").strip()
    if tts_mode == "clone" and not clone_b64 and (ref_audio_url or "").strip():
        clone_b64 = await _fetch_ref_audio_base64(ref_audio_url, timeout)
        logger.info("TTS 参考音频已缓存: url=%s, b64_len=%d", ref_audio_url, len(clone_b64))

    logger.info("TTS 分段合成: segments=%d, max_chars=%s, mode=%s, clone=%s",
                len(segments), max_chars or TTS_SEGMENT_MAX_CHARS, tts_mode, "yes" if clone_b64 else "no")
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
            ref_audio_base64=clone_b64 or None,
            ref_text=clone_text or None,
            tts_mode=tts_mode,
            tts_instruct=tts_instruct,
            tts_language=tts_language,
        )
        pcm_parts.append(pcm)
        if on_segment is not None:
            await on_segment(i, len(segments), seg, pcm, out_rate, i == len(segments) - 1)

    return b"".join(pcm_parts), out_rate, segments


def pcm_to_base64(pcm: bytes) -> str:
    return base64.b64encode(pcm).decode("ascii")
