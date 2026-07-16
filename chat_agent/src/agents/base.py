"""
LLM 调用封装模块

基于 OpenAI SDK / Anthropic Messages API 封装 LLM 调用，支持流式和非流式两种模式。
"""
from __future__ import annotations

import json
import logging
from typing import AsyncIterator

import httpx
from openai import AsyncOpenAI

logger = logging.getLogger(__name__)

ANTHROPIC_VERSION = "2023-06-01"


def _llm_http_timeout() -> float:
    try:
        from src.config import LLM_HTTP_TIMEOUT
        return float(LLM_HTTP_TIMEOUT)
    except Exception:
        return 300.0


def resolve_anthropic_endpoint(base_url: str) -> str:
    """解析 Anthropic Messages API 完整 URL（与 Java ModelConnectivityService 一致）。"""
    url = base_url.rstrip("/")
    if url.endswith("/messages"):
        return url
    return f"{url}/messages"


class BaseAgent:
    """LLM 调用基类，封装 OpenAI 与 Anthropic 客户端。"""

    def __init__(self, api_key: str = "", base_url: str = "", model: str = "", provider: str = "") -> None:
        # 仅使用传入的 DB 默认模型配置，不做环境变量兜底
        self._api_key = api_key
        self._base_url = base_url
        self._model = model or ""
        self._provider = (provider or "").strip().lower()

        if not api_key:
            logger.warning("未提供默认模型配置，系统级 LLM 调用将依赖角色绑定的模型")
            self._client = None
        else:
            self._client = AsyncOpenAI(
                base_url=base_url,
                api_key=api_key,
                timeout=_llm_http_timeout(),
            )
        logger.info("LLM 客户端初始化完成，base_url=%s，model=%s，provider=%s", base_url, model, self._provider)

    def _resolve_config(
        self,
        model: str,
        base_url: str,
        api_key: str,
        provider: str,
    ) -> tuple[str, str, str, str]:
        """解析最终使用的模型配置；未传完整三要素时回退实例默认值。"""
        if model and base_url and api_key:
            resolved_provider = (provider or "openai").strip().lower()
            return model, base_url, api_key, resolved_provider
        return self._model, self._base_url, self._api_key, self._provider or "openai"

    async def chat(
        self,
        messages: list[dict[str, str]],
        max_tokens: int = 4096,
        system: str = "",
        stream: bool = True,
        model: str = "",
        base_url: str = "",
        api_key: str = "",
        provider: str = "",
    ) -> AsyncIterator[str]:
        """
        流式发送消息并逐块返回 LLM 响应文本。

        支持 per-agent 模型覆盖：传入 model/base_url/api_key 时使用指定配置，
        provider=anthropic 时走 Anthropic Messages API，否则走 OpenAI 兼容接口。
        """
        model_name, resolved_base_url, resolved_api_key, resolved_provider = self._resolve_config(
            model, base_url, api_key, provider
        )
        try:
            if resolved_provider == "anthropic":
                logger.debug(
                    "使用 Anthropic 模型: model=%s, endpoint=%s",
                    model_name,
                    resolve_anthropic_endpoint(resolved_base_url),
                )
                async for text in self._anthropic_chat_stream(
                    messages=messages,
                    system=system,
                    max_tokens=max_tokens,
                    model=model_name,
                    base_url=resolved_base_url,
                    api_key=resolved_api_key,
                ):
                    yield text
                return

            client = self._client
            if model and base_url and api_key:
                client = AsyncOpenAI(
                    base_url=resolved_base_url,
                    api_key=resolved_api_key,
                    timeout=_llm_http_timeout(),
                )
                logger.debug(
                    "使用 OpenAI 兼容模型: model=%s, base_url=%s",
                    model_name,
                    resolved_base_url,
                )
            elif client is None:
                raise RuntimeError(
                    "LLM_API_KEY 未设置且未提供角色绑定模型配置，无法创建 LLM 客户端"
                )

            full_messages: list[dict[str, str]] = []
            if system:
                full_messages.append({"role": "system", "content": system})
            full_messages.extend(messages)

            if stream:
                response = await client.chat.completions.create(
                    model=model_name,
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
                response = await client.chat.completions.create(
                    model=model_name,
                    max_tokens=max_tokens,
                    messages=full_messages,
                    stream=False,
                    extra_body={"enable_thinking": False},
                )
                text = response.choices[0].message.content or ""
                yield text
        except Exception as e:
            logger.error(
                "LLM 调用失败: provider=%s, model=%s, base_url=%s, error=%s",
                resolved_provider,
                model_name,
                resolved_base_url,
                str(e),
                exc_info=True,
            )
            raise

    async def chat_sync(
        self,
        messages: list[dict[str, str]],
        max_tokens: int = 4096,
        system: str = "",
        model: str = "",
        base_url: str = "",
        api_key: str = "",
        provider: str = "",
        json_mode: bool = False,
        json_schema: dict | None = None,
    ) -> str:
        """非流式调用 LLM，返回完整响应文本。支持 per-agent 模型覆盖。

        Args:
            json_mode: 若为 True，强制 LLM 输出 JSON 格式。
                       Anthropic 路径通过 prefill 实现，OpenAI 路径通过 response_format 实现。
            json_schema: 可选的 JSON Schema 字典（OpenAI 结构化输出格式）。
                         传入时使用 response_format: {"type": "json_schema", "json_schema": {...}}
                         比 json_mode 更严格，确保输出符合指定 schema。
        """
        model_name, resolved_base_url, resolved_api_key, resolved_provider = self._resolve_config(
            model, base_url, api_key, provider
        )
        try:
            if resolved_provider == "anthropic":
                return await self._anthropic_chat_sync(
                    messages=messages,
                    system=system,
                    max_tokens=max_tokens,
                    model=model_name,
                    base_url=resolved_base_url,
                    api_key=resolved_api_key,
                    json_mode=json_mode,
                    json_schema=json_schema,
                )

            client = self._client
            if model and base_url and api_key:
                client = AsyncOpenAI(
                    base_url=resolved_base_url,
                    api_key=resolved_api_key,
                    timeout=_llm_http_timeout(),
                )
            elif client is None:
                raise RuntimeError(
                    "LLM_API_KEY 未设置且未提供角色绑定模型配置，无法创建 LLM 客户端"
                )

            full_messages: list[dict[str, str]] = []
            if system:
                full_messages.append({"role": "system", "content": system})
            full_messages.extend(messages)

            # DeepSeek 要求使用 response_format: json_object 时 prompt 中必须出现 "json" 字样
            if json_mode:
                all_text = " ".join(m.get("content", "") for m in full_messages)
                if "json" not in all_text.lower():
                    for m in reversed(full_messages):
                        if m.get("role") == "user":
                            m["content"] = m["content"] + "\n请用 JSON 格式输出。"
                            logger.debug("LLM 非流式：自动追加 JSON 提示词（DeepSeek 兼容）")
                            break

            is_deepseek = "deepseek" in model_name.lower()
            extra_body: dict[str, object] = {}
            # DeepSeek V4 推理模型在 json_mode 下需要 thinking 才能正常输出
            if not (is_deepseek and (json_mode or json_schema)):
                extra_body["enable_thinking"] = False
            create_kwargs: dict[str, object] = {
                "model": model_name,
                "max_tokens": max_tokens,
                "messages": full_messages,
                "stream": False,
                "extra_body": extra_body,
            }
            if json_schema and not is_deepseek:
                # OpenAI 结构化输出（DeepSeek 不支持 json_schema，跳过）
                create_kwargs["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": json_schema.get("name", "response"),
                        "strict": True,
                        "schema": json_schema.get("schema", json_schema),
                    },
                }
            elif json_mode or (json_schema and is_deepseek):
                create_kwargs["response_format"] = {"type": "json_object"}
            response = await client.chat.completions.create(**create_kwargs)  # type: ignore[arg-type]
            result = response.choices[0].message.content or ""
            # DeepSeek V4 等推理模型可能把内容放在 reasoning_content 字段
            if not result:
                reasoning = getattr(response.choices[0].message, "reasoning_content", None)
                if reasoning:
                    result = reasoning or ""
                    logger.info("LLM 非流式：从 reasoning_content 获取内容，%d 字符", len(result))
            # 仍为空则记录完整响应结构以便排查
            if not result:
                logger.warning(
                    "LLM 非流式：返回空内容！model=%s, finish_reason=%s, raw_message=%s",
                    model_name,
                    response.choices[0].finish_reason,
                    str(response.choices[0].message)[:500],
                )
            logger.info("LLM 非流式调用完成，返回 %d 字符%s", len(result), " (json_mode)" if json_mode else "")
            return result
        except Exception as e:
            logger.error(
                "LLM 非流式调用失败: provider=%s, model=%s, base_url=%s, error=%s",
                resolved_provider,
                model_name,
                resolved_base_url,
                str(e),
                exc_info=True,
            )
            return ""

    async def _anthropic_chat_stream(
        self,
        messages: list[dict[str, str]],
        system: str,
        max_tokens: int,
        model: str,
        base_url: str,
        api_key: str,
    ) -> AsyncIterator[str]:
        """Anthropic Messages API 流式调用。"""
        endpoint = resolve_anthropic_endpoint(base_url)
        body: dict[str, object] = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": messages,
            "stream": True,
        }
        if system:
            body["system"] = system

        headers = {
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=_llm_http_timeout(), proxy=None) as client:
            async with client.stream("POST", endpoint, headers=headers, json=body) as resp:
                if resp.status_code >= 400:
                    body_text = await resp.aread()
                    raise RuntimeError(
                        f"Anthropic API HTTP {resp.status_code}: "
                        f"{body_text.decode(errors='replace')[:300]}"
                    )
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    payload = line[6:].strip()
                    if not payload or payload == "[DONE]":
                        continue
                    try:
                        event = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    if event.get("type") != "content_block_delta":
                        continue
                    delta = event.get("delta", {})
                    if delta.get("type") == "text_delta":
                        text = delta.get("text", "")
                        if text:
                            yield text

    async def _anthropic_chat_sync(
        self,
        messages: list[dict[str, str]],
        system: str,
        max_tokens: int,
        model: str,
        base_url: str,
        api_key: str,
        json_mode: bool = False,
        json_schema: dict | None = None,
    ) -> str:
        """Anthropic Messages API 非流式调用。

        Args:
            json_mode: 若为 True，强制输出 JSON。
                       Claude 模型使用 assistant prefill，
                       非 Claude 模型（DeepSeek 等）使用 response_format。
            json_schema: 可选的 JSON Schema，用于 response_format: json_schema。
        """
        endpoint = resolve_anthropic_endpoint(base_url)
        is_claude = "claude" in model.lower()

        # ---- JSON 模式处理：Claude prefill vs OpenAI response_format ----
        json_prefill = json_mode and is_claude
        if json_prefill:
            # Anthropic 官方 prefill：追加 assistant 消息 {"role": "assistant", "content": "{"}
            messages = list(messages)
            messages.append({"role": "assistant", "content": "{"})

        body: dict[str, object] = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": messages,
        }
        if system:
            body["system"] = system
        # 非 Claude 模型（DeepSeek 等）：使用 OpenAI 风格的 response_format 强制 JSON
        if (json_mode or json_schema) and not is_claude:
            is_deepseek_body = "deepseek" in model.lower()
            if json_schema and not is_deepseek_body:
                body["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": json_schema.get("name", "response"),
                        "strict": True,
                        "schema": json_schema.get("schema", json_schema),
                    },
                }
            else:
                body["response_format"] = {"type": "json_object"}
            # DeepSeek 要求 prompt 含 "json" 才能启用 response_format: json_object
            all_text = system + " " + " ".join(
                m.get("content", "") for m in messages if isinstance(m, dict)
            )
            if "json" not in all_text.lower():
                for m in reversed(messages):
                    if isinstance(m, dict) and m.get("role") == "user":
                        m["content"] = m["content"] + "\n请用 JSON 格式输出。"
                        logger.debug("Anthropic 非流式：自动追加 JSON 提示词（DeepSeek 兼容）")
                        break

        headers = {
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=_llm_http_timeout(), proxy=None) as client:
            resp = await client.post(endpoint, headers=headers, json=body)
            if resp.status_code >= 400:
                logger.error(
                    "Anthropic API 错误: HTTP %s, body=%s",
                    resp.status_code,
                    resp.text[:300],
                )
                resp.raise_for_status()
            data = resp.json()
            texts = [
                block.get("text", "")
                for block in data.get("content", [])
                if block.get("type") == "text"
            ]
            result = "".join(texts)
            if json_prefill:
                result = "{" + result
            logger.info(
                "Anthropic 非流式调用完成，返回 %d 字符%s",
                len(result),
                " (json_mode)" if json_mode else "",
            )
            return result
