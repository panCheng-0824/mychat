"""
LightRAG 引擎封装

将 LightRAG（三层存储：图 + 向量 + KV）的核心能力封装为统一异步引擎。
参考 LightRAG 开源库的核心理念，但与 Memory Agent Platform 的多租户存储客户端
深度集成，不使用 LightRAG 原库的存储抽象。

三层存储后端：
  1. Neo4j（图） —— 实体关系图谱：存储记忆抽取出的实体节点和关系边
  2. Milvus（向量）—— 语义 embedding：存储记忆摘要的向量化表示，支持余弦相似度检索
  3. Redis（KV）  —— 文档原文缓存：存储完整记忆 JSON，用于快速回源读取

所有写入/查询均通过 LightRAGAdapter 进行记忆格式转换。
LLM 调用失败不抛异常，降级运行（跳过失效存储，保证其他存储正常写入）。
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any

from src.memory.config.models import LLMConfig
from src.memory.engines.lightrag_adapter import LightRAGAdapter, LightRAGDocument
from src.memory.storage.milvus_client import MilvusClient
from src.memory.storage.neo4j_client import Neo4jClient
from src.memory.storage.redis_client import RedisClient

logger = logging.getLogger(__name__)

# ============================================================
# 常量定义
# ============================================================

# 实体-关系抽取的系统 Prompt
# 要求 LLM 从文本中识别关键实体并分析它们之间的关系，输出结构化 JSON
ENTITY_EXTRACTION_SYSTEM_PROMPT = """你是一个知识图谱构建专家。请从给定的文本中抽取出所有关键实体以及它们之间的关系。

要求：
1. 识别文本中提到的所有重要实体（人物、技术、概念、事件、组织、地点等）
2. 分析实体之间的关系（依赖、使用、创建、属于、关联、对比、参考 等）
3. 每个实体最多保留 5 个关键属性
4. 只输出有价值的关系，不要输出琐碎或无意义的关系

请严格按照以下 JSON 格式输出，不要包含任何其他文字：
{
  "entities": [
    {
      "name": "实体名称（简洁明确）",
      "type": "实体类型（如 人物/技术/概念/事件/组织/文件/项目/其他）",
      "attributes": {
        "属性名": "属性值"
      }
    }
  ],
  "relations": [
    {
      "subject": "主体实体名（必须与 entities 中的 name 完全一致）",
      "predicate": "关系描述（如 依赖、使用、创建、属于）",
      "object": "客体实体名（必须与 entities 中的 name 完全一致）"
    }
  ]
}

