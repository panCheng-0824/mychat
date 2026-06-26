"""
Neo4j 图数据库客户端

使用 neo4j 官方驱动（bolt 协议），封装连接管理、基本查询与租户隔离能力。

租户隔离策略：
  - 节点标签前缀：所有节点标签前加 "{tenant_id}:"，如 "tenant_alpha:Memory"
  - 在写入/查询时自动拼接前缀，确保多租户数据隔离
"""

from __future__ import annotations

import logging
from typing import Any, AsyncIterator

from neo4j import AsyncGraphDatabase, AsyncDriver
from neo4j.exceptions import Neo4jError, ServiceUnavailable

logger = logging.getLogger(__name__)


class Neo4jClient:
    """
    Neo4j 图数据库客户端

    封装 AsyncDriver，提供连接管理、租户标签前缀和基础查询能力。

    Attributes:
        uri: bolt 连接地址，如 bolt://localhost:7687
        user: 用户名
        password: 密码
        tenant_id: 当前租户标识（用于标签前缀）
        driver: neo4j AsyncDriver 实例
    """

    def __init__(self, uri: str, user: str, password: str, tenant_id: str = "") -> None:
        """
        初始化 Neo4j 客户端

        Args:
            uri: bolt 连接地址
            user: 用户名
            password: 密码（不得硬编码，由外部配置传入）
            tenant_id: 租户标识，用于标签前缀隔离
        """
        if not uri:
            raise ValueError("Neo4j URI 不能为空")
        if not user:
            raise ValueError("Neo4j 用户名不能为空")
        if not password:
            raise ValueError("Neo4j 密码不能为空（请从环境变量或配置传入）")

        self.uri: str = uri
        self.user: str = user
        self.password: str = password
        self.tenant_id: str = tenant_id
        self.driver: AsyncDriver | None = None

        logger.info("Neo4jClient 已创建，URI: %s，租户: %s", self._mask_uri(uri), tenant_id or "(无)")

    # ---------- 连接管理 ----------

    async def connect(self) -> None:
        """
        建立 Neo4j bolt 连接

        Raises:
            ServiceUnavailable: 连接服务不可达时抛出
        """
        if self.driver is not None:
            logger.warning("Neo4j 驱动已存在，跳过重复连接")
            return

        try:
            self.driver = AsyncGraphDatabase.driver(
                self.uri,
                auth=(self.user, self.password),
                max_connection_lifetime=3600,  # 1 小时后回收连接
                max_connection_pool_size=50,
            )
            # 验证连接可用性
            await self.driver.verify_connectivity()
            logger.info("Neo4j 连接已建立，URI: %s", self._mask_uri(self.uri))
        except ServiceUnavailable as e:
            logger.error("Neo4j 服务不可达: %s", e)
            self.driver = None
            raise
        except Exception as e:
            logger.error("Neo4j 连接建立失败: %s", e)
            self.driver = None
            raise

    async def close(self) -> None:
        """关闭 Neo4j 驱动连接"""
        if self.driver is not None:
            await self.driver.close()
            self.driver = None
            logger.info("Neo4j 连接已关闭")

    @property
    def is_connected(self) -> bool:
        """检查驱动是否已初始化"""
        return self.driver is not None

    # ---------- 租户标签工具 ----------

    def _label(self, base_label: str) -> str:
        """
        生成带租户前缀的标签名

        无租户时返回原始标签，有租户时返回 "{tenant_id}:{base_label}"。

        Args:
            base_label: 基础标签名，如 "Memory"

        Returns:
            str: 带租户前缀的标签字符串，如 "tenant_alpha:Memory"
        """
        if self.tenant_id:
            return f"{self.tenant_id}:{base_label}"
        return base_label

    # ---------- 基础查询封装 ----------

    async def run_query(self, cypher: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """
        执行 Cypher 查询并返回结果列表

        Args:
            cypher: Cypher 查询语句
            params: 查询参数（使用 $param 占位符，防注入）

        Returns:
            list[dict]: 查询结果，每条记录转为字典

        Raises:
            RuntimeError: 驱动未连接时抛出
        """
        if self.driver is None:
            raise RuntimeError("Neo4j 驱动未连接，请先调用 connect()")

        params = params or {}
        logger.debug("执行 Neo4j 查询: %s，参数: %s", cypher[:200], params)

        try:
            async with self.driver.session() as session:
                result = await session.run(cypher, params)
                records = await result.data()  # 直接获取字典列表
                logger.debug("Neo4j 查询完成，返回 %d 条记录", len(records))
                return records
        except Neo4jError as e:
            logger.error("Neo4j 查询执行失败: %s，查询: %s...", e, cypher[:100])
            raise

    async def run_write(self, cypher: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """
        执行写事务（自动使用 write_transaction）

        Args:
            cypher: Cypher 写入语句
            params: 参数

        Returns:
            list[dict]: 写入结果
        """
        if self.driver is None:
            raise RuntimeError("Neo4j 驱动未连接，请先调用 connect()")

        params = params or {}
        logger.debug("执行 Neo4j 写事务: %s", cypher[:200])

        try:
            async with self.driver.session() as session:

                async def do_write(tx: Any) -> list[dict[str, Any]]:
                    result = await tx.run(cypher, params)
                    return await result.data()

                records = await session.execute_write(do_write)
                logger.debug("Neo4j 写事务完成，返回 %d 条记录", len(records))
                return records
        except Neo4jError as e:
            logger.error("Neo4j 写事务失败: %s", e)
            raise

    async def stream_query(
        self, cypher: str, params: dict[str, Any] | None = None
    ) -> AsyncIterator[dict[str, Any]]:
        """
        流式执行查询，逐条返回结果（适用于大结果集）

        Args:
            cypher: Cypher 查询语句
            params: 查询参数

        Yields:
            dict: 每条查询记录转为字典
        """
        if self.driver is None:
            raise RuntimeError("Neo4j 驱动未连接，请先调用 connect()")

        params = params or {}
        logger.debug("流式执行 Neo4j 查询: %s", cypher[:200])

        try:
            async with self.driver.session() as session:
                result = await session.run(cypher, params)
                async for record in result:
                    yield dict(record)
        except Neo4jError as e:
            logger.error("Neo4j 流式查询失败: %s", e)
            raise

    # ---------- 工具方法 ----------

    @staticmethod
    def _mask_uri(uri: str) -> str:
        """脱敏 URI 中的密码信息，用于日志输出"""
        if "@" in uri:
            # bolt://user:pass@host:port → bolt://user:***@host:port
            scheme_rest = uri.split("://", 1)
            if len(scheme_rest) == 2:
                rest = scheme_rest[1]
                if "@" in rest:
                    before_at, after_at = rest.rsplit("@", 1)
                    if ":" in before_at:
                        user_part = before_at.split(":", 1)[0]
                        return f"{scheme_rest[0]}://{user_part}:***@{after_at}"
        return uri
