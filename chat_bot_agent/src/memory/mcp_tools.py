"""
Memory MCP 工具实现

提供 5 个 MCP 工具：memory_ingest / memory_search / memory_inject / memory_cite / memory_status

采用按租户懒加载策略：首次调用某租户的工具时，自动创建该租户的完整引擎/Pipeline 栈
并缓存复用。缓存生命周期与服务进程一致，关闭时统一清理。

引擎实例通过主模块 lifespan 中的 set_shared_resources() 注入共享资源，
各租户的存储客户端和引擎实例由 _get_tenant_engines() 按需创建。
"""

import json
import logging
from typing import Any, Optional

from src.memory.storage.connection import (
    Neo4jClient,
    MilvusClient,
    RedisClient,
    SQLiteClient,
)
from src.memory.engines import LightRAGEngine, GrepRAGEngine
from src.memory.pipeline import Extractor, MergeJudge, Writer, IngestPipeline
from src.memory.pipeline.search import SearchPipeline
from src.memory.pipeline.citation import CitationTracker
from src.memory.services import ImportanceCalculator, ExpiryManager, LifecycleManager
from openai import AsyncOpenAI

logger = logging.getLogger(__name__)

# ---- 共享资源（由主模块 lifespan 注入） ----
_shared_llm_client: Optional[Any] = None
_shared_prompt_manager: Optional[Any] = None
_shared_base_config: Optional[Any] = None  # TenantConfig 实例

# ---- 按租户缓存的引擎/Pipeline 栈 ----
_tenant_engines: dict[str, dict[str, Any]] = {}


def set_shared_resources(
    llm_client: Any,
    prompt_manager: Any,
    base_config: Any,
) -> None:
    """
    由 FastAPI lifespan 在启动时调用，注入 LLM 客户端、Prompt 管理器和默认配置。
    不在此处创建任何存储连接（存储连接按租户延迟创建）。
    """
    global _shared_llm_client, _shared_prompt_manager, _shared_base_config
    _shared_llm_client = llm_client
    _shared_prompt_manager = prompt_manager
    _shared_base_config = base_config
    logger.info("Memory 共享资源已注入（LLM 客户端 + Prompt 管理器 + 默认配置）")


