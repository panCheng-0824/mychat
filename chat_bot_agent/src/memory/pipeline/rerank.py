"""
记忆精排器（Reranker）

对合并去重后的候选记忆进行精细化排序，支持两种排序策略：

  1. LLM 精排（主策略）：
     调用 LLM 对每个候选从三维度打分（relevance / freshness / authority），
     按加权总分排序，低于阈值的丢弃，截断到 top_k。

  2. 规则排序（降级策略）：
     LLM 不可用时使用启发式公式计算分数：
     citation_count × 0.35 + search_hit_count × 0.15
     + recency × 0.25 + importance × 0.25

LLM 调用失败 / JSON 解析异常不抛异常，自动降级为规则排序。
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from src.memory.prompts import PromptManager

logger = logging.getLogger(__name__)

# 规则排序默认权重（Reranker 实例配置中的权重仅用于 LLM 精排的 total 计算验证）
_RULE_WEIGHTS = {
    "citation_count": 0.35,
    "search_hit_count": 0.15,
    "recency": 0.25,
    "importance": 0.25,
}

# 双引擎命中奖励分数
_BOTH_SOURCE_BONUS = 0.1

# LLM 响应最大 token 数
_RERANK_MAX_TOKENS = 4096


class Reranker:
    """
    记忆精排器

    负责对候选记忆列表进行精细化排序，支持 LLM 打分与规则降级两种策略。

    Attributes:
        llm_client: LLM 异步客户端（AsyncOpenAI 兼容协议）
        model_name: LLM 模型名称（从 TenantConfig.llm.tasks.rerank.model 读取）
        prompt_manager: PromptManager 实例，用于渲染 rerank 模板
        weights: LLM 精排权重 {"relevance": 0.6, "freshness": 0.2, "authority": 0.2}
        tenant_overrides: 租户级别的 Prompt 模板覆盖
    """

    def __init__(
        self,
        llm_client: Any,
        model_name: str,
        prompt_manager: PromptManager,
        weights: dict[str, float] | None = None,
        tenant_overrides: dict[str, str] | None = None,
    ) -> None:
        """
        初始化精排器。

        Args:
            llm_client: LLM 异步客户端，需支持 chat.completions.create 接口
            model_name: LLM 模型名称
            prompt_manager: PromptManager 实例
            weights: 三维度权重字典，默认 {"relevance": 0.6, "freshness": 0.2, "authority": 0.2}
            tenant_overrides: 租户 Prompt 模板覆盖
        """
        if llm_client is None:
            raise ValueError("LLM 客户端不能为 None")
        if prompt_manager is None:
            raise ValueError("PromptManager 不能为 None")
        if not model_name:
            raise ValueError("model_name 不能为空")

        self.llm_client = llm_client
        self.model_name = model_name
        self.prompt_manager = prompt_manager
        self.weights = weights or {
            "relevance": 0.6,
            "freshness": 0.2,
            "authority": 0.2,
        }
        self.tenant_overrides = tenant_overrides

        logger.info(
            "Reranker 初始化完成，模型: %s，权重: %s",
            model_name,
            self.weights,
        )

    # ================================================================
    # 公开接口 —— LLM 精排
    # ================================================================

    async def rerank(
        self,
        query: str,
        candidates: list[dict[str, Any]],
        top_k: int = 5,
        score_threshold: float = 3.0,
    ) -> list[dict[str, Any]]:
        """
        对候选记忆进行 LLM 精排。

        流程：
          1. 调用 rerank Prompt 模板，传入 query + candidates
          2. 调用 LLM 获取三维度打分
          3. 解析 LLM 返回的 JSON rankings
          4. 按 total 降序排列
          5. 低于 score_threshold 的丢弃
          6. 截断到 top_k

        LLM 调用失败 / JSON 解析异常时，自动降级为规则排序。

        Args:
            query: 用户搜索查询
            candidates: 候选记忆列表，每项至少含 memory_id / title / summary
            top_k: 最终返回的记忆数量上限
            score_threshold: 最低总分阈值，低于此值的记忆被丢弃

        Returns:
            精排后的记忆列表，每条新增 relevance / freshness / authority / total / reason 字段
        """
        if not candidates:
            logger.info("rerank: 候选列表为空，返回空列表")
            return []

        if not query or not query.strip():
            logger.warning("rerank: 查询为空，降级为规则排序")
            return Reranker.rule_based_rerank(candidates, top_k, score_threshold)

        logger.info(
            "rerank 开始，query: %s，候选数: %d，top_k: %d，阈值: %.1f",
            query[:80],
            len(candidates),
            top_k,
            score_threshold,
        )

        try:
            # 1. 构建候选信息摘要（只传 LLM 需要的字段）
            candidate_summaries = self._build_candidate_summaries(candidates)

            # 2. 渲染 Prompt 模板
            prompt = self.prompt_manager.render(
                name="rerank",
                variables={
                    "query": query,
                    "candidates": candidate_summaries,
                },
                tenant_overrides=self.tenant_overrides,
            )
            logger.debug("rerank Prompt 渲染完成，长度: %d 字符", len(prompt))

            # 3. 调用 LLM
            llm_response = await self._call_llm_rerank(prompt)

            # 4. 解析 JSON 响应
            rankings = self._parse_llm_rerank_response(llm_response)

            if not rankings:
                logger.warning("rerank: LLM 响应解析为空，降级为规则排序")
                return Reranker.rule_based_rerank(candidates, top_k, score_threshold)

            # 5. 将打分结果与候选记忆合并
            reranked = self._apply_rankings(candidates, rankings)

            # 6. 过滤 + 截断
            final_results = self._filter_and_truncate(reranked, top_k, score_threshold)

            logger.info(
                "rerank LLM 精排完成，返回 %d / %d 条结果",
                len(final_results),
                len(candidates),
            )
            return final_results

        except Exception as e:
            logger.error("rerank LLM 精排异常: %s，降级为规则排序", e)
            return Reranker.rule_based_rerank(candidates, top_k, score_threshold)

    # ================================================================
    # 公开接口 —— 规则排序（降级方案）
    # ================================================================

    @staticmethod
    def rule_based_rerank(
        candidates: list[dict[str, Any]],
        top_k: int = 5,
        score_threshold: float = 3.0,
    ) -> list[dict[str, Any]]:
        """
        基于启发式公式的规则排序（LLM 不可用时的降级方案）。

        公式：
          score = citation_count × 0.35 + search_hit_count × 0.15
                + recency × 0.25 + importance × 0.25

        其中：
          - citation_count 和 search_hit_count 从候选 metadata 中读取，无则默认 0
          - recency = max(0, 1 - days_since_last_cited / 365)
          - importance 从候选 metadata 中读取，无则默认 0.5
          - source="both" 额外加 0.1 分

        Args:
            candidates: 候选记忆列表
            top_k: 最终返回的上限
            score_threshold: 最低分数阈值

        Returns:
            规则排序后的记忆列表
        """
        logger.info(
            "规则排序开始，候选数: %d，top_k: %d，阈值: %.1f",
            len(candidates),
            top_k,
            score_threshold,
        )

        now = datetime.now(timezone.utc)
        scored: list[dict[str, Any]] = []

        for c in candidates:
            metadata = c.get("metadata", {}) or {}
            citation_count = float(metadata.get("citation_count", 0) or 0)
            search_hit_count = float(metadata.get("search_hit_count", 0) or 0)
            importance = float(metadata.get("importance", 0.5) or 0.5)

            # 计算时间衰减
            last_cited_at = metadata.get("last_cited_at")
            days_since_cited = 365  # 默认最大天数
            if last_cited_at:
                try:
                    if isinstance(last_cited_at, (int, float)):
                        last_cited_dt = datetime.fromtimestamp(float(last_cited_at), tz=timezone.utc)
                    elif isinstance(last_cited_at, str):
                        last_cited_dt = datetime.fromisoformat(last_cited_at.replace("Z", "+00:00"))
                    else:
                        last_cited_dt = None
                    if last_cited_dt:
                        days_since_cited = (now - last_cited_dt).days
                except (ValueError, TypeError) as e:
                    logger.debug("解析 last_cited_at 失败: %s，值: %s", e, last_cited_at)

            recency = max(0.0, 1.0 - days_since_cited / 365.0)

            # 计算总分
            score = (
                citation_count * _RULE_WEIGHTS["citation_count"]
                + search_hit_count * _RULE_WEIGHTS["search_hit_count"]
                + recency * _RULE_WEIGHTS["recency"]
                + importance * _RULE_WEIGHTS["importance"]
            )

            # 双引擎命中奖励
            if c.get("source") == "both":
                score += _BOTH_SOURCE_BONUS

            # 将分数缩放到 0-10 范围（与 LLM 打分可比）
            # citation_count 和 search_hit_count 无上限，用 log 缩放
            normalized_score = min(10.0, score * 10.0)

            scored.append({
                **c,
                "relevance": round(importance * 5.0, 1),
                "freshness": round(recency * 10.0, 1),
                "authority": round(importance * 5.0, 1),
                "total": round(normalized_score, 2),
                "reason": _generate_rule_reason(
                    citation_count, search_hit_count, recency, importance, c.get("source", "")
                ),
            })

        # 按 total 降序排列
        scored.sort(key=lambda r: r.get("total", 0), reverse=True)

        # 过滤低于阈值的结果
        filtered = [r for r in scored if r.get("total", 0) >= score_threshold]

        # 截断到 top_k
        final = filtered[:top_k]

        logger.info(
            "规则排序完成，返回 %d / %d 条结果",
            len(final),
            len(candidates),
        )
        return final

    # ================================================================
    # 内部方法 —— LLM 调用
    # ================================================================

    async def _call_llm_rerank(self, prompt: str) -> str:
        """
        调用 LLM 执行精排打分。

        Args:
            prompt: 渲染后的 rerank Prompt

        Returns:
            LLM 原始响应文本

        Raises:
            Exception: LLM 调用失败时抛出，由上层降级处理
        """
        logger.info("LLM 精排调用开始，模型: %s，Prompt 长度: %d", self.model_name, len(prompt))

        response = await self.llm_client.chat.completions.create(
            model=self.model_name,
            messages=[
                {"role": "user", "content": prompt},
            ],
            max_tokens=_RERANK_MAX_TOKENS,
            temperature=0.1,  # 低温度确保输出结构化
        )

        content = response.choices[0].message.content
        if content is None:
            raise ValueError("LLM 精排返回内容为空")

        logger.info("LLM 精排调用完成，响应长度: %d 字符", len(content))
        return content

    # ================================================================
    # 内部方法 —— 响应解析
    # ================================================================

    @staticmethod
    def _parse_llm_rerank_response(response_text: str) -> list[dict[str, Any]]:
        """
        解析 LLM Rerank 响应，提取 rankings 数组。

        兼容多种格式：
          - 纯 JSON：{"rankings": [...]}
          - Markdown 代码块包裹：```json ... ```
          - JSON 前后有废话文本

        Args:
            response_text: LLM 原始响应文本

        Returns:
            rankings 列表，每项含 memory_id / relevance / freshness / authority / total / reason；
            解析失败返回空列表
        """
        if not response_text:
            logger.warning("LLM 精排响应为空")
            return []

        text = response_text.strip()

        # 策略 1：尝试直接解析整个文本
        try:
            data = json.loads(text)
            rankings = data.get("rankings", [])
            if isinstance(rankings, list) and rankings:
                logger.info("LLM 精排解析成功（纯 JSON），rankings 数量: %d", len(rankings))
                return rankings
        except json.JSONDecodeError:
            pass

        # 策略 2：尝试提取 markdown 代码块中的 JSON
        # 匹配 ```json ... ``` 或 ``` ... ```
        code_block_pattern = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.DOTALL)
        matches = code_block_pattern.findall(text)
        for match in matches:
            try:
                data = json.loads(match.strip())
                rankings = data.get("rankings", [])
                if isinstance(rankings, list) and rankings:
                    logger.info("LLM 精排解析成功（代码块），rankings 数量: %d", len(rankings))
                    return rankings
            except json.JSONDecodeError:
                continue

        # 策略 3：尝试在文本中匹配 JSON 对象
        # 匹配 {"rankings": [...]} 的最外层结构
        json_obj_pattern = re.compile(r'\{[^{}]*"rankings"\s*:\s*\[[\s\S]*?\][^{}]*\}')
        match = json_obj_pattern.search(text)
        if match:
            try:
                data = json.loads(match.group(0))
                rankings = data.get("rankings", [])
                if isinstance(rankings, list) and rankings:
                    logger.info("LLM 精排解析成功（正则提取），rankings 数量: %d", len(rankings))
                    return rankings
            except json.JSONDecodeError:
                pass

        logger.warning(
            "无法从 LLM 精排响应中解析 rankings，原始响应前 300 字符: %s",
            text[:300],
        )
        return []

    # ================================================================
    # 内部方法 —— 辅助
    # ================================================================

    def _build_candidate_summaries(
        self, candidates: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        构建传递给 LLM 的候选记忆摘要列表。

        只保留 LLM Prompt 需要的字段，减少不必要的信息传递。

        Args:
            candidates: 原始候选记忆列表

        Returns:
            精简后的候选列表
        """
        summaries: list[dict[str, Any]] = []
        for c in candidates:
            metadata = c.get("metadata", {}) or {}
            summaries.append({
                "memory_id": c.get("memory_id", ""),
                "title": c.get("title", ""),
                "type": c.get("type", metadata.get("type", "")),
                "summary": c.get("summary", ""),
                "created_at": c.get("created_at", metadata.get("created_at", "")),
                "last_cited_at": metadata.get("last_cited_at", ""),
                "citation_count": metadata.get("citation_count", 0),
            })
        return summaries

    def _apply_rankings(
        self,
        candidates: list[dict[str, Any]],
        rankings: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """
        将 LLM 打分结果合并回候选记忆列表中。

        Args:
            candidates: 原始候选记忆列表
            rankings: LLM 返回的 rankings 列表

        Returns:
            合并了打分信息的候选记忆列表
        """
        # 构建 memory_id → ranking 的映射
        ranking_map: dict[str, dict[str, Any]] = {}
        for r in rankings:
            mid = r.get("memory_id", "")
            if mid:
                ranking_map[mid] = r

        merged: list[dict[str, Any]] = []
        for c in candidates:
            mid = c.get("memory_id", "")
            ranking = ranking_map.get(mid)

            if ranking:
                merged.append({
                    **c,
                    "relevance": ranking.get("relevance", 0),
                    "freshness": ranking.get("freshness", 0),
                    "authority": ranking.get("authority", 0),
                    "total": ranking.get("total", 0),
                    "reason": ranking.get("reason", ""),
                })
            else:
                # LLM 未对该候选打分，给默认低分
                logger.debug("候选 %s 未被 LLM 打分，使用默认分数", mid)
                merged.append({
                    **c,
                    "relevance": 0,
                    "freshness": 0,
                    "authority": 0,
                    "total": 0,
                    "reason": "LLM 未评分",
                })

        # 按 total 降序排列
        merged.sort(key=lambda r: r.get("total", 0), reverse=True)
        return merged

    @staticmethod
    def _filter_and_truncate(
        candidates: list[dict[str, Any]],
        top_k: int,
        score_threshold: float,
    ) -> list[dict[str, Any]]:
        """
        按分数阈值过滤并截断到 top_k。

        Args:
            candidates: 已打分的候选记忆
            top_k: 最终返回上限
            score_threshold: 最低总分阈值

        Returns:
            过滤截断后的结果
        """
        # 过滤低于阈值的
        filtered = [
            c for c in candidates if c.get("total", 0) >= score_threshold
        ]

        if len(filtered) < len(candidates):
            logger.info(
                "分数阈值过滤：%d 条低于 %.1f 被丢弃",
                len(candidates) - len(filtered),
                score_threshold,
            )

        # 截断到 top_k
        return filtered[:top_k]


# ============================================================
# 工具函数
# ============================================================


def _generate_rule_reason(
    citation_count: float,
    search_hit_count: float,
    recency: float,
    importance: float,
    source: str,
) -> str:
    """
    生成规则排序的评分理由简述。

    Args:
        citation_count: 引用次数
        search_hit_count: 搜索命中次数
        recency: 时间衰减因子
        importance: 重要性分数
        source: 来源标记

    Returns:
        简短的中文评分理由
    """
    parts: list[str] = []

    if source == "both":
        parts.append("双引擎命中")
    if citation_count > 0:
        parts.append(f"引用{citation_count:.0f}次")
    if search_hit_count > 0:
        parts.append(f"搜索命中{search_hit_count:.0f}次")
    if recency > 0.8:
        parts.append("近期活跃")
    if importance > 0.7:
        parts.append("高重要性")

    if not parts:
        parts.append("规则综合评分")

    return "，".join(parts)
