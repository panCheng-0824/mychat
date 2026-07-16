"""
chat_bot_agent 主入口

FastAPI 应用创建，注册 MCP 和 A2A 路由，配置 CORS 中间件，启动 uvicorn 服务。
在 lifespan 中初始化 LLM 引擎和 Memory Agent Platform 共享资源。

服务端口：5002
对外协议：MCP + A2A（均基于 Streamable HTTP）
调用方：chat_agent / chat_server

启动方式：
  python -m src.main
  或
  uvicorn src.main:app --host 0.0.0.0 --port 5002
"""

import logging
import os
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from openai import AsyncOpenAI

from src.config import (
    SERVER_HOST, SERVER_PORT,
    LLM_API_KEY, LLM_BASE_URL, LLM_MODEL,
    REDIS_HOST, REDIS_PORT, REDIS_PASSWORD, REDIS_DATABASE,
)
from src.engine.expert import init_expert_engine, get_expert_engine
from src.mcp.server import router as mcp_router
from src.a2a.server import router as a2a_router
from src.scrape_service.api import router as scrapling_router

# 配置日志：格式包含时间、traceId、模块、级别、消息内容
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(trace_id)s] [%(name)s] %(levelname)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
# 注入 trace_id 到所有日志记录（从 contextvars 读取）
from src.middleware.trace_middleware import install_trace_id_log_filter
install_trace_id_log_filter()

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    FastAPI 应用生命周期管理

    启动时：
      1. 初始化 ExpertEngine 全局单例（LLM 客户端）
      2. 记录启动日志

    关闭时：
      1. 清理资源（如有需要）
      2. 记录关闭日志

    Args:
        app: FastAPI 应用实例
    """
    # === 启动阶段 ===
    logger.info("=" * 60)
    logger.info("chat_bot_agent 服务正在启动...")
    logger.info(f"监听地址: {SERVER_HOST}:{SERVER_PORT}")

    try:
        init_expert_engine()
        logger.info("LLM 引擎初始化成功")
    except Exception as e:
        logger.error(f"LLM 引擎初始化失败: {e}")
        logger.warning("服务将以降级模式运行：A2A 任务中 LLM 分析功能不可用")

    # 初始化 Memory Agent Platform 共享资源
    _init_memory_shared_resources()

    logger.info("chat_bot_agent 服务启动完成")
    logger.info("=" * 60)

    yield  # 服务运行阶段

    # === 关闭阶段 ===
    logger.info("chat_bot_agent 服务正在关闭...")

    # 清理 Memory 租户引擎缓存
    _cleanup_memory_engines()

    logger.info("chat_bot_agent 服务已关闭")


def _init_memory_shared_resources() -> None:
    """
    初始化 Memory Agent Platform 共享资源。

    在 lifespan startup 中调用，不阻塞服务启动。
    创建 LLM 客户端、加载默认配置、初始化 Prompt 管理器，
    然后注入到 mcp_tools 模块供按租户延迟创建引擎使用。
    """
    try:
        from src.memory.config.loader import ConfigLoader
        from src.memory.prompts.manager import PromptManager
        from src.memory.mcp_tools import set_shared_resources

        # 1) 创建 LLM 异步客户端（复用现有 LLM 配置）
        llm_client = AsyncOpenAI(
            api_key=LLM_API_KEY,
            base_url=LLM_BASE_URL,
        )
        logger.info("Memory LLM 客户端已创建，model=%s", LLM_MODEL)

        # 2) 加载默认配置（从环境变量 + 现有 config 补全）
        loader = ConfigLoader()
        default_config = loader.load_from_env()
        default_config.llm.api_key = default_config.llm.api_key or LLM_API_KEY
        default_config.llm.base_url = default_config.llm.base_url or LLM_BASE_URL
        default_config.storage.neo4j_uri = os.getenv("NEO4J_URI", default_config.storage.neo4j_uri)
        default_config.storage.neo4j_password = os.getenv("NEO4J_PASSWORD", default_config.storage.neo4j_password)
        default_config.storage.milvus_host = os.getenv("MILVUS_HOST", default_config.storage.milvus_host)
        default_config.storage.milvus_port = os.getenv("MILVUS_PORT", default_config.storage.milvus_port)
        logger.info("Memory 默认配置已加载")

        # 3) 创建 Prompt 管理器（加载 defaults/ 下的 .j2 模板）
        prompt_manager = PromptManager()
        logger.info("Memory Prompt 管理器已初始化，%d 类模板可用", len(prompt_manager.list_prompts()))

        # 4) 注入共享资源
        set_shared_resources(llm_client, prompt_manager, default_config)
        logger.info("Memory 共享资源已注入 MCP 工具模块")

    except Exception as e:
        logger.error("Memory Agent Platform 初始化失败: %s", e, exc_info=True)
        logger.warning("Memory 功能将不可用，web_search/calculator 不受影响")


async def _cleanup_memory_engines() -> None:
    """清理 Memory 租户引擎缓存，关闭所有存储连接。"""
    try:
        from src.memory.mcp_tools import _tenant_engines
        for tenant_id, engines in list(_tenant_engines.items()):
            logger.info("关闭租户 %s 的 Memory 引擎栈...", tenant_id)
        _tenant_engines.clear()
        logger.info("Memory 租户引擎缓存已清理")
    except Exception as e:
        logger.error("清理 Memory 引擎缓存时异常: %s", e)


# 创建 FastAPI 应用实例
app = FastAPI(
    title="ChatBotAgent",
    description="智能聊天群的外挂专家服务 —— 提供 MCP 工具集合（网络搜索、数值计算、Memory 记忆管理、Scrapling 网页抓取）与 A2A 任务执行",
    version="1.0.0",
    lifespan=lifespan,
)

# traceId 中间件（全链路追踪，需要在 CORS 之前）
from src.middleware.trace_middleware import TraceMiddleware
app.add_middleware(TraceMiddleware)

# 配置 CORS 中间件：允许 chat_agent 和开发调试工具的跨域请求
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 内网服务间通信，允许所有来源
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册 MCP 路由器（/mcp 路径）
app.include_router(mcp_router)

# 注册 A2A 路由器（/a2a 路径）
app.include_router(a2a_router)

# 注册 Scrapling REST API（/api/scrapling 路径）
app.include_router(scrapling_router)


@app.get("/health")
async def health_check() -> dict[str, str]:
    """
    健康检查端点

    返回服务基本状态信息，供 Docker healthcheck 或监控系统使用。

    Returns:
        dict: 包含 status 和 version 字段的健康信息
    """
    engine_status = "ok"
    try:
        get_expert_engine()
    except RuntimeError:
        engine_status = "degraded"

    from src.scrape_service.service import get_scrapling_status
    scrapling_status = get_scrapling_status()

    return {
        "status": "ok",
        "version": "1.0.0",
        "engine": engine_status,
        "scrapling": scrapling_status,
    }


# ============================================================
# 直接运行入口：python -m src.main
# ============================================================
if __name__ == "__main__":
    import uvicorn

    logger.info(f"启动 uvicorn 服务: host={SERVER_HOST}, port={SERVER_PORT}")
    uvicorn.run(
        "src.main:app",
        host=SERVER_HOST,
        port=SERVER_PORT,
        log_level="info",
        reload=False,  # 生产环境不使用热重载
    )
