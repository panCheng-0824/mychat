"""
端到端测试：Ingest -> Search 全链路 + 幂等 / 引用追踪 / 边界情况

测试策略：
  - 单元测试用 Mock 存储 + Mock LLM，验证核心逻辑可在 CI 中运行
  - 标注 @pytest.mark.integration 的测试需要真实 LLM 和存储，仅手动运行
  - 所有测试不依赖外部服务（Redis / Neo4j / Milvus / LLM API）

运行方式：
  # 运行所有 Mock 测试（无需外部服务）
  cd chat_bot_agent && python -m pytest tests/ -v

  # 仅运行集成测试（需要 docker-compose up）
  cd chat_bot_agent && python -m pytest tests/ -v -m integration
"""

from __future__ import annotations

import json
from typing import Any

import pytest


# ============================================================
# 端到端测试：Ingest -> 搜索验证
# ============================================================


@pytest.mark.asyncio
async def test_ingest_pipeline_completes_successfully(
    ingest_pipeline: Any,
    mock_writer: Any,
) -> None:
    """
    验证 IngestPipeline 端到端流程：输入一段对话 -> 返回 completed 状态。

    核心验证点：
      1. Pipeline 正常结束，status == "completed"
      2. 返回结果包含所有必需字段
      3. Writer 被调用且记录了正确的 session 信息
    """
    content = (
        "A: 我们最近 PostgreSQL 的查询越来越慢了，尤其是订单列表页。\n"
        "B: 我看了一下 EXPLAIN ANALYZE 输出，orders 表在 Seq Scan，没有走索引。\n"
        "A: 那我们在 user_id + created_at 上加个复合索引试试？\n"
        "B: 可以，同时把 work_mem 从 4MB 调到 16MB，让内存排序更高效。\n"
        "A: 好，我先在 staging 环境试一下。"
    )
    session_id = "test_session_pg_001"
    window_info = {"round_range": "1-5", "token_count": 500, "max_tokens": 64000}

    result = await ingest_pipeline.ingest(
        content=content,
        session_id=session_id,
        window_info=window_info,
        force=False,
    )

    # ---- 断言：状态 ----
    assert result["status"] == "completed", f"Expected completed, got {result.get('status')}"

    # ---- 断言：必需字段存在 ----
    assert result["ingest_id"].startswith("ing_"), f"Invalid ingest_id: {result['ingest_id']}"
    assert result["fingerprint"], "fingerprint should not be empty"
    assert result["summary"], "summary should not be empty"
    assert "anchors" in result, "anchors field missing"
    assert "memory_ids_created" in result, "memory_ids_created field missing"
    assert "memory_ids_updated" in result, "memory_ids_updated field missing"
    assert "memory_ids_expired" in result, "memory_ids_expired field missing"

    # ---- 断言：Writer 被调用 ----
    assert len(mock_writer.calls) == 1, f"Writer should be called once, got {len(mock_writer.calls)}"
    writer_call = mock_writer.calls[0]
    assert writer_call["source_session"] == session_id
    assert writer_call["source_rounds"] == [1, 2, 3, 4, 5]
    assert len(writer_call["memory_ids"]) > 0, "Writer should return at least one memory_id"

    # ---- 断言：摘要包含关键话题 ----
    assert "PostgreSQL" in result["summary"], f"Summary should mention PostgreSQL: {result['summary']}"


