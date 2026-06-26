"""
后台清理调度器（CleanupScheduler）

负责启动和管理后台定时清理任务，使用 Redis 分布式锁
防止多进程并发执行，支持手动触发和超时中断。

调度逻辑：
    1. 每 interval_hours 触发一次清理
    2. 使用 Redis SETNX 获取分布式锁（防多进程并发）
    3. 获取锁成功后调用 expiry_manager.review_expired()
    4. 单次运行超过 max_runtime_minutes 自动中断
    5. 完成后释放分布式锁

分布式锁：
    Key:    {tenant_id}:cleanup:lock
    操作:   SET key worker_id NX EX lock_ttl
    释放:   DEL key（仅当值匹配时释放，防止误删他人锁）
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

# 默认轮询间隔（秒），用于检查 stop 信号和超时
_POLL_INTERVAL_SECONDS = 5


class CleanupScheduler:
    """
    后台清理任务调度器

    负责启动和停止后台定时清理任务，使用 Redis 分布式锁确保
    同一租户同一时间只有一个 worker 在执行清理。

    Attributes:
        expiry_manager: 过期策略执行器
        redis_client: Redis 异步客户端
        tenant_id: 租户标识
        interval_hours: 清理间隔（小时）
        max_runtime_minutes: 单次清理最大运行时间（分钟）
        _task: 后台 asyncio.Task 对象
        _worker_id: 当前 worker 的唯一标识
        _stop_event: 停止信号
    """

    def __init__(
        self,
        expiry_manager: Any,
        redis_client: Any,
        tenant_id: str,
        interval_hours: int = 24,
        max_runtime_minutes: int = 30,
    ) -> None:
        """
        初始化后台清理调度器。

        Args:
            expiry_manager: ExpiryManager 实例
            redis_client: RedisClient 实例（需已连接）
            tenant_id: 租户标识
            interval_hours: 清理间隔（小时），默认 24
            max_runtime_minutes: 单次清理最大运行时间（分钟），默认 30

        Raises:
            ValueError: 关键参数为 None 或空时抛出
        """
        if expiry_manager is None:
            raise ValueError("expiry_manager 不能为 None")
        if redis_client is None:
            raise ValueError("redis_client 不能为 None")
        if not tenant_id:
            raise ValueError("tenant_id 不能为空")
        if interval_hours < 1:
            raise ValueError(f"interval_hours 必须 >= 1，当前: {interval_hours}")
        if max_runtime_minutes < 1:
            raise ValueError(f"max_runtime_minutes 必须 >= 1，当前: {max_runtime_minutes}")

        self.expiry_manager = expiry_manager
        self.redis_client = redis_client
        self.tenant_id = tenant_id
        self.interval_hours = interval_hours
        self.max_runtime_minutes = max_runtime_minutes

        self._task: asyncio.Task[Any] | None = None
        self._worker_id: str = uuid.uuid4().hex[:12]
        self._stop_event: asyncio.Event = asyncio.Event()

        logger.info(
            "CleanupScheduler 初始化完成，租户: %s，间隔: %d 小时，"
            "最大运行时间: %d 分钟，worker_id: %s",
            tenant_id,
            interval_hours,
            max_runtime_minutes,
            self._worker_id,
        )

    # ================================================================
    # 公开接口 —— 启动/停止
    # ================================================================

    async def start(self) -> asyncio.Task[Any]:
        """
        启动后台定时清理任务。

        使用 asyncio.create_task 创建后台协程，不阻塞调用方。
        任务会按 interval_hours 周期性执行清理。

        Returns:
            asyncio.Task: 后台任务对象，调用方可 cancel()

        Raises:
            RuntimeError: 任务已在运行时抛出
        """
        if self._task is not None and not self._task.done():
            raise RuntimeError("后台清理任务已在运行中，请先调用 stop()")

        self._stop_event.clear()
        self._task = asyncio.create_task(self._run_loop(), name="cleanup-scheduler")

        logger.info(
            "后台清理任务已启动，worker_id: %s，间隔: %d 小时",
            self._worker_id,
            self.interval_hours,
        )
        return self._task

    async def stop(self) -> None:
        """
        停止后台清理任务。

        发送停止信号，等待当前运行的任务完成（或取消），
        并释放分布式锁（如果持有）。
        """
        if self._task is None or self._task.done():
            logger.debug("后台清理任务未在运行，无需停止")
            self._task = None
            return

        logger.info("正在停止后台清理任务，worker_id: %s", self._worker_id)

        # 发送停止信号
        self._stop_event.set()

        # 等待任务结束（最多等待 max_runtime_minutes + 30 秒）
        try:
            await asyncio.wait_for(
                self._task,
                timeout=(self.max_runtime_minutes * 60) + 30,
            )
        except asyncio.TimeoutError:
            logger.warning("后台清理任务停止超时，强制取消")
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        except asyncio.CancelledError:
            pass

        # 释放锁（如果持有）
        await self._release_lock()

        self._task = None
        logger.info("后台清理任务已停止，worker_id: %s", self._worker_id)

    # ================================================================
    # 公开接口 —— 手动触发 / 状态检查
    # ================================================================

    async def run_once(self) -> dict[str, int]:
        """
        手动触发一次清理（不经过定时器）。

        流程与后台定时任务相同：获取锁 → 执行审查 → 释放锁。

        Returns:
            dict: {"kept": N, "expired": N, "archived": N}，
                  获取锁失败时返回 {"kept": 0, "expired": 0, "archived": 0}
        """
        logger.info("手动触发清理，worker_id: %s", self._worker_id)

        # 尝试获取锁
        acquired = await self._acquire_lock()
        if not acquired:
            logger.warning("手动清理：获取分布式锁失败，可能有其他 worker 正在执行")
            return {"kept": 0, "expired": 0, "archived": 0}

        try:
            # 执行清理（带超时保护）
            result = await asyncio.wait_for(
                self.expiry_manager.review_expired(),
                timeout=self.max_runtime_minutes * 60,
            )
            logger.info(
                "手动清理完成，保留: %d，过期: %d，归档: %d",
                result.get("kept", 0),
                result.get("expired", 0),
                result.get("archived", 0),
            )
            return result
        except asyncio.TimeoutError:
            logger.error("手动清理超时（%d 分钟），中断执行", self.max_runtime_minutes)
            return {"kept": 0, "expired": 0, "archived": 0}
        except Exception as e:
            logger.error("手动清理异常: %s", e)
            return {"kept": 0, "expired": 0, "archived": 0}
        finally:
            await self._release_lock()

    def is_running(self) -> bool:
        """
        检查后台清理任务是否在运行。

        Returns:
            bool: 任务正在运行返回 True
        """
        return self._task is not None and not self._task.done()

    # ================================================================
    # 内部方法 —— 后台循环
    # ================================================================

    async def _run_loop(self) -> None:
        """
        后台清理主循环。

        定期尝试获取分布式锁并执行清理，支持优雅停止和异常恢复。
        异常不崩溃，记录日志后继续等待下一轮。
        """
        logger.info(
            "后台清理循环开始，worker_id: %s，间隔: %d 小时",
            self._worker_id,
            self.interval_hours,
        )

        while not self._stop_event.is_set():
            try:
                # 尝试获取分布式锁
                acquired = await self._acquire_lock()
                if acquired:
                    try:
                        logger.info("获取分布式锁成功，开始清理，worker_id: %s", self._worker_id)

                        # 执行清理（带超时保护）
                        result = await asyncio.wait_for(
                            self.expiry_manager.review_expired(),
                            timeout=self.max_runtime_minutes * 60,
                        )

                        logger.info(
                            "后台清理完成，worker_id: %s，保留: %d，过期: %d，归档: %d",
                            self._worker_id,
                            result.get("kept", 0),
                            result.get("expired", 0),
                            result.get("archived", 0),
                        )
                    except asyncio.TimeoutError:
                        logger.error(
                            "后台清理超时（%d 分钟），中断执行，worker_id: %s",
                            self.max_runtime_minutes,
                            self._worker_id,
                        )
                    except Exception as e:
                        logger.error(
                            "后台清理执行异常，worker_id: %s，错误: %s",
                            self._worker_id,
                            e,
                        )
                    finally:
                        await self._release_lock()
                else:
                    logger.debug(
                        "未获取到分布式锁，跳过本轮清理，worker_id: %s",
                        self._worker_id,
                    )

            except Exception as e:
                logger.error(
                    "后台清理循环异常，worker_id: %s，错误: %s",
                    self._worker_id,
                    e,
                )
                # 异常不崩溃，继续等待下一轮

            # 等待下一轮（使用 Event.wait 实现可中断的 sleep）
            if not self._stop_event.is_set():
                # 分段等待，以便及时响应停止信号
                interval_seconds = self.interval_hours * 3600
                try:
                    await asyncio.wait_for(
                        self._stop_event.wait(),
                        timeout=interval_seconds,
                    )
                except asyncio.TimeoutError:
                    pass  # 超时意味着应该执行下一轮

        logger.info("后台清理循环已退出，worker_id: %s", self._worker_id)

    # ================================================================
    # 内部方法 —— 分布式锁
    # ================================================================

    async def _acquire_lock(self) -> bool:
        """
        尝试获取 Redis 分布式锁。

        使用 SET key value NX EX ttl 原子操作。

        Returns:
            bool: 获取成功返回 True
        """
        if not self._redis_available():
            logger.warning("_acquire_lock: Redis 未连接，无法获取锁")
            return False

        lock_key = self._make_key("cleanup", "lock")
        # 锁 TTL 为最大运行时间的 2 倍（秒），防止死锁
        lock_ttl = self.max_runtime_minutes * 60 * 2

        try:
            # SET key value NX EX ttl → 成功返回 True/None，失败返回 None
            result = await self.redis_client.redis.set(
                lock_key,
                self._worker_id,
                nx=True,
                ex=lock_ttl,
            )
            if result:
                logger.debug("获得分布式锁，key: %s，TTL: %ds", lock_key, lock_ttl)
                return True
            else:
                logger.debug("分布式锁被占用，key: %s", lock_key)
                return False
        except Exception as e:
            logger.error("获取分布式锁异常，key: %s，错误: %s", lock_key, e)
            return False

    async def _release_lock(self) -> None:
        """
        释放 Redis 分布式锁。

        使用 Lua 脚本原子性检查并删除：仅当锁的 value 与当前
        worker_id 匹配时才删除，防止误删他人持有的锁。
        """
        if not self._redis_available():
            return

        lock_key = self._make_key("cleanup", "lock")

        # Lua 脚本：仅当值匹配时才删除
        lua_script = """
        if redis.call("GET", KEYS[1]) == ARGV[1] then
            return redis.call("DEL", KEYS[1])
        else
            return 0
        end
        """

        try:
            result = await self.redis_client.redis.eval(
                lua_script, 1, lock_key, self._worker_id
            )
            if result:
                logger.debug("已释放分布式锁，key: %s", lock_key)
            else:
                logger.debug(
                    "分布式锁不属于当前 worker（已过期或被抢占），key: %s",
                    lock_key,
                )
        except Exception as e:
            logger.error("释放分布式锁异常，key: %s，错误: %s", lock_key, e)

    # ================================================================
    # 内部方法 —— 工具
    # ================================================================

    def _redis_available(self) -> bool:
        """检查 Redis 是否可用。"""
        return self.redis_client is not None and self.redis_client.redis is not None

    def _make_key(self, *parts: str) -> str:
        """生成带租户前缀的 Redis Key。"""
        return self.redis_client._make_key(*parts)