注意：
- 如果没有明确的实体，返回空的 entities 数组
- 如果没有明确的关系，返回空的 relations 数组
- entities 中的 name 必须唯一，relations 中的 subject/object 必须在 entities 中存在
"""

# 默认 embedding 模型
DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"

# Milvus Collection 基础名称
MILVUS_COLLECTION_BASE = "memories"

# 图数据库标签名称
LABEL_MEMORY_NODE = "MemoryNode"
LABEL_MEMORY_ENTITY = "MemoryEntity"


# ============================================================
# LightRAGEngine
# ============================================================


class LightRAGEngine:
    """
    LightRAG 引擎封装类

    将 LightRAG 的三层存储后端（Neo4j + Milvus + Redis）连接到已有的存储客户端，
    提供统一的记忆写入、更新、删除和检索接口。

    核心特性：
      - 写入时自动调 LLM 抽取实体关系（→Neo4j）并向量化（→Milvus）
      - 检索时混合图谱遍历与向量相似度搜索
      - 租户隔离：Neo4j 标签前缀 / Milvus Collection 前缀 / Redis Key 前缀
      - embedding 不可用时降级：跳过向量写入，仅做图谱 + KV
      - LLM 调用失败不抛异常，记录日志后继续

    Attributes:
        neo4j: Neo4j 图数据库客户端（异步）
        milvus: Milvus 向量数据库客户端（同步，内部通过线程池桥接）
        redis: Redis KV 缓存客户端（异步）
        llm_client: LLM 异步客户端（OpenAI 兼容协议）
        llm_config: LLM 配置（provider / api_key / model 等）
        tenant_id: 当前租户标识
        embedding_model: 使用的 embedding 模型名称
    """

    def __init__(
        self,
        neo4j_client: Neo4jClient,
        milvus_client: MilvusClient,
        redis_client: RedisClient,
        llm_client: Any,  # AsyncOpenAI 或兼容对象
        llm_config: LLMConfig,
        tenant_id: str = "",
        embedding_model: str = DEFAULT_EMBEDDING_MODEL,
    ) -> None:
        """
        初始化 LightRAG 引擎

        Args:
            neo4j_client: 已初始化的 Neo4j 客户端（需 connect() 后传入）
            milvus_client: 已初始化的 Milvus 客户端（需 connect() 后传入）
            redis_client: 已初始化的 Redis 客户端（需 connect() 后传入）
            llm_client: LLM 异步客户端，需支持以下接口：
                        - llm_client.chat.completions.create(model, messages, ...)
                        - llm_client.embeddings.create(model, input, ...)
            llm_config: LLM 配置对象（从 TenantConfig.llm 传入）
            tenant_id: 租户标识，用于各存储层的数据隔离
            embedding_model: embedding 模型名称，默认 text-embedding-3-small
        """
        if neo4j_client is None:
            raise ValueError("Neo4j 客户端不能为 None")
        if milvus_client is None:
            raise ValueError("Milvus 客户端不能为 None")
        if redis_client is None:
            raise ValueError("Redis 客户端不能为 None")
        if llm_client is None:
            raise ValueError("LLM 客户端不能为 None")
        if llm_config is None:
            raise ValueError("LLM 配置不能为 None")

        self.neo4j = neo4j_client
        self.milvus = milvus_client
        self.redis = redis_client
        self.llm_client = llm_client
        self.llm_config = llm_config
        self.tenant_id = tenant_id or neo4j_client.tenant_id or ""
        self.embedding_model = embedding_model

        # 初始化 LightRAG 适配器（记忆格式转换）
        self.adapter = LightRAGAdapter()

        logger.info(
            "LightRAGEngine 初始化完成，租户: %s，embedding 模型: %s",
            self.tenant_id or "(无)",
            self.embedding_model,
        )

    # ============================================================
    # 公开接口 —— 写入 / 更新 / 删除
    # ============================================================

    async def ainsert(self, memory: dict) -> str:
        """
        插入单条记忆到 LightRAG 三层存储

        流程：
          1. 生成/使用 memory_id
          2. 通过适配器转换为 LightRAGDocument
          3. 调 LLM 抽取实体关系 → 写入 Neo4j 图谱
          4. 调 LLM 生成 embedding → 写入 Milvus 向量库
          5. 将完整记忆 JSON 缓存到 Redis

        每一步失败不阻塞后续步骤（降级运行）。

        Args:
            memory: 原始记忆字典，需含 title/summary/content 等字段

        Returns:
            str: memory_id（原始传入的或自动生成的）
        """
        # 1. 确定 memory_id
        memory_id = memory.get("memory_id") or memory.get("id")
        if not memory_id:
            memory_id = self._generate_memory_id()
            memory["memory_id"] = memory_id

        # 注入 tenant_id（如果未提供）
        if "tenant_id" not in memory:
            memory["tenant_id"] = self.tenant_id

        logger.info("LightRAG ainsert 开始，memory_id: %s", memory_id)

        # 2. 转换为 LightRAG 文档格式
        doc = self.adapter.memory_to_document(memory)

        # 3-5. 并行写入三层存储（各层独立，失败不影响其他）
        neo4j_task = asyncio.create_task(self._write_to_neo4j(memory_id, doc))
        milvus_task = asyncio.create_task(self._write_to_milvus(memory_id, doc))
        redis_task = asyncio.create_task(self._write_to_redis(memory_id, memory))

        # 等待所有写入完成（任一失败不影响其他）
        results = await asyncio.gather(neo4j_task, milvus_task, redis_task, return_exceptions=True)

        # 记录各层写入结果
        layers = ["Neo4j", "Milvus", "Redis"]
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.warning(
                    "LightRAG ainsert 第 %d 层（%s）写入失败: %s，memory_id: %s",
                    i + 1,
                    layers[i],
                    result,
                    memory_id,
                )
            else:
                logger.debug(
                    "LightRAG ainsert 第 %d 层（%s）写入成功，memory_id: %s",
                    i + 1,
                    layers[i],
                    memory_id,
                )

        logger.info("LightRAG ainsert 完成，memory_id: %s", memory_id)
        return memory_id

    async def aupdate(self, memory_id: str, updates: dict) -> None:
        """
        更新记忆：更新 Redis 缓存，并重新执行实体/关系抽取和向量写入

        更新策略：
          - Redis: 读取现有缓存 → 合并 updates → 重新写入
          - Neo4j: 删除旧的实体关系 → 重新抽取并写入
          - Milvus: 删除旧向量 → 重新生成 embedding 并写入

        Args:
            memory_id: 记忆唯一标识
            updates: 需要更新的字段（可含 title/summary/content/metadata 等）

        Raises:
            ValueError: memory_id 为空时抛出
        """
        if not memory_id:
            raise ValueError("aupdate 的 memory_id 不能为空")

        logger.info("LightRAG aupdate 开始，memory_id: %s", memory_id)

        # 1. 从 Redis 读取现有记忆
        redis_key = self._memory_redis_key(memory_id)
        existing = None
        try:
            existing = await self.redis.get_json(redis_key)
        except Exception as e:
            logger.warning("LightRAG aupdate 从 Redis 读取记忆失败: %s，将仅使用 updates", e)

        # 2. 合并更新
        if existing and isinstance(existing, dict):
            merged = {**existing, **updates}
        else:
            merged = {**updates, "memory_id": memory_id}

        if "tenant_id" not in merged:
            merged["tenant_id"] = self.tenant_id

        # 3. 删除旧的图谱关系（实体节点保留，因为可能被其他记忆共享）
        await self._remove_memory_from_neo4j(memory_id)

        # 4. 删除旧的向量
        await self._remove_memory_from_milvus(memory_id)

        # 5. 重新写入（复用 ainsert 的逻辑，但使用已有 memory_id）
        doc = self.adapter.memory_to_document(merged)

        neo4j_task = asyncio.create_task(self._write_to_neo4j(memory_id, doc))
        milvus_task = asyncio.create_task(self._write_to_milvus(memory_id, doc))
        redis_task = asyncio.create_task(self._write_to_redis(memory_id, merged))

        results = await asyncio.gather(neo4j_task, milvus_task, redis_task, return_exceptions=True)
        layers = ["Neo4j", "Milvus", "Redis"]
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.warning(
                    "LightRAG aupdate 第 %d 层（%s）更新失败: %s，memory_id: %s",
                    i + 1, layers[i], result, memory_id,
                )

        logger.info("LightRAG aupdate 完成，memory_id: %s", memory_id)

    async def adelete(self, memory_id: str) -> None:
        """
        软删除记忆：将 status 标记为 "deleted" 而非物理删除

        操作：
          - Redis: 更新 status 字段为 "deleted"，保留原始数据用于审计
          - Neo4j: 移除记忆节点与其关联的 CONTAINS 边
          - Milvus: 通过 expr 删除对应向量记录

        Args:
            memory_id: 要删除的记忆 ID
        """
        if not memory_id:
            raise ValueError("adelete 的 memory_id 不能为空")

        logger.info("LightRAG adelete 开始（软删除），memory_id: %s", memory_id)

        # 1. 软删除 Redis（标记 deleted 状态）
        try:
            redis_key = self._memory_redis_key(memory_id)
            existing = await self.redis.get_json(redis_key)
            if existing and isinstance(existing, dict):
                existing["status"] = "deleted"
                existing["deleted_at"] = time.time()
                await self.redis.set_json(redis_key, existing)
                logger.info("LightRAG Redis 软删除完成，memory_id: %s", memory_id)
            else:
                logger.warning("LightRAG Redis 中未找到记忆 %s，无法软删除", memory_id)
        except Exception as e:
            logger.error("LightRAG Redis 软删除失败: %s，memory_id: %s", e, memory_id)

        # 2. 移除 Neo4j 中的记忆与实体连接
        try:
            await self._remove_memory_from_neo4j(memory_id)
        except Exception as e:
            logger.error("LightRAG Neo4j 删除关系失败: %s，memory_id: %s", e, memory_id)

        # 3. 移除 Milvus 中的向量
        try:
            await self._remove_memory_from_milvus(memory_id)
        except Exception as e:
            logger.error("LightRAG Milvus 删除向量失败: %s，memory_id: %s", e, memory_id)

        logger.info("LightRAG adelete 完成，memory_id: %s", memory_id)

    # ============================================================
    # 公开接口 —— 检索
    # ============================================================

    async def hybrid_search(self, query: str, top_k: int = 20) -> list[dict]:
        """
        混合检索：图谱搜索 + 向量搜索，合并去重后返回

        流程：
          1. 并行执行 graph_search 和 vector_search
          2. 合并两组 memory_id，去重
          3. 从 Redis 批量读取记忆原文
          4. 按得分排序返回（both > graph > vector）

        Args:
            query: 搜索查询
            top_k: 每路返回的候选数上限

        Returns:
            list[dict]: 搜索结果，每条包含 memory_id / title / content / score / source 等
        """
        if not query or not query.strip():
            logger.debug("hybrid_search 查询为空，返回空列表")
            return []

        logger.info("LightRAG hybrid_search 开始，query: %s，top_k: %d", query[:100], top_k)

        # 并行执行图谱搜索和向量搜索
        graph_task = asyncio.create_task(self._graph_search(query, top_k))
        vector_task = asyncio.create_task(self._vector_search(query, top_k))

        graph_results, vector_results = await asyncio.gather(
            graph_task, vector_task, return_exceptions=True
        )

        if isinstance(graph_results, Exception):
            logger.warning("hybrid_search 图谱搜索异常: %s，降级为纯向量搜索", graph_results)
            graph_results = []
        if isinstance(vector_results, Exception):
            logger.warning("hybrid_search 向量搜索异常: %s，降级为纯图谱搜索", vector_results)
            vector_results = []

        # 合并去重
        merged: dict[str, dict] = {}

        # 图谱结果
        for mid in graph_results:
            merged[mid] = {"memory_id": mid, "source": "graph", "score": 0.8}

        # 向量结果（带相似度分数）
        for item in vector_results:
            mid = item.get("memory_id", "")
            vec_score = item.get("score", 0.0)
            if mid in merged:
                # 同时出现在两路结果中
                merged[mid]["source"] = "both"
                merged[mid]["score"] = max(merged[mid]["score"], vec_score)
            else:
                merged[mid] = {"memory_id": mid, "source": "vector", "score": vec_score}

        memory_ids = list(merged.keys())

        if not memory_ids:
            logger.info("hybrid_search 无结果，query: %s", query[:100])
            return []

        # 从 Redis 批量读取记忆原文
        try:
            docs = await self._read_from_redis(memory_ids)
        except Exception as e:
            logger.error("hybrid_search 从 Redis 读取失败: %s", e)
            docs = []

        # 构建完整结果：合并 Redis 内容 + 搜索元信息
        doc_map: dict[str, dict] = {d.get("memory_id", ""): d for d in docs}

        final_results: list[dict] = []
        for mid, meta in merged.items():
            result: dict = {
                "memory_id": mid,
                "source": meta["source"],
                "score": meta["score"],
            }
            # 合并 Redis 中的完整记忆信息
            if mid in doc_map:
                full_doc = doc_map[mid]
                # 排除已删除的记忆
                if full_doc.get("status") == "deleted":
                    continue
                result["title"] = full_doc.get("title", "")
                result["summary"] = full_doc.get("summary", "")
                result["content"] = full_doc.get("content", "")
                result["type"] = full_doc.get("type", "")
                result["importance"] = full_doc.get("importance", 0.0)
                result["created_at"] = full_doc.get("created_at", "")
                result["metadata"] = full_doc.get("metadata", {})
            else:
                # 若 Redis 中无缓存，仅返回搜索元信息
                logger.debug("hybrid_search: memory_id %s 在 Redis 中无缓存", mid)
                result["title"] = ""
                result["summary"] = ""
                result["content"] = ""

            final_results.append(result)

        # 排序：source 优先级 both > graph > vector，同 source 按 score 降序
        source_order = {"both": 0, "graph": 1, "vector": 2}
        final_results.sort(key=lambda r: (source_order.get(r.get("source", "vector"), 99), -r.get("score", 0)))

        logger.info(
            "LightRAG hybrid_search 完成，query: %s，图谱: %d，向量: %d，合并: %d，最终: %d",
            query[:100],
            len(graph_results),
            len(vector_results),
            len(merged),
            len(final_results),
        )

        return final_results

    async def local_search(self, query: str, top_k: int = 20) -> list[dict]:
        """
        局部搜索（实体精确定位）：仅通过图谱查找与查询相关的实体及其关联记忆

        适用场景：精确查找某个具体概念/实体相关的记忆

        Args:
            query: 搜索查询
            top_k: 返回结果上限

        Returns:
            list[dict]: 搜索结果列表
        """
        if not query or not query.strip():
            return []

        logger.info("LightRAG local_search 开始，query: %s，top_k: %d", query[:100], top_k)

        try:
            memory_ids = await self._graph_search(query, top_k)
        except Exception as e:
            logger.error("LightRAG local_search 图谱搜索失败: %s", e)
            return []

        if not memory_ids:
            logger.info("LightRAG local_search 无图谱结果，query: %s", query[:100])
            return []

        # 从 Redis 读取记忆全文
        try:
            docs = await self._read_from_redis(memory_ids)
        except Exception as e:
            logger.error("LightRAG local_search 从 Redis 读取失败: %s", e)
            return []

        results: list[dict] = []
        for doc in docs:
            if doc.get("status") == "deleted":
                continue
            doc["source"] = "graph"
            doc["score"] = 0.9  # 图谱精确匹配给较高基础分
            results.append(doc)

        logger.info("LightRAG local_search 完成，返回 %d 条结果", len(results))
        return results

    async def global_search(self, query: str, top_k: int = 20) -> list[dict]:
        """
        全局搜索（宏观主题）：仅通过向量相似度搜索

        适用场景：语义相关性查询、宏观主题探索

        Args:
            query: 搜索查询
            top_k: 返回结果上限

        Returns:
            list[dict]: 搜索结果列表
        """
        if not query or not query.strip():
            return []

        logger.info("LightRAG global_search 开始，query: %s，top_k: %d", query[:100], top_k)

        try:
            vector_results = await self._vector_search(query, top_k)
        except Exception as e:
            logger.error("LightRAG global_search 向量搜索失败: %s", e)
            return []

        if not vector_results:
            logger.info("LightRAG global_search 无向量结果，query: %s", query[:100])
            return []

        # 提取 memory_id 列表
        memory_ids = [item["memory_id"] for item in vector_results if item.get("memory_id")]
        score_map = {item["memory_id"]: item.get("score", 0.0) for item in vector_results}

        # 从 Redis 读取记忆全文
        try:
            docs = await self._read_from_redis(memory_ids)
        except Exception as e:
            logger.error("LightRAG global_search 从 Redis 读取失败: %s", e)
            return []

        results: list[dict] = []
        for doc in docs:
            if doc.get("status") == "deleted":
                continue
            mid = doc.get("memory_id", "")
            doc["source"] = "vector"
            doc["score"] = score_map.get(mid, 0.0)
            results.append(doc)

        # 按得分降序排列
        results.sort(key=lambda r: r.get("score", 0), reverse=True)

        logger.info("LightRAG global_search 完成，返回 %d 条结果", len(results))
        return results

    # ============================================================
    # 公开接口 —— 批量写入
    # ============================================================

    async def batch_insert(self, memories: list[dict]) -> list[str]:
        """
        批量插入多条记忆

        每条记忆独立写入三层存储，各条之间相互独立（单条失败不影响其他）。

        Args:
            memories: 记忆字典列表

        Returns:
            list[str]: 所有成功写入的 memory_id 列表
        """
        if not memories:
            logger.debug("batch_insert 输入为空列表，跳过")
            return []

        logger.info("LightRAG batch_insert 开始，共 %d 条", len(memories))

        # 逐条并行插入
        tasks = [asyncio.create_task(self.ainsert(m)) for m in memories]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        memory_ids: list[str] = []
        failed_count = 0

        for i, result in enumerate(results):
            if isinstance(result, Exception):
                failed_count += 1
                logger.error("batch_insert 第 %d 条插入失败: %s", i + 1, result)
            elif result:
                memory_ids.append(result)

        logger.info(
            "LightRAG batch_insert 完成，成功: %d，失败: %d，总数: %d",
            len(memory_ids),
            failed_count,
            len(memories),
        )

        return memory_ids

    # ============================================================
    # 内部方法 —— LLM 调用
    # ============================================================

    async def _call_llm_extract_entities(self, text: str) -> dict:
        """
        调用 LLM 从文本中抽取实体和关系

        Args:
            text: 需要抽取实体的文本内容

        Returns:
            dict: 含 entities 和 relations 的字典；LLM 调用失败时返回空结果

        降级策略：LLM 不可用时返回 {"entities": [], "relations": []}，不抛异常
        """
        if not text or not text.strip():
            logger.debug("实体抽取：输入文本为空，跳过 LLM 调用")
            return {"entities": [], "relations": []}

        # 限制输入长度，避免超出模型上下文窗口
        max_input_chars = 8000
        if len(text) > max_input_chars:
            text = text[:max_input_chars]
            logger.debug("实体抽取：输入文本过长，截断至 %d 字符", max_input_chars)

        model = self.llm_config.tasks.summarize.model

        try:
            response = await self.llm_client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": ENTITY_EXTRACTION_SYSTEM_PROMPT},
                    {"role": "user", "content": text},
                ],
                max_tokens=self.llm_config.tasks.summarize.max_tokens,
                temperature=0.1,  # 低温度确保输出结构化
                response_format={"type": "json_object"},
            )

            content = response.choices[0].message.content
            if content is None:
                logger.warning("实体抽取：LLM 返回内容为空")
                return {"entities": [], "relations": []}

            result = json.loads(content)
            logger.info(
                "实体抽取完成，文本长度: %d，实体数: %d，关系数: %d",
                len(text),
                len(result.get("entities", [])),
                len(result.get("relations", [])),
            )
            return result

        except json.JSONDecodeError as e:
            logger.error("实体抽取：LLM 返回的 JSON 解析失败: %s，原始内容: %s...", e, content[:200])
            return {"entities": [], "relations": []}
        except Exception as e:
            logger.error("实体抽取 LLM 调用异常: %s", e)
            return {"entities": [], "relations": []}

    async def _call_llm_embedding(self, text: str) -> list[float] | None:
        """
        调用 LLM Embedding API 将文本向量化

        Args:
            text: 需要向量化的文本

        Returns:
            list[float] | None: 向量列表；LLM 不可用时返回 None

        降级策略：embedding 失败时返回 None，由上层跳过向量写入
        """
        if not text or not text.strip():
            logger.debug("Embedding：输入文本为空，跳过调用")
            return None

        # 截断超长文本（embedding 模型通常有 token 限制）
        max_chars = 4000
        if len(text) > max_chars:
            text = text[:max_chars]
            logger.debug("Embedding：输入文本过长，截断至 %d 字符", max_chars)

        try:
            response = await self.llm_client.embeddings.create(
                model=self.embedding_model,
                input=text,
            )
            embedding = response.data[0].embedding
            logger.debug("Embedding 完成，维度: %d，文本长度: %d", len(embedding), len(text))
            return embedding

        except Exception as e:
            logger.warning("Embedding 调用失败（模型: %s）: %s，将跳过向量写入", self.embedding_model, e)
            return None

    # ============================================================
    # 内部方法 —— Neo4j 图谱写入 / 删除 / 搜索
    # ============================================================

    async def _write_to_neo4j(self, memory_id: str, doc: LightRAGDocument) -> None:
        """
        将记忆的实体和关系写入 Neo4j 图谱

        流程：
          1. 调 LLM 从文档内容中抽取实体 + 关系
          2. 创建 MemoryNode 节点（代表该记忆）
          3. 为每个实体创建 MERGE MemoryEntity 节点
          4. 创建 MemoryNode → MemoryEntity 的 CONTAINS 边
          5. 创建 Entity → Entity 的 RELATES_TO 边

        LLM 抽取失败时仅跳过图谱写入（不抛异常）。

        Args:
            memory_id: 记忆标识
            doc: LightRAGDocument 格式的文档
        """
        # 1. 抽取实体关系
        extraction = await self._call_llm_extract_entities(doc["content"])
        entities = extraction.get("entities", [])
        relations = extraction.get("relations", [])

        if not entities:
            logger.debug("图谱写入：未抽取到实体，跳过 Neo4j 写入，memory_id: %s", memory_id)
            return

        # 2. 生成带租户前缀的标签名
        entity_label = self.neo4j._label(LABEL_MEMORY_ENTITY)
        memory_label = self.neo4j._label(LABEL_MEMORY_NODE)

        try:
            # 2a. 创建记忆节点
            create_memory_cypher = (
                f"MERGE (m:{memory_label} {{memory_id: $memory_id}}) "
                "SET m.title = $title, "
                "    m.tenant_id = $tenant_id, "
                "    m.created_at = $created_at"
            )
            await self.neo4j.run_write(
                create_memory_cypher,
                {
                    "memory_id": memory_id,
                    "title": doc.get("title", ""),
                    "tenant_id": self.tenant_id,
                    "created_at": doc.get("metadata", {}).get("created_at", time.time()),
                },
            )

            # 2b. 逐个创建实体节点 + CONTAINS 关系
            for entity in entities:
                entity_name = (entity.get("name") or "").strip()
                entity_type = (entity.get("type") or "").strip()
                attrs = entity.get("attributes", {}) or {}

                if not entity_name:
                    continue

                # MERGE 实体节点（通过 name + tenant_id 唯一定位）
                create_entity_cypher = (
                    f"MERGE (e:{entity_label} {{name: $name}}) "
                    "SET e.type = $type, "
                    "    e.tenant_id = $tenant_id "
                    "SET e += $attributes"
                )
                await self.neo4j.run_write(
                    create_entity_cypher,
                    {
                        "name": entity_name,
                        "type": entity_type,
                        "tenant_id": self.tenant_id,
                        "attributes": attrs,
                    },
                )

                # 创建 MemoryNode → Entity 的 CONTAINS 关系
                link_cypher = (
                    f"MATCH (m:{memory_label} {{memory_id: $memory_id}}) "
                    f"MATCH (e:{entity_label} {{name: $entity_name, tenant_id: $tenant_id}}) "
                    "MERGE (m)-[:CONTAINS]->(e)"
                )
                await self.neo4j.run_write(
                    link_cypher,
                    {
                        "memory_id": memory_id,
                        "entity_name": entity_name,
                        "tenant_id": self.tenant_id,
                    },
                )

            # 2c. 创建实体间的关系
            for rel in relations:
                subject = (rel.get("subject") or "").strip()
                predicate = (rel.get("predicate") or "").strip()
                obj = (rel.get("object") or "").strip()

                if not subject or not obj or not predicate:
                    continue

                relate_cypher = (
                    f"MATCH (s:{entity_label} {{name: $subject, tenant_id: $tenant_id}}) "
                    f"MATCH (o:{entity_label} {{name: $object, tenant_id: $tenant_id}}) "
                    "MERGE (s)-[r:RELATES_TO {predicate: $predicate}]->(o)"
                )
                await self.neo4j.run_write(
                    relate_cypher,
                    {
                        "subject": subject,
                        "predicate": predicate,
                        "object": obj,
                        "tenant_id": self.tenant_id,
                    },
                )

            logger.info(
                "图谱写入完成，memory_id: %s，实体: %d，关系: %d",
                memory_id,
                len(entities),
                len(relations),
            )

        except Exception as e:
            logger.error("图谱写入失败: %s，memory_id: %s", e, memory_id)
            # 不抛异常，降级运行

    async def _remove_memory_from_neo4j(self, memory_id: str) -> None:
        """
        从 Neo4j 中移除记忆节点及其与实体的连接关系

        注意：实体节点本身不删除（可能被其他记忆共享），只删除 MemoryNode 和 CONTAINS 边

        Args:
            memory_id: 记忆标识
        """
        memory_label = self.neo4j._label(LABEL_MEMORY_NODE)

        try:
            delete_cypher = (
                f"MATCH (m:{memory_label} {{memory_id: $memory_id}}) "
                "DETACH DELETE m"
            )
            await self.neo4j.run_write(delete_cypher, {"memory_id": memory_id})
            logger.debug("图谱移除记忆节点完成，memory_id: %s", memory_id)
        except Exception as e:
            logger.error("图谱移除记忆节点失败: %s，memory_id: %s", e, memory_id)
            # 不抛异常

    async def _graph_search(self, query: str, limit: int = 20) -> list[str]:
        """
        在图谱中按实体名称查找相关记忆

        搜索策略：
          1. 按 query 关键词匹配实体名称（模糊匹配）
          2. 沿 CONTAINS 边反向找到包含该实体的记忆节点
          3. 返回去重后的 memory_id 列表

        Args:
            query: 搜索关键词
            limit: 返回上限

        Returns:
            list[str]: 匹配的 memory_id 列表
        """
        entity_label = self.neo4j._label(LABEL_MEMORY_ENTITY)
        memory_label = self.neo4j._label(LABEL_MEMORY_NODE)

        # 将用户查询拆分为关键词，用于实体名匹配
        keywords = self._tokenize_query(query)
        if not keywords:
            return []

        try:
            results: set[str] = set()

            for kw in keywords[:5]:  # 最多用 5 个关键词搜索，避免图谱查询过重
                search_cypher = (
                    f"MATCH (e:{entity_label}) "
                    "WHERE e.name CONTAINS $keyword "
                    f"MATCH (m:{memory_label})-[:CONTAINS]->(e) "
                    "WHERE m.tenant_id = $tenant_id "
                    "AND m.memory_id IS NOT NULL "
                    "RETURN DISTINCT m.memory_id AS memory_id "
                    "LIMIT $limit"
                )
                records = await self.neo4j.run_query(
                    search_cypher,
                    {
                        "keyword": kw,
                        "tenant_id": self.tenant_id,
                        "limit": limit,
                    },
                )
                for r in records:
                    mid = r.get("memory_id")
                    if mid:
                        results.add(mid)

            logger.info(
                "图谱搜索完成，query: %s，关键词: %s，找到 %d 个 memory_id",
                query[:100],
                keywords[:5],
                len(results),
            )
            return list(results)[:limit]

        except Exception as e:
            logger.error("图谱搜索失败: %s，query: %s", e, query[:100])
            raise

    # ============================================================
    # 内部方法 —— Milvus 向量写入 / 删除 / 搜索
    # ============================================================

    async def _write_to_milvus(self, memory_id: str, doc: LightRAGDocument) -> None:
        """
        将记忆的向量表示写入 Milvus

        流程：
          1. 调 LLM embedding 将 title + summary 向量化
          2. 写入 Milvus Collection（Collection 名已含租户前缀）

        embedding 失败时仅跳过向量写入（不抛异常）。

        Args:
            memory_id: 记忆标识
            doc: LightRAGDocument 格式的文档
        """
        # 构建用于 embedding 的文本（标题 + 摘要，避免全文过长）
        embed_text = f"{doc.get('title', '')}\n{doc.get('content', '')}"[:4000]

        embedding = await self._call_llm_embedding(embed_text)
        if embedding is None:
            logger.info("向量写入跳过：embedding 不可用，memory_id: %s", memory_id)
            return

        # 创建 Collection（如不存在则自动创建）
        collection_name = self.milvus._collection_name(MILVUS_COLLECTION_BASE)

        try:
            # Milvus 客户端是同步的，用 run_in_executor 桥接到异步上下文
            loop = asyncio.get_event_loop()

            # 确保 Collection 存在
            if not self.milvus.has_collection(MILVUS_COLLECTION_BASE):
                await loop.run_in_executor(
                    None,
                    lambda: self.milvus.create_collection(
                        collection_name=MILVUS_COLLECTION_BASE,
                        dim=len(embedding),
                        description=f"Memory vectors for tenant: {self.tenant_id}",
                    ),
                )

            # 准备元数据
            metadata_dict = {
                "title": doc.get("title", ""),
                "type": doc.get("metadata", {}).get("type", ""),
                "importance": doc.get("metadata", {}).get("importance", 0.0),
            }

            # 写入向量
            await loop.run_in_executor(
                None,
                lambda: self.milvus.insert(
                    collection_name=MILVUS_COLLECTION_BASE,
                    vectors=[embedding],
                    memory_ids=[memory_id],
                    tenant_id=self.tenant_id,
                    metadata_list=[metadata_dict],
                ),
            )

            logger.info("向量写入完成，memory_id: %s，维度: %d", memory_id, len(embedding))

        except Exception as e:
            logger.error("向量写入失败: %s，memory_id: %s", e, memory_id)
            # 不抛异常，降级运行

    async def _remove_memory_from_milvus(self, memory_id: str) -> None:
        """
        从 Milvus 中删除指定记忆的向量

        使用 delete_by_expr 按 memory_id 精确删除。

        Args:
            memory_id: 记忆标识
        """
        collection_name = self.milvus._collection_name(MILVUS_COLLECTION_BASE)

        try:
            if not self.milvus.has_collection(MILVUS_COLLECTION_BASE):
                logger.debug("Milvus Collection 不存在，跳过删除向量，memory_id: %s", memory_id)
                return

            loop = asyncio.get_event_loop()

            # 获取 Collection 对象
            collection = self.milvus.get_collection(MILVUS_COLLECTION_BASE)
            if collection is None:
                logger.warning("无法获取 Milvus Collection，跳过删除，memory_id: %s", memory_id)
                return

            # 按 memory_id 删除
            expr = f'memory_id == "{memory_id}"'
            await loop.run_in_executor(
                None,
                lambda: collection.delete(expr),
            )

            logger.debug("Milvus 向量删除完成，memory_id: %s", memory_id)

        except Exception as e:
            logger.error("Milvus 向量删除失败: %s，memory_id: %s", e, memory_id)
            # 不抛异常

    async def _vector_search(self, query: str, limit: int = 20) -> list[dict]:
        """
        在 Milvus 中按语义相似度搜索

        Args:
            query: 搜索查询
            limit: 返回结果上限

        Returns:
            list[dict]: 搜索结果列表，每项含 {memory_id, score}
        """
        # 先将 query 向量化
        embedding = await self._call_llm_embedding(query)
        if embedding is None:
            logger.warning("向量搜索跳过：embedding 不可用，query: %s", query[:100])
            return []

        collection_name = self.milvus._collection_name(MILVUS_COLLECTION_BASE)

        try:
            if not self.milvus.has_collection(MILVUS_COLLECTION_BASE):
                logger.debug("Milvus Collection 不存在，query: %s", query[:100])
                return []

            loop = asyncio.get_event_loop()

            # 构建租户过滤表达式
            expr = f'tenant_id == "{self.tenant_id}"'

            # Milvus 搜索（同步，通过 executor 桥接）
            hits = await loop.run_in_executor(
                None,
                lambda: self.milvus.search(
                    collection_name=MILVUS_COLLECTION_BASE,
                    query_vector=embedding,
                    top_k=limit,
                    expr=expr,
                    output_fields=["memory_id", "metadata"],
                ),
            )

            results: list[dict] = []
            for hit in hits:
                entity = hit.get("entity", {})
                memory_id = entity.get("memory_id", "")
                distance = hit.get("distance", 0.0)

                if memory_id:
                    results.append({
                        "memory_id": memory_id,
                        "score": float(distance),  # COSINE 距离 = 相似度
                        "metadata": entity.get("metadata", {}),
                    })

            logger.info(
                "向量搜索完成，query: %s，返回 %d 条结果",
                query[:100],
                len(results),
            )
            return results

        except Exception as e:
            logger.error("向量搜索失败: %s，query: %s", e, query[:100])
            raise

    # ============================================================
    # 内部方法 —— Redis 读写
    # ============================================================

    async def _write_to_redis(self, memory_id: str, memory: dict) -> None:
        """
        将完整记忆 JSON 写入 Redis 缓存

        使用 set_json 自动序列化，Key 格式为 {tenant_id}:memory:{memory_id}。

        Args:
            memory_id: 记忆标识
            memory: 完整记忆字典
        """
        try:
            redis_key = self._memory_redis_key(memory_id)
            # 确保 status 字段存在
            if "status" not in memory:
                memory["status"] = "active"
            if "updated_at" not in memory:
                memory["updated_at"] = time.time()

            await self.redis.set_json(redis_key, memory, ttl=None)  # 永不过期，由过期策略模块控制
            logger.debug("Redis 写入完成，memory_id: %s", memory_id)

        except Exception as e:
            logger.error("Redis 写入失败: %s，memory_id: %s", e, memory_id)
            # 不抛异常，降级运行

    async def _read_from_redis(self, memory_ids: list[str]) -> list[dict]:
        """
        从 Redis 批量读取记忆原文

        使用 mget 批量获取，自动反序列化 JSON。

        Args:
            memory_ids: 要读取的记忆 ID 列表

        Returns:
            list[dict]: 记忆字典列表（不含已删除状态的和读取失败的）
        """
        if not memory_ids:
            return []

        try:
            # 构建 Redis Key 列表
            redis_keys = [self._memory_redis_key(mid) for mid in memory_ids]
            raw_values = await self.redis.mget(*redis_keys)

            results: list[dict] = []
            for mid, raw in zip(memory_ids, raw_values):
                if raw is None:
                    logger.debug("Redis 中未找到记忆 %s", mid)
                    continue

                try:
                    doc = json.loads(raw) if isinstance(raw, str) else raw
                    if isinstance(doc, dict):
                        doc["memory_id"] = mid  # 确保 memory_id 字段存在
                        results.append(doc)
                except json.JSONDecodeError as e:
                    logger.warning("Redis 反序列化失败，memory_id: %s: %s", mid, e)
                    continue

            logger.debug("Redis 批量读取完成，请求: %d，命中: %d", len(memory_ids), len(results))
            return results

        except Exception as e:
            logger.error("Redis 批量读取失败: %s", e)
            raise

    def _memory_redis_key(self, memory_id: str) -> str:
        """
        生成记忆的 Redis Key

        格式：{tenant_id}:memory:{memory_id}
        RedisClient 的 _key 方法会自动加 tenant 前缀。

        Args:
            memory_id: 记忆标识

        Returns:
            str: 带租户前缀的完整 Redis Key
        """
        return self.redis._make_key("memory", memory_id)

    # ============================================================
    # 工具方法
    # ============================================================

    @staticmethod
    def _generate_memory_id() -> str:
        """
        生成唯一的 memory_id

        格式：mem_{timestamp}_{uuid8}

        Returns:
            str: 生成的 memory_id
        """
        ts = int(time.time() * 1000)
        short_uuid = uuid.uuid4().hex[:8]
        return f"mem_{ts}_{short_uuid}"

    @staticmethod
    def _tokenize_query(query: str) -> list[str]:
        """
        将用户查询拆分为有意义的关键词列表

        用于图谱实体名称匹配。

        Args:
            query: 用户查询字符串

        Returns:
            list[str]: 关键词列表，过滤掉过短的词（1 字符）
        """
        if not query or not query.strip():
            return []

        # 简单按空格切分，过滤单字词和纯标点
        tokens = query.strip().split()
        keywords = [t for t in tokens if len(t) > 1]
        # 如果没有多字词，保留单字词
        if not keywords:
            keywords = [t for t in tokens if t]

        return keywords
