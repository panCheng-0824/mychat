"""
Redis 缓存客户端

使用 redis.asyncio 异步驱动，封装连接池管理、Key 前缀隔离和基本 KV 操作。

租户隔离策略：
  - 所有 Key 自动添加 "{tenant_id}:" 前缀，确保多租户数据隔离
  - 可选默认 TTL，防止冷数据无限堆积
"""

from __future__ import annotations

import logging
from typing import Any

import redis.asyncio as aioredis

logger = logging.getLogger(__name__)

# 默认 TTL（秒），0 表示永不过期
DEFAULT_TTL = 3600 * 24 * 7  # 7 天


class RedisClient:
    """
    Redis 异步缓存客户端

    封装 redis.asyncio 连接池，提供 Key 前缀隔离和基础 KV 操作。

    Attributes:
        redis: aioredis.Redis 实例
        tenant_id: 当前租户标识（用于 Key 前缀）
        default_ttl: 默认 TTL（秒）
    """

    def __init__(
        self,
        host: str = "localhost",
        port: int = 6379,
        password: str = "",
        database: int = 0,
        tenant_id: str = "",
        default_ttl: int = DEFAULT_TTL,
        **kwargs: Any,
    ) -> None:
        """
        初始化 Redis 客户端

        Args:
            host: Redis 服务地址
            port: Redis 端口
            password: 密码（可选，不得硬编码）
            database: 数据库编号
            tenant_id: 租户标识，用于 Key 前缀隔离
            default_ttl: 默认 TTL（秒），0 表示永不过期
            **kwargs: 其他 aioredis.Redis 支持的参数
        """
        if not host:
            raise ValueError("Redis host 不能为空")

        self.host: str = host
        self.port: int = port
        self.password: str = password
        self.database: int = database
        self.tenant_id: str = tenant_id
        self.default_ttl: int = default_ttl
        self.extra_kwargs: dict[str, Any] = kwargs
        self.redis: aioredis.Redis | None = None

        logger.info(
            "RedisClient 已创建，地址: %s:%d，DB: %d，租户: %s，默认TTL: %ds",
            host, port, database,
            tenant_id or "(无)",
            default_ttl,
        )

    # ---------- 连接管理 ----------

    async def connect(self) -> None:
        """
        建立 Redis 连接（创建连接池）

        Raises:
            redis.RedisError: 连接失败时抛出
        """
        if self.redis is not None:
            logger.warning("Redis 连接已存在，跳过重复连接")
            return

        try:
            conn_kwargs: dict[str, Any] = {
                "host": self.host,
                "port": self.port,
                "db": self.database,
                "decode_responses": True,  # 自动将 bytes 解码为 str
                "max_connections": 50,
                "socket_keepalive": True,
                **self.extra_kwargs,
            }
            if self.password:
                conn_kwargs["password"] = self.password

            self.redis = await aioredis.Redis(**conn_kwargs)  # type: ignore[arg-type]

            # 验证连接
            pong = await self.redis.ping()
            logger.info("Redis 连接已建立（%s），地址: %s:%d", pong, self.host, self.port)
        except Exception as e:
            logger.error("Redis 连接建立失败: %s", e)
            self.redis = None
            raise

    async def close(self) -> None:
        """关闭 Redis 连接，释放连接池资源"""
        if self.redis is not None:
            try:
                await self.redis.aclose()  # type: ignore[attr-defined]
                logger.info("Redis 连接已关闭")
            except Exception as e:
                logger.error("Redis 关闭连接时发生异常: %s", e)
            finally:
                self.redis = None

    @property
    def is_connected(self) -> bool:
        """检查是否已建立连接"""
        return self.redis is not None

    # ---------- Key 前缀工具 ----------

    def _key(self, raw_key: str) -> str:
        """
        生成带租户前缀的 Redis Key

        Args:
            raw_key: 原始 Key

        Returns:
            str: 带租户前缀的 Key，如 "tenant_alpha:memory:123"
        """
        if self.tenant_id:
            return f"{self.tenant_id}:{raw_key}"
        return raw_key

    def _make_key(self, *parts: str) -> str:
        """
        用冒号拼接 Key 片段并添加租户前缀

        Args:
            *parts: Key 片段，如 "memory", "123", "embedding"

        Returns:
            str: 完整 Key，如 "tenant_alpha:memory:123:embedding"
        """
        return self._key(":".join(parts))

    # ---------- 基础 KV 操作 ----------

    async def get(self, key: str) -> str | None:
        """
        获取 Key 对应的值

        Args:
            key: Redis Key（不含租户前缀，自动拼接）

        Returns:
            str | None: 值，Key 不存在时返回 None
        """
        if self.redis is None:
            raise RuntimeError("Redis 未连接，请先调用 connect()")

        full_key = self._key(key)
        try:
            value = await self.redis.get(full_key)
            return value
        except Exception as e:
            logger.error("Redis GET '%s' 失败: %s", full_key, e)
            raise

    async def set(self, key: str, value: str, ttl: int | None = None) -> bool:
        """
        设置 Key-Value

        Args:
            key: Redis Key（不含租户前缀）
            value: 值
            ttl: 过期时间（秒），None 则使用 default_ttl，0 表示永不过期

        Returns:
            bool: 写入成功返回 True
        """
        if self.redis is None:
            raise RuntimeError("Redis 未连接，请先调用 connect()")

        full_key = self._key(key)
        effective_ttl = ttl if ttl is not None else self.default_ttl

        try:
            if effective_ttl > 0:
                await self.redis.setex(full_key, effective_ttl, value)
            else:
                await self.redis.set(full_key, value)
            logger.debug("Redis SET '%s'，TTL: %ds", full_key, effective_ttl)
            return True
        except Exception as e:
            logger.error("Redis SET '%s' 失败: %s", full_key, e)
            raise

    async def delete(self, *keys: str) -> int:
        """
        删除一个或多个 Key

        Args:
            *keys: 要删除的 Key（不含租户前缀）

        Returns:
            int: 实际删除的 Key 数量
        """
        if self.redis is None:
            raise RuntimeError("Redis 未连接，请先调用 connect()")

        full_keys = [self._key(k) for k in keys]
        if not full_keys:
            return 0

        try:
            count = await self.redis.delete(*full_keys)
            logger.debug("Redis DELETE %d 个 Key，实际删除: %d", len(full_keys), count)
            return count
        except Exception as e:
            logger.error("Redis DELETE 失败: %s", e)
            raise

    async def exists(self, key: str) -> bool:
        """
        检查 Key 是否存在

        Args:
            key: Redis Key（不含租户前缀）

        Returns:
            bool: Key 存在返回 True
        """
        if self.redis is None:
            raise RuntimeError("Redis 未连接，请先调用 connect()")

        full_key = self._key(key)
        try:
            result = await self.redis.exists(full_key)
            return bool(result)
        except Exception as e:
            logger.error("Redis EXISTS '%s' 失败: %s", full_key, e)
            raise

    async def get_json(self, key: str) -> Any | None:
        """
        获取 JSON 格式缓存并自动反序列化（使用 RedisJSON 或手动 JSON 序列化）

        当前实现：存储为普通字符串，读取后手动 json.loads。

        Args:
            key: Redis Key（不含租户前缀）

        Returns:
            Any | None: 反序列化后的 Python 对象，不存在返回 None
        """
        import json

        raw = await self.get(key)
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError as e:
            logger.error("Redis GET JSON '%s' 反序列化失败: %s", key, e)
            return None

    async def set_json(self, key: str, value: Any, ttl: int | None = None) -> bool:
        """
        将 Python 对象序列化为 JSON 字符串后存入 Redis

        Args:
            key: Redis Key（不含租户前缀）
            value: 任意可 JSON 序列化的 Python 对象
            ttl: 过期时间（秒）

        Returns:
            bool: 写入成功返回 True
        """
        import json

        raw = json.dumps(value, ensure_ascii=False, default=str)
        return await self.set(key, raw, ttl=ttl)

    async def expire(self, key: str, ttl: int) -> bool:
        """
        设置或更新 Key 的过期时间

        Args:
            key: Redis Key（不含租户前缀）
            ttl: 过期时间（秒）

        Returns:
            bool: 设置成功返回 True
        """
        if self.redis is None:
            raise RuntimeError("Redis 未连接，请先调用 connect()")

        full_key = self._key(key)
        try:
            return await self.redis.expire(full_key, ttl)
        except Exception as e:
            logger.error("Redis EXPIRE '%s' 失败: %s", full_key, e)
            raise

    # ---------- 批量操作 ----------

    async def mget(self, *keys: str) -> list[str | None]:
        """
        批量获取多个 Key 的值

        Args:
            *keys: Redis Key 列表（不含租户前缀）

        Returns:
            list[str | None]: 各 Key 对应的值，不存在的 Key 返回 None
        """
        if self.redis is None:
            raise RuntimeError("Redis 未连接，请先调用 connect()")

        full_keys = [self._key(k) for k in keys]
        try:
            return await self.redis.mget(full_keys)
        except Exception as e:
            logger.error("Redis MGET %d 个 Key 失败: %s", len(full_keys), e)
            raise

    async def mset(self, mapping: dict[str, str], ttl: int | None = None) -> bool:
        """
        批量设置多个 Key-Value

        Args:
            mapping: {key: value} 映射（key 不含租户前缀）
            ttl: 过期时间（秒）

        Returns:
            bool: 写入成功返回 True
        """
        if self.redis is None:
            raise RuntimeError("Redis 未连接，请先调用 connect()")

        full_mapping = {self._key(k): v for k, v in mapping.items()}
        try:
            await self.redis.mset(full_mapping)
            if ttl is not None and ttl > 0:
                for k in full_mapping:
                    await self.redis.expire(k, ttl)
            logger.debug("Redis MSET %d 对 Key-Value", len(full_mapping))
            return True
        except Exception as e:
            logger.error("Redis MSET 失败: %s", e)
            raise
