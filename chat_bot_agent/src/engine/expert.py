"""
chat_bot_agent 独立 LLM 推理引擎

封装 OpenAI SDK 客户端，提供流式与非流式 LLM 调用能力。
"""
from __future__ import annotations

import logging
from typing import AsyncIterator

from openai import AsyncOpenAI

from src.config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL

logger = logging.getLogger(__name__)


class ExpertEngine:
    """独立 LLM 推理引擎，封装 OpenAI 客户端。"""

    def __init__(self) -> None:
        logger.info(f"正在初始化 ExpertEngine，模型: {LLM_MODEL}，端点: {LLM_BASE_URL}")
        self.client: AsyncOpenAI = AsyncOpenAI(
            api_key=LLM_API_KEY,
            base_url=LLM_BASE_URL,
        )
        logger.info("ExpertEngine 初始化完成")

    async def chat(
        self,
        messages: list[dict[str, str]],
        system: str | None = None,
        max_tokens: int = 4096,
        stream: bool = True,
    ) -> AsyncIterator[str]:
        """流式调用 LLM，逐块返回生成文本"""
        if not messages:
            raise ValueError("消息列表不能为空")

        logger.info(f"开始流式 LLM 调用，消息数: {len(messages)}，max_tokens: {max_tokens}")

        full_messages: list[dict[str, str]] = []
        if system:
            full_messages.append({"role": "system", "content": system})
        full_messages.extend(messages)

        try:
            if stream:
                response = await self.client.chat.completions.create(
                    model=LLM_MODEL,
                    max_tokens=max_tokens,
                    messages=full_messages,
                    stream=True,
                    extra_body={"enable_thinking": False},
                )
                async for chunk in response:
                    delta = chunk.choices[0].delta
                    if delta.content:
                        yield delta.content
            else:
                response = await self.client.chat.completions.create(
                    model=LLM_MODEL,
                    max_tokens=max_tokens,
                    messages=full_messages,
                    stream=False,
                    extra_body={"enable_thinking": False},
                )
                result = response.choices[0].message.content or ""
                yield result
        except Exception as e:
            logger.error(f"LLM 调用失败: {e}", exc_info=True)
            raise

    async def chat_sync(
        self,
        messages: list[dict[str, str]],
        system: str | None = None,
        max_tokens: int = 4096,
    ) -> str:
        """非流式调用 LLM，返回完整响应文本。"""
        full_messages: list[dict[str, str]] = []
        if system:
            full_messages.append({"role": "system", "content": system})
        full_messages.extend(messages)

        try:
            response = await self.client.chat.completions.create(
                model=LLM_MODEL,
                max_tokens=max_tokens,
                messages=full_messages,
                stream=False,
                extra_body={"enable_thinking": False},
            )
            result = response.choices[0].message.content or ""
            logger.info(f"LLM 非流式调用完成，返回 {len(result)} 字符")
            return result
        except Exception as e:
            logger.error(f"LLM 非流式调用失败: {e}")
            return ""


# ---- 全局单例 ----
_expert_instance: ExpertEngine | None = None


def init_expert_engine() -> None:
    """初始化全局 ExpertEngine 单例"""
    global _expert_instance
    logger.info("正在初始化全局 ExpertEngine 单例...")
    _expert_instance = ExpertEngine()
    logger.info("全局 ExpertEngine 单例初始化完成")


def get_expert_engine() -> ExpertEngine:
    """获取全局 ExpertEngine 单例"""
    if _expert_instance is None:
        raise RuntimeError("ExpertEngine 未初始化，请先调用 init_expert_engine()")
    return _expert_instance
