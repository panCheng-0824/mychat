"""
搜索主流程管道（SearchPipeline）

编排完整的记忆搜索链路：

  Step 1: 双引擎并行检索
    LightRAG.hybrid_search + GrepRAG.search 同时执行
  Step 2: 合并去重
    按 memory_id 去重，标记来源（lightrag / greprag / both）
  Step 3: 数据富化
    从 Redis 批量读取完整记忆信息与引用统计
  Step 4: Rerank 精排
    LLM 三维度打分 → 加权计算 → 阈值过滤 → Top-K 返回
  Step 5: 引用追踪
    search_hit_count +1，异步写入，不阻塞搜索返回
  Step 6: 格式化返回
    每条结果附带完整引用元数据

降级策略：
  - 单引擎故障 → 另一引擎单独返回，标记降级状态
  - 双引擎全挂 → 返回空列表 + 错误日志
  - Rerank LLM 失败 → 降级为规则排序
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from src.memory.config.models import TenantConfig
from src.memory.pipeline.citation import CitationTracker
from src.memory.pipeline.merge_results import ResultMerger
from src.memory.pipeline.rerank import Reranker
from src.memory.prompts import PromptManager

logger = logging.getLogger(__name__)

# 降级状态常量
DEGRADATION_NONE = "none"
DEGRADATION_LIGHTRAG_FAILED = "lightrag_failed"
DEGRADATION_GREPRAG_FAILED = "greprag_failed"
DEGRADATION_BOTH_FAILED = "both_failed"
DEGRADATION_RERANK_FALLBACK = "rerank_fallback"


class SearchPipeline:
    """
    搜索主流程管道

    编排从双引擎检索到精排返回的完整搜索链路，支持降级运行与异步引用追踪。

    Attributes:
        lightrag_engine: LightRAG 混合检索引擎
        greprag_engine: GrepRAG 关键词检索引擎
        redis_client: Redis 异步客户端（用于读取记忆原文与统计信息）
        tenant_id: 当前租户标识
        config: 租户配置（TenantConfig 实例）
        citation_tracker: 引用追踪器
        reranker: 精排器（延迟初始化）
        prompt_manager: Prompt 管理器
    """

    def __init__(
        self,
        lightrag_engine: Any,
        greprag_engine: Any,
        redis_client: Any,
        tenant_id: str,
        config: TenantConfig,
        llm_client: Any = None,
        prompt_manager: PromptManager | None = None,
    ) -> None:
        """
        初始化搜索管道。

        Args:
            lightrag_engine: LightRAGEngine 实例
            greprag_engine: GrepRAGEngine 实例
            redis_client: RedisClient 实例（需已连接）
            tenant_id: 租户标识
            config: TenantConfig 租户配置
            llm_client: LLM 异步客户端（用于 Rerank，可选）
            prompt_manager: PromptManager 实例（可选，用于 Rerank）

        Raises:
            ValueError: 引擎或 Redis 客户端为 None 时抛出
        """
        if lightrag_engine is None:
            raise ValueError("lightrag_engine 不能为 None")
        if greprag_engine is None:
            raise ValueError("greprag_engine 不能为 None")
        if redis_client is None:
            raise ValueError("redis_client 不能为 None")
        if not tenant_id:
            raise ValueError("tenant_id 不能为空")
        if config is None:
            raise ValueError("config 不能为 None")

        self.lightrag_engine = lightrag_engine
        self.greprag_engine = greprag_engine
        self.redis_client = redis_client
        self.tenant_id = tenant_id
        self.config = config
        self.llm_client = llm_client
        self.prompt_manager = prompt_manager

        # 引用追踪器
        self.citation_tracker = CitationTracker(
            redis_client=redis_client,
            tenant_id=tenant_id,
        )

        # 精排器（延迟初始化，因为需要 LLM 客户端）
        self._reranker: Reranker | None = None

        logger.info(
            "SearchPipeline 初始化完成，租户: %s，召回数: %d，Rerank top_k: %d，"
            "Rerank 阈值: %.1f",
            tenant_id,
            config.search.recall_count,
            config.rerank.top_k,
            config.rerank.score_threshold,
        )

    # ============================================================
    # 公开接口 —— 完整搜索
    # ============================================================

    async def search(
        self,
        query: str,
        top_k: int | None = None,
        score_threshold: float | None = None,
    ) -> dict[str, Any]:
        """
        完整搜索链路。

        流程：
          Step 1: 双引擎并行检索
          Step 2: 合并去重
          Step 3: 数据富化
          Step 4: Rerank 精排
          Step 5: 引用追踪（异步）
          Step 6: 格式化返回

        Args:
            query: 用户搜索查询
            top_k: 最终返回的记忆数量上限（不传则使用配置值）
            score_threshold: 最低分数阈值（不传则使用配置值）

        Returns:
            搜索结果字典：
              {
                "results": list[dict],    # 精排后的记忆列表
                "total_candidates": int,  # 合并后的候选总数
                "degradation": str,       # 降级状态标记
                "latency_ms": float,      # 总耗时（毫秒）
                "query": str,             # 原始查询
              }
        """
        t_start = time.time()

        effective_top_k = top_k if top_k is not None else self.config.rerank.top_k
        effective_threshold = (
            score_threshold
            if score_threshold is not None
            else self.config.rerank.score_threshold
        )
        recall_count = self.config.search.recall_count

        degradation = DEGRADATION_NONE

        if not query or not query.strip():
            logger.warning("search: 查询为空，返回空结果")
            return {
                "results": [],
                "total_candidates": 0,
                "degradation": DEGRADATION_NONE,
                "latency_ms": 0,
                "query": query or "",
            }

        logger.info(
            "搜索开始，query: %s，top_k: %d，阈值: %.1f，召回数: %d",
            query[:80],
            effective_top_k,
            effective_threshold,
            recall_count,
        )

        # ---- Step 1: 双引擎并行检索 ----
        engine_results, step1_degradation = await self._parallel_retrieve(query, recall_count)
        if step1_degradation:
            degradation = step1_degradation

        # 双引擎全挂 → 返回空列表
        if degradation == DEGRADATION_BOTH_FAILED:
            elapsed = (time.time() - t_start) * 1000
            logger.error("双引擎全部故障，返回空结果，耗时: %.0fms", elapsed)
            return {
                "results": [],
                "total_candidates": 0,
                "degradation": degradation,
                "latency_ms": round(elapsed, 2),
                "query": query,
            }

        # ---- Step 2: 合并去重 ----
        merged = ResultMerger.merge(
            lightrag_results=engine_results["lightrag"],
            greprag_results=engine_results["greprag"],
        )

        if not merged:
            elapsed = (time.time() - t_start) * 1000
            logger.info("合并后无候选记忆，返回空结果，耗时: %.0fms", elapsed)
            return {
                "results": [],
                "total_candidates": 0,
                "degradation": degradation,
                "latency_ms": round(elapsed, 2),
                "query": query,
            }

        # ---- Step 3: 数据富化 ----
        enriched = await self._enrich_candidates(merged)

        # ---- Step 4: Rerank 精排 ----
        try:
            reranker = self._get_reranker()
            reranked = await reranker.rerank(
                query=query,
                candidates=enriched,
                top_k=effective_top_k,
                score_threshold=effective_threshold,
            )
        except Exception as e:
            logger.error("Rerank 阶段异常: %s，降级为规则排序", e)
            reranked = Reranker.rule_based_rerank(
                candidates=enriched,
                top_k=effective_top_k,
                score_threshold=effective_threshold,
            )
            if degradation == DEGRADATION_NONE:
                degradation = DEGRADATION_RERANK_FALLBACK

        # ---- Step 5: 引用追踪（异步，不阻塞返回） ----
        returned_ids = [r.get("memory_id", "") for r in reranked if r.get("memory_id")]
        if returned_ids:
            asyncio.create_task(
                self.citation_tracker.record_search_hits(returned_ids)
            )

        # ---- Step 6: 格式化返回 ----
        results = self._format_results(reranked)

        elapsed = (time.time() - t_start) * 1000

        logger.info(
            "搜索完成，query: %s，返回: %d / %d 条，降级: %s，耗时: %.0fms",
            query[:80],
            len(results),
            len(merged),
            degradation,
            elapsed,
        )

        return {
            "results": results,
            "total_candidates": len(merged),
            "degradation": degradation,
            "latency_ms": round(elapsed, 2),
            "query": query,
        }

    # ============================================================
    # 公开接口 —— 仅召回（不做 Rerank）
    # ============================================================

    async def search_raw(
        self,
        query: str,
        recall_count: int | None = None,
    ) -> dict[str, Any]:
        """
        仅搜索引擎召回，不做 Rerank 精排。

        供 merge_judge 等下游模块使用，需要更大候选集做后续处理。

        Args:
            query: 用户搜索查询
            recall_count: 召回数量上限（不传则使用配置值）

        Returns:
            召回结果字典：
              {
                "results": list[dict],
                "total_candidates": int,
                "degradation": str,
                "latency_ms": float,
                "query": str,
              }
        """
        t_start = time.time()
        effective_recall = recall_count or self.config.search.recall_count
        degradation = DEGRADATION_NONE

        if not query or not query.strip():
            return {
                "results": [],
                "total_candidates": 0,
                "degradation": DEGRADATION_NONE,
                "latency_ms": 0,
                "query": query or "",
            }

        # 并行检索
        engine_results, step1_degradation = await self._parallel_retrieve(query, effective_recall)
        if step1_degradation:
            degradation = step1_degradation

        if degradation == DEGRADATION_BOTH_FAILED:
            return {
                "results": [],
                "total_candidates": 0,
                "degradation": degradation,
                "latency_ms": round((time.time() - t_start) * 1000, 2),
                "query": query,
            }

        # 合并去重
        merged = ResultMerger.merge(
            lightrag_results=engine_results["lightrag"],
            greprag_results=engine_results["greprag"],
        )

        # 富化
        enriched = await self._enrich_candidates(merged)

        # 格式化
        results = self._format_results(enriched)

        elapsed = (time.time() - t_start) * 1000

        logger.info(
            "search_raw 完成，query: %s，返回: %d / %d 条，耗时: %.0fms",
            query[:80],
            len(results),
            len(merged),
            elapsed,
        )

        return {
            "results": results,
            "total_candidates": len(merged),
            "degradation": degradation,
            "latency_ms": round(elapsed, 2),
            "query": query,
        }

    # ============================================================
    # 内部方法 —— 并行检索
    # ============================================================

    async def _parallel_retrieve(
        self,
        query: str,
        recall_count: int,
    ) -> tuple[dict[str, list[dict[str, Any]]], str]:
        """
        双引擎并行检索。

        两个引擎同时执行，互不阻塞。单引擎故障不中断另一个。

        Returns:
            ({"lightrag": [...], "greprag": [...]}, degradation_status)
        """
        degradation = DEGRADATION_NONE

        # 并行发起两个检索任务
        lightrag_task = asyncio.create_task(
            self.lightrag_engine.hybrid_search(query, recall_count)
        )
        greprag_task = asyncio.create_task(
            self.greprag_engine.search(query, recall_count)
        )

        # 等待两路结果
        lightrag_raw, greprag_raw = await asyncio.gather(
            lightrag_task, greprag_task, return_exceptions=True
        )

        lightrag_results: list[dict[str, Any]] = []
        greprag_results: list[dict[str, Any]] = []

        # 处理 LightRAG 结果
        if isinstance(lightrag_raw, Exception):
            logger.warning("LightRAG 检索异常: %s，降级为仅 GrepRAG", lightrag_raw)
            degradation = DEGRADATION_LIGHTRAG_FAILED
        elif lightrag_raw is None:
            logger.warning("LightRAG 检索返回 None，视为空结果")
            lightrag_results = []
        else:
            lightrag_results = lightrag_raw

        # 处理 GrepRAG 结果
        if isinstance(greprag_raw, Exception):
            logger.warning("GrepRAG 检索异常: %s，降级为仅 LightRAG", greprag_raw)
            if degradation == DEGRADATION_LIGHTRAG_FAILED:
                degradation = DEGRADATION_BOTH_FAILED
            else:
                degradation = DEGRADATION_GREPRAG_FAILED
        elif greprag_raw is None:
            logger.warning("GrepRAG 检索返回 None，视为空结果")
            greprag_results = []
        else:
            greprag_results = greprag_raw

        # GrepRAG search 返回的是 GrepRAGSearchResult（TypedDict-like），需要转为普通 dict
        greprag_results = [dict(r) for r in greprag_results]

        logger.info(
            "并行检索完成，LightRAG: %d 条，GrepRAG: %d 条，降级: %s",
            len(lightrag_results),
            len(greprag_results),
            degradation,
        )

        return (
            {"lightrag": lightrag_results, "greprag": greprag_results},
            degradation,
        )

    # ============================================================
    # 内部方法 —— 数据富化
    # ============================================================

    async def _enrich_candidates(
        self,
        candidates: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """
        从 Redis 批量读取记忆的完整信息和引用统计，富化候选列表。

        富化字段：
          - type, created_at, expires_at（从 Redis 记忆原文）
          - citation_count, last_cited_at, search_hit_count, importance（从 stats）
          - metadata 字典（合并上述所有字段）

        Args:
            candidates: 合并后的候选记忆列表

        Returns:
            富化后的候选列表
        """
        if not candidates:
            return []

        memory_ids = [c.get("memory_id", "") for c in candidates if c.get("memory_id")]

        if not memory_ids:
            return candidates

        # 1. 批量读取 Redis 记忆原文
        memory_docs: dict[str, dict[str, Any]] = {}
        try:
            redis_keys = [
                self.redis_client._make_key("memory", mid) for mid in memory_ids
            ]
            raw_values = await self.redis_client.redis.mget(redis_keys)
            import json as _json
            for mid, raw in zip(memory_ids, raw_values):
                if raw:
                    try:
                        doc = _json.loads(raw) if isinstance(raw, str) else raw
                        if isinstance(doc, dict):
                            memory_docs[mid] = doc
                    except _json.JSONDecodeError:
                        logger.debug("Redis 反序列化失败，memory_id: %s", mid)
        except Exception as e:
            logger.error("批量读取 Redis 记忆原文失败: %s", e)

        # 2. 批量读取引用统计数据
        stats_map: dict[str, dict[str, Any]] = {}
        try:
            stats_map = await self.citation_tracker.get_stats_batch(memory_ids)
        except Exception as e:
            logger.error("批量读取引用统计失败: %s", e)

        # 3. 合并富化
        enriched: list[dict[str, Any]] = []
        for c in candidates:
            mid = c.get("memory_id", "")
            doc = memory_docs.get(mid, {})
            stats = stats_map.get(mid, {})

            # 从记忆原文获取字段
            memory_type = doc.get("type", c.get("type", ""))
            created_at = doc.get("created_at", c.get("created_at", ""))
            expires_at = doc.get("expires_at", "")
            importance = doc.get("importance", stats.get("importance", 0.5))

            # 构建 metadata
            metadata = dict(c.get("metadata", {}) or {})
            metadata["citation_count"] = stats.get("citation_count", metadata.get("citation_count", 0))
            metadata["last_cited_at"] = stats.get("last_cited_at", metadata.get("last_cited_at", ""))
            metadata["search_hit_count"] = stats.get("search_hit_count", metadata.get("search_hit_count", 0))
            metadata["last_searched_at"] = stats.get("last_searched_at", metadata.get("last_searched_at", ""))
            metadata["importance"] = importance

            enriched.append({
                **c,
                "type": c.get("type") or memory_type or doc.get("type", ""),
                "created_at": c.get("created_at") or created_at,
                "expires_at": c.get("expires_at") or expires_at,
                "importance": importance,
                "metadata": metadata,
            })

        logger.info(
            "候选记忆富化完成，Redis 原文命中: %d / %d，统计命中: %d / %d",
            len(memory_docs),
            len(candidates),
            len(stats_map),
            len(candidates),
        )
        return enriched

    # ============================================================
    # 内部方法 —— 格式化返回
    # ============================================================

    def _format_results(
        self,
        candidates: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """
        格式化最终返回的记忆列表。

        每条结果包含：
          memory_id, title, summary, type, score, source,
          citation_count, last_cited_at, created_at, expires_at,
          relevance, freshness, authority, total, reason（如有 Rerank 打分）

        Args:
            candidates: 精排后的候选记忆

        Returns:
            格式化后的结果列表
        """
        formatted: list[dict[str, Any]] = []
        for c in candidates:
            metadata = c.get("metadata", {}) or {}
            item: dict[str, Any] = {
                "memory_id": c.get("memory_id", ""),
                "title": c.get("title", ""),
                "summary": c.get("summary", ""),
                "type": c.get("type", ""),
                "score": c.get("total", c.get("score", 0)),
                "source": c.get("source", ""),
                "citation_count": metadata.get("citation_count", 0),
                "last_cited_at": metadata.get("last_cited_at", ""),
                "created_at": c.get("created_at", ""),
                "expires_at": c.get("expires_at", ""),
                "importance": c.get("importance", metadata.get("importance", 0.5)),
            }

            # 附加 Rerank 打分字段（如有）
            if "relevance" in c:
                item["relevance"] = c["relevance"]
            if "freshness" in c:
                item["freshness"] = c["freshness"]
            if "authority" in c:
                item["authority"] = c["authority"]
            if "total" in c:
                item["total"] = c["total"]
            if "reason" in c:
                item["reason"] = c["reason"]

            # 附加 snippet（如有）
            if c.get("snippet"):
                item["snippet"] = c["snippet"]

            # 附加 lightrag_score / greprag_score（如有）
            if "lightrag_score" in c:
                item["lightrag_score"] = c["lightrag_score"]
            if "greprag_score" in c:
                item["greprag_score"] = c["greprag_score"]

            formatted.append(item)

        return formatted

    # ============================================================
    # 内部方法 —— 辅助
    # ============================================================

    def _get_reranker(self) -> Reranker:
        """
        获取或延迟初始化精排器。

        Returns:
            Reranker 实例

        Raises:
            RuntimeError: LLM 客户端或 PromptManager 未提供时抛出
        """
        if self._reranker is not None:
            return self._reranker

        if self.llm_client is None:
            raise RuntimeError(
                "LLM 客户端未提供，无法初始化 Reranker。"
                "请传入 llm_client 参数或仅使用 search_raw()"
            )
        if self.prompt_manager is None:
            raise RuntimeError(
                "PromptManager 未提供，无法初始化 Reranker。"
                "请传入 prompt_manager 参数或仅使用 search_raw()"
            )

        weights = {
            "relevance": self.config.rerank.weights.relevance,
            "freshness": self.config.rerank.weights.freshness,
            "authority": self.config.rerank.weights.authority,
        }

        self._reranker = Reranker(
            llm_client=self.llm_client,
            model_name=self.config.llm.tasks.rerank.model,
            prompt_manager=self.prompt_manager,
            weights=weights,
            tenant_overrides=self.config.prompts if self.config.prompts else None,
        )

        logger.info("Reranker 延迟初始化完成")
        return self._reranker