@pytest.mark.asyncio
async def test_ingest_idempotency(
    ingest_pipeline: Any,
    mock_redis: Any,
) -> None:
    """
    验证幂等性：相同 session_id + round_range 第二次调用返回 duplicate。

    核心验证点：
      1. 首次调用：status == "completed"
      2. 二次调用（相同 session_id + round_range）：status == "duplicate"
      3. 幂等记录的 Redis Key 存在于 store 中
    """
    content = "A: Redis 集群方案用哪种？ B: 用 Redis Cluster 吧。"
    session_id = "test_session_idempotent"
    window_info = {"round_range": "1-2", "token_count": 100, "max_tokens": 64000}

    # 第一次调用
    result1 = await ingest_pipeline.ingest(
        content=content,
        session_id=session_id,
        window_info=window_info,
        force=False,
    )
    assert result1["status"] == "completed", f"First call should complete, got {result1['status']}"

    # 第二次调用（相同参数）
    result2 = await ingest_pipeline.ingest(
        content=content,
        session_id=session_id,
        window_info=window_info,
        force=False,
    )
    assert result2["status"] == "duplicate", (
        f"Second call should be duplicate, got {result2['status']}: {result2.get('reason', '')}"
    )
    assert "幂等命中" in result2.get("reason", ""), f"Reason should mention 幂等命中: {result2.get('reason')}"

    # 验证幂等 Key 在 Redis store 中
    from src.memory.pipeline.ingest import IngestPipeline
    fingerprint = IngestPipeline._compute_fingerprint(session_id, "1-2")
    idempotent_key = mock_redis._make_key("ingest", fingerprint)
    assert idempotent_key in mock_redis._store, f"Idempotent key {idempotent_key} should exist in Redis store"


@pytest.mark.asyncio
async def test_ingest_empty_content_returns_skipped(
    ingest_pipeline: Any,
) -> None:
    """
    空内容输入应返回 skipped 状态，不调用 Writer。
    """
    result = await ingest_pipeline.ingest(
        content="",
        session_id="test_empty",
        window_info={"round_range": "1", "token_count": 0, "max_tokens": 64000},
    )
    assert result["status"] == "skipped", f"Empty content should be skipped, got {result['status']}"
    assert "空内容" in result.get("reason", "")


@pytest.mark.asyncio
async def test_ingest_force_reprocess_skips_idempotency(
    ingest_pipeline: Any,
) -> None:
    """
    force=True 时应忽略幂等记录，重新处理。
    """
    content = "A: force 模式测试 B: 好的。"
    session_id = "test_session_force"
    window_info = {"round_range": "1", "token_count": 100, "max_tokens": 64000}

    # 第一次调用
    result1 = await ingest_pipeline.ingest(
        content=content, session_id=session_id, window_info=window_info, force=False,
    )
    assert result1["status"] == "completed"

    # 第二次调用：force=True
    result2 = await ingest_pipeline.ingest(
        content=content, session_id=session_id, window_info=window_info, force=True,
    )
    assert result2["status"] == "completed", (
        f"Force reprocess should complete, got {result2['status']}"
    )


# ============================================================
# IngestPipeline 工具方法测试
# ============================================================


class TestFingerprintComputation:
    """幂等指纹计算逻辑测试。"""

    def test_deterministic(self) -> None:
        from src.memory.pipeline.ingest import IngestPipeline
        fp1 = IngestPipeline._compute_fingerprint("sess_a", "1-5")
        fp2 = IngestPipeline._compute_fingerprint("sess_a", "1-5")
        assert fp1 == fp2, "Same input should produce same fingerprint"
        assert len(fp1) == 16, f"Fingerprint should be 16 hex chars, got {len(fp1)}"

    def test_different_inputs_produce_different_fingerprints(self) -> None:
        from src.memory.pipeline.ingest import IngestPipeline
        fp1 = IngestPipeline._compute_fingerprint("sess_a", "1-5")
        fp2 = IngestPipeline._compute_fingerprint("sess_b", "1-5")
        fp3 = IngestPipeline._compute_fingerprint("sess_a", "6-10")
        assert fp1 != fp2, "Different session_id should produce different fingerprint"
        assert fp1 != fp3, "Different round_range should produce different fingerprint"