async def _get_tenant_engines(tenant_id: str) -> dict[str, Any]:
    """
    获取或懒创建指定租户的完整引擎/Pipeline 栈。

    首次调用时：
      - 从 chat_server 拉取租户解析配置（含模型引用展开后的完整 LLM 参数）
      - 创建四个存储客户端（Neo4j / Milvus / Redis / SQLite）
      - 为每项任务创建独立 LLM 客户端
      - 创建 LightRAGEngine + GrepRAGEngine
      - 创建 Extractor + MergeJudge + Writer → IngestPipeline
      - 创建 SearchPipeline + CitationTracker
      - 创建 ImportanceCalculator + ExpiryManager → LifecycleManager

    后续调用直接返回缓存实例。
    """
    if tenant_id in _tenant_engines:
        return _tenant_engines[tenant_id]

    if _shared_llm_client is None:
        raise RuntimeError("Memory 引擎未初始化：LLM 客户端未注入，请检查服务启动日志")
    if _shared_prompt_manager is None:
        raise RuntimeError("Memory 引擎未初始化：Prompt 管理器未注入，请检查服务启动日志")

    # ---- 0. 加载租户解析配置（从 chat_server 拉取模型引用展开后的完整配置） ----
    config = _shared_base_config
    try:
        from src.memory.config.loader import ConfigLoader
        import os as _os
        server_url = _os.getenv("CHAT_SERVER_URL", "http://localhost:8080")
        loader = ConfigLoader()
        resolved = await loader.load_from_server(server_url, tenant_id, timeout=5.0)
        if resolved.tenant.id == tenant_id:
            config = resolved
            logger.info("租户 %s 配置已从 chat_server 加载", tenant_id)
    except Exception as e:
        logger.warning("无法从 chat_server 加载租户 %s 配置: %s，使用全局默认", tenant_id, e)

    logger.info("为租户 %s 懒创建 Memory 引擎栈...", tenant_id)

    # ---- 0.1 为每项任务创建独立 LLM 客户端 ----
    tasks_cfg = config.tasks if hasattr(config, 'tasks') else {}
    # 从 resolved 配置或全局 LLM 配置中提取
    if isinstance(tasks_cfg, dict) and tasks_cfg:
        llm_clients = {}
        for task_name, task_info in tasks_cfg.items():
            if isinstance(task_info, dict) and task_info.get("api_key"):
                llm_clients[task_name] = AsyncOpenAI(
                    api_key=task_info["api_key"],
                    base_url=task_info.get("base_url", ""),
                )
                logger.info("租户 %s 任务 %s LLM 客户端已创建: model=%s",
                            tenant_id, task_name, task_info.get("model", "?"))
        summarize_llm = llm_clients.get("summarize", _shared_llm_client)
        merge_judge_llm = llm_clients.get("merge_judge", _shared_llm_client)
        rerank_llm = llm_clients.get("rerank", _shared_llm_client)
        expiry_llm = llm_clients.get("expiry_review", _shared_llm_client)
        # 提取各任务的模型名
        summarize_model = tasks_cfg.get("summarize", {}).get("model", "claude-haiku-4-5")
        merge_judge_model = tasks_cfg.get("merge_judge", {}).get("model", "claude-sonnet-4-6")
        rerank_model = tasks_cfg.get("rerank", {}).get("model", "claude-sonnet-4-6")
        expiry_model = tasks_cfg.get("expiry_review", {}).get("model", "claude-haiku-4-5")
    else:
        summarize_llm = merge_judge_llm = rerank_llm = expiry_llm = _shared_llm_client
        summarize_model = config.llm.tasks.summarize.model
        merge_judge_model = config.llm.tasks.merge_judge.model
        rerank_model = config.llm.tasks.rerank.model
        expiry_model = config.llm.tasks.expiry_review.model

    # ---- 1. 创建存储客户端（每租户独立） ----
    storage_cfg = config.storage

    neo4j_client = Neo4jClient(
        uri=storage_cfg.neo4j_uri,
        user=storage_cfg.neo4j_user,
        password=storage_cfg.neo4j_password,
        tenant_id=tenant_id,
    )
    await neo4j_client.connect()

    milvus_client = MilvusClient(
        host=storage_cfg.milvus_host,
        port=storage_cfg.milvus_port,
        user="",
        password="",
        tenant_id=tenant_id,
    )
    milvus_client.connect()

    # Redis 连接参数从环境变量读取（与现有 src/config.py 一致）
    import os as _os
    redis_client = RedisClient(
        host=_os.getenv("REDIS_HOST", "localhost"),
        port=int(_os.getenv("REDIS_PORT", "6379")),
        password=_os.getenv("REDIS_PASSWORD", ""),
        database=int(_os.getenv("REDIS_DATABASE", _os.getenv("REDIS_DB", "0"))),
        tenant_id=tenant_id,
    )
    await redis_client.connect()

    sqlite_client = SQLiteClient(
        data_dir="data/greprag",
        tenant_id=tenant_id,
        base_dir=None,
    )
    sqlite_client.connect()

    # ---- 2. 创建检索引擎（使用按任务分配的 LLM 客户端） ----
    lightrag_engine = LightRAGEngine(
        neo4j_client=neo4j_client,
        milvus_client=milvus_client,
        redis_client=redis_client,
        llm_client=summarize_llm,
        llm_config=config.llm if hasattr(config, 'llm') else _shared_base_config.llm,
        tenant_id=tenant_id,
    )

    greprag_engine = GrepRAGEngine(
        sqlite_client=sqlite_client,
        llm_client=summarize_llm,
        model=summarize_model,
        enable_llm_channel=config.greprag.enable_llm_channel,
        tenant_id=tenant_id,
    )

    # ---- 3. 创建 Ingest Pipeline 组件（按任务分配 LLM） ----
    extractor = Extractor(
        llm_client=summarize_llm,
        model_name=summarize_model,
        prompt_manager=_shared_prompt_manager,
        tenant_overrides=config.prompts if hasattr(config, 'prompts') and config.prompts else None,
    )

    merge_judge = MergeJudge(
        llm_client=merge_judge_llm,
        model_name=merge_judge_model,
        prompt_manager=_shared_prompt_manager,
        lightrag_engine=lightrag_engine,
        greprag_engine=greprag_engine,
        tenant_overrides=config.prompts if hasattr(config, 'prompts') and config.prompts else None,
        merge_candidate_limit=config.ingest.merge_candidate_limit if hasattr(config.ingest, 'merge_candidate_limit') else 20,
    )

    writer = Writer(
        lightrag_engine=lightrag_engine,
        greprag_engine=greprag_engine,
        redis_client=redis_client,
        tenant_id=tenant_id,
    )

    ingest_pipeline = IngestPipeline(
        extractor=extractor,
        merge_judge=merge_judge,
        writer=writer,
        redis_client=redis_client,
        tenant_id=tenant_id,
    )

    # ---- 4. 创建 Search Pipeline ----
    search_pipeline = SearchPipeline(
        lightrag_engine=lightrag_engine,
        greprag_engine=greprag_engine,
        redis_client=redis_client,
        tenant_id=tenant_id,
        config=config,
        llm_client=rerank_llm,
        prompt_manager=_shared_prompt_manager,
    )

    # ---- 5. 创建生命周期管理 ----
    citation_tracker = CitationTracker(
        redis_client=redis_client,
        tenant_id=tenant_id,
    )

    importance_calc = ImportanceCalculator(
        redis_client=redis_client,
        tenant_id=tenant_id,
    )

    expiry_manager = ExpiryManager(
        redis_client=redis_client,
        llm_client=expiry_llm,
        model_name=expiry_model,
        prompt_manager=_shared_prompt_manager,
        tenant_id=tenant_id,
        config=config.expiry if hasattr(config, 'expiry') else _shared_base_config.expiry,
    )

    lifecycle_manager = LifecycleManager(
        importance_calc=importance_calc,
        expiry_manager=expiry_manager,
        redis_client=redis_client,
        tenant_id=tenant_id,
        sqlite_client=sqlite_client,
    )

    # ---- 缓存并返回 ----
    engines = {
        "ingest_pipeline": ingest_pipeline,
        "search_pipeline": search_pipeline,
        "citation_tracker": citation_tracker,
        "lifecycle_manager": lifecycle_manager,
    }
    _tenant_engines[tenant_id] = engines
    logger.info("租户 %s 的 Memory 引擎栈创建完成（%d 个组件）", tenant_id, len(engines))
    return engines


