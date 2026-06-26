"""
Ingest 主流程编排 (IngestPipeline) —— 完整摄入流水线

将原始对话内容转换为结构化长期记忆的端到端流程编排器。

六步流程：
  Step 1: 幂等检查 —— 计算 fingerprint = sha256(session_id + round_range)
           检查 Redis 中是否已有处理记录，有且 force=False 时直接返回缓存结果
  Step 2: extractor.extract(content) —— LLM 提取摘要 + 锚点 + 资产变更
           若 skip=True（闲聊内容）则直接返回跳过
  Step 3: merge_judge.judge(summary, assets) —— 双引擎召回 + LLM 合并判断
           返回 decisions + new_memories
  Step 4: writer.execute(decisions, new_memories) —— 双写执行 + 审计日志
  Step 5: 写入幂等记录到 Redis（TTL 30天）
  Step 6: 返回结构化结果

支持单条和批量 ingest。
"""

from __future__ import annotations

import hashlib
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 幂等记录 TTL（30 天，单位秒）
# ---------------------------------------------------------------------------
_IDEMPOTENT_TTL = 30 * 24 * 3600


class IngestPipeline:
    """
    Ingest 主流程编排器。

    将 Extractor / MergeJudge / Writer 串联为完整的摄入流水线，
    并负责幂等去重（基于 session_id + round_range 的指纹）。

    Attributes:
        extractor: Extractor 实例
        merge_judge: MergeJudge 实例
        writer: Writer 实例
        redis_client: RedisClient 实例（用于幂等去重）
        tenant_id: 租户标识
    """

    def __init__(
        self,
        extractor: Any,  # Extractor 实例
        merge_judge: Any,  # MergeJudge 实例
        writer: Any,  # Writer 实例
        redis_client: Any,  # RedisClient 实例
        tenant_id: str,
    ) -> None:
        """
        初始化 Ingest 流水线。

        Args:
            extractor: Extractor 实例
            merge_judge: MergeJudge 实例
            writer: Writer 实例
            redis_client: 已连接的 RedisClient 实例
            tenant_id: 租户标识

        Raises:
            ValueError: 任一必需组件为空时抛出
        """
        if extractor is None:
            raise ValueError("IngestPipeline 的 extractor 不能为 None")
        if merge_judge is None:
            raise ValueError("IngestPipeline 的 merge_judge 不能为 None")
        if writer is None:
            raise ValueError("IngestPipeline 的 writer 不能为 None")
        if redis_client is None:
            raise ValueError("IngestPipeline 的 redis_client 不能为 None")
        if not tenant_id:
            raise ValueError("IngestPipeline 的 tenant_id 不能为空")

        self.extractor = extractor
        self.merge_judge = merge_judge
        self.writer = writer
        self.redis_client = redis_client
        self.tenant_id = tenant_id

        logger.info(
            "IngestPipeline 初始化完成，租户: %s",
            tenant_id,
        )

    async def ingest(
        self,
        content: str,
        session_id: str,
        window_info: dict,
        force: bool = False,
    ) -> dict:
        """
        执行完整 Ingest 流水线。

        Args:
            content: 原始对话内容（多轮拼接文本）
            session_id: 会话唯一标识
            window_info: 窗口信息 dict，格式:
                         {"round_range": "2-5", "token_count": 12000, "max_tokens": 64000}
            force: 是否强制重新处理（忽略幂等检查）

        Returns:
            dict: {
                "ingest_id": str,           # 本次 ingest 唯一标识
                "status": "completed" | "skipped" | "duplicate",
                "fingerprint": str,          # 幂等指纹
                "summary": str,              # 提取的会话摘要
                "memory_ids_created": [...], # 新创建的记忆 ID 列表
                "memory_ids_updated": [...], # 已更新的记忆 ID 列表
                "memory_ids_expired": [...], # 已过期的记忆 ID 列表
                "anchors": [...],            # 提取的锚点关键词
                "reason": str,               # 若 status != completed，说明原因
            }
        """
        if not content or not content.strip():
            logger.warning("IngestPipeline 收到空内容，session_id: %s", session_id)
            return self._result_skipped("空内容", session_id, window_info)

        # ------------------------------------------------------------------
        # Step 1: 幂等检查
        # ------------------------------------------------------------------
        round_range = window_info.get("round_range", "")
        fingerprint = self._compute_fingerprint(session_id, round_range)
        ingest_id = self._generate_ingest_id()

        logger.info(
            "IngestPipeline 开始，ingest_id: %s，fingerprint: %s，force: %s",
            ingest_id, fingerprint, force,
        )

        if not force:
            cached = await self._check_idempotent(fingerprint)
            if cached is not None:
                logger.info(
                    "IngestPipeline 幂等命中，fingerprint: %s，返回缓存结果",
                    fingerprint,
                )
                cached["status"] = "duplicate"
                cached["reason"] = "幂等命中，已跳过重复处理"
                return cached

        # ------------------------------------------------------------------
        # Step 2: 摘要提取
        # ------------------------------------------------------------------
        logger.info("IngestPipeline Step 2: 开始摘要提取，ingest_id: %s", ingest_id)

        try:
            current_time = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            extract_result = await self.extractor.extract(content, current_time=current_time)
        except Exception as e:
            logger.error("IngestPipeline 摘要提取异常: %s", e)
            return self._result_error(f"摘要提取失败: {e}", session_id, window_info, ingest_id, fingerprint)

        # 闲聊判断
        if extract_result.get("skip", False):
            logger.info(
                "IngestPipeline 检测到闲聊内容，跳过后续步骤，ingest_id: %s",
                ingest_id,
            )
            result = self._result_skipped(
                extract_result.get("summary", "闲聊内容"),
                session_id, window_info,
                ingest_id=ingest_id, fingerprint=fingerprint,
            )
            # 闲聊也记录幂等，避免重复处理
            await self._save_idempotent(fingerprint, result)
            return result

        summary = extract_result.get("summary", "")
        anchors = extract_result.get("anchors", [])

        # 构建 assets（传给 merge_judge 的新资产）
        new_assets = {
            "anchors": anchors,
            "persona_changes": extract_result.get("persona_changes", []),
            "knowledge_changes": extract_result.get("knowledge_changes", []),
            "facts": extract_result.get("facts", []),
        }

        logger.info(
            "IngestPipeline Step 2 完成，摘要: %d 字，锚点: %d 个，ingest_id: %s",
            len(summary), len(anchors), ingest_id,
        )

        # ------------------------------------------------------------------
        # Step 3: 合并判断（双引擎召回 + LLM 判断）
        # ------------------------------------------------------------------
        logger.info("IngestPipeline Step 3: 开始合并判断，ingest_id: %s", ingest_id)

        try:
            judge_result = await self.merge_judge.judge(
                new_summary=summary,
                new_assets=new_assets,
                tenant_id=self.tenant_id,
            )
        except Exception as e:
            logger.error("IngestPipeline 合并判断异常: %s", e)
            return self._result_error(f"合并判断失败: {e}", session_id, window_info, ingest_id, fingerprint)

        decisions = judge_result.get("decisions", [])
        new_memories = judge_result.get("new_memories", [])

        logger.info(
            "IngestPipeline Step 3 完成，decisions: %d，new_memories: %d，ingest_id: %s",
            len(decisions), len(new_memories), ingest_id,
        )

        # ------------------------------------------------------------------
        # Step 4: 双写执行
        # ------------------------------------------------------------------
        logger.info("IngestPipeline Step 4: 开始双写执行，ingest_id: %s", ingest_id)

        # 解析 source_rounds
        round_range = window_info.get("round_range", "")
        source_rounds = self._parse_round_range(round_range)

        try:
            written_ids = await self.writer.execute(
                decisions=decisions,
                new_memories=new_memories,
                source_session=session_id,
                source_rounds=source_rounds,
                ingest_id=ingest_id,
            )
        except Exception as e:
            logger.error("IngestPipeline 双写执行异常: %s", e)
            return self._result_error(f"双写执行失败: {e}", session_id, window_info, ingest_id, fingerprint)

        logger.info(
            "IngestPipeline Step 4 完成，写入 %d 条记忆，ingest_id: %s",
            len(written_ids), ingest_id,
        )

        # 分类汇总：区分 created / updated / expired
        memory_ids_created, memory_ids_updated, memory_ids_expired = \
            self._classify_written_ids(decisions, new_memories, written_ids)

        # ------------------------------------------------------------------
        # Step 5: 写入幂等记录到 Redis
        # ------------------------------------------------------------------
        result = {
            "ingest_id": ingest_id,
            "status": "completed",
            "fingerprint": fingerprint,
            "summary": summary,
            "memory_ids_created": memory_ids_created,
            "memory_ids_updated": memory_ids_updated,
            "memory_ids_expired": memory_ids_expired,
            "anchors": anchors,
            "session_id": session_id,
            "round_range": round_range,
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

        await self._save_idempotent(fingerprint, result)

        logger.info(
            "IngestPipeline 完成，ingest_id: %s，created: %d，updated: %d，expired: %d",
            ingest_id,
            len(memory_ids_created),
            len(memory_ids_updated),
            len(memory_ids_expired),
        )

        return result

    async def ingest_batch(
        self,
        sessions: list[dict],
        session_id: str,
        force: bool = False,
    ) -> list[dict]:
        """
        批量 ingest：多个窗口溢出片段按顺序处理并汇总结果。

        每条独立执行 ingest()，互不影响。单条失败不阻塞后续。

        Args:
            sessions: 会话窗口列表，每条格式:
                      {"content": str, "window_info": {"round_range": "2-5", ...}}
            session_id: 会话唯一标识
            force: 是否强制重新处理

        Returns:
            list[dict]: 每条会话的 ingest 结果列表
        """
        if not sessions:
            logger.warning("IngestPipeline batch 收到空列表")
            return []

        logger.info(
            "IngestPipeline batch 开始，共 %d 个窗口片段，session_id: %s",
            len(sessions), session_id,
        )

        results: list[dict] = []
        success_count = 0
        error_count = 0

        for i, session in enumerate(sessions):
            content = session.get("content", "")
            window_info = session.get("window_info", {})

            if not content.strip():
                logger.warning("IngestPipeline batch 第 %d 条内容为空，跳过", i)
                results.append(
                    self._result_skipped("空内容", session_id, window_info)
                )
                error_count += 1
                continue

            try:
                result = await self.ingest(
                    content=content,
                    session_id=session_id,
                    window_info=window_info,
                    force=force,
                )
                results.append(result)
                if result.get("status") == "completed":
                    success_count += 1
                else:
                    error_count += 1
            except Exception as e:
                logger.error(
                    "IngestPipeline batch 第 %d 条处理异常: %s",
                    i, e,
                )
                results.append({
                    "ingest_id": self._generate_ingest_id(),
                    "status": "error",
                    "error": str(e),
                    "session_id": session_id,
                    "window_info": window_info,
                    "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                })
                error_count += 1

        logger.info(
            "IngestPipeline batch 完成，总数: %d，成功: %d，失败/跳过: %d",
            len(sessions), success_count, error_count,
        )

        return results

    # ------------------------------------------------------------------
    # 幂等处理
    # ------------------------------------------------------------------

    @staticmethod
    def _compute_fingerprint(session_id: str, round_range: str) -> str:
        """
        计算幂等指纹：sha256(session_id + ":" + round_range) 的前 16 位 hex。

        Args:
            session_id: 会话 ID
            round_range: 对话轮次范围（如 "2-5"）

        Returns:
            16 位 hex 字符串作为指纹
        """
        raw = f"{session_id}:{round_range}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def _idempotent_key(self, fingerprint: str) -> str:
        """
        生成幂等记录的 Redis Key。

        格式: {tenant_id}:ingest:{fingerprint}

        Args:
            fingerprint: 幂等指纹

        Returns:
            Redis Key 字符串（已含租户前缀）
        """
        # RedisClient._make_key 自动添加租户前缀
        return self.redis_client._make_key("ingest", fingerprint)

    async def _check_idempotent(self, fingerprint: str) -> dict | None:
        """
        检查 Redis 中是否已存在该指纹的处理结果。

        Args:
            fingerprint: 幂等指纹

        Returns:
            dict | None: 缓存的结果，不存在时返回 None
        """
        try:
            full_key = self._idempotent_key(fingerprint)
            cached = await self.redis_client.get_json(full_key)
            if cached and isinstance(cached, dict):
                logger.debug("幂等检查命中，fingerprint: %s", fingerprint)
                return cached
        except Exception as e:
            logger.warning("幂等检查 Redis 读取失败: %s，将重新处理", e)

        return None

    async def _save_idempotent(self, fingerprint: str, result: dict) -> None:
        """
        将处理结果写入 Redis 幂等记录（TTL 30 天）。

        Args:
            fingerprint: 幂等指纹
            result: 完整的 ingest 结果 dict
        """
        try:
            full_key = self._idempotent_key(fingerprint)
            await self.redis_client.set_json(full_key, result, ttl=_IDEMPOTENT_TTL)
            logger.debug("幂等记录已保存，fingerprint: %s，TTL: %d 天", fingerprint, 30)
        except Exception as e:
            logger.warning("幂等记录 Redis 写入失败: %s", e)
            # 幂等写入失败不影响主流程

    # ------------------------------------------------------------------
    # 工具方法
    # ------------------------------------------------------------------

    @staticmethod
    def _generate_ingest_id() -> str:
        """
        生成唯一的 ingest_id。

        格式：ing_{timestamp}_{uuid8}

        Returns:
            str: ingest_id
        """
        ts = int(time.time() * 1000)
        short_uuid = uuid.uuid4().hex[:8]
        return f"ing_{ts}_{short_uuid}"

    @staticmethod
    def _parse_round_range(round_range: str) -> list[int]:
        """
        解析 round_range 字符串为整数列表。

        支持格式：
          - "2-5" → [2, 3, 4, 5]
          - "7" → [7]
          - "1,3,5" → [1, 3, 5]
          - "" → []

        Args:
            round_range: 轮次范围字符串

        Returns:
            整数列表
        """
        if not round_range or not round_range.strip():
            return []

        rounds: list[int] = []

        # 尝试解析逗号分隔
        if "," in round_range:
            for part in round_range.split(","):
                part = part.strip()
                if part.isdigit():
                    rounds.append(int(part))
            return rounds

        # 尝试解析范围格式 "start-end"
        if "-" in round_range:
            parts = round_range.split("-", 1)
            if len(parts) == 2:
                try:
                    start = int(parts[0].strip())
                    end = int(parts[1].strip())
                    if start <= end:
                        rounds = list(range(start, end + 1))
                        return rounds
                except (ValueError, TypeError):
                    pass

        # 尝试解析单个数字
        stripped = round_range.strip()
        if stripped.isdigit():
            rounds.append(int(stripped))

        return rounds

    @staticmethod
    def _classify_written_ids(
        decisions: list[dict],
        new_memories: list[dict],
        written_ids: list[str],
    ) -> tuple[list[str], list[str], list[str]]:
        """
        将写入的 memory_id 分类为 created / updated / expired。

        因为 Writer.execute 返回的是所有涉及的 memory_id（不分类型），
        此处根据 decisions 中的 action 和 new_memories 来推断分类。

        Args:
            decisions: 合并判断的 decisions 列表
            new_memories: 新增记忆列表
            written_ids: Writer 返回的所有 memory_id

        Returns:
            (created_ids, updated_ids, expired_ids) 三个列表
        """
        updated_ids: list[str] = []
        expired_ids: list[str] = []

        for d in decisions:
            action = d.get("action", "").upper()
            mid = d.get("memory_id", "")
            if not mid:
                continue
            if action == "MERGE":
                updated_ids.append(mid)
            elif action == "EXPIRE":
                expired_ids.append(mid)

        # created_ids = written_ids 中不属于 updated/expired 的部分
        non_created = set(updated_ids) | set(expired_ids)
        created_ids = [mid for mid in written_ids if mid not in non_created]

        return created_ids, updated_ids, expired_ids

    # ------------------------------------------------------------------
    # 结果构建
    # ------------------------------------------------------------------

    def _result_skipped(
        self,
        reason: str,
        session_id: str,
        window_info: dict,
        ingest_id: str | None = None,
        fingerprint: str | None = None,
    ) -> dict:
        """
        构建"已跳过"结果。

        Args:
            reason: 跳过原因
            session_id: 会话 ID
            window_info: 窗口信息
            ingest_id: ingest ID（可选）
            fingerprint: 幂等指纹（可选）

        Returns:
            标准结果 dict（status=skipped）
        """
        if ingest_id is None:
            ingest_id = self._generate_ingest_id()
        if fingerprint is None:
            round_range = window_info.get("round_range", "")
            fingerprint = self._compute_fingerprint(session_id, round_range)

        return {
            "ingest_id": ingest_id,
            "status": "skipped",
            "fingerprint": fingerprint,
            "summary": reason,
            "memory_ids_created": [],
            "memory_ids_updated": [],
            "memory_ids_expired": [],
            "anchors": [],
            "session_id": session_id,
            "round_range": window_info.get("round_range", ""),
            "reason": reason,
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    def _result_error(
        self,
        error: str,
        session_id: str,
        window_info: dict,
        ingest_id: str,
        fingerprint: str,
    ) -> dict:
        """
        构建"处理失败"结果。

        Args:
            error: 错误描述
            session_id: 会话 ID
            window_info: 窗口信息
            ingest_id: ingest ID
            fingerprint: 幂等指纹

        Returns:
            标准结果 dict（status=error）
        """
        return {
            "ingest_id": ingest_id,
            "status": "error",
            "fingerprint": fingerprint,
            "summary": "",
            "memory_ids_created": [],
            "memory_ids_updated": [],
            "memory_ids_expired": [],
            "anchors": [],
            "session_id": session_id,
            "round_range": window_info.get("round_range", ""),
            "error": error,
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