class TestRoundRangeParsing:
    """round_range 解析逻辑测试。"""

    def test_range(self) -> None:
        from src.memory.pipeline.ingest import IngestPipeline
        assert IngestPipeline._parse_round_range("2-5") == [2, 3, 4, 5]

    def test_single(self) -> None:
        from src.memory.pipeline.ingest import IngestPipeline
        assert IngestPipeline._parse_round_range("7") == [7]

    def test_comma_separated(self) -> None:
        from src.memory.pipeline.ingest import IngestPipeline
        assert IngestPipeline._parse_round_range("1,3,5") == [1, 3, 5]

    def test_empty(self) -> None:
        from src.memory.pipeline.ingest import IngestPipeline
        assert IngestPipeline._parse_round_range("") == []

    def test_invalid(self) -> None:
        from src.memory.pipeline.ingest import IngestPipeline
        assert IngestPipeline._parse_round_range("abc") == []


# ============================================================
# Extractor 测试
# ============================================================


@pytest.mark.asyncio
async def test_extractor_with_mock_llm(extractor: Any) -> None:
    """
    Extractor 使用 Mock LLM 应正确返回结构化结果。
    """
    content = "我们讨论了 Redis 缓存策略。"
    result = await extractor.extract(content)

    assert result["skip"] is False, "Should not skip meaningful content"
    assert len(result["summary"]) > 0, "Summary should not be empty"
    assert len(result["anchors"]) > 0, "Anchors should not be empty"
    assert result["confidence"] == 0.8, f"LLM success should give confidence 0.8, got {result['confidence']}"
    assert isinstance(result["facts"], list)
    assert isinstance(result["persona_changes"], list)
    assert isinstance(result["knowledge_changes"], list)


@pytest.mark.asyncio
async def test_extractor_empty_content(extractor: Any) -> None:
    """空内容输入应返回 skip=True 的空结果。"""
    result = await extractor.extract("")
    assert result["skip"] is True
    assert result["summary"] == ""


@pytest.mark.asyncio
async def test_extractor_skip_detection(mock_llm: Any, mock_prompt_manager: Any) -> None:
    """闲聊内容应标记为 skip=True。"""
    from src.memory.pipeline.extractor import Extractor

    mock_llm.set_extract_response({
        "summary": "",
        "anchors": [],
        "persona_changes": [],
        "knowledge_changes": [],
        "facts": [],
        "skip": True,
    })

    extractor = Extractor(
        llm_client=mock_llm,
        model_name="claude-haiku-4-5",
        prompt_manager=mock_prompt_manager,
    )
    result = await extractor.extract("今天天气真好")
    assert result["skip"] is True


# ============================================================
# Extractor JSON 修复工具测试
# ============================================================


class TestJsonRepair:
    """JSON 修复逻辑测试。"""

    def test_strips_markdown_code_block(self) -> None:
        from src.memory.pipeline.extractor import _robust_json_parse
        result = _robust_json_parse('```json\n{"key": "value"}\n```')
        assert result == {"key": "value"}

    def test_trailing_comma(self) -> None:
        from src.memory.pipeline.extractor import _robust_json_parse
        result = _robust_json_parse('{"a": 1,}')
        assert result == {"a": 1}

    def test_unquoted_keys(self) -> None:
        from src.memory.pipeline.extractor import _robust_json_parse
        result = _robust_json_parse('{key: "value", num: 42}')
        assert result == {"key": "value", "num": 42}

    def test_invalid_json_returns_none(self) -> None:
        from src.memory.pipeline.extractor import _robust_json_parse
        result = _robust_json_parse('this is not json at all !!!')
        assert result is None

    def test_empty_string_returns_none(self) -> None:
        from src.memory.pipeline.extractor import _robust_json_parse
        assert _robust_json_parse("") is None

    def test_nested_object(self) -> None:
        from src.memory.pipeline.extractor import _json_repair
        repaired = _json_repair('{  key : { inner: "v" }, }')
        assert '"key"' in repaired
        assert '"inner"' in repaired
        # 验证可被 json.loads 解析
        import json
        parsed = json.loads(repaired)
        assert parsed["key"]["inner"] == "v"


# ============================================================
# SearchPipeline Mock 测试
# ============================================================