async def _get_ingest_pipeline(tenant_id: str) -> Any:
    engines = await _get_tenant_engines(tenant_id)
    return engines["ingest_pipeline"]


async def _get_search_pipeline(tenant_id: str) -> Any:
    engines = await _get_tenant_engines(tenant_id)
    return engines["search_pipeline"]


async def _get_citation_tracker(tenant_id: str) -> Any:
    engines = await _get_tenant_engines(tenant_id)
    return engines["citation_tracker"]


async def _get_lifecycle_manager(tenant_id: str) -> Any:
    engines = await _get_tenant_engines(tenant_id)
    return engines["lifecycle_manager"]


# ---- MCP 工具实现 ----

async def memory_ingest(tenant_id: str, content: str, session_id: str,
                         window_info: Optional[dict] = None, force: bool = False) -> str:
    """将滑动窗口溢出的会话内容写入记忆存储。"""
    if not _shared_llm_client:
        return _error("Memory 引擎未初始化，请检查服务启动日志")
    if not tenant_id or not content or not session_id:
        return _error("缺少必填参数：tenant_id、content、session_id")
    try:
        pipeline = await _get_ingest_pipeline(tenant_id)
        result = await pipeline.ingest(
            content=content,
            session_id=session_id,
            window_info=window_info or {},
            force=force,
        )
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        logger.error("memory_ingest 执行失败: %s", e, exc_info=True)
        return _error(f"Ingest 处理失败: {str(e)}")


async def memory_search(tenant_id: str, query: str, top_k: int = 5,
                         score_threshold: float = 3.0) -> str:
    """双引擎检索 + Rerank 精排，返回最相关的记忆。"""
    if not _shared_llm_client:
        return _error("Memory 引擎未初始化")
    if not tenant_id or not query:
        return _error("缺少必填参数：tenant_id、query")
    if not isinstance(top_k, int) or top_k < 1:
        top_k = 5
    top_k = min(top_k, 20)
    if not isinstance(score_threshold, (int, float)) or score_threshold < 0:
        score_threshold = 3.0
    try:
        pipeline = await _get_search_pipeline(tenant_id)
        results = await pipeline.search(query=query, top_k=top_k, score_threshold=score_threshold)
        result_count = len(results.get("results", [])) if isinstance(results, dict) else 0
        logger.info("memory_search 完成，返回 %d 条结果", result_count)
        return json.dumps(results, ensure_ascii=False, default=str)
    except Exception as e:
        logger.error("memory_search 执行失败: %s", e, exc_info=True)
        return _error(f"搜索失败: {str(e)}")


