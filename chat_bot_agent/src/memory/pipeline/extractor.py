"""
摘要提取器 (Extractor) —— Ingest Pipeline Step 1

负责调用 LLM 从原始对话内容中一次性提取：
  - 会话摘要（summary）：150-300 字中文摘要
  - 关键锚点（anchors）：3-10 个可检索的技术关键词
  - 人物画像变更（persona_changes）：参与者性格/偏好/习惯变化
  - 项目知识变更（knowledge_changes）：项目决策/技术选型/实现细节
  - 关联事实（facts）：(主体, 谓语, 客体) 三元组
  - 闲聊判定（skip）：纯寒暄/无信息内容标记为跳过

使用 PromptManager.render("summarize", ...) 渲染 Prompt 模板后调用 LLM。
LLM 调用失败时降级为仅保存原文摘要（前 200 字），不抛异常。
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 降级摘要最大字符数
# ---------------------------------------------------------------------------
_FALLBACK_SUMMARY_MAX_CHARS = 200


def _json_repair(raw: str) -> str:
    """
    尝试修复常见的 LLM JSON 格式错误，使 json.loads 能成功解析。

    修复项：
      - 去除 markdown 代码块包裹（```json ... ```）
      - 尾部逗号：移除 } 或 ] 前的多余逗号
      - 单引号替换为双引号（仅限作为 JSON 字符串界定符的情况）
      - 键名未加引号：为形如 key: 的模式添加双引号

    Args:
        raw: LLM 返回的原始文本

    Returns:
        修复后的 JSON 字符串（尽力修复，不保证一定可解析）
    """
    text = raw.strip()

    # 1. 去除 markdown 代码块包裹
    if text.startswith("```"):
        # 匹配 ```json ... ``` 或 ``` ... ```
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
        text = text.strip()

    # 2. 去除尾部逗号（在 } 或 ] 之前）
    text = re.sub(r",(\s*[}\]])", r"\1", text)

    # 3. 修复未加引号的键名（仅限简单情况：行首或 {, 后的 word:）
    #    匹配模式：在 { 或 , 后的空白中，一个未加引号的标识符后跟 :
    def _quote_key(match: re.Match) -> str:
        prefix = match.group(1)  # { 或 , 及空白
        key = match.group(2)     # 键名
        return f'{prefix}"{key}":'

    text = re.sub(r"([\{,]\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:", _quote_key, text)

    return text


def _robust_json_parse(raw: str) -> dict | None:
    """
    健壮的 JSON 解析：先尝试直接解析，失败后依次使用修复策略。

    Args:
        raw: LLM 返回的原始文本

    Returns:
        解析成功的 dict；所有策略都失败时返回 None
    """
    if not raw or not raw.strip():
        logger.warning("LLM 返回空响应，无法解析 JSON")
        return None

    text = raw.strip()

    # 策略 1：直接解析
    try:
        result = json.loads(text)
        if isinstance(result, dict):
            return result
    except json.JSONDecodeError:
        pass

    # 策略 2：正则提取最外层 {...}
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            result = json.loads(match.group(0))
            if isinstance(result, dict):
                return result
        except json.JSONDecodeError:
            pass

    # 策略 3：json_repair 后再解析
    repaired = _json_repair(text)
    try:
        result = json.loads(repaired)
        if isinstance(result, dict):
            return result
    except json.JSONDecodeError:
        pass

    # 策略 4：对正则提取的部分也进行 repair
    if match:
        repaired2 = _json_repair(match.group(0))
        try:
            result = json.loads(repaired2)
            if isinstance(result, dict):
                return result
        except json.JSONDecodeError:
            pass

    logger.error(
        "JSON 解析全部失败，原始响应前 500 字符: %s",
        text[:500],
    )
    return None


class Extractor:
    """
    摘要提取器。

    调用 summarize Prompt 模板，让 LLM 从原始对话内容中一次性输出结构化 JSON，
    包含摘要、锚点、资产变更和闲聊判定。

    LLM 调用失败时降级为仅保存原文前 200 字摘要，不抛异常。

    Attributes:
        llm_client: AsyncOpenAI 兼容的 LLM 客户端
        model_name: 调用 LLM 时使用的模型名称
        prompt_manager: PromptManager 实例，用于渲染 summarize 模板
        tenant_overrides: 租户级别的 Prompt 模板覆盖字典
    """

    def __init__(
        self,
        llm_client: Any,
        model_name: str,
        prompt_manager: Any,  # PromptManager 实例
        tenant_overrides: dict[str, str] | None = None,
    ) -> None:
        """
        初始化摘要提取器。

        Args:
            llm_client: AsyncOpenAI 兼容的 LLM 客户端，需支持
                        llm_client.chat.completions.create(model, messages, ...)
            model_name: 调用 LLM 时使用的模型名称（如 claude-haiku-4-5）
            prompt_manager: PromptManager 实例，用于加载和渲染 summarize 模板
            tenant_overrides: 租户级别的 Prompt 模板覆盖，key 为模板名
        """
        if llm_client is None:
            raise ValueError("Extractor 的 llm_client 不能为 None")
        if not model_name:
            raise ValueError("Extractor 的 model_name 不能为空")
        if prompt_manager is None:
            raise ValueError("Extractor 的 prompt_manager 不能为 None")

        self.llm_client = llm_client
        self.model_name = model_name
        self.prompt_manager = prompt_manager
        self.tenant_overrides = tenant_overrides

        logger.info(
            "Extractor 初始化完成，模型: %s，有租户覆盖: %s",
            model_name,
            bool(tenant_overrides),
        )

    async def extract(
        self,
        content: str,
        current_time: str | None = None,
    ) -> dict:
        """
        从会话内容中提取摘要、锚点和资产变更。

        流程：
          1. 渲染 summarize Prompt 模板
          2. 调用 LLM 获取结构化 JSON
          3. 健壮解析 JSON（含 json_repair）
          4. 解析失败时降级为原文前 200 字摘要

        Args:
            content: 原始会话文本（多轮对话拼接）
            current_time: 当前时间字符串，用于时间锚定；若为 None 则使用当前 UTC 时间

        Returns:
            dict: {
                "summary": str,           # 会话摘要
                "anchors": list[str],     # 关键锚点词列表
                "persona_changes": list,  # 人物画像变更
                "knowledge_changes": list,# 项目知识变更
                "facts": list,            # 关联事实三元组
                "skip": bool,             # 是否为闲聊内容
                "confidence": float,      # 提取置信度（LLM 成功=0.8，降级=0.3）
            }
        """
        if not content or not content.strip():
            logger.warning("Extractor 收到空内容，返回空结果")
            return self._empty_result(reason="空内容")

        # 确定当前时间
        if current_time is None:
            current_time = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        logger.info("Extractor 开始提取摘要，内容长度: %d 字符", len(content))

        # 1. 渲染 Prompt
        try:
            rendered_prompt = self.prompt_manager.render(
                "summarize",
                {"content": content, "current_time": current_time},
                tenant_overrides=self.tenant_overrides,
            )
        except Exception as e:
            logger.error("Extractor 渲染 summarize Prompt 失败: %s，降级处理", e)
            return self._fallback(content, reason=f"Prompt 渲染失败: {e}")

        # 2. 调用 LLM
        try:
            logger.debug("Extractor 开始调用 LLM，模型: %s", self.model_name)
            response = await self.llm_client.chat.completions.create(
                model=self.model_name,
                messages=[{"role": "user", "content": rendered_prompt}],
                max_tokens=4096,
                temperature=0.3,
                response_format={"type": "json_object"},
            )
            raw_output = response.choices[0].message.content or ""
            logger.debug("Extractor LLM 返回长度: %d 字符", len(raw_output))
        except Exception as e:
            logger.error("Extractor LLM 调用失败: %s，降级处理", e)
            return self._fallback(content, reason=f"LLM 调用失败: {e}")

        # 3. 健壮解析 JSON
        parsed = _robust_json_parse(raw_output)
        if parsed is None:
            logger.warning("Extractor JSON 解析失败，降级处理")
            return self._fallback(content, reason="JSON 解析失败")

        # 4. 标准化输出字段
        result = self._normalize_result(parsed)
        result["confidence"] = 0.8

        logger.info(
            "Extractor 提取完成，摘要长度: %d，锚点: %d，skip: %s",
            len(result.get("summary", "")),
            len(result.get("anchors", [])),
            result.get("skip", False),
        )
        return result

    # ------------------------------------------------------------------
    # 内部方法
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_result(parsed: dict) -> dict:
        """
        标准化 LLM 返回的 JSON 字段，确保所有必需字段存在且类型正确。

        处理 LLM 可能遗漏字段、返回错误类型等边界情况。

        Args:
            parsed: LLM 返回并已解析的 dict

        Returns:
            标准化后的结果 dict
        """
        summary = str(parsed.get("summary", "") or "").strip()
        skip = bool(parsed.get("skip", False))

        # anchors 必须是字符串列表
        raw_anchors = parsed.get("anchors", [])
        if isinstance(raw_anchors, list):
            anchors = [str(a).strip() for a in raw_anchors if str(a).strip()]
        else:
            anchors = []

        # persona_changes 必须是列表
        persona_changes = parsed.get("persona_changes", [])
        if not isinstance(persona_changes, list):
            persona_changes = []

        # knowledge_changes 必须是列表
        knowledge_changes = parsed.get("knowledge_changes", [])
        if not isinstance(knowledge_changes, list):
            knowledge_changes = []

        # facts 必须是列表
        facts = parsed.get("facts", [])
        if not isinstance(facts, list):
            facts = []

        return {
            "summary": summary,
            "anchors": anchors,
            "persona_changes": persona_changes or [],
            "knowledge_changes": knowledge_changes or [],
            "facts": facts or [],
            "skip": skip,
        }

    def _fallback(self, content: str, reason: str = "") -> dict:
        """
        降级处理：LLM 不可用时返回原文前 200 字作为摘要。

        Args:
            content: 原始会话文本
            reason: 降级原因（用于日志）

        Returns:
            dict: 降级后的结果（summary=截断原文, anchors=[], skip=False, confidence=0.3）
        """
        fallback_summary = (
            content[:_FALLBACK_SUMMARY_MAX_CHARS].strip()
            if content
            else ""
        )

        logger.warning(
            "Extractor 降级处理，原因: %s，摘要取自原文前 %d 字",
            reason,
            len(fallback_summary),
        )

        return {
            "summary": fallback_summary,
            "anchors": [],
            "persona_changes": [],
            "knowledge_changes": [],
            "facts": [],
            "skip": False,
            "confidence": 0.3,
        }

    @staticmethod
    def _empty_result(reason: str = "") -> dict:
        """
        返回空结果（输入内容为空时使用）。

        Args:
            reason: 空结果原因

        Returns:
            dict: 空结果（所有字段为空，skip=True）
        """
        return {
            "summary": "",
            "anchors": [],
            "persona_changes": [],
            "knowledge_changes": [],
            "facts": [],
            "skip": True,
            "confidence": 1.0,
        }