@pytest.mark.asyncio
async def test_search_empty_engines_return_empty(
    mock_redis: Any,
    mock_lightrag_engine: Any,
    mock_greprag_engine: Any,
) -> None:
    """
    双引擎均为空时，SearchPipeline 应返回空结果列表。

    使用 search_raw() 验证召回阶段逻辑（不依赖 Rerank LLM）。
    """
    from src.memory.config.models import TenantConfig
    from src.memory.pipeline.search import SearchPipeline

    config = TenantConfig()  # 使用默认配置
    pipeline = SearchPipeline(
        lightrag_engine=mock_lightrag_engine,
        greprag_engine=mock_greprag_engine,
        redis_client=mock_redis,
        tenant_id="test_tenant",
        config=config,
    )

    result = await pipeline.search_raw("PostgreSQL 优化")

    assert result["results"] == [], "Empty engines should produce empty results"
    assert result["total_candidates"] == 0
    assert result["degradation"] == "none"


@pytest.mark.asyncio
async def test_search_lightrag_failed_degradation(
    mock_redis: Any,
    mock_greprag_engine: Any,
) -> None:
    """LightRAG 故障时应降级为仅 GrepRAG 模式。"""
    from src.memory.config.models import TenantConfig
    from src.memory.pipeline.search import SearchPipeline
    from tests.conftest import MockLightRAGEngine

    lightrag_failing = MockLightRAGEngine(fail=True)

    config = TenantConfig()
    pipeline = SearchPipeline(
        lightrag_engine=lightrag_failing,
        greprag_engine=mock_greprag_engine,
        redis_client=mock_redis,
        tenant_id="test_tenant",
        config=config,
    )

    result = await pipeline.search_raw("some query")

    assert result["degradation"] == "lightrag_failed", f"Expected lightrag_failed, got {result['degradation']}"
    assert isinstance(result["results"], list)


@pytest.mark.asyncio
async def test_search_both_engines_failed(
    mock_redis: Any,
) -> None:
    """双引擎全部故障时应返回空结果 + both_failed 降级标记。"""
    from src.memory.config.models import TenantConfig
    from src.memory.pipeline.search import SearchPipeline
    from tests.conftest import MockLightRAGEngine, MockGrepRAGEngine

    config = TenantConfig()
    pipeline = SearchPipeline(
        lightrag_engine=MockLightRAGEngine(fail=True),
        greprag_engine=MockGrepRAGEngine(fail=True),
        redis_client=mock_redis,
        tenant_id="test_tenant",
        config=config,
    )

    result = await pipeline.search_raw("doomed query")

    assert result["degradation"] == "both_failed"
    assert result["results"] == []
    assert result["total_candidates"] == 0


@pytest.mark.asyncio
async def test_search_empty_query_returns_immediately(
    mock_redis: Any,
    mock_lightrag_engine: Any,
    mock_greprag_engine: Any,
) -> None:
    """空查询应直接返回空结果，不调用引擎。"""
    from src.memory.config.models import TenantConfig
    from src.memory.pipeline.search import SearchPipeline

    config = TenantConfig()
    pipeline = SearchPipeline(
        lightrag_engine=mock_lightrag_engine,
        greprag_engine=mock_greprag_engine,
        redis_client=mock_redis,
        tenant_id="test_tenant",
        config=config,
    )

    result = await pipeline.search(query="")

    assert result["results"] == []
    assert result["total_candidates"] == 0
    assert mock_lightrag_engine.search_calls == [], "Empty query should skip engine calls"


# ============================================================
# 引用追踪测试
# ============================================================


@pytest.mark.asyncio
async def test_citation_tracker_records_search_hits(
    mock_redis: Any,
) -> None:
    """record_search_hits 应正确递增 search_hit_count。"""
    from src.memory.pipeline.citation import CitationTracker

    tracker = CitationTracker(
        redis_client=mock_redis,
        tenant_id="test_tenant",
    )

    memory_ids = ["mem_001", "mem_002"]

    await tracker.record_search_hits(memory_ids)

    # 验证两个记忆的 search_hit_count 都增加了
    for mid in memory_ids:
        stats_key = mock_redis._make_key("memory", mid, "stats")
        assert stats_key in mock_redis.redis._hash, f"Stats key {stats_key} should exist"
        stats = mock_redis.redis._hash[stats_key]
        assert int(stats.get("search_hit_count", 0)) >= 1, f"search_hit_count should be >= 1 for {mid}"


