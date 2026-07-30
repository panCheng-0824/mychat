"""
外部音频注入 Handler —— 接收 chat_agent HTTP 推送的 TTS PCM，输出 AVATAR_AUDIO 驱动 LiteAvatar。
"""

from __future__ import annotations

import base64
from typing import Dict, Optional, cast

import numpy as np
from loguru import logger
from pydantic import BaseModel, Field

from chat_engine.common.handler_base import HandlerBase, HandlerBaseInfo, HandlerDataInfo, HandlerDetail
from chat_engine.contexts.handler_context import HandlerContext
from chat_engine.contexts.session_context import SessionContext
from chat_engine.data_models.chat_data.chat_data_model import ChatData
from chat_engine.data_models.chat_data_type import ChatDataType
from chat_engine.data_models.chat_engine_config_data import ChatEngineConfigModel, HandlerBaseConfigModel
from chat_engine.data_models.runtime_data.data_bundle import DataBundle, DataBundleDefinition, DataBundleEntry

# 相对导入：无论本文件被当成 external_injector.* 还是 handlers.external_injector.*，
# session_registry 都作为其子模块加载；真正状态在 sys 单例里，不会分裂。
try:
    from .session_registry import (
        get_registered_session_ids,
        inject_status,
        is_handler_loaded,
        mark_handler_loaded,
        register_context,
        resolve_inject_context,
        unregister_context,
    )
except ImportError:  # pragma: no cover
    from handlers.external_injector.session_registry import (  # type: ignore
        get_registered_session_ids,
        inject_status,
        is_handler_loaded,
        mark_handler_loaded,
        register_context,
        resolve_inject_context,
        unregister_context,
    )

# 兼容旧 import：control_plane 可能 from ...external_injector_handler import get_registered_session_ids
__all__ = [
    "ExternalInjectorConfig",
    "ExternalInjectorContext",
    "ExternalInjectorHandler",
    "get_registered_session_ids",
    "inject_pcm_to_session",
    "inject_status",
    "is_handler_loaded",
    "resolve_inject_context",
]


class ExternalInjectorConfig(HandlerBaseConfigModel, BaseModel):
    sample_rate: int = Field(default=24000)


class ExternalInjectorContext(HandlerContext):
    def __init__(self, session_id: str):
        super().__init__(session_id)
        self.config: Optional[ExternalInjectorConfig] = None
        self.audio_definition: Optional[DataBundleDefinition] = None


def inject_pcm_to_session(
    *,
    pcm_bytes: bytes,
    sample_rate: int,
    session_id: Optional[str] = None,
    text: str = "",
    finish: bool = True,
    digital_human_id: Optional[str] = None,
    avatar_name: Optional[str] = None,
) -> bool:
    """将 16-bit PCM 注入指定会话的 AVATAR_AUDIO 流。优先按 digital_human_id 路由。"""
    target_session = session_id
    try:
        from handlers.external_injector.avatar_instance_registry import (
            resolve_session_id_for_inject,
        )
        target_session = resolve_session_id_for_inject(
            digital_human_id=digital_human_id,
            session_id=session_id,
            avatar_name=avatar_name,
        ) or session_id
    except Exception as e:
        logger.warning("resolve_session_id_for_inject failed: {}", e)

    ctx = resolve_inject_context(target_session)
    if ctx is None:
        logger.warning(
            "ExternalInjector: 无可用会话，跳过注入 dh={} session_id={} status={}",
            digital_human_id,
            target_session,
            inject_status(),
        )
        return False
    if ctx.audio_definition is None or ctx.data_submitter is None:
        logger.warning("ExternalInjector: 会话 {} 尚未就绪", ctx.session_id)
        return False

    if not pcm_bytes:
        logger.warning("ExternalInjector: 空音频，跳过")
        return False

    samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32767.0
    audio = samples[np.newaxis, ...]

    bundle = DataBundle(ctx.audio_definition)
    bundle.set_main_data(audio)
    if text:
        bundle.add_meta("avatar_speech_text", text)

    # ExternalInjector 可能声明了多个 output；裸 DataBundle 会触发
    # "Bare DataBundle is supported only if handler outputs single chat data type"
    # → HTTP 500，chat_agent 降级浏览器播报（有声无口型）
    try:
        ctx.submit_data((ChatDataType.AVATAR_AUDIO, bundle), finish_stream=finish)
    except Exception as e:
        logger.exception(
            "ExternalInjector: submit 失败 session={} err={}",
            ctx.session_id,
            e,
        )
        return False
    logger.info(
        "ExternalInjector: 已注入音频 dh={} session={}, samples={}, sr={}, finish={}",
        digital_human_id,
        ctx.session_id,
        samples.shape[-1],
        sample_rate,
        finish,
    )
    return True


