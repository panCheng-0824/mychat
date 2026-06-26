"""
集成测试 Fixtures

使用内存 Mock 模拟存储后端和 LLM，避免测试依赖外部服务。

Mock 策略：
  - MockRedisClient: 内存 dict 模拟 Redis，支持 _make_key / get_json / set_json
  - MockLLMClient: 返回预定义 JSON，模拟 LLM 的 extract / merge_judge 响应
  - MockPromptManager: 返回占位字符串，不依赖真实模板文件
  - MockEngine: 空引擎返回空列表，用于 SearchPipeline 降级测试
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

import pytest


# ============================================================
# Mock Redis 客户端（内存版）
# ============================================================


class _MockRedisCore:
    """模拟 redis.asyncio.Redis 的核心方法（Hash 操作 + mget）。"""

    def __init__(self, parent_store: dict[str, str]) -> None:
        self._kv = parent_store  # 共享 KV 存储
        self._hash: dict[str, dict[str, str]] = {}

    async def mget(self, keys: list[str]) -> list[str | None]:
        return [self._kv.get(k) for k in keys]

    async def get(self, key: str) -> str | None:
        return self._kv.get(key)

    async def set(self, key: str, value: str) -> bool:
        self._kv[key] = value
        return True

    async def hincrby(self, key: str, field: str, amount: int) -> int:
        if key not in self._hash:
            self._hash[key] = {}
        current = int(self._hash[key].get(field, 0))
        new_val = current + amount
        self._hash[key][field] = str(new_val)
        return new_val

    async def hset(self, key: str, mapping: dict[str, str] | None = None, **kwargs: str) -> int:
        if key not in self._hash:
            self._hash[key] = {}
        if mapping:
            self._hash[key].update(mapping)
        self._hash[key].update(kwargs)
        return len(self._hash[key])

    async def hgetall(self, key: str) -> dict[str, str]:
        return self._hash.get(key, {})


class MockRedisClient:
    """
    内存 Mock Redis 客户端。

    内置 dict 存储，完全模拟 RedisClient 的公开接口，无需连接外部 Redis。
    额外暴露 _store 属性以便在测试中断言写入内容。
    """

    def __init__(self, tenant_id: str = "test_tenant", default_ttl: int = 3600 * 24 * 7) -> None:
        self.tenant_id = tenant_id
        self.default_ttl = default_ttl
        self._store: dict[str, str] = {}
        self.redis = _MockRedisCore(self._store)

    def _key(self, raw_key: str) -> str:
        if self.tenant_id:
            return f"{self.tenant_id}:{raw_key}"
        return raw_key

    def _make_key(self, *parts: str) -> str:
        return self._key(":".join(parts))

    async def get_json(self, key: str) -> Any | None:
        raw = self._store.get(key)
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    async def set_json(self, key: str, value: Any, ttl: int | None = None) -> bool:
        self._store[key] = json.dumps(value, ensure_ascii=False, default=str)
        return True

    async def get(self, key: str) -> str | None:
        return self._store.get(self._key(key))

    async def set(self, key: str, value: str, ttl: int | None = None) -> bool:
        self._store[self._key(key)] = value
        return True

    @property
    def is_connected(self) -> bool:
        return True

    async def connect(self) -> None:
        pass

    async def close(self) -> None:
        self._store.clear()


# ============================================================
# Mock LLM 客户端
# ============================================================


class _MockMessage:
    def __init__(self, content: str) -> None:
        self.content = content


class _MockChoice:
    def __init__(self, message: _MockMessage) -> None:
        self.message = message


class _MockResponse:
    def __init__(self, choices: list[_MockChoice]) -> None:
        self.choices = choices


class _MockCompletions:
    def __init__(self, fixed_response: dict) -> None:
        self._response = fixed_response
        self._call_count = 0

    async def create(self, **kwargs: Any) -> _MockResponse:
        self._call_count += 1
        content = json.dumps(self._response, ensure_ascii=False)
        return _MockResponse([_MockChoice(_MockMessage(content))])


class _MockChat:
    def __init__(self, fixed_response: dict) -> None:
        self.completions = _MockCompletions(fixed_response)


class MockLLMClient:
    """
    Mock LLM 客户端，返回预定义的 JSON 响应。

    Attributes:
        chat: 包含 completions.create 方法的对象
        extract_response: 最后一次 extract 响应的 dict 别名
    """

    def __init__(self, extract_response: dict | None = None, merge_judge_response: dict | None = None) -> None:
        self.extract_response = extract_response or _DEFAULT_EXTRACT_RESPONSE
        self.chat = _MockChat(self.extract_response)
        # 保存引用以便测试中修改
        self._extract_resp = extract_response or _DEFAULT_EXTRACT_RESPONSE.copy()
        self._merge_resp = merge_judge_response or _DEFAULT_MERGE_JUDGE_RESPONSE.copy()

    def set_extract_response(self, resp: dict) -> None:
        self._extract_resp = resp
        self.chat = _MockChat(resp)

    def set_merge_judge_response(self, resp: dict) -> None:
        self._merge_resp = resp


# ============================================================
# 预定义 Mock 响应
# ============================================================

_DEFAULT_EXTRACT_RESPONSE: dict[str, Any] = {
    "summary": "讨论了 PostgreSQL 查询性能优化，包括索引策略（BRIN/B-Tree）、查询计划分析（EXPLAIN ANALYZE）及慢查询根因定位。决定在 orders 表上添加复合索引并调整 work_mem 参数。",
    "anchors": ["PostgreSQL", "性能优化", "索引", "查询计划", "EXPLAIN ANALYZE", "BRIN"],
    "persona_changes": [],
    "knowledge_changes": [
        {
            "topic": "PostgreSQL 索引策略",
            "detail": "orders 表采用 BRIN + B-Tree 复合索引方案",
            "confidence": 0.9,
        }
    ],
    "facts": [
        {"subject": "orders 表", "predicate": "添加复合索引", "object": "user_id + created_at"},
    ],
    "skip": False,
}

_DEFAULT_MERGE_JUDGE_RESPONSE: dict[str, Any] = {
    "decisions": [
        {
            "memory_id": "",
            "action": "INSERT",
            "reason": "新话题，无相似已有记忆",
            "confidence": 0.9,
        }
    ],
    "new_memories": [
        {
            "title": "PostgreSQL 性能优化",
            "type": "knowledge",
            "importance": 0.8,
            "summary": "讨论了 PostgreSQL 查询性能优化，包括索引策略和查询计划分析",
            "anchors": ["PostgreSQL", "性能优化", "索引"],
        }
    ],
}


# ============================================================
# Mock Prompt 管理器
# ============================================================


class MockPromptManager:
    """Mock Prompt 管理器，返回模板名作为占位内容。"""

    def render(self, template_name: str, variables: dict | None = None, tenant_overrides: dict | None = None) -> str:
        return f"[{template_name}] prompt with {len(variables or {})} variables"


# ============================================================
# Mock 检索引擎
# ============================================================


class MockLightRAGEngine:
    """Mock LightRAG 引擎，返回空列表（模拟冷启动状态）。"""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.search_calls: list[tuple[str, int]] = []

    async def hybrid_search(self, query: str, recall_count: int) -> list[dict[str, Any]]:
        self.search_calls.append((query, recall_count))
        if self.fail:
            raise RuntimeError("Mock LightRAG engine failure")
        return []

    async def ainsert(self, *args: Any, **kwargs: Any) -> None:
        pass

    async def aupdate(self, *args: Any, **kwargs: Any) -> None:
        pass


class MockGrepRAGEngine:
    """Mock GrepRAG 引擎，返回空列表（模拟冷启动状态）。"""

    def __init__(self, fail: bool = False, results: list[dict] | None = None) -> None:
        self.fail = fail
        self._results = results or []
        self.search_calls: list[tuple[str, int]] = []
        self.written: list[dict] = []

    async def search(self, query: str, recall_count: int) -> list[dict[str, Any]]:
        self.search_calls.append((query, recall_count))
        if self.fail:
            raise RuntimeError("Mock GrepRAG engine failure")
        return self._results

    def index(self, memory_id: str, title: str, summary: str, anchors: str = "", content: str = "") -> None:
        self.written.append({
            "memory_id": memory_id,
            "title": title,
            "summary": summary,
            "anchors": anchors,
            "content": content,
        })

    def update(self, memory_id: str, title: str, summary: str, anchors: str = "", content: str = "") -> None:
        self.written.append({
            "memory_id": memory_id,
            "title": title,
            "summary": summary,
            "anchors": anchors,
            "content": content,
            "action": "update",
        })


# ============================================================
# Mock Writer（双写执行器）
# ============================================================


class MockWriter:
    """
    Mock Writer，记录写入调用但不执行真实存储操作。

    execute() 返回所有涉及的 memory_id 列表（由 new_memories 生成）。
    """

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def execute(
        self,
        decisions: list[dict],
        new_memories: list[dict],
        source_session: str,
        source_rounds: list[int],
        ingest_id: str,
    ) -> list[str]:
        import uuid
        import time

        memory_ids: list[str] = []
        for i, nm in enumerate(new_memories):
            ts = int(time.time() * 1000)
            short_uuid = uuid.uuid4().hex[:8]
            mid = f"mem_{ts}_{short_uuid}_{i}"
            memory_ids.append(mid)

        self.calls.append({
            "decisions": decisions,
            "new_memories": new_memories,
            "source_session": source_session,
            "source_rounds": source_rounds,
            "ingest_id": ingest_id,
            "memory_ids": memory_ids,
        })
        return memory_ids


# ============================================================
# Mock MergeJudge（合并判断器）
# ============================================================


class MockMergeJudge:
    """
    Mock MergeJudge，返回固定的 decisions 和 new_memories。

    可通过 constructor 参数控制返回值。
    """

    def __init__(self, decisions: list[dict] | None = None, new_memories: list[dict] | None = None) -> None:
        self.decisions = decisions or _DEFAULT_MERGE_JUDGE_RESPONSE["decisions"]
        self.new_memories = new_memories or _DEFAULT_MERGE_JUDGE_RESPONSE["new_memories"]

    async def judge(self, new_summary: str, new_assets: dict, tenant_id: str) -> dict:
        return {
            "decisions": self.decisions,
            "new_memories": self.new_memories,
        }


# ============================================================
# Pytest Fixtures
# ============================================================


@pytest.fixture
def temp_db_dir() -> str:
    """创建临时 SQLite 数据目录（自动清理）。"""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield tmpdir


@pytest.fixture
def mock_redis() -> MockRedisClient:
    """创建内存 Mock Redis 客户端。"""
    return MockRedisClient(tenant_id="test_tenant")


@pytest.fixture
def mock_llm() -> MockLLMClient:
    """创建返回固定 JSON 的 Mock LLM 客户端。"""
    return MockLLMClient()


@pytest.fixture
def mock_prompt_manager() -> MockPromptManager:
    """创建 Mock Prompt 管理器。"""
    return MockPromptManager()


@pytest.fixture
def mock_lightrag_engine() -> MockLightRAGEngine:
    """创建 Mock LightRAG 引擎（空结果）。"""
    return MockLightRAGEngine()


@pytest.fixture
def mock_greprag_engine() -> MockGrepRAGEngine:
    """创建 Mock GrepRAG 引擎（空结果）。"""
    return MockGrepRAGEngine()


@pytest.fixture
def mock_writer() -> MockWriter:
    """创建 Mock Writer。"""
    return MockWriter()


@pytest.fixture
def mock_merge_judge() -> MockMergeJudge:
    """创建 Mock MergeJudge（默认返回 INSERT 决策）。"""
    return MockMergeJudge()


@pytest.fixture
def extractor(mock_llm: MockLLMClient, mock_prompt_manager: MockPromptManager) -> Any:
    """创建真实的 Extractor 实例（使用 Mock LLM + Mock PromptManager）。"""
    from src.memory.pipeline.extractor import Extractor

    return Extractor(
        llm_client=mock_llm,
        model_name="claude-haiku-4-5",
        prompt_manager=mock_prompt_manager,
    )


@pytest.fixture
def ingest_pipeline(
    extractor: Any,
    mock_merge_judge: MockMergeJudge,
    mock_writer: MockWriter,
    mock_redis: MockRedisClient,
) -> Any:
    """创建 IngestPipeline 实例（全 Mock 组件）。"""
    from src.memory.pipeline.ingest import IngestPipeline

    return IngestPipeline(
        extractor=extractor,
        merge_judge=mock_merge_judge,
        writer=mock_writer,
        redis_client=mock_redis,
        tenant_id="test_tenant",
    )