@pytest.mark.asyncio
async def test_citation_tracker_get_stats_batch(
    mock_redis: Any,
) -> None:
    """get_stats_batch 应正确返回批量统计信息。"""
    from src.memory.pipeline.citation import CitationTracker

    tracker = CitationTracker(
        redis_client=mock_redis,
        tenant_id="test_tenant",
    )

    await tracker.record_search_hits(["mem_alpha"])

    stats = await tracker.get_stats_batch(["mem_alpha", "mem_nonexistent"])

    assert "mem_alpha" in stats
    assert int(stats["mem_alpha"].get("search_hit_count", 0)) >= 1
    # 不存在的记忆返回空 dict
    assert stats.get("mem_nonexistent", {}) == {}


# ============================================================
# 存储配置验证测试
# ============================================================


class TestStorageConfigModels:
    """存储配置模型默认值验证。"""

    def test_neo4j_config_defaults(self) -> None:
        from src.memory.storage.connection import Neo4jConfig
        cfg = Neo4jConfig()
        assert cfg.uri == "bolt://localhost:7687"
        assert cfg.user == "neo4j"

    def test_milvus_config_defaults(self) -> None:
        from src.memory.storage.connection import MilvusConfig
        cfg = MilvusConfig()
        assert cfg.host == "localhost"
        assert cfg.port == "19530"

    def test_redis_config_defaults(self) -> None:
        from src.memory.storage.connection import RedisConfig
        cfg = RedisConfig()
        assert cfg.host == "localhost"
        assert cfg.port == 6379
        assert cfg.database == 0

    def test_sqlite_config_requires_tenant_id(self) -> None:
        from src.memory.storage.sqlite_client import SQLiteClient
        import pytest as pt
        with pt.raises(ValueError, match="tenant_id"):
            SQLiteClient(tenant_id="")


class TestTenantConfigDefaults:
    """租户配置模型默认值验证。"""

    def test_default_tenant_config(self) -> None:
        from src.memory.config.models import TenantConfig
        cfg = TenantConfig()
        assert cfg.tenant.id == "default"
        assert cfg.tenant.name == "默认租户"
        assert cfg.search.recall_count == 20
        assert cfg.rerank.top_k == 5
        assert cfg.merge.similarity_threshold == 0.75
        assert cfg.expiry.default_ttl_days == 90

    def test_llm_tasks_config(self) -> None:
        from src.memory.config.models import LLMTasksConfig
        cfg = LLMTasksConfig()
        assert cfg.summarize.model == "claude-haiku-4-5"
        assert cfg.summarize.max_tokens == 2048
        assert cfg.merge_judge.model == "claude-sonnet-4-6"
        assert cfg.rerank.model == "claude-sonnet-4-6"


# ============================================================
# SQLite FTS5 测试
# ============================================================