class ExternalInjectorHandler(HandlerBase):
    """将外部 TTS 音频注入 LiteAvatar 管线（输出 AVATAR_AUDIO）。"""

    def __init__(self):
        super().__init__()
        self.sample_rate = 24000

    def get_handler_info(self) -> HandlerBaseInfo:
        return HandlerBaseInfo(config_model=ExternalInjectorConfig)

    def load(self, engine_config: ChatEngineConfigModel, handler_config: Optional[ExternalInjectorConfig] = None):
        cfg = cast(ExternalInjectorConfig, handler_config or ExternalInjectorConfig())
        self.sample_rate = cfg.sample_rate
        mark_handler_loaded(True)
        logger.info("ExternalInjector 已加载: sample_rate={}", self.sample_rate)

    def create_context(self, session_context: SessionContext,
                       handler_config: Optional[ExternalInjectorConfig] = None) -> HandlerContext:
        cfg = cast(ExternalInjectorConfig, handler_config or ExternalInjectorConfig())
        ctx = ExternalInjectorContext(session_context.session_info.session_id)
        ctx.config = cfg

        definition = DataBundleDefinition()
        definition.add_entry(DataBundleEntry.create_audio_entry("avatar_audio", 1, cfg.sample_rate))
        definition.lockdown()
        ctx.audio_definition = definition

        register_context(ctx.session_id, ctx)
        try:
            from handlers.external_injector.avatar_instance_registry import (
                bind_session,
                get_instance_fuzzy,
                parse_dh_from_session_id,
            )
            dh_token = parse_dh_from_session_id(ctx.session_id)
            if dh_token:
                inst = get_instance_fuzzy(dh_token)
                if inst is not None:
                    bind_session(inst.digital_human_id, ctx.session_id)
        except Exception as e:
            logger.warning("ExternalInjector bind_session skipped: {}", e)
        logger.info(
            "ExternalInjector 会话已注册: {} | {}",
            ctx.session_id,
            inject_status(),
        )
        return ctx

    def start_context(self, session_context: SessionContext, handler_context: HandlerContext):
        pass

    def get_handler_detail(self, session_context: SessionContext, context: HandlerContext) -> HandlerDetail:
        context = cast(ExternalInjectorContext, context)
        # 只声明 AVATAR_AUDIO，避免多 output 时裸 DataBundle 提交失败
        outputs = {
            ChatDataType.AVATAR_AUDIO: HandlerDataInfo(
                type=ChatDataType.AVATAR_AUDIO,
                definition=context.audio_definition,
            ),
        }
        return HandlerDetail(inputs={}, outputs=outputs)

    def handle(self, context: HandlerContext, inputs: ChatData,
               output_definitions: Dict[ChatDataType, HandlerDataInfo]):
        # 纯外部注入，不处理管线输入
        return

    def destroy_context(self, context: HandlerContext):
        context = cast(ExternalInjectorContext, context)
        unregister_context(context.session_id)
        try:
            from handlers.external_injector.avatar_instance_registry import unbind_session
            unbind_session(context.session_id)
        except Exception as e:
            logger.warning("ExternalInjector unbind_session skipped: {}", e)
        logger.info("ExternalInjector 会话已注销: {}", context.session_id)