async def memory_inject(tenant_id: str, session_id: str, project: str = "",
                         context: str = "", budget_tokens: int = 2000) -> str:
    """
    会话启动时注入记忆到 Agent 上下文。

    改进点：
      - 尊重 budget_tokens（按字符近似裁剪）
      - 优先保留 persona / preference 类记忆
      - 返回 memory_ids 供前端引用展示
      - 详细日志便于用 run 上下文排查
    """
    if not _shared_llm_client:
        return _error("Memory 引擎未初始化")
    if not tenant_id or not session_id:
        return _error("缺少必填参数：tenant_id、session_id")

    # 字符预算：粗略按 1 token ≈ 1.5 汉字/字符，下限 400
    try:
        budget = int(budget_tokens) if budget_tokens else 2000
    except (TypeError, ValueError):
        budget = 2000
    budget = max(400, min(budget, 8000))
    max_chars = int(budget * 1.5)
    top_k = 8

    logger.info(
        "memory_inject 开始: tenant=%s, session=%s, project=%s, "
        "context_len=%d, budget_tokens=%d, max_chars=%d",
        tenant_id, session_id, project or "-",
        len(context or ""), budget, max_chars,
    )

    try:
        pipeline = await _get_search_pipeline(tenant_id)
        query = (context or project or session_id).strip()
        results = await pipeline.search(query=query, top_k=top_k, score_threshold=2.0)
        memory_list = results.get("results", []) if isinstance(results, dict) else []
        if not memory_list:
            logger.info("memory_inject 冷启动: tenant=%s, session=%s", tenant_id, session_id)
            return json.dumps(
                {"injected_text": "", "memory_ids": [], "status": "cold_start"},
                ensure_ascii=False,
            )

        # 人物/偏好类记忆优先（私聊好用化）
        def _rank_key(m: dict) -> tuple:
            t = str(m.get("type", "")).lower()
            persona_boost = 0 if t in ("persona", "preference", "profile", "人物", "偏好") else 1
            score = m.get("total") or m.get("score") or m.get("relevance") or 0
            try:
                score_f = -float(score)
            except (TypeError, ValueError):
                score_f = 0.0
            return (persona_boost, score_f)

        memory_list = sorted(memory_list, key=_rank_key)

        parts: list[str] = []
        ids: list[str] = []
        used = 0
        header = "## 历史相关记忆\n\n"
        used += len(header)

        for m in memory_list:
            mid = str(m.get("memory_id", "") or "")
            line = f"- [{m.get('type', '?')}] {m.get('title', '')}: {m.get('summary', '')}\n"
            if used + len(line) > max_chars:
                logger.info(
                    "memory_inject 达到预算停止追加: used=%d, max_chars=%d, kept=%d",
                    used, max_chars, len(parts),
                )
                break
            parts.append(line.rstrip("\n"))
            if mid:
                ids.append(mid)
            used += len(line)

        injected = header + "\n".join(parts) if parts else ""
        logger.info(
            "memory_inject 完成: tenant=%s, kept=%d, ids=%s, text_len=%d",
            tenant_id, len(parts), ids[:5], len(injected),
        )
        return json.dumps(
            {"injected_text": injected, "memory_ids": ids, "status": "ok"},
            ensure_ascii=False,
        )
    except Exception as e:
        logger.error("memory_inject 执行失败: %s", e, exc_info=True)
        return json.dumps(
            {"injected_text": "", "memory_ids": [], "status": "error"},
            ensure_ascii=False,
        )


async def memory_cite(tenant_id: str, memory_ids: list, session_id: str) -> str:
    """Agent 显式告知采纳了某条记忆。即时更新引用计数。"""
    if not _shared_llm_client:
        return _error("Memory 引擎未初始化")
    if not tenant_id or not memory_ids or not session_id:
        return _error("缺少必填参数：tenant_id、memory_ids、session_id")
    if isinstance(memory_ids, str):
        memory_ids = [memory_ids]
    if not isinstance(memory_ids, list):
        return _error("memory_ids 必须是字符串或字符串数组")
    try:
        tracker = await _get_citation_tracker(tenant_id)
        await tracker.record_citation(memory_ids, session_id)
        return json.dumps({"cited": memory_ids, "status": "ok"}, ensure_ascii=False)
    except Exception as e:
        logger.error("memory_cite 执行失败: %s", e, exc_info=True)
        return _error(f"引用记录失败: {str(e)}")


async def memory_status(tenant_id: str, session_id: str = "") -> str:
    """查询当前会话/租户的记忆状态。"""
    if not _shared_llm_client:
        return _error("Memory 引擎未初始化")
    if not tenant_id:
        return _error("缺少必填参数：tenant_id")
    try:
        lm = await _get_lifecycle_manager(tenant_id)
        import asyncio
        from src.memory.storage.health import check_redis, check_sqlite
        # 采集基本统计
        engine_count = len(_tenant_engines)
        redis_health = await check_redis(lm.redis_client)
        return json.dumps({
            "tenant_id": tenant_id,
            "session_id": session_id,
            "status": "active" if redis_health.get("status") == "ok" else "degraded",
            "cached_tenants": engine_count,
            "redis": redis_health.get("status", "unknown"),
        }, ensure_ascii=False)
    except Exception as e:
        logger.error("memory_status 执行失败: %s", e, exc_info=True)
        return _error(f"状态查询失败: {str(e)}")


def _error(message: str) -> str:
    """生成错误响应 JSON"""
    return json.dumps({"error": message}, ensure_ascii=False)
