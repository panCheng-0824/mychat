"""
TTS 调度器 —— 解耦 LLM 输出与 TTS 合成。

LLM 输出完整文本 → Dispatcher 按句切分 → 入队 → 单 Worker 串行消费。
只保留 stream 模式：逐段合成 → 推 tts_segment SSE 事件 → 前端排队播放。

LiveAct 模式：tts_segment 不含音频（视频流自带音轨），合成后回调提交 GPU。

用法：

  dispatcher = build_tts_dispatcher(
      agent_def=..., stream_queue=..., emit_process=...,
      liveact_enabled=False,
      on_segment_tts_done=None,          # LiveAct 回调：(pcm, index, total) → None
  )
  await dispatcher.dispatch(full_text)  # → None
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Coroutine, Dict, Optional

from src.services.tts_service import synthesize_tts, pcm_to_base64, _fetch_ref_audio_base64, DEFAULT_SAMPLE_RATE
from src.services.tts_segment import split_tts_segments
from src.config import TTS_HTTP_TIMEOUT

logger = logging.getLogger(__name__)

# ── 回调类型 ──────────────────────────────────────────────

# on_segment_tts_done(pcm: bytes, seg_index: int, seg_total: int) → None
OnSegmentTtsDone = Callable[[bytes, int, int], Coroutine[Any, Any, None]]


# ── 分段数据 ──────────────────────────────────────────────


class _SegmentItem:
    """队列中的单个分段。"""
    __slots__ = ("index", "total", "text")

    def __init__(self, index: int, total: int, text: str):
        self.index = index
        self.total = total
        self.text = text


# ── TtsDispatcher ─────────────────────────────────────────


class TtsDispatcher:
    """
    TTS 调度器（stream-only）。

    职责：
      1. 接收 LLM 完整输出文本
      2. 按句切分为分段列表
      3. 单 Worker 串行消费（逐段 await synthesize_tts → 下一段）
      4. 每段合成后推 tts_segment SSE 事件

    LiveAct 模式：
      - tts_segment 不含 audio_base64（视频流自带音轨）
      - 每段 TTS 完成后串行 await 回调 on_segment_tts_done(pcm, index, total)
      - 回调内等待 GPU 轮询完成、推送 liveact_stream 后再处理下一段 TTS

    特点：
      - 同一 Dispatcher 实例内 Worker 严格串行，TTS 请求永不并发
      - 支持 clone / preset 两种 TTS 模式
    """

    def __init__(
        self,
        *,
        agent_name: str,
        agent_def: Dict[str, Any],
        stream_queue: Optional[asyncio.Queue],
        emit_process: Callable[..., Coroutine[Any, Any, None]],
        liveact_enabled: bool = False,
        liveact_mode: str = "api",
        on_segment_tts_done: Optional[OnSegmentTtsDone] = None,
    ):
        self._agent_name = agent_name
        self._agent_def = agent_def
        self._stream_queue = stream_queue
        self._emit = emit_process
        self._liveact_enabled = liveact_enabled
        self._liveact_mode = liveact_mode
        self._on_segment_tts_done = on_segment_tts_done

        # 从 agent_def 中提取 TTS 配置（一次性解析）
        self._tts_model: str = agent_def.get("tts_model", "")
        self._tts_base_url: str = agent_def.get("tts_base_url", "")
        self._tts_api_key: str = agent_def.get("tts_api_key", "")
        self._tts_provider: str = agent_def.get("tts_provider", "openai")
        self._speaker: str = (agent_def.get("tts_speaker") or agent_def.get("tts_model_speaker") or "").strip()
        self._tts_mode: str = (agent_def.get("tts_mode") or "clone").strip().lower()
        self._tts_instruct: Optional[str] = (agent_def.get("tts_instruct") or "").strip() or None
        self._tts_language: Optional[str] = (agent_def.get("tts_language") or "").strip() or None
        self._ref_audio_url: str = (agent_def.get("tts_ref_audio_url") or "").strip()
        self._ref_text: str = (agent_def.get("tts_ref_text") or "").strip()

        # clone 模式参考音缓存（只拉一次）
        self._clone_b64: Optional[str] = None
        # 分段队列 + 哨兵
        self._seg_queue: asyncio.Queue[Optional[_SegmentItem]] = asyncio.Queue()
        # 是否已启动
        self._started: bool = False
        # LiveAct 串行模式：逐段 await 等待 GPU 完成后再处理下一段

    # ── 公共接口 ──────────────────────────────────────────

    def is_configured(self) -> bool:
        """检查 TTS 配置是否完整。"""
        return bool(self._speaker and self._tts_model and self._tts_base_url and self._tts_api_key)

    async def dispatch(
        self,
        full_text: str,
        *,
        round_index: int = 0,
        message_id: str = "",
        max_chars: int = 80,
    ) -> None:
        """
        入口：LLM 完成后调用，传入完整回复文本。

        - 每段合成后 stream_queue.put(tts_segment)（LiveAct 模式不含音频）
        - 完成后 stream_queue.put(done)
        """
        if self._started:
            logger.warning("[tts-dispatcher] %s dispatch 已被调用，跳过重复", self._agent_name)
            return
        self._started = True

        if not self.is_configured():
            logger.warning("[tts-dispatcher] %s TTS 未配置完整，跳过", self._agent_name)
            await self._push_done(round_index, message_id)
            return

        # 预拉取参考音（clone 模式）
        await self._prefetch_clone()

        # 切分 + 校验
        segments = split_tts_segments(full_text, max_chars=max_chars)
        if not segments:
            logger.warning("[tts-dispatcher] %s 切分后为空 | text_len=%d", self._agent_name, len(full_text))
            await self._push_done(round_index, message_id)
            return

        logger.info(
            "[tts-dispatcher] %s 分段结果: %d 段 → %s  liveact=%s",
            self._agent_name, len(segments),
            [s[:30] + ("…" if len(s) > 30 else "") for s in segments],
            self._liveact_enabled,
        )

        await self._emit(
            phase="tts",
            content=f"开始 TTS · {len(segments)} 段 · speaker={self._speaker or '-'}"
                    + (" · liveact" if self._liveact_enabled else ""),
            agent_name=self._agent_name,
            round_index=round_index,
        )

        # 入队
        total = len(segments)
        for i, seg in enumerate(segments):
            await self._seg_queue.put(_SegmentItem(i, total, seg))
        await self._seg_queue.put(None)  # 哨兵

        # 启动 Worker，阻塞等待所有分段 TTS 完成
        await self._worker(round_index, message_id)

        await self._push_done(round_index, message_id)

    # ── Worker ────────────────────────────────────────────

    async def _worker(self, round_index: int, message_id: str) -> None:
        """
        串行 Worker：从队列逐段取出 → TTS 合成 → 推 tts_segment → 下一段。

        - 普通模式：tts_segment 含 audio_base64
        - LiveAct 模式：tts_segment 不含 audio_base64，回调 on_segment_tts_done
        """
        out_rate = DEFAULT_SAMPLE_RATE
        segment_count = 0

        while True:
            item = await self._seg_queue.get()
            if item is None:
                break

            seg = item
            logger.info(
                "[tts-dispatcher] %s 处理段 %d/%d: \"%s\"",
                self._agent_name, seg.index + 1, seg.total, seg.text[:60],
            )

            await self._emit(
                phase="tts",
                content=f"TTS 合成 {seg.index + 1}/{seg.total} · {seg.text[:30]}…",
                agent_name=self._agent_name,
                round_index=round_index,
            )

            try:
                pcm, out_rate = await self._synthesize_one(seg.text)
            except Exception as e:
                logger.error(
                    "[tts-dispatcher] %s 段 %d/%d TTS 失败: %s",
                    self._agent_name, seg.index + 1, seg.total, e,
                )
                await self._emit(
                    phase="tts",
                    content=f"TTS 段 {seg.index + 1}/{seg.total} 失败: {str(e)[:120]}",
                    level="warn",
                    agent_name=self._agent_name,
                    round_index=round_index,
                )
                self._seg_queue.task_done()
                continue

            segment_count += 1

            # ★ 构造 tts_segment 事件（LiveAct 模式不含音频）
            event: Dict[str, Any] = {
                "agent_name": self._agent_name,
                "type": "tts_segment",
                "segment_text": seg.text,
                "segment_index": seg.index,
                "segment_total": seg.total,
                "round": round_index,
                "message_id": message_id,
            }

            if self._liveact_enabled:
                if self._liveact_mode == "local":
                    # 本地模式：视频无音轨，前端分开播 TTS 音频 + 视频
                    audio_b64 = pcm_to_base64(pcm)
                    event["audio_base64"] = audio_b64
                    event["sample_rate"] = out_rate
                    event["content_type"] = "audio/pcm"
                else:
                    # API 模式：视频流自带音轨，前端只展示字幕
                    event["content_type"] = "text/plain"
                # ★ 串行提交 LiveAct：等待当前段 GPU 完成后再处理下一段 TTS
                if self._on_segment_tts_done:
                    await self._on_segment_tts_done(pcm, seg.index, seg.total)
            else:
                # 普通模式：前端播放 PCM 音频
                audio_b64 = pcm_to_base64(pcm)
                event["audio_base64"] = audio_b64
                event["sample_rate"] = out_rate
                event["content_type"] = "audio/pcm"

            if self._stream_queue:
                await self._stream_queue.put(event)

            await self._emit(
                phase="tts",
                content=f"TTS 段 {seg.index + 1}/{seg.total} · {len(seg.text)} 字 · pcm={len(pcm)}",
                agent_name=self._agent_name,
                round_index=round_index,
            )

            self._seg_queue.task_done()

        await self._emit(
            phase="tts",
            content=f"TTS 完成 · {segment_count} 段",
            agent_name=self._agent_name,
            round_index=round_index,
        )

    # ── 内部方法 ──────────────────────────────────────────

    async def _synthesize_one(self, text: str):
        """合成单段文本，参数统一从 self 取。"""
        return await synthesize_tts(
            text,
            model=self._tts_model,
            base_url=self._tts_base_url,
            api_key=self._tts_api_key,
            speaker=self._speaker,
            provider=self._tts_provider,
            sample_rate=DEFAULT_SAMPLE_RATE,
            ref_audio_base64=self._clone_b64 or None,
            ref_text=self._ref_text or None,
            tts_mode=self._tts_mode,
            tts_instruct=self._tts_instruct,
            tts_language=self._tts_language,
        )

    async def _prefetch_clone(self) -> None:
        """clone 模式：预拉取参考音频 base64（仅调用一次，结果缓存）。"""
        if self._tts_mode != "clone" or not self._ref_audio_url or self._clone_b64 is not None:
            return
        try:
            self._clone_b64 = await _fetch_ref_audio_base64(self._ref_audio_url, float(TTS_HTTP_TIMEOUT))
            logger.info(
                "[tts-dispatcher] %s 参考音频已缓存: url=%s, b64_len=%d",
                self._agent_name, self._ref_audio_url, len(self._clone_b64),
            )
        except Exception as e:
            logger.warning("[tts-dispatcher] %s 参考音频拉取失败: %s", self._agent_name, e)

    async def _push_done(self, round_index: int, message_id: str) -> None:
        """推送 done 事件到 stream_queue。"""
        if self._stream_queue:
            await self._stream_queue.put({
                "agent_name": self._agent_name,
                "type": "done",
                "round": round_index,
                "message_id": message_id,
            })


# ── 工厂函数 ──────────────────────────────────────────────


def build_tts_dispatcher(
    *,
    agent_name: str,
    agent_def: Dict[str, Any],
    stream_queue: Optional[asyncio.Queue],
    emit_process: Callable[..., Coroutine[Any, Any, None]],
    liveact_enabled: bool = False,
    liveact_mode: str = "api",
    on_segment_tts_done: Optional[OnSegmentTtsDone] = None,
) -> TtsDispatcher:
    """
    工厂函数：从 agent_def 构建 TtsDispatcher 实例。

    Args:
        agent_name: agent 名称（用于日志）
        agent_def: agent 配置 dict
        stream_queue: SSE 事件队列
        emit_process: 进度回调函数
        liveact_enabled: 是否 LiveAct 模式
        liveact_mode: LiveAct 模式 — "api"(实时 GPU) 或 "local"(本地 TS 拼合)
        on_segment_tts_done: LiveAct 回调，每段 TTS 完成后调用（pcm, index, total）

    Returns:
        已就绪的 TtsDispatcher 实例，调用 .dispatch(full_text) 即可
    """
    return TtsDispatcher(
        agent_name=agent_name,
        agent_def=agent_def,
        stream_queue=stream_queue,
        emit_process=emit_process,
        liveact_enabled=liveact_enabled,
        liveact_mode=liveact_mode,
        on_segment_tts_done=on_segment_tts_done,
    )
