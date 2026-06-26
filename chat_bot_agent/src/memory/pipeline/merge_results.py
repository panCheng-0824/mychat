"""
双引擎搜索结果合并器

将 LightRAG（图谱+向量混合检索）和 GrepRAG（关键词精确检索）两路
搜索结果按 memory_id 合并去重，标记每一条的来源通道，并统一排序。
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# 来源标记常量
SOURCE_LIGHTRAG = "lightrag"
SOURCE_GREPRAG = "greprag"
SOURCE_BOTH = "both"


class ResultMerger:
    """
    双引擎搜索结果合并器

    负责将 LightRAG 和 GrepRAG 两路独立检索结果合并为统一的候选列表，
    按 memory_id 去重、标记来源通道、按 rank 排序。

    合并规则：
      - 两路均有命中 → source="both"，取两者中较低的 rank 值（rank 越小越相关）
      - 仅 LightRAG 命中 → source="lightrag"
      - 仅 GrepRAG 命中 → source="greprag"
      - 排序：按 rank 升序（rank 越小相关性越高）
    """

    @staticmethod
    def merge(
        lightrag_results: list[dict[str, Any]],
        greprag_results: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """
        合并两个引擎的搜索结果。

        Args:
            lightrag_results: LightRAG hybrid_search 返回的结果列表，
                              每项含 memory_id / title / summary / score / source 等
            greprag_results:  GrepRAG search 返回的结果列表，
                              每项含 memory_id / title / summary / snippet / rank / source 等

        Returns:
            去重合并后的结果列表，每项含：
              memory_id, title, summary, snippet, rank, source,
              lightrag_score, greprag_score
        """
        merged: dict[str, dict[str, Any]] = {}

        # ---- 第一轮：LightRAG 结果入池 ----
        for item in lightrag_results:
            mid = item.get("memory_id", "")
            if not mid:
                logger.debug("跳过无 memory_id 的 LightRAG 结果")
                continue

            # 从 LightRAG 结果中提取信息
            merged[mid] = {
                "memory_id": mid,
                "title": item.get("title", ""),
                "summary": item.get("summary", ""),
                "snippet": item.get("snippet", ""),
                "rank": _score_to_rank(item.get("score", 0)),
                "source": SOURCE_LIGHTRAG,
                "lightrag_score": item.get("score", 0.0),
                "greprag_score": None,
            }

        # ---- 第二轮：GrepRAG 结果合并 ----
        for item in greprag_results:
            mid = item.get("memory_id", "")
            if not mid:
                logger.debug("跳过无 memory_id 的 GrepRAG 结果")
                continue

            greprag_score = item.get("rank", float("inf"))

            if mid in merged:
                # 双引擎命中
                existing = merged[mid]
                existing["source"] = SOURCE_BOTH
                existing["greprag_score"] = greprag_score
                # rank 取两者中较低的值（越小越相关）
                existing_rank = existing.get("rank", float("inf"))
                greprag_rank = greprag_score  # GrepRAG 的 rank 字段直接就是 rank
                existing["rank"] = min(existing_rank, greprag_rank)
                # 如果 LightRAG 没有 snippet，用 GrepRAG 的 snippet 补充
                if not existing.get("snippet"):
                    existing["snippet"] = item.get("snippet", "")
                # 如果 LightRAG 没有 title/summary，用 GrepRAG 补充
                if not existing.get("title"):
                    existing["title"] = item.get("title", "")
                if not existing.get("summary"):
                    existing["summary"] = item.get("summary", "")
            else:
                # 仅 GrepRAG 命中
                merged[mid] = {
                    "memory_id": mid,
                    "title": item.get("title", ""),
                    "summary": item.get("summary", ""),
                    "snippet": item.get("snippet", ""),
                    "rank": greprag_score,
                    "source": SOURCE_GREPRAG,
                    "lightrag_score": None,
                    "greprag_score": greprag_score,
                }

        # ---- 按 rank 升序排序（rank 越小相关性越高） ----
        sorted_results = sorted(
            merged.values(),
            key=lambda r: r.get("rank", float("inf")),
        )

        # ---- 统计日志 ----
        lightrag_count = sum(
            1 for r in sorted_results if r["source"] in (SOURCE_LIGHTRAG, SOURCE_BOTH)
        )
        greprag_count = sum(
            1 for r in sorted_results if r["source"] in (SOURCE_GREPRAG, SOURCE_BOTH)
        )
        both_count = sum(1 for r in sorted_results if r["source"] == SOURCE_BOTH)

        logger.info(
            "双引擎合并完成，LightRAG: %d，GrepRAG: %d，合并去重后: %d（双命中: %d）",
            len(lightrag_results),
            len(greprag_results),
            len(sorted_results),
            both_count,
        )

        return sorted_results


def _score_to_rank(score: float) -> float:
    """
    将 LightRAG 的 score（0-1 相似度，越大越好）转换为 rank（越小越相关）。

    转换公式：rank = 1.0 - score
    这样 rank 值越小越相关，与 GrepRAG 的 rank 语义一致。

    Args:
        score: LightRAG 返回的相似度分数（0-1）

    Returns:
        转换后的 rank 值
    """
    if score is None:
        return float("inf")
    return max(0.0, 1.0 - float(score))