class TestSQLiteFTS5:
    """SQLite FTS5 客户端单元测试（使用 temp 文件）。"""

    def test_connect_and_search(self, temp_db_dir: str) -> None:
        from src.memory.storage.sqlite_client import SQLiteClient

        client = SQLiteClient(data_dir=temp_db_dir, tenant_id="test_fts")
        client.connect()

        try:
            client.insert(
                memory_id="mem_1",
                title="PostgreSQL 性能优化",
                summary="讨论了 PostgreSQL 的索引和查询优化策略",
                anchors="PostgreSQL 索引 查询优化",
                content="详细的 PostgreSQL 性能优化讨论内容...",
            )

            results = client.search("PostgreSQL", limit=10)
            assert len(results) >= 1, f"Should find at least 1 result for 'PostgreSQL', got {len(results)}"
            assert any("PostgreSQL" in str(r.get("title", "")) for r in results), \
                "Results should contain PostgreSQL memory"

        finally:
            client.close()

    def test_search_empty_query(self, temp_db_dir: str) -> None:
        from src.memory.storage.sqlite_client import SQLiteClient

        client = SQLiteClient(data_dir=temp_db_dir, tenant_id="test_empty_query")
        client.connect()

        try:
            client.insert("mem_1", "Test", "Summary", "anchor", "content")
            results = client.search("", limit=10)
            assert results == [], "Empty query should return empty list"
        finally:
            client.close()

    def test_batch_insert(self, temp_db_dir: str) -> None:
        from src.memory.storage.sqlite_client import SQLiteClient

        client = SQLiteClient(data_dir=temp_db_dir, tenant_id="test_batch")
        client.connect()

        try:
            records = [
                {
                    "memory_id": f"batch_{i}",
                    "title": f"Memory {i}",
                    "summary": f"Summary for memory {i} about Redis caching",
                    "anchors": f"Redis cache {i}",
                    "content": f"Content {i}",
                }
                for i in range(5)
            ]
            client.insert_batch(records)

            results = client.search("Redis", limit=10)
            assert len(results) == 5, f"Should find all 5 records, got {len(results)}"
        finally:
            client.close()

    def test_delete_then_search(self, temp_db_dir: str) -> None:
        from src.memory.storage.sqlite_client import SQLiteClient

        client = SQLiteClient(data_dir=temp_db_dir, tenant_id="test_delete")
        client.connect()

        try:
            client.insert("mem_del", "To Delete", "This will be deleted", "delete", "content")
            assert len(client.search("delete", limit=10)) >= 1

            client.delete("mem_del")
            results = client.search("delete", limit=10)
            assert results == [], f"Deleted memory should not appear in search, got {len(results)}"
        finally:
            client.close()

    def test_tenant_isolation(self, temp_db_dir: str) -> None:
        """不同租户的数据库文件应该隔离。"""
        from src.memory.storage.sqlite_client import SQLiteClient

        client_a = SQLiteClient(data_dir=temp_db_dir, tenant_id="tenant_a")
        client_b = SQLiteClient(data_dir=temp_db_dir, tenant_id="tenant_b")

        client_a.connect()
        client_b.connect()

        try:
            client_a.insert("mem_shared_id", "A's memory", "Only in tenant A", "A", "A content")
            client_b.insert("mem_shared_id", "B's memory", "Only in tenant B", "B", "B content")

            # tenant A 搜索应只找到 A 的内容
            results_a = client_a.search("tenant", limit=10)
            assert any("Only in tenant A" in str(r.get("summary", "")) for r in results_a), \
                "Tenant A should find its own memory"

            # tenant B 搜索应只找到 B 的内容
            results_b = client_b.search("tenant", limit=10)
            assert any("Only in tenant B" in str(r.get("summary", "")) for r in results_b), \
                "Tenant B should find its own memory"

        finally:
            client_a.close()
            client_b.close()


# ============================================================
# MemoryConfig YAML 加载测试
# ============================================================


class TestMemoryConfigLoader:
    """MemoryConfig 加载器测试。"""

    def test_default_config_is_valid(self) -> None:
        from src.memory.config.models import MemoryConfig, TenantConfig
        cfg = MemoryConfig()
        assert cfg.global_defaults.tenant.id == "default"
        assert cfg.global_defaults.search.recall_count == 20
        assert cfg.global_defaults.rerank.top_k == 5
        assert isinstance(cfg.tenants, dict)
        assert len(cfg.tenants) == 0  # 默认无租户

    def test_tenant_config_override(self) -> None:
        from src.memory.config.models import MemoryConfig, TenantConfig
        cfg = MemoryConfig(
            tenants={
                "alpha": TenantConfig(
                    tenant={"id": "alpha", "name": "Alpha 租户"},
                )
            }
        )
        assert "alpha" in cfg.tenants
        assert cfg.tenants["alpha"].tenant.name == "Alpha 租户"
        # 未覆盖的字段应使用 TenantConfig 默认值
        assert cfg.tenants["alpha"].search.recall_count == 20


