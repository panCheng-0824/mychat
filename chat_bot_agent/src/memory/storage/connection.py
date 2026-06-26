"""
统一存储连接管理器

负责管理四种存储后端（Neo4j、Milvus、Redis、SQLite）的生命周期：
  - 并行连接建立（connect_all）
  - 优雅关闭（close_all）
  - 综合健康检查（health_check）

设计意图：作为 FastAPI lifespan 的一环，在服务启动时初始化所有存储连接，
服务关闭时释放资源。单个存储连接失败不阻塞其他存储的初始化。
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

from src.memory.storage.neo4j_client import Neo4jClient
from src.memory.storage.milvus_client import MilvusClient
from src.memory.storage.redis_client import RedisClient
from src.memory.storage.sqlite_client import SQLiteClient
from src.memory.storage.health import (
    check_neo4j,
    check_milvus,
    check_redis,
    check_sqlite,
)

logger = logging.getLogger(__name__)


# ============================================================
# 配置数据类
# ============================================================


@dataclass
class Neo4jConfig:
    """Neo4j 连接配置"""
    uri: str = "bolt://localhost:7687"
    user: str = "neo4j"
    password: str = ""  # 必须从环境变量或外部传入
    tenant_id: str = ""


@dataclass
class MilvusConfig:
    """Milvus 连接配置"""
    host: str = "localhost"
    port: str = "19530"
    user: str = ""
    password: str = ""
    tenant_id: str = ""


@dataclass
class RedisConfig:
    """Redis 连接配置（兼容现有 REDIS_* 环境变量）"""
    host: str = "localhost"
    port: int = 6379
    password: str = ""
    database: int = 0
    tenant_id: str = ""
    default_ttl: int = 3600 * 24 * 7  # 7 天


@dataclass
class SQLiteConfig:
    """SQLite FTS5 配置"""
    data_dir: str = "data/greprag"
    tenant_id: str = "default"
    base_dir: str | None = None


@dataclass
class StorageConfig:
    """统一存储配置"""
    neo4j: Neo4jConfig = field(default_factory=Neo4jConfig)
    milvus: MilvusConfig = field(default_factory=MilvusConfig)
    redis: RedisConfig = field(default_factory=RedisConfig)
    sqlite: SQLiteConfig = field(default_factory=SQLiteConfig)


# ============================================================
# 存储管理器
# ============================================================


class StorageManager:
    """
    统一存储连接管理器

    负责管理四种存储后端的完整生命周期：
      - init: 创建各客户端实例
      - connect_all: 并行建立所有连接（单点失败不阻塞其他）
      - health_check: 综合健康检查
      - close_all: 优雅关闭所有连接

    使用示例 (FastAPI lifespan):
        @asynccontextmanager
        async def lifespan(app: FastAPI):
            storage = StorageManager(config)
            await storage.connect_all()
            app.state.storage = storage
            yield
            await storage.close_all()
    """

    def __init__(self, config: StorageConfig | None = None) -> None:
        """
        初始化存储管理器

        Args:
            config: 统一存储配置，None 时使用默认配置（仅用于开发模式）
        """
        if config is None:
            config = StorageConfig()

        self.config: StorageConfig = config

        # 初始化各客户端实例
        self.neo4j: Neo4jClient = Neo4jClient(
            uri=config.neo4j.uri,
            user=config.neo4j.user,
            password=config.neo4j.password,
            tenant_id=config.neo4j.tenant_id,
        )
        self.milvus: MilvusClient = MilvusClient(
            host=config.milvus.host,
            port=config.milvus.port,
            user=config.milvus.user,
            password=config.milvus.password,
            tenant_id=config.milvus.tenant_id,
        )
        self.redis: RedisClient = RedisClient(
            host=config.redis.host,
            port=config.redis.port,
            password=config.redis.password,
            database=config.redis.database,
            tenant_id=config.redis.tenant_id,
            default_ttl=config.redis.default_ttl,
        )
        self.sqlite: SQLiteClient = SQLiteClient(
            data_dir=config.sqlite.data_dir,
            tenant_id=config.sqlite.tenant_id,
            base_dir=config.sqlite.base_dir,
        )

        self._connected: bool = False
        logger.info("StorageManager 已创建，各客户端实例已初始化")

    # ---------- 生命周期 ----------

    async def connect_all(self) -> dict[str, bool]:
        """
        并行建立所有存储连接

        每个连接的建立独立运行，单个失败不会阻塞其他存储的初始化。
        连接结果汇总在返回字典中。

        Returns:
            dict[str, bool]: 各存储的连接结果，True 表示连接成功

        Example:
            results = await storage.connect_all()
            # {"neo4j": True, "milvus": True, "redis": False, "sqlite": True}
        """
        logger.info("开始并行建立所有存储连接...")

        results: dict[str, bool] = {}

        async def _connect_neo4j() -> None:
            try:
                await self.neo4j.connect()
                results["neo4j"] = True
                logger.info("Neo4j 连接成功")
            except Exception as e:
                results["neo4j"] = False
                logger.error("Neo4j 连接失败: %s", e)

        async def _connect_redis() -> None:
            try:
                await self.redis.connect()
                results["redis"] = True
                logger.info("Redis 连接成功")
            except Exception as e:
                results["redis"] = False
                logger.error("Redis 连接失败: %s", e)

        def _connect_milvus() -> None:
            try:
                self.milvus.connect()
                results["milvus"] = True
                logger.info("Milvus 连接成功")
            except Exception as e:
                results["milvus"] = False
                logger.error("Milvus 连接失败: %s", e)

        def _connect_sqlite() -> None:
            try:
                self.sqlite.connect()
                results["sqlite"] = True
                logger.info("SQLite 连接成功")
            except Exception as e:
                results["sqlite"] = False
                logger.error("SQLite 连接失败: %s", e)

        # 并行执行：异步任务用 asyncio.create_task，同步任务用 run_in_executor
        tasks = [
            asyncio.create_task(_connect_neo4j()),
            asyncio.create_task(_connect_redis()),
            asyncio.get_event_loop().run_in_executor(None, _connect_milvus),
            asyncio.get_event_loop().run_in_executor(None, _connect_sqlite),
        ]

        # 等待所有任务完成（不因单个失败而取消其他）
        await asyncio.gather(*tasks, return_exceptions=True)

        self._connected = all(results.values())
        success_count = sum(1 for v in results.values() if v)
        logger.info(
            "存储连接初始化完成: %d/%d 成功 (%s)",
            success_count, len(results), results,
        )

        return results

    async def close_all(self) -> None:
        """
        优雅关闭所有存储连接

        每个连接的关闭独立执行，单个失败不阻塞其他连接的释放。
        """
        logger.info("开始关闭所有存储连接...")

        close_tasks = []

        async def _close_neo4j() -> None:
            try:
                await self.neo4j.close()
            except Exception as e:
                logger.error("Neo4j 关闭连接时发生异常: %s", e)

        async def _close_redis() -> None:
            try:
                await self.redis.close()
            except Exception as e:
                logger.error("Redis 关闭连接时发生异常: %s", e)

        def _close_milvus() -> None:
            try:
                self.milvus.close()
            except Exception as e:
                logger.error("Milvus 关闭连接时发生异常: %s", e)

        def _close_sqlite() -> None:
            try:
                self.sqlite.close()
            except Exception as e:
                logger.error("SQLite 关闭连接时发生异常: %s", e)

        close_tasks.append(asyncio.create_task(_close_neo4j()))
        close_tasks.append(asyncio.create_task(_close_redis()))
        close_tasks.append(asyncio.get_event_loop().run_in_executor(None, _close_milvus))
        close_tasks.append(asyncio.get_event_loop().run_in_executor(None, _close_sqlite))

        await asyncio.gather(*close_tasks, return_exceptions=True)
        self._connected = False
        logger.info("所有存储连接已关闭")

    # ---------- 健康检查 ----------

    async def health_check(self) -> dict[str, Any]:
        """
        执行综合健康检查，返回所有存储的状态

        Returns:
            dict: 格式为
                {
                    "status": "ok"|"degraded"|"unhealthy",
                    "stores": {
                        "neo4j": {"status": "ok"|"unhealthy", "detail": str, "latency_ms": float},
                        "milvus": {...},
                        "redis": {...},
                        "sqlite": {...},
                    }
                }
        """
        logger.info("执行存储综合健康检查...")

        # 并行检查各存储状态
        neo4j_task = asyncio.create_task(check_neo4j(self.neo4j))
        redis_task = asyncio.create_task(check_redis(self.redis))

        # Milvus 和 SQLite 健康检查是同步的，放到线程池
        loop = asyncio.get_event_loop()
        milvus_task = loop.run_in_executor(None, check_milvus, self.milvus)
        sqlite_task = loop.run_in_executor(None, check_sqlite, self.sqlite)

        neo4j_status, redis_status, milvus_status, sqlite_status = await asyncio.gather(
            neo4j_task, redis_task, milvus_task, sqlite_task,
            return_exceptions=True,
        )

        # 处理可能的异常
        def _safe_result(task_result: Any, store_name: str) -> dict[str, Any]:
            if isinstance(task_result, Exception):
                logger.error("%s 健康检查异常: %s", store_name, task_result)
                return {"status": "unhealthy", "detail": str(task_result), "latency_ms": 0}
            return task_result

        stores = {
            "neo4j": _safe_result(neo4j_status, "neo4j"),
            "milvus": _safe_result(milvus_status, "milvus"),
            "redis": _safe_result(redis_status, "redis"),
            "sqlite": _safe_result(sqlite_status, "sqlite"),
        }

        # 汇总整体状态
        ok_count = sum(1 for s in stores.values() if s.get("status") == "ok")
        if ok_count == 4:
            overall = "ok"
        elif ok_count > 0:
            overall = "degraded"
        else:
            overall = "unhealthy"

        logger.info("综合健康检查完成: %s (%d/4 正常)", overall, ok_count)
        return {"status": overall, "stores": stores}

    @property
    def is_connected(self) -> bool:
        """检查所有存储是否均已连接"""
        return self._connected
