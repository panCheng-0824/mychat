"""
合并判断器 (MergeJudge) —— Ingest Pipeline Step 3

负责判断新提取的内容与已有记忆之间的关系，输出 MERGE / EXPIRE / INSERT / SKIP 决策。

流程：
  1. 从 new_assets 的 anchors 中取前 5 个关键词作为查询词
  2. 并行调用 LightRAG（语义+图谱）和 GrepRAG（关键词精确）进行双引擎召回
  3. 候选合并去重（按 memory_id），按搜索命中次数降序排序
  4. 截断到 merge_candidate_limit 条
  5. 渲染 merge_judge Prompt 并调用 LLM 判断每条候选的处理方式
  6. 解析 LLM 返回的 decisions + new_memories

LLM 调用失败时降级：全部标记为 INSERT。
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

# 复用 extractor 中的健壮 JSON 解析
from src.memory.pipeline.extractor import _robust_json_parse

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 默认搜索每路召回数
# ---------------------------------------------------------------------------
_DEFAULT_SEARCH_TOP_K = 20

# ---------------------------------------------------------------------------
# 默认合并候选上限
# ---------------------------------------------------------------------------
_DEFAULT_MERGE_CANDIDATE_LIMIT = 20


class MergeJudge:
    """
    合并判断器。

    负责搜索已有记忆、调用 LLM 判断新旧记忆的关系，输出合并/插入/过期/跳过决策。

    Attributes:
        llm_client: AsyncOpenAI 兼容的 LLM 客户端
        model_name: 调用 LLM 时使用的模型名称
        prompt_manager: PromptManager 实例，用于渲染 merge_judge 模板
        lightrag_engine: LightRAGEngine 实例，用于语义+图谱召回
        greprag_engine: GrepRAGEngine 实例，用于关键词精确召回
        tenant_overrides: 租户级别的 Prompt 模板覆盖字典
        merge_candidate_limit: 候选记忆截断上限
    """

    def __init__(
        self,
        llm_client: Any,
        model_name: str,
        prompt_manager: Any,  # PromptManager 实例
        lightrag_engine: Any,  # LightRAGEngine 实例
        greprag_engine: Any,  # GrepRAGEngine 实例
        tenant_overrides: dict[str, str] | None = None,
        merge_candidate_limit: int = _DEFAULT_MERGE_CANDIDATE_LIMIT,
    ) -> None:
        """
        初始化合并判断器。

        Args:
            llm_client: AsyncOpenAI 兼容的 LLM 客户端
            model_name: LLM 模型名称
            prompt_manager: PromptManager 实例
            lightrag_engine: LightRAGEngine 实例
            greprag_engine: GrepRAGEngine 实例
            tenant_overrides: 租户 Prompt 模板覆盖
            merge_candidate_limit: 候选记忆截断上限
        """
        if llm_client is None:
            raise ValueError("MergeJudge 的 llm_client 不能为 None")
        if not model_name:
            raise ValueError("MergeJudge 的 model_name 不能为空")
        if prompt_manager is None:
            raise ValueError("MergeJudge 的 prompt_manager 不能为 None")
        if lightrag_engine is None:
            raise ValueError("MergeJudge 的 lightrag_engine 不能为 None")
        if greprag_engine is None:
            raise ValueError("MergeJudge 的 greprag_engine 不能为 None")

        self.llm_client = llm_client
        self.model_name = model_name
        self.prompt_manager = prompt_manager
        self.lightrag_engine = lightrag_engine
        self.greprag_engine = greprag_engine
        self.tenant_overrides = tenant_overrides
        self.merge_candidate_limit = merge_candidate_limit

        logger.info(
            "MergeJudge 初始化完成，模型: %s，候选上限: %d",
            model_name,
            merge_candidate_limit,
        )

    async def judge(
        self,
        new_summary: str,
        new_assets: dict,
        tenant_id: str,
    ) -> dict:
        """
        判断新内容与已有记忆的关系，输出合并决策。

        流程：
          1. 从 new_assets["anchors"] 提取前 5 个关键词作为查询词
          2. 双引擎并行召回已有记忆
          3. 候选合并去重，按搜索得分排序截断
          4. 调用 LLM 做合并判断
          5. 解析 JSON 响应
          6. LLM 失败时全部降级为 INSERT

        Args:
            new_summary: 新生成的会话摘要文本
            new_assets: 新提取的数据资产 dict，至少包含 anchors 字段
            tenant_id: 租户标识（用于日志追踪）

        Returns:
            dict: {
                "decisions": [         # 对已有记忆的操作决策
                    {
                        "memory_id": str,
                        "action": "MERGE" | "EXPIRE" | "SKIP",
                        "merged_content": str,   # MERGE 时的合并后文本
                        "reason": str,           # 决策理由
                    }
                ],
                "new_memories": [      # 需要新增的记忆
                    {
                        "action": "INSERT",
                        "type": "persona" | "project_knowledge" | "fact",
                        "title": str,
                        "content": str,
                        "importance": float,
                        "reason": str,
                    }
                ],
            }
        """
        logger.info(
            "MergeJudge 开始判断，租户: %s，摘要长度: %d，锚点: %d 个",
            tenant_id,
            len(new_summary or ""),
            len(new_assets.get("anchors", [])),
        )

        # ------------------------------------------------------------------
        # Step 1: 搜索已有记忆（双引擎召回）
        # ------------------------------------------------------------------
        candidates = await self._search_candidates(new_assets, tenant_id)

        logger.info(
            "MergeJudge 候选记忆召回完成，候选数: %d（截断上限: %d）",
            len(candidates),
            self.merge_candidate_limit,
        )

        # ------------------------------------------------------------------
        # Step 2: 渲染 merge_judge Prompt 并调用 LLM
        # ------------------------------------------------------------------
        # 构建 new_assets 的可读摘要（避免 JSON 过长超出上下文）
        new_assets_summary = self._summarize_assets(new_assets)

        try:
            rendered_prompt = self.prompt_manager.render(
                "merge_judge",
                {
                    "new_summary": new_summary or "",
                    "new_assets": new_assets_summary,
                    "candidates": candidates,
                },
                tenant_overrides=self.tenant_overrides,
            )
        except Exception as e:
            logger.error("MergeJudge 渲染 merge_judge Prompt 失败: %s，全部降级为 INSERT", e)
            return self._fallback_all_insert(new_assets)

        try:
            logger.debug("MergeJudge 开始调用 LLM，模型: %s", self.model_name)
            response = await self.llm_client.chat.completions.create(
                model=self.model_name,
                messages=[{"role": "user", "content": rendered_prompt}],
                max_tokens=4096,
                temperature=0.3,
                response_format={"type": "json_object"},
            )
            raw_output = response.choices[0].message.content or ""
            logger.debug("MergeJudge LLM 返回长度: %d 字符", len(raw_output))
        except Exception as e:
            logger.error("MergeJudge LLM 调用失败: %s，全部降级为 INSERT", e)
            return self._fallback_all_insert(new_assets)

        # ------------------------------------------------------------------
        # Step 3: 解析 JSON
        # ------------------------------------------------------------------
        parsed = _robust_json_parse(raw_output)
        if parsed is None:
            logger.warning("MergeJudge JSON 解析失败，全部降级为 INSERT")
            return self._fallback_all_insert(new_assets)

        # 标准化输出
        result = self._normalize_result(parsed)

        decision_count = len(result.get("decisions", []))
        new_count = len(result.get("new_memories", []))

        logger.info(
            "MergeJudge 判断完成，decisions: %d 条，new_memories: %d 条",
            decision_count,
            new_count,
        )

        # 统计各动作数量
        action_counts: dict[str, int] = {}
        for d in result.get("decisions", []):
            action = d.get("action", "UNKNOWN")
            action_counts[action] = action_counts.get(action, 0) + 1
        logger.info("MergeJudge 决策分布: %s", action_counts)

        return result

    # ------------------------------------------------------------------
    # 内部方法 —— 候选搜索
    # ------------------------------------------------------------------

    async def _search_candidates(
        self,
        new_assets: dict,
        tenant_id: str,
    ) -> list[dict]:
        """
        从 new_assets 的 anchors 中提取关键词，双引擎并行搜索已有记忆。

        搜索策略：
          - 从 anchors 取前 5 个作为查询关键词
          - 每路召回 20 条
          - 按 memory_id 合并去重
          - 按搜索得分排序，截断到 merge_candidate_limit

        Args:
            new_assets: 新提取的资产 dict
            tenant_id: 租户标识

        Returns:
            排序截断后的候选记忆列表，每条含 memory_id / type / title / summary / importance
        """
        anchors = new_assets.get("anchors", [])
        if not anchors:
            logger.info("MergeJudge 无锚点关键词，跳过搜索")
            return []

        # 取前 5 个关键词作为查询词
        query_keywords = anchors[:5]
        query = " ".join(query_keywords)
        logger.info("MergeJudge 搜索查询: %s", query)

        # 并行双引擎搜索
        lightrag_task = asyncio.create_task(
            self._safe_lightrag_search(query, _DEFAULT_SEARCH_TOP_K)
        )
        greprag_task = asyncio.create_task(
            self._safe_greprag_search(query, _DEFAULT_SEARCH_TOP_K)
        )

        lightrag_results, greprag_results = await asyncio.gather(
            lightrag_task, greprag_task
        )

        logger.info(
            "MergeJudge 双引擎召回完成，LightRAG: %d，GrepRAG: %d",
            len(lightrag_results),
            len(greprag_results),
        )

        # 合并去重：按 memory_id
        merged: dict[str, dict] = {}

        # 处理 LightRAG 结果
        for item in lightrag_results:
            mid = item.get("memory_id", "")
            if not mid:
                continue
            score = item.get("score", 0.0)
            merged[mid] = {
                "memory_id": mid,
                "type": item.get("type", ""),
                "title": item.get("title", ""),
                "summary": item.get("summary", ""),
                "importance": item.get("importance", 0.5),
                "search_hit_count": 1,
                "citation_count": item.get("metadata", {}).get("citation_count", 0) if isinstance(item.get("metadata"), dict) else 0,
                "_score": score,
                "_source": "lightrag",
            }

        # 处理 GrepRAG 结果（合并到已有条目或新增）
        for item in greprag_results:
            mid = item.get("memory_id", "")
            if not mid:
                continue
            # GrepRAG rank 越小越相关，转换为正向分数
            rank = item.get("rank", 999.0)
            grep_score = 1.0 / (1.0 + rank)  # 归一化到 0~1

            if mid in merged:
                merged[mid]["search_hit_count"] += 1
                merged[mid]["_source"] = "both"
                merged[mid]["_score"] = max(merged[mid]["_score"], grep_score)
            else:
                merged[mid] = {
                    "memory_id": mid,
                    "type": item.get("type", ""),
                    "title": item.get("title", ""),
                    "summary": item.get("summary", ""),
                    "importance": item.get("importance", 0.5),
                    "search_hit_count": 1,
                    "citation_count": 0,
                    "_score": grep_score,
                    "_source": "greprag",
                }

        # 排序：优先按 search_hit_count（双引擎命中）降序，再按 _score 降序
        sorted_candidates = sorted(
            merged.values(),
            key=lambda c: (c.get("search_hit_count", 0), c.get("_score", 0)),
            reverse=True,
        )

        # 截断到上限
        truncated = sorted_candidates[: self.merge_candidate_limit]

        # 移除内部排序字段，保留 Prompt 需要的字段
        clean_candidates = []
        for c in truncated:
            clean_candidates.append({
                "memory_id": c["memory_id"],
                "type": c.get("type", ""),
                "title": c.get("title", ""),
                "summary": c.get("summary", ""),
                "importance": c.get("importance", 0.5),
            })

        return clean_candidates

    async def _safe_lightrag_search(self, query: str, top_k: int) -> list[dict]:
        """
        安全调用 LightRAG 搜索，失败时返回空列表不抛异常。

        Args:
            query: 搜索查询
            top_k: 返回上限

        Returns:
            搜索结果列表
        """
        try:
            results = await self.lightrag_engine.hybrid_search(query, top_k=top_k)
            return results if isinstance(results, list) else []
        except Exception as e:
            logger.error("MergeJudge LightRAG 搜索异常: %s", e)
            return []

    async def _safe_greprag_search(self, query: str, top_k: int) -> list[dict]:
        """
        安全调用 GrepRAG 搜索，失败时返回空列表不抛异常。

        Args:
            query: 搜索查询
            top_k: 返回上限

        Returns:
            搜索结果列表（dict 形式）
        """
        try:
            results = await self.greprag_engine.search(query, top_k=top_k)
            if not results:
                return []
            # GrepRAG 返回的是 GrepRAGSearchResult TypedDict，转为普通 dict
            return [dict(r) for r in results]
        except Exception as e:
            logger.error("MergeJudge GrepRAG 搜索异常: %s", e)
            return []

    # ------------------------------------------------------------------
    # 内部方法 —— 资产摘要生成
    # ------------------------------------------------------------------

    @staticmethod
    def _summarize_assets(new_assets: dict) -> str:
        """
        将 new_assets 字典转为可读字符串摘要，避免 JSON 过长超出 LLM 上下文。

        仅截取 persona_changes / knowledge_changes / facts 每种前 3 条。

        Args:
            new_assets: 包含 anchors / persona_changes / knowledge_changes / facts 的字典

        Returns:
            可读的资产摘要字符串
        """
        parts: list[str] = []

        anchors = new_assets.get("anchors", [])
        if anchors:
            parts.append(f"锚点关键词: {', '.join(anchors[:10])}")

        persona = new_assets.get("persona_changes", [])
        if persona:
            items = persona[:3]
            lines = [
                f"  - [{p.get('entity', '?')}] {p.get('trait', '?')}: {p.get('value', '?')} (置信度: {p.get('confidence', 0)})"
                for p in items
            ]
            parts.append(f"人物画像变更 ({len(persona)} 条):\n" + "\n".join(lines))

        knowledge = new_assets.get("knowledge_changes", [])
        if knowledge:
            items = knowledge[:3]
            lines = [
                f"  - [{k.get('project', '?')}] {k.get('title', '?')}: {k.get('summary', '?')}"
                for k in items
            ]
            parts.append(f"项目知识变更 ({len(knowledge)} 条):\n" + "\n".join(lines))

        facts = new_assets.get("facts", [])
        if facts:
            items = facts[:3]
            lines = [
                f"  - ({f.get('subject', '?')}) -[{f.get('predicate', '?')}]-> ({f.get('object', '?')})"
                for f in items
            ]
            parts.append(f"关联事实 ({len(facts)} 条):\n" + "\n".join(lines))

        return "\n\n".join(parts) if parts else "(无资产信息)"

    # ------------------------------------------------------------------
    # 内部方法 —— 结果标准化与降级
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_result(parsed: dict) -> dict:
        """
        标准化 LLM 返回的 merge_judge 结果字段。

        Args:
            parsed: LLM JSON 解析后的 dict

        Returns:
            标准化后的 {"decisions": [...], "new_memories": [...]}
        """
        decisions = parsed.get("decisions", [])
        if not isinstance(decisions, list):
            decisions = []

        # 标准化每条 decision
        normalized_decisions = []
        for d in decisions:
            if not isinstance(d, dict):
                continue
            normalized_decisions.append({
                "memory_id": str(d.get("memory_id", "")),
                "action": str(d.get("action", "SKIP")).upper(),
                "merged_content": str(d.get("merged_content", "") or ""),
                "reason": str(d.get("reason", "") or ""),
            })

        new_memories = parsed.get("new_memories", [])
        if not isinstance(new_memories, list):
            new_memories = []

        # 标准化每条 new_memory
        normalized_new = []
        for nm in new_memories:
            if not isinstance(nm, dict):
                continue
            normalized_new.append({
                "action": "INSERT",
                "type": str(nm.get("type", "knowledge")),
                "title": str(nm.get("title", "")),
                "content": str(nm.get("content", "")),
                "importance": float(nm.get("importance", 0.5)),
                "reason": str(nm.get("reason", "") or ""),
            })

        return {
            "decisions": normalized_decisions,
            "new_memories": normalized_new,
        }

    def _fallback_all_insert(self, new_assets: dict) -> dict:
        """
        降级处理：LLM 不可用时将所有新资产标记为 INSERT。

        为 persona_changes / knowledge_changes / facts 分别创建独立的 INSERT 条目。

        Args:
            new_assets: 新提取的资产 dict

        Returns:
            {"decisions": [], "new_memories": [...]}
        """
        logger.warning("MergeJudge 降级：所有新资产标记为 INSERT")

        new_memories = []

        # 人物画像变更 → INSERT
        for pc in new_assets.get("persona_changes", []):
            title = f"人物画像: {pc.get('entity', '用户')} - {pc.get('trait', '未知')}"
            content_parts = [
                f"角色: {pc.get('entity', '用户')}",
                f"特征: {pc.get('trait', '')}",
                f"表现: {pc.get('value', '')}",
                f"证据: {pc.get('evidence', '')}",
            ]
            new_memories.append({
                "action": "INSERT",
                "type": "persona",
                "title": title,
                "content": "\n".join(content_parts),
                "importance": float(pc.get("confidence", 0.5)),
                "reason": "LLM 降级自动 INSERT",
            })

        # 项目知识变更 → INSERT
        for kc in new_assets.get("knowledge_changes", []):
            title = kc.get("title", "项目知识")
            content_parts = [
                f"项目: {kc.get('project', '未知')}",
                f"分类: {kc.get('category', '')}",
                f"标题: {kc.get('title', '')}",
                f"内容: {kc.get('summary', '')}",
                f"原因: {kc.get('why', '')}",
            ]
            new_memories.append({
                "action": "INSERT",
                "type": "project_knowledge",
                "title": title,
                "content": "\n".join(content_parts),
                "importance": 0.5,
                "reason": "LLM 降级自动 INSERT",
            })

        # 关联事实 → INSERT
        for fact in new_assets.get("facts", []):
            title = f"事实: {fact.get('subject', '?')} {fact.get('predicate', '?')} {fact.get('object', '?')}"
            content_parts = [
                f"主体: {fact.get('subject', '')}",
                f"关系: {fact.get('predicate', '')}",
                f"客体: {fact.get('object', '')}",
                f"状态: {fact.get('status', 'active')}",
            ]
            new_memories.append({
                "action": "INSERT",
                "type": "fact",
                "title": title,
                "content": "\n".join(content_parts),
                "importance": 0.5,
                "reason": "LLM 降级自动 INSERT",
            })

        logger.info("MergeJudge 降级生成 %d 条 INSERT 新记忆", len(new_memories))

        return {
            "decisions": [],
            "new_memories": new_memories,
        }