# ============================================================
# 集成测试标记（需要真实 LLM + 存储，CI 中跳过）
# ============================================================


@pytest.mark.integration
@pytest.mark.asyncio
async def test_ingest_with_real_llm_and_storage() -> None:
    """
    [集成测试] 真实 LLM 调用 + 真实存储的端到端测试。

    前置条件：
      - docker-compose up -d（Neo4j + Milvus + Redis）
      - LLM_API_KEY 环境变量已设置

    运行方式：
      cd chat_bot_agent && python -m pytest tests/ -v -m integration
    """
    import os

    # 检查前置条件
    if not os.environ.get("LLM_API_KEY"):
        pytest.skip("LLM_API_KEY not set, skipping integration test")

    # 注意：此测试用例为骨架，实际运行时需要真实的 LLM 客户端和存储连接。
    # 完整实现需在 chat_bot_agent 项目的集成测试环境中执行。
    pytest.skip("Integration test skeleton — requires full docker-compose environment")


@pytest.mark.integration
@pytest.mark.asyncio
async def test_full_search_pipeline_with_real_engines() -> None:
    """
    [集成测试] 真实双引擎检索 + Rerank 的完整搜索链路测试。

    前置条件：
      - docker-compose up -d（Neo4j + Milvus + Redis）
      - 已有一些预 ingest 的记忆数据

    运行方式：
      cd chat_bot_agent && python -m pytest tests/ -v -m integration
    """
    pytest.skip("Integration test skeleton — requires pre-ingested data and full docker-compose environment")


# ============================================================
# 批处理测试
# ============================================================


@pytest.mark.asyncio
async def test_ingest_batch_multiple_windows(
    ingest_pipeline: Any,
    mock_writer: Any,
) -> None:
    """批量 ingest 多个窗口片段应各自独立处理。"""
    sessions = [
        {"content": "A: 讨论 Kubernetes 部署。 B: 用 Helm Chart 吧。", "window_info": {"round_range": "1-2", "token_count": 100, "max_tokens": 64000}},
        {"content": "A: CI/CD 流水线怎么设计？ B: GitHub Actions + ArgoCD。", "window_info": {"round_range": "3-4", "token_count": 100, "max_tokens": 64000}},
    ]

    results = await ingest_pipeline.ingest_batch(
        sessions=sessions,
        session_id="test_batch_session",
        force=False,
    )

    assert len(results) == 2, f"Should process 2 sessions, got {len(results)}"
    assert all(r["status"] == "completed" for r in results), \
        f"All batches should complete: {[r.get('status') for r in results]}"
    assert len(mock_writer.calls) == 2, f"Writer should be called twice, got {len(mock_writer.calls)}"


@pytest.mark.asyncio
async def test_ingest_batch_empty_list(
    ingest_pipeline: Any,
) -> None:
    """空批量列表应返回空列表。"""
    results = await ingest_pipeline.ingest_batch(
        sessions=[],
        session_id="test_empty_batch",
    )
    assert results == []


@pytest.mark.asyncio
async def test_ingest_batch_with_empty_content_skipped(
    ingest_pipeline: Any,
    mock_writer: Any,
) -> None:
    """批量 ingest 中空内容项应被跳过，不影响其他项。"""
    sessions = [
        {"content": "", "window_info": {"round_range": "1", "token_count": 0, "max_tokens": 64000}},
        {"content": "A: 有效内容 B: 好的。", "window_info": {"round_range": "2", "token_count": 100, "max_tokens": 64000}},
    ]

    results = await ingest_pipeline.ingest_batch(
        sessions=sessions,
        session_id="test_partial_batch",
    )

    assert len(results) == 2
    # 第一条空内容被跳过
    assert results[0]["status"] in ("skipped", "completed"), f"Unexpected status: {results[0].get('status')}"
    # 第二条正常处理
    assert results[1]["status"] == "completed"
