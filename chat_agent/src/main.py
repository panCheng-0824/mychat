"""
chat_agent 主入口模块

FastAPI 应用创建、生命周期管理、CORS 配置、服务启动。
chat_agent 是群聊系统的核心 Agent 引擎，负责：
  - Router 角色分发
  - LLM 驱动角色回复（流式输出）
  - Topic Guard 话题偏离检测
  - Reflect 继续/总结判断
  - L1/L2 摘要生成
  - Redis Checkpoint 状态持久化

启动方式：
    python -m uvicorn src.main:app --host 0.0.0.0 --port 5001
"""

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.config import (
    SERVER_HOST,
    SERVER_PORT,
    LOG_LEVEL,
    REDIS_HOST,
    REDIS_PORT,
    REDIS_DATABASE,
    REDIS_PASSWORD,
    REDIS_TIMEOUT,
)
from src.server.routes import router as rpc_router

# ============================================================================
# 日志配置
# ============================================================================

from src.middleware.trace_middleware import TraceIdLogFilter

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(trace_id)s] [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
# trace_id 必须挂在 Handler 上：子 logger 写日志时不会经过 root logger 的 filter
_trace_id_filter = TraceIdLogFilter()
for _handler in logging.getLogger().handlers:
    _handler.addFilter(_trace_id_filter)

logger = logging.getLogger(__name__)


# ============================================================================
# 全局资源引用（在 lifespan 中初始化，在各模块中通过依赖注入或全局变量使用）
# ============================================================================

# LLM 客户端实例（BaseAgent），在 lifespan startup 中创建
_llm_client = None

# Redis 客户端实例（redis.asyncio.Redis），在 lifespan startup 中创建
_redis_client = None


# ============================================================================
# 应用生命周期管理
# ============================================================================

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """
    FastAPI 应用生命周期管理器。

    Startup:
      1. 初始化 Anthropic LLM 客户端（连接 DeepSeek 代理）
      2. 初始化 Redis 连接（后续 FP09 用于 Checkpointer）
      3. 记录启动日志

    Shutdown:
      1. 关闭 Redis 连接
      2. 清理 LLM 客户端资源
      3. 记录关闭日志

    Args:
        app: FastAPI 应用实例
    """
    global _llm_client, _redis_client

    # ==== Startup ====
    logger.info("=" * 60)
    logger.info("chat_agent 服务启动中...")
    logger.info("LLM 模型配置由数据库默认模型或角色绑定模型提供，不使用环境变量兜底")
    logger.info("Redis 连接: %s:%d", REDIS_HOST, REDIS_PORT)
    logger.info("=" * 60)

    # 初始化 LLM 客户端
    try:
        from src.agents.base import BaseAgent

        _llm_client = BaseAgent()
        logger.info("LLM 客户端初始化成功")
    except Exception as e:
        logger.error("LLM 客户端初始化失败: %s", str(e), exc_info=True)
        # LLM 客户端初始化失败不阻塞服务启动，
        # 具体的 API 调用错误在 run 时再暴露

    # 初始化 Redis 连接（先建立连接，FP09 完善 Checkpointer 集成）
    try:
        import redis.asyncio as aioredis

        redis_kwargs = {
            "host": REDIS_HOST,
            "port": REDIS_PORT,
            "db": REDIS_DATABASE,
            "decode_responses": False,
            "socket_connect_timeout": REDIS_TIMEOUT,
            "socket_timeout": REDIS_TIMEOUT,
        }
        if REDIS_PASSWORD:
            redis_kwargs["password"] = REDIS_PASSWORD

        _redis_client = aioredis.Redis(**redis_kwargs)
        # 测试连接是否可达
        await _redis_client.ping()
        logger.info("Redis 连接成功，host=%s:%d", REDIS_HOST, REDIS_PORT)
    except Exception as e:
        logger.error("Redis 连接失败: %s（服务将继续运行，Checkpointer 功能暂不可用）", str(e))

    # 将全局实例挂到 app.state 上供各模块访问
    app.state.llm_client = _llm_client
    app.state.redis_client = _redis_client

    logger.info("chat_agent 服务启动完成，端口=%d", SERVER_PORT)

    yield  # 服务运行中...

    # ==== Shutdown ====
    logger.info("chat_agent 服务关闭中...")

    # 关闭 Redis 连接
    if _redis_client:
        try:
            await _redis_client.close()
            logger.info("Redis 连接已关闭")
        except Exception as e:
            logger.error("Redis 连接关闭异常: %s", str(e))

    logger.info("chat_agent 服务已关闭")


# ============================================================================
# FastAPI 应用创建
# ============================================================================

app = FastAPI(
    title="chat_agent",
    description="智能聊天群 · 主 Agent 引擎（FastAPI + LangGraph）",
    version="0.1.0",
    lifespan=lifespan,
)

# traceId 中间件（全链路追踪，需要在 CORS 之前）
from src.middleware.trace_middleware import TraceMiddleware
app.add_middleware(TraceMiddleware)

# CORS 中间件（开发阶段允许所有来源，生产环境需收紧）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册 JSON-RPC 路由
app.include_router(rpc_router)


# ============================================================================
# 直接启动入口（开发调试用）
# ============================================================================

if __name__ == "__main__":
    import uvicorn

    logger.info(
        "以 __main__ 方式启动 uvicorn，host=%s，port=%d",
        SERVER_HOST,
        SERVER_PORT,
    )
    uvicorn.run(
        "src.main:app",
        host=SERVER_HOST,
        port=SERVER_PORT,
        log_level=LOG_LEVEL.lower(),
    )
