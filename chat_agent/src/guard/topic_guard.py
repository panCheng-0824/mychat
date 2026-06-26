"""
Topic Guard 话题偏离检测模块

通过轻量 LLM 调用判断本轮回复是否偏离当前话题，区分"自然延伸"和"真正跑题"两种偏离类型，
供 graph/nodes.py 中的 topic_guard_node 调用。

======================== 红线规则 ========================
- 不静默异常：所有异常必须记录 log.error 并返回安全的降级值
- 不硬编码敏感信息：LLM 调用通过 contextvars 注入的客户端
- 输入校验：responses 为空时直接返回未偏离
"""

import json as _json_guard
import logging
import re as _re_guard
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


async def detect_topic_shift(
    responses: List[Dict[str, Any]],
    current_topic: str,
    key_points: List[str],
    llm_client: Any,
) -> Tuple[bool, Optional[str], Optional[str]]:
    """
    话题偏离检测：通过轻量 LLM 调用判断本轮所有角色回复是否偏离当前话题。

    ======================== 输入参数 ========================
    :param responses: 本轮所有角色的回复列表
                      格式: [{"agent_name": str, "content": str, "round": int}, ...]
    :param current_topic: 当前话题标签（如"量子隧穿基本原理"）
    :param key_points: 当前话题下积累的关键知识点列表（来自 L1 笔记）
    :param llm_client: LLM 客户端实例（BaseAgent），从 contextvars 传入

    ======================== 返回值 ========================
    :return: (need_switch: bool, new_topic: str | None, switch_type: str | None)
             - need_switch: 是否需要切换话题
             - new_topic: 新话题标签（仅当 need_switch=True 时有值）
             - switch_type: "extension"（自然延伸）或 "drift"（真正跑题），
                           未偏离时为 None
    """
    # ---- 输入校验：空回复直接返回未偏离 ----
    if not responses:
        logger.warning("话题偏离检测：responses 为空，直接返回未偏离")
        return False, None, None

    # ---- 步骤 1：拼接本轮所有回复内容 ----
    combined_parts: List[str] = []
    for resp in responses:
        content = resp.get("content", "")
        if content and content.strip():
            agent_name = resp.get("agent_name", "unknown")
            combined_parts.append(f"【{agent_name}】：{content.strip()}")
    combined_text = "\n\n".join(combined_parts)

    if not combined_text:
        logger.warning("话题偏离检测：所有回复内容为空，直接返回未偏离")
        return False, None, None

    # ---- 步骤 2：构建 LLM prompt（JSON 输出） ----
    key_points_text = ""
    if key_points:
        for i, kp in enumerate(key_points, 1):
            key_points_text += f"{i}. {kp}\n"
    else:
        key_points_text = "（暂无积累的核心知识点）"

    prompt = (
        f"当前话题：{current_topic}\n"
        f"核心知识点：\n{key_points_text}\n"
        f"本轮回复：\n{combined_text}\n\n"
        "请判断本轮回复是否偏离了当前话题。只输出一个 JSON 对象，不要输出任何其他文字。\n\n"
        '{"decision": "CONTINUE|EXTENSION|DRIFT", "new_topic": "新话题标签"}\n\n'
        "decision 取值为：\n"
        '- CONTINUE：延续当前话题 → new_topic 填写空字符串 ""\n'
        "- EXTENSION：话题自然延伸 → new_topic 填写新方向\n"
        "- DRIFT：明显跑题 → new_topic 填写新话题"
    )

    # ---- 步骤 3：调用 LLM（json_mode 强制 JSON） ----
    try:
        logger.info(
            "话题偏离检测：开始 LLM 判断，当前话题=%s，回复角色数=%d",
            current_topic,
            len(responses),
        )

        raw_result = await llm_client.chat_sync(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=80,
            json_mode=True,
        )

        if not raw_result:
            logger.warning("话题偏离检测：LLM 返回空内容，默认未偏离")
            return False, None, None

        result_text = raw_result.strip()
        logger.info("话题偏离检测：LLM 原始返回=%s", result_text[:120])

        # ---- 步骤 4：解析 JSON ----
        decision = "CONTINUE"
        new_topic = None

        # 尝试直接解析
        parsed = None
        try:
            parsed = _json_guard.loads(result_text)
        except _json_guard.JSONDecodeError:
            # 尝试提取 JSON 对象
            m = _re_guard.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', result_text)
            if m:
                try:
                    parsed = _json_guard.loads(m.group())
                except _json_guard.JSONDecodeError:
                    pass

        if isinstance(parsed, dict):
            decision = str(parsed.get("decision", "CONTINUE")).strip().upper()
            new_topic = str(parsed.get("new_topic", "")).strip() or None

        logger.info(
            "话题偏离检测：解析结果 decision=%s, new_topic=%s",
            decision, new_topic or "无",
        )

        # ---- 步骤 5：根据 decision 返回 ----
        if decision == "CONTINUE":
            return False, None, None

        elif decision == "EXTENSION":
            if new_topic:
                logger.info("话题偏离检测：EXTENSION → 新话题=%s", new_topic)
                return True, new_topic, "extension"
            return False, None, None

        elif decision == "DRIFT":
            if new_topic:
                logger.info("话题偏离检测：DRIFT → 新话题=%s", new_topic)
                return True, new_topic, "drift"
            return False, None, None

        else:
            logger.warning("话题偏离检测：无法识别的 decision=%s，默认 CONTINUE", decision)
            return False, None, None

    except Exception as e:
        logger.error("话题偏离检测：LLM 调用失败: %s，默认未偏离", str(e), exc_info=True)
        return False, None, None
