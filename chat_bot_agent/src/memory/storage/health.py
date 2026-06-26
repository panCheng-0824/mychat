"""
存储健康检查工具模块

提供统一的健康检查入口函数，每个函数返回标准化的状态字典。
返回格式：{"status": "ok"|"unhealthy", "detail": str, "latency_ms": float}
"""

from __future__ import annotations

import logging
import time
from typing import Any

logger = logging.getLogger(__name__)


async def check_neo4j(client: Any) -> dict[str, Any]:
    """
    检查 Neo4j 连接状态

    通过 driver.verify_connectivity() 验证 bolt 连接是否正常。

    Args:
        client: Neo4jClient 实例

    Returns:
        dict: 包含 status / detail / latency_ms 的健康信息
    """
    t0 = time.monotonic()
    try:
        await client.driver.verify_connectivity()
        latency_ms = (time.monotonic() - t0) * 1000
        logger.info("Neo4j 健康检查通过，耗时 %.2f ms", latency_ms)
        return {"status": "ok", "detail": "Neo4j 连接正常", "latency_ms": round(latency_ms, 2)}
    except Exception as e:
        latency_ms = (time.monotonic() - t0) * 1000
        logger.error("Neo4j 健康检查失败: %s", e)
        return {"status": "unhealthy", "detail": str(e), "latency_ms": round(latency_ms, 2)}


def check_milvus(client: Any) -> dict[str, Any]:
    """
    检查 Milvus 连接状态

    通过 pymilvus utility.get_server_version() 验证服务是否可达。

    Args:
        client: MilvusClient 实例

    Returns:
        dict: 包含 status / detail / latency_ms 的健康信息
    """
    from pymilvus import utility

    t0 = time.monotonic()
    try:
        # 确保连接已建立
        if client._connected:
            version = utility.get_server_version()
            latency_ms = (time.monotonic() - t0) * 1000
            logger.info("Milvus 健康检查通过，服务端版本: %s，耗时 %.2f ms", version, latency_ms)
            return {"status": "ok", "detail": f"Milvus 连接正常，版本 {version}", "latency_ms": round(latency_ms, 2)}
        else:
            latency_ms = (time.monotonic() - t0) * 1000
            logger.warning("Milvus 健康检查失败：连接未建立")
            return {"status": "unhealthy", "detail": "Milvus 连接未建立", "latency_ms": round(latency_ms, 2)}
    except Exception as e:
        latency_ms = (time.monotonic() - t0) * 1000
        logger.error("Milvus 健康检查失败: %s", e)
        return {"status": "unhealthy", "detail": str(e), "latency_ms": round(latency_ms, 2)}


async def check_redis(client: Any) -> dict[str, Any]:
    """
    检查 Redis 连接状态

    通过 redis.ping() 验证连接池是否正常。

    Args:
        client: RedisClient 实例

    Returns:
        dict: 包含 status / detail / latency_ms 的健康信息
    """
    t0 = time.monotonic()
    try:
        pong = await client.redis.ping()
        latency_ms = (time.monotonic() - t0) * 1000
        logger.info("Redis 健康检查通过（%s），耗时 %.2f ms", pong, latency_ms)
        return {"status": "ok", "detail": f"Redis 连接正常（{pong}）", "latency_ms": round(latency_ms, 2)}
    except Exception as e:
        latency_ms = (time.monotonic() - t0) * 1000
        logger.error("Redis 健康检查失败: %s", e)
        return {"status": "unhealthy", "detail": str(e), "latency_ms": round(latency_ms, 2)}


def check_sqlite(client: Any) -> dict[str, Any]:
    """
    检查 SQLite 连接状态

    通过 PRAGMA quick_check 验证数据库文件完整性。

    Args:
        client: SQLiteClient 实例

    Returns:
        dict: 包含 status / detail / latency_ms 的健康信息
    """
    t0 = time.monotonic()
    try:
        with client._lock:
            cursor = client._conn.execute("PRAGMA quick_check")
            result = cursor.fetchone()
        latency_ms = (time.monotonic() - t0) * 1000
        status_text = result[0] if result else "unknown"
        if status_text == "ok":
            logger.info("SQLite 健康检查通过，耗时 %.2f ms", latency_ms)
            return {"status": "ok", "detail": f"SQLite 完整性检查通过（{status_text}）", "latency_ms": round(latency_ms, 2)}
        else:
            logger.warning("SQLite 完整性检查异常: %s", status_text)
            return {"status": "unhealthy", "detail": f"SQLite 完整性异常: {status_text}", "latency_ms": round(latency_ms, 2)}
    except Exception as e:
        latency_ms = (time.monotonic() - t0) * 1000
        logger.error("SQLite 健康检查失败: %s", e)
        return {"status": "unhealthy", "detail": str(e), "latency_ms": round(latency_ms, 2)}
