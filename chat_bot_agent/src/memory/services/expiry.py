"""
过期策略执行器（ExpiryManager）

负责记忆的过期审查、手动过期/恢复/归档操作。核心流程：

1. 从 Redis SCAN 筛选候选记忆（status=active 且满足过期条件）
2. 分批次调用 LLM 审查（每批最多 20 条），使用 expiry_review Prompt
3. 根据 LLM 返回的 KEEP / EXPIRE / ARCHIVE 判断执行决策
4. 高重要性记忆（importance > min_importance_to_keep）受保护，仅降权不删除
5. 所有状态变更写入 SQLite audit_log 表

Redis 元数据结构：
    Key: {tenant_id}:memory:{memory_id}:meta
    Hash: {status, type, importance, created_at, updated_at, expired_at}
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from ..config.models import ExpiryConfig
from ..prompts.manager import PromptManager

logger = logging.getLogger(__name__)

# 过期审查 Prompt 模板名
_EXPIRY_REVIEW_PROMPT = "expiry_review"

# LLM 审查批次大小
_REVIEW_BATCH_SIZE = 20

# audit_log 建表 DDL
_AUDIT_LOG_CREATE_SQL = """
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    memory_id TEXT NOT NULL,
    session_id TEXT DEFAULT '',
    timestamp REAL NOT NULL,
    detail TEXT DEFAULT ''
)
"""

_AUDIT_LOG_INSERT_SQL = """
INSERT INTO audit_log (tenant_id, event_type, memory_id, session_id, timestamp, detail)
VALUES (?, ?, ?, ?, ?, ?)
"""


class ExpiryManager:
    """
    过期策略执行器

    负责记忆的过期审查、手动过期/恢复/归档操作。LLM 审查时
    使用 PromptManager 渲染 expiry_review 模板并调用 LLM 客户端。

    Attributes:
        redis_client: Redis 异步客户端
        llm_client: LLM 异步客户端（需支持 chat.completions.create 接口）
        model_name: 过期审查使用的模型名称
        prompt_manager: Prompt 管理器
        tenant_id: 租户标识
        config: 过期策略配置
        sqlite_client: SQLite 客户端（可选，用于写 audit_log）
    """

    def __init__(
        self,
        redis_client: Any,
        llm_client: Any,
        model_name: str,
        prompt_manager: PromptManager,
        tenant_id: str,
        config: ExpiryConfig,
        sqlite_client: Any = None,
    ) -> None:
        """
        初始化过期策略执行器。

        Args:
            redis_client: RedisClient 实例（需已连接）
            llm_client: LLM 异步客户端，需支持 chat.completions.create 接口
            model_name: 过期审查使用的模型名称
            prompt_manager: PromptManager 实例，用于渲染 expiry_review 模板
            tenant_id: 租户标识
            config: TenantConfig.expiry 子配置
            sqlite_client: SQLiteClient 实例（可选，用于写 audit_log）

        Raises:
            ValueError: 关键参数为 None 或空时抛出
        """
        if redis_client is None:
            raise ValueError("redis_client 不能为 None")
        if llm_client is None:
            raise ValueError("llm_client 不能为 None")
        if not model_name:
            raise ValueError("model_name 不能为空")
        if prompt_manager is None:
            raise ValueError("prompt_manager 不能为 None")
        if not tenant_id:
            raise ValueError("tenant_id 不能为空")
        if config is None:
            raise ValueError("config 不能为 None")

        self.redis_client = redis_client
        self.llm_client = llm_client
        self.model_name = model_name
        self.prompt_manager = prompt_manager
        self.tenant_id = tenant_id
        self.config = config
        self.sqlite_client = sqlite_client

        # 确保 audit_log 表存在
        if self.sqlite_client is not None and self.sqlite_client.is_connected:
            self._init_audit_log()

        logger.info(
            "ExpiryManager 初始化完成，租户: %s，TTL: %d 天，"
            "最低保留重要性: %.2f，引用衰减: %d 天，audit_log: %s",
            tenant_id,
            config.default_ttl_days,
            config.min_importance_to_keep,
            config.citation_decay_days,
            "已启用" if sqlite_client else "未启用",
        )

    # ================================================================
    # 公开接口 —— 过期审查
    # ================================================================

    async def review_expired(self, limit: int = 50) -> dict[str, int]:
        """
        执行完整的过期审查流程。

        流程：
        1. 从 Redis SCAN 所有 stats，筛选候选记忆（status=active 且满足过期条件）
        2. 分批次调用 LLM 审查（每批最多 20 条）
        3. 根据 LLM 返回的 KEEP / EXPIRE / ARCHIVE 判断执行决策
        4. 高重要性记忆受保护（importance > min_importance_to_keep）

        Args:
            limit: 最多审查的记忆条数

        Returns:
            dict: {"kept": N, "expired": N, "archived": N}
        """
        if not self._redis_available():
            logger.warning("review_expired: Redis 未连接，跳过审查")
            return {"kept": 0, "expired": 0, "archived": 0}

        logger.info("开始过期审查，租户: %s，上限: %d 条", self.tenant_id, limit)

        try:
            # 1. 筛选候选记忆
            candidates = await self._find_expired_candidates(limit)
            if not candidates:
                logger.info("过期审查：无候选记忆，跳过")
                return {"kept": 0, "expired": 0, "archived": 0}

            logger.info("过期审查：发现 %d 条候选记忆", len(candidates))

            # 2. 分批次 LLM 审查
            decisions: dict[str, str] = {}  # {memory_id: "KEEP"|"EXPIRE"|"ARCHIVE"}
            for i in range(0, len(candidates), _REVIEW_BATCH_SIZE):
                batch = candidates[i : i + _REVIEW_BATCH_SIZE]
                batch_decisions = await self._review_batch(batch)
                decisions.update(batch_decisions)

            # 3. 执行决策
            kept = 0
            expired = 0
            archived = 0

            for memory_id, importance in candidates:
                decision = decisions.get(memory_id, "KEEP")  # 默认保留

                # 高重要性保护
                if (
                    decision in ("EXPIRE", "ARCHIVE")
                    and importance > self.config.min_importance_to_keep
                ):
                    logger.info(
                        "高重要性记忆受保护，memory_id: %s，importance: %.4f，"
                        "原决策: %s → 降为 KEEP（降权）",
                        memory_id,
                        importance,
                        decision,
                    )
                    # 高重要性记忆即使过期也只降权（保留但降低搜索优先级）
                    await self._downgrade_memory(memory_id)
                    kept += 1
                    continue

                # 执行操作
                if decision == "KEEP":
                    await self._extend_ttl(memory_id)
                    kept += 1
                elif decision == "EXPIRE":
                    await self._execute_expire(memory_id, "LLM 过期审查判定为过期")
                    expired += 1
                elif decision == "ARCHIVE":
                    await self._execute_archive(memory_id, "LLM 过期审查判定为归档")
                    archived += 1
                else:
                    logger.warning("未知决策 '%s'，memory_id: %s，默认保留", decision, memory_id)
                    await self._extend_ttl(memory_id)
                    kept += 1

            logger.info(
                "过期审查完成，租户: %s，保留: %d，过期: %d，归档: %d",
                self.tenant_id,
                kept,
                expired,
                archived,
            )
            return {"kept": kept, "expired": expired, "archived": archived}

        except Exception as e:
            logger.error("过期审查异常，租户: %s，错误: %s", self.tenant_id, e)
            return {"kept": 0, "expired": 0, "archived": 0}

    # ================================================================
    # 公开接口 —— 手动操作
    # ================================================================

    async def mark_expired(self, memory_id: str, reason: str = "") -> None:
        """
        手动标记一条记忆为过期。

        将 meta 中 status 设为 "expired"，并写入 audit_log。

        Args:
            memory_id: 记忆唯一标识
            reason: 过期原因
        """
        if not memory_id:
            logger.warning("mark_expired: memory_id 为空")
            return

        if not self._redis_available():
            logger.warning("mark_expired: Redis 未连接，跳过")
            return

        detail = f"手动过期" + (f": {reason}" if reason else "")
        logger.info("手动标记过期，memory_id: %s，原因: %s", memory_id, detail)

        try:
            await self._execute_expire(memory_id, detail)
        except Exception as e:
            logger.error("手动标记过期失败，memory_id: %s，错误: %s", memory_id, e)
            raise

    async def restore_memory(self, memory_id: str, reason: str = "") -> None:
        """
        恢复过期或被取代的记忆为 active 状态。

        更新 meta：status=active，expired_at 延长至 TTL 天后。
        写入 audit_log。

        Args:
            memory_id: 记忆唯一标识
            reason: 恢复原因
        """
        if not memory_id:
            logger.warning("restore_memory: memory_id 为空")
            return

        if not self._redis_available():
            logger.warning("restore_memory: Redis 未连接，跳过")
            return

        detail = f"手动恢复" + (f": {reason}" if reason else "")
        logger.info("手动恢复记忆，memory_id: %s，原因: %s", memory_id, detail)

        try:
            meta_key = self._make_key("memory", memory_id, "meta")
            now = datetime.now(timezone.utc)
            new_expired_at = now + timedelta(days=self.config.default_ttl_days)

            await self.redis_client.redis.hset(meta_key, mapping={
                "status": "active",
                "updated_at": now.isoformat(),
                "expired_at": new_expired_at.isoformat(),
            })

            self._write_audit_log(
                event_type="RESTORED",
                memory_id=memory_id,
                detail=detail,
            )

            logger.info("记忆恢复完成，memory_id: %s，新过期时间: %s", memory_id, new_expired_at.isoformat())
        except Exception as e:
            logger.error("记忆恢复失败，memory_id: %s，错误: %s", memory_id, e)
            raise

    async def archive_memory(self, memory_id: str, reason: str = "") -> None:
        """
        手动归档一条记忆。

        将 meta 中 status 设为 "archived"，并写入 audit_log。

        Args:
            memory_id: 记忆唯一标识
            reason: 归档原因
        """
        if not memory_id:
            logger.warning("archive_memory: memory_id 为空")
            return

        if not self._redis_available():
            logger.warning("archive_memory: Redis 未连接，跳过")
            return

        detail = f"手动归档" + (f": {reason}" if reason else "")
        logger.info("手动归档记忆，memory_id: %s，原因: %s", memory_id, detail)

        try:
            await self._execute_archive(memory_id, detail)
        except Exception as e:
            logger.error("手动归档失败，memory_id: %s，错误: %s", memory_id, e)
            raise

    # ================================================================
    # 内部方法 —— 候选记忆筛选
    # ================================================================

    async def _find_expired_candidates(self, limit: int) -> list[tuple[str, float]]:
        """
        从 Redis 中扫描并筛选候选过期记忆。

        使用 SCAN 遍历所有 meta Key，筛选条件：
            - status == "active"
            - expired_at 已到期 或 last_cited_at 超过 citation_decay_days 天前

        Args:
            limit: 最多返回条数

        Returns:
            list[tuple[str, float]]: [(memory_id, importance), ...]
        """
        now = datetime.now(timezone.utc)
        pattern = self._make_key("memory", "*", "meta")
        candidates: list[tuple[str, float]] = []

        cursor = 0
        while True:
            try:
                cursor, keys = await self.redis_client.redis.scan(
                    cursor, match=pattern, count=100
                )
            except Exception as e:
                logger.error("Redis SCAN 失败，pattern: %s，错误: %s", pattern, e)
                break

            for key in keys:
                if len(candidates) >= limit:
                    break

                # 从 Key 中提取 memory_id
                # Key 格式: {tenant_id}:memory:{memory_id}:meta
                memory_id = self._extract_memory_id(key)
                if not memory_id:
                    continue

                # 读取 meta
                try:
                    meta = await self.redis_client.redis.hgetall(key)
                    if not meta:
                        continue

                    status = self._decode_field(meta, "status", "active")
                    if status != "active":
                        continue  # 只审查 active 状态的记忆

                    importance = float(self._decode_field(meta, "importance", "0"))
                    expired_at_str = self._decode_field(meta, "expired_at", "")

                    # 判断是否满足过期条件
                    is_expired = False
                    if expired_at_str:
                        try:
                            expired_at = datetime.fromisoformat(expired_at_str)
                            if now >= expired_at:
                                is_expired = True
                        except (ValueError, TypeError):
                            logger.debug("无法解析 expired_at: %s", expired_at_str)

                    # 检查引用衰减（即使未到期，长时间未引用也可能是候选）
                    if not is_expired:
                        stats_key = self._make_key("memory", memory_id, "stats")
                        try:
                            last_cited_raw = await self.redis_client.redis.hget(
                                stats_key, "last_cited_at"
                            )
                            if last_cited_raw:
                                days_since = self._parse_days_since(last_cited_raw)
                                if days_since > self.config.citation_decay_days:
                                    is_expired = True
                        except Exception as e:
                            logger.debug(
                                "读取 stats 失败，memory_id: %s，错误: %s",
                                memory_id, e,
                            )

                    if is_expired:
                        candidates.append((memory_id, importance))

                except Exception as e:
                    logger.error("检查候选记忆失败，key: %s，错误: %s", key, e)
                    continue

            if cursor == 0 or len(candidates) >= limit:
                break

        # 按重要性从低到高排序（优先清理低价值记忆）
        candidates.sort(key=lambda x: x[1])

        logger.info(
            "过期候选筛选完成，共 %d 条（扫描到上限: %s）",
            len(candidates),
            len(candidates) >= limit,
        )
        return candidates[:limit]

    # ================================================================
    # 内部方法 —— LLM 审查
    # ================================================================

    async def _review_batch(
        self, batch: list[tuple[str, float]]
    ) -> dict[str, str]:
        """
        对一批候选记忆调用 LLM 进行过期审查。

        使用 PromptManager 渲染 expiry_review 模板，将候选记忆的
        memory_id 和 importance 传给 LLM，解析返回的 KEEP/EXPIRE/ARCHIVE 决策。

        Args:
            batch: [(memory_id, importance), ...]

        Returns:
            dict[str, str]: {memory_id: "KEEP"|"EXPIRE"|"ARCHIVE"}
        """
        if not batch:
            return {}

        # 构造审查数据
        memories_for_review = [
            {"memory_id": mid, "importance": round(imp, 4)}
            for mid, imp in batch
        ]

        try:
            current_time = datetime.now(timezone.utc).isoformat()

            # 渲染 Prompt
            prompt = self.prompt_manager.render(
                _EXPIRY_REVIEW_PROMPT,
                {
                    "memories": memories_for_review,
                    "current_time": current_time,
                },
            )

            logger.info(
                "LLM 过期审查调用开始，批次大小: %d，模型: %s",
                len(batch), self.model_name,
            )

            # 调用 LLM
            response = await self.llm_client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {"role": "user", "content": prompt},
                ],
                max_tokens=2048,
                temperature=0.1,  # 低温度确保输出稳定
            )

            content = response.choices[0].message.content
            if content is None:
                logger.warning("LLM 过期审查返回内容为空，全部默认保留")
                return {mid: "KEEP" for mid, _ in batch}

            logger.info("LLM 过期审查完成，响应长度: %d 字符", len(content))

            # 解析 LLM 响应
            decisions = self._parse_review_response(content, batch)
            return decisions

        except Exception as e:
            logger.error("LLM 过期审查失败，错误: %s，默认全部保留", e)
            # LLM 不可用时默认保留所有记忆（安全策略）
            return {mid: "KEEP" for mid, _ in batch}

    @staticmethod
    def _parse_review_response(
        response_text: str,
        batch: list[tuple[str, float]],
    ) -> dict[str, str]:
        """
        解析 LLM 返回的过期审查结果。

        支持的格式：
            - JSON 数组：[{"memory_id": "x", "decision": "KEEP"}, ...]
            - JSON 对象：{"decisions": [...]}
            - 逐行格式：memory_id: DECISION

        Args:
            response_text: LLM 响应原始文本
            batch: 原始批次 [(memory_id, importance), ...]

        Returns:
            dict[str, str]: {memory_id: decision}
        """
        batch_ids = {mid for mid, _ in batch}
        decisions: dict[str, str] = {}

        # 尝试 JSON 解析
        try:
            # 提取可能的 JSON 块
            text = response_text.strip()
            # 尝试找到 JSON 数组或对象
            if "```" in text:
                # 从 markdown 代码块中提取
                lines = text.split("\n")
                json_lines = []
                in_block = False
                for line in lines:
                    if line.startswith("```"):
                        if in_block:
                            break
                        in_block = True
                        continue
                    if in_block:
                        json_lines.append(line)
                text = "\n".join(json_lines)

            parsed = json.loads(text)

            if isinstance(parsed, list):
                for item in parsed:
                    mid = item.get("memory_id", "")
                    decision = item.get("decision", "KEEP").upper().strip()
                    if mid and decision in ("KEEP", "EXPIRE", "ARCHIVE"):
                        decisions[mid] = decision

            elif isinstance(parsed, dict):
                items = parsed.get("decisions", [parsed])
                if isinstance(items, list):
                    for item in items:
                        mid = item.get("memory_id", "")
                        decision = item.get("decision", "KEEP").upper().strip()
                        if mid and decision in ("KEEP", "EXPIRE", "ARCHIVE"):
                            decisions[mid] = decision

        except (json.JSONDecodeError, AttributeError):
            # JSON 解析失败，尝试逐行解析
            for line in response_text.split("\n"):
                line = line.strip()
                if ":" in line and not line.startswith("#"):
                    parts = line.split(":", 1)
                    potential_mid = parts[0].strip()
                    potential_decision = parts[1].strip().upper()
                    if potential_mid in batch_ids:
                        for valid in ("KEEP", "EXPIRE", "ARCHIVE"):
                            if valid in potential_decision:
                                decisions[potential_mid] = valid
                                break

        # 确保批次中每条记忆都有决策（未解析到的默认 KEEP）
        for mid, _ in batch:
            if mid not in decisions:
                decisions[mid] = "KEEP"

        logger.info(
            "过期审查解析完成，KEEP: %d，EXPIRE: %d，ARCHIVE: %d",
            sum(1 for v in decisions.values() if v == "KEEP"),
            sum(1 for v in decisions.values() if v == "EXPIRE"),
            sum(1 for v in decisions.values() if v == "ARCHIVE"),
        )
        return decisions

    # ================================================================
    # 内部方法 —— 决策执行
    # ================================================================

    async def _extend_ttl(self, memory_id: str) -> None:
        """延长记忆的过期时间。"""
        meta_key = self._make_key("memory", memory_id, "meta")
        new_expired_at = (
            datetime.now(timezone.utc) + timedelta(days=self.config.default_ttl_days)
        )
        try:
            await self.redis_client.redis.hset(
                meta_key, "expired_at", new_expired_at.isoformat()
            )
            logger.debug("TTL 已延长，memory_id: %s，新过期时间: %s", memory_id, new_expired_at.isoformat())
        except Exception as e:
            logger.error("延长 TTL 失败，memory_id: %s，错误: %s", memory_id, e)

    async def _execute_expire(self, memory_id: str, detail: str) -> None:
        """执行过期操作：设置 status=expired，写 audit_log。"""
        meta_key = self._make_key("memory", memory_id, "meta")
        now = datetime.now(timezone.utc)

        await self.redis_client.redis.hset(meta_key, mapping={
            "status": "expired",
            "updated_at": now.isoformat(),
        })

        self._write_audit_log(
            event_type="EXPIRED",
            memory_id=memory_id,
            detail=detail,
        )
        logger.info("记忆已过期，memory_id: %s，详情: %s", memory_id, detail)

    async def _execute_archive(self, memory_id: str, detail: str) -> None:
        """执行归档操作：设置 status=archived，写 audit_log。"""
        meta_key = self._make_key("memory", memory_id, "meta")
        now = datetime.now(timezone.utc)

        await self.redis_client.redis.hset(meta_key, mapping={
            "status": "archived",
            "updated_at": now.isoformat(),
        })

        self._write_audit_log(
            event_type="ARCHIVED",
            memory_id=memory_id,
            detail=detail,
        )
        logger.info("记忆已归档，memory_id: %s，详情: %s", memory_id, detail)

    async def _downgrade_memory(self, memory_id: str) -> None:
        """
        降权高重要性记忆。

        不改变 status，但将 importance 乘以衰减系数记录到 meta，
        同时写入 audit_log 记录降权事件。
        """
        meta_key = self._make_key("memory", memory_id, "meta")

        try:
            # 获取当前重要性并衰减
            raw = await self.redis_client.redis.hget(meta_key, "importance")
            current_imp = float(raw) if raw else 0.5
            new_imp = max(0.1, current_imp * 0.8)  # 保留但降低 20%

            now = datetime.now(timezone.utc)
            await self.redis_client.redis.hset(meta_key, mapping={
                "importance": str(new_imp),
                "updated_at": now.isoformat(),
            })

            self._write_audit_log(
                event_type="DOWNGRADED",
                memory_id=memory_id,
                detail=f"高重要性记忆降权: {current_imp:.4f} → {new_imp:.4f}（受 min_importance_to_keep={self.config.min_importance_to_keep} 保护）",
            )

            logger.info(
                "高重要性记忆已降权，memory_id: %s，importance: %.4f → %.4f",
                memory_id, current_imp, new_imp,
            )
        except Exception as e:
            logger.error("记忆降权失败，memory_id: %s，错误: %s", memory_id, e)

    # ================================================================
    # 内部方法 —— 工具方法
    # ================================================================

    def _redis_available(self) -> bool:
        """检查 Redis 是否可用。"""
        return self.redis_client is not None and self.redis_client.redis is not None

    def _make_key(self, *parts: str) -> str:
        """生成带租户前缀的 Redis Key。"""
        return self.redis_client._make_key(*parts)

    @staticmethod
    def _extract_memory_id(key: str) -> str:
        """
        从完整的 Redis Key 中提取 memory_id。

        Key 格式: {tenant_id}:memory:{memory_id}:meta
        使用 rsplit 从右侧分割，memory_id 是倒数第二个元素。

        Args:
            key: 完整的 Redis Key

        Returns:
            memory_id 字符串，解析失败时返回空字符串
        """
        parts = key.rsplit(":", 2)  # 从右侧分割，最多分 2 次
        if len(parts) >= 3:
            return parts[-2]
        return ""

    @staticmethod
    def _decode_field(
        mapping: dict[Any, Any],
        key: str,
        default: Any = "",
    ) -> Any:
        """
        从 Redis hgetall 返回的字典中解码字段值。

        兼容 bytes 和 str 类型的 key/value。

        Args:
            mapping: hgetall 返回的字典
            key: 目标字段名
            default: 字段缺失时的默认值

        Returns:
            解码后的值
        """
        val = mapping.get(key)
        if val is None:
            val = mapping.get(key.encode("utf-8") if isinstance(key, str) else key)
        if val is None:
            return default
        if isinstance(val, bytes):
            return val.decode("utf-8")
        return val

    @staticmethod
    def _parse_days_since(timestamp_raw: str) -> int:
        """
        解析时间戳字符串，计算距今天数。

        支持两种格式：Unix 时间戳（float 字符串）和 ISO 8601。

        Args:
            timestamp_raw: 时间戳原始字符串

        Returns:
            int: 距今天数，解析失败时返回 365（最大衰减）
        """
        try:
            ts = float(timestamp_raw)
            last_dt = datetime.fromtimestamp(ts, tz=timezone.utc)
            now = datetime.now(timezone.utc)
            return max(0, (now - last_dt).days)
        except (ValueError, TypeError):
            pass

        try:
            last_dt = datetime.fromisoformat(timestamp_raw)
            now = datetime.now(timezone.utc)
            return max(0, (now - last_dt).days)
        except (ValueError, TypeError):
            return 365

    # ================================================================
    # 内部方法 —— audit_log
    # ================================================================

    def _init_audit_log(self) -> None:
        """在 SQLite 中初始化 audit_log 表（如不存在则创建）。"""
        if self.sqlite_client is None or self.sqlite_client._conn is None:
            return

        try:
            self.sqlite_client._conn.execute(_AUDIT_LOG_CREATE_SQL)
            self.sqlite_client._conn.commit()
            logger.info("ExpiryManager: audit_log 表初始化完成")
        except Exception as e:
            logger.error("ExpiryManager: audit_log 表初始化失败: %s", e)

    def _write_audit_log(
        self,
        event_type: str,
        memory_id: str,
        session_id: str = "",
        detail: str = "",
    ) -> None:
        """
        写入一条审计日志到 SQLite。

        Args:
            event_type: 事件类型（如 "EXPIRED", "RESTORED", "ARCHIVED"）
            memory_id: 相关记忆 ID
            session_id: 会话标识
            detail: 详细信息
        """
        if self.sqlite_client is None or self.sqlite_client._conn is None:
            return

        try:
            self.sqlite_client._conn.execute(
                _AUDIT_LOG_INSERT_SQL,
                (
                    self.tenant_id,
                    event_type,
                    memory_id,
                    session_id,
                    time.time(),
                    detail,
                ),
            )
            self.sqlite_client._conn.commit()
            logger.debug(
                "ExpiryManager audit_log 写入: %s memory_id=%s detail=%s",
                event_type, memory_id, detail,
            )
        except Exception as e:
            logger.error(
                "ExpiryManager audit_log 写入失败: %s，类型: %s，memory_id: %s",
                e, event_type, memory_id,
            )
            # 不抛出异常，审计日志写入失败不应阻断主流程
