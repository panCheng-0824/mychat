"""
Milvus 向量数据库客户端

使用 pymilvus 库，封装连接管理、Collection 创建/检查以及租户隔离能力。

租户隔离策略：
  - 通过 Milvus Partition Key 按 tenant_id 隔离数据
  - 或为每个租户创建独立 Collection（通过 collection_name 前缀区分）
"""

from __future__ import annotations

import logging
import time
from typing import Any

from pymilvus import (
    connections,
    Collection,
    CollectionSchema,
    FieldSchema,
    DataType,
    utility,
    MilvusException,
)

logger = logging.getLogger(__name__)

# 默认向量维度（与 embedding 模型对应）
DEFAULT_DIM = 1536


class MilvusClient:
    """
    Milvus 向量数据库客户端

    封装 pymilvus 连接与 Collection 管理，支持租户隔离。

    Attributes:
        host: Milvus 服务地址
        port: Milvus 服务端口
        alias: 连接别名（用于 pymilvus connections）
        tenant_id: 当前租户标识
        _connected: 是否已建立连接
    """

    def __init__(
        self,
        host: str = "localhost",
        port: str = "19530",
        user: str = "",
        password: str = "",
        tenant_id: str = "",
        alias: str = "default",
    ) -> None:
        """
        初始化 Milvus 客户端

        Args:
            host: Milvus 服务地址
            port: Milvus 服务端口
            user: 用户名（可选，开启认证时需提供）
            password: 密码（可选，不得硬编码，由配置传入）
            tenant_id: 租户标识，用于 Collection 名称前缀隔离
            alias: pymilvus 连接别名
        """
        if not host:
            raise ValueError("Milvus host 不能为空")
        if not port:
            raise ValueError("Milvus port 不能为空")

        self.host: str = host
        self.port: str = port
        self.user: str = user
        self.password: str = password
        self.tenant_id: str = tenant_id
        self.alias: str = alias
        self._connected: bool = False

        logger.info(
            "MilvusClient 已创建，地址: %s:%s，租户: %s",
            host, port,
            tenant_id or "(无)",
        )

    # ---------- 连接管理 ----------

    def connect(self) -> None:
        """
        建立 Milvus 连接

        Raises:
            MilvusException: 连接失败时抛出
        """
        if self._connected:
            logger.warning("Milvus 连接已存在（别名: %s），跳过重复连接", self.alias)
            return

        try:
            conn_kwargs: dict[str, Any] = {
                "alias": self.alias,
                "host": self.host,
                "port": self.port,
            }
            if self.user and self.password:
                conn_kwargs["user"] = self.user
                conn_kwargs["password"] = self.password

            connections.connect(**conn_kwargs)
            self._connected = True

            # 验证连接：获取服务端版本
            version = utility.get_server_version(using=self.alias)
            logger.info("Milvus 连接已建立，服务端版本: %s", version)
        except MilvusException as e:
            logger.error("Milvus 连接建立失败: %s", e)
            self._connected = False
            raise
        except Exception as e:
            logger.error("Milvus 连接未知错误: %s", e)
            self._connected = False
            raise

    def disconnect(self) -> None:
        """断开 Milvus 连接"""
        if self._connected:
            try:
                connections.disconnect(alias=self.alias)
                logger.info("Milvus 连接已断开（别名: %s）", self.alias)
            except Exception as e:
                logger.error("Milvus 断开连接时发生异常: %s", e)
            finally:
                self._connected = False

    def close(self) -> None:
        """关闭连接（disconnect 的别名，保持与其他客户端接口一致）"""
        self.disconnect()

    @property
    def is_connected(self) -> bool:
        """检查是否已建立连接"""
        return self._connected

    # ---------- Collection 管理 ----------

    def _collection_name(self, base_name: str) -> str:
        """
        生成带租户前缀的 Collection 名称

        Args:
            base_name: 基础 Collection 名称，如 "memories"

        Returns:
            str: 带租户前缀的 Collection 名，如 "tenant_alpha_memories"
        """
        if self.tenant_id:
            return f"{self.tenant_id}_{base_name}"
        return base_name

    def create_collection(
        self,
        collection_name: str,
        dim: int = DEFAULT_DIM,
        description: str = "",
        metric_type: str = "COSINE",
    ) -> Collection:
        """
        创建 Milvus Collection

        默认 Schema：
          - id: int64 主键，自动生成
          - vector: float_vector(dim) 向量字段
          - tenant_id: varchar 租户标识字段（作为 Partition Key）
          - metadata: JSON 格式的元数据

        Args:
            collection_name: Collection 名称（不含租户前缀，自动拼接）
            dim: 向量维度，默认 1536
            description: Collection 描述信息
            metric_type: 距离度量类型（COSINE / IP / L2）

        Returns:
            Collection: 创建的 Collection 对象

        Raises:
            MilvusException: 创建失败时抛出
        """
        if not self._connected:
            raise RuntimeError("Milvus 未连接，请先调用 connect()")

        full_name = self._collection_name(collection_name)

        # 检查是否已存在
        if utility.has_collection(full_name, using=self.alias):
            logger.info("Milvus Collection '%s' 已存在，跳过创建", full_name)
            return Collection(full_name, using=self.alias)

        try:
            fields = [
                FieldSchema(name="id", dtype=DataType.INT64, is_primary=True, auto_id=True),
                FieldSchema(name="tenant_id", dtype=DataType.VARCHAR, max_length=64, is_partition_key=True),
                FieldSchema(name="vector", dtype=DataType.FLOAT_VECTOR, dim=dim),
                FieldSchema(name="memory_id", dtype=DataType.VARCHAR, max_length=128),
                FieldSchema(name="metadata", dtype=DataType.JSON),
            ]
            schema = CollectionSchema(
                fields=fields,
                description=description or f"Memory vectors for {full_name}",
            )
            collection = Collection(
                name=full_name,
                schema=schema,
                using=self.alias,
                consistency_level="Strong",
            )

            # 创建 IVF_FLAT 索引（默认索引类型）
            index_params: dict[str, Any] = {
                "metric_type": metric_type,
                "index_type": "IVF_FLAT",
                "params": {"nlist": 128},
            }
            collection.create_index(
                field_name="vector",
                index_params=index_params,
            )
            logger.info(
                "Milvus Collection '%s' 创建成功，向量维度: %d，度量类型: %s",
                full_name, dim, metric_type,
            )

            # 加载到内存
            collection.load()
            logger.info("Milvus Collection '%s' 已加载到内存", full_name)

            return collection
        except MilvusException as e:
            logger.error("Milvus Collection '%s' 创建失败: %s", full_name, e)
            raise

    def get_collection(self, collection_name: str) -> Collection | None:
        """
        获取现有 Collection

        Args:
            collection_name: Collection 名称（不含租户前缀）

        Returns:
            Collection | None: Collection 对象，不存在时返回 None
        """
        if not self._connected:
            raise RuntimeError("Milvus 未连接，请先调用 connect()")

        full_name = self._collection_name(collection_name)

        if utility.has_collection(full_name, using=self.alias):
            collection = Collection(full_name, using=self.alias)
            collection.load()
            return collection

        logger.warning("Milvus Collection '%s' 不存在", full_name)
        return None

    def has_collection(self, collection_name: str) -> bool:
        """
        检查 Collection 是否存在

        Args:
            collection_name: Collection 名称（不含租户前缀）

        Returns:
            bool: 是否存在
        """
        if not self._connected:
            raise RuntimeError("Milvus 未连接，请先调用 connect()")

        full_name = self._collection_name(collection_name)
        return utility.has_collection(full_name, using=self.alias)

    def drop_collection(self, collection_name: str) -> None:
        """
        删除 Collection

        Args:
            collection_name: Collection 名称（不含租户前缀）
        """
        if not self._connected:
            raise RuntimeError("Milvus 未连接，请先调用 connect()")

        full_name = self._collection_name(collection_name)

        if utility.has_collection(full_name, using=self.alias):
            utility.drop_collection(full_name, using=self.alias)
            logger.info("Milvus Collection '%s' 已删除", full_name)
        else:
            logger.warning("Milvus Collection '%s' 不存在，无需删除", full_name)

    def list_collections(self) -> list[str]:
        """
        列出所有 Collection

        Returns:
            list[str]: Collection 名称列表
        """
        if not self._connected:
            raise RuntimeError("Milvus 未连接，请先调用 connect()")

        return utility.list_collections(using=self.alias)

    # ---------- 向量操作 ----------

    def insert(
        self,
        collection_name: str,
        vectors: list[list[float]],
        memory_ids: list[str],
        tenant_id: str = "",
        metadata_list: list[dict] | None = None,
    ) -> list[int]:
        """
        插入向量数据

        Args:
            collection_name: Collection 名称（不含租户前缀）
            vectors: 向量列表
            memory_ids: 对应的 memory_id 列表
            tenant_id: 租户标识（不传则使用客户端初始化时的 tenant_id）
            metadata_list: 元数据列表（可选）

        Returns:
            list[int]: 插入的主键 id 列表

        Raises:
            RuntimeError: 插入失败时抛出
        """
        if not self._connected:
            raise RuntimeError("Milvus 未连接，请先调用 connect()")

        full_name = self._collection_name(collection_name)
        collection = Collection(full_name, using=self.alias)

        effective_tenant = tenant_id or self.tenant_id
        n = len(vectors)

        if metadata_list is None:
            metadata_list = [{}] * n

        data: list[list[Any]] = [
            [effective_tenant] * n,        # tenant_id
            vectors,                        # vector
            memory_ids,                     # memory_id
            metadata_list,                  # metadata
        ]

        try:
            insert_result = collection.insert(data)
            collection.flush()
            logger.info(
                "Milvus 插入 %d 条向量到 Collection '%s'，主键: %s",
                n, full_name, insert_result.primary_keys,
            )
            return insert_result.primary_keys
        except MilvusException as e:
            logger.error("Milvus 插入向量失败: %s", e)
            raise

    def search(
        self,
        collection_name: str,
        query_vector: list[float],
        top_k: int = 10,
        expr: str | None = None,
        output_fields: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """
        向量相似度搜索

        Args:
            collection_name: Collection 名称（不含租户前缀）
            query_vector: 查询向量
            top_k: 返回最相似的 top_k 条结果
            expr: 过滤表达式（如 'memory_id == "xxx"'）
            output_fields: 返回的额外字段列表

        Returns:
            list[dict]: 搜索结果，每条包含 id / distance / entity 字段
        """
        if not self._connected:
            raise RuntimeError("Milvus 未连接，请先调用 connect()")

        full_name = self._collection_name(collection_name)
        collection = Collection(full_name, using=self.alias)

        search_params: dict[str, Any] = {
            "metric_type": "COSINE",
            "params": {"nprobe": 16},
        }

        if output_fields is None:
            output_fields = ["memory_id", "tenant_id"]

        try:
            results = collection.search(
                data=[query_vector],
                anns_field="vector",
                param=search_params,
                limit=top_k,
                expr=expr,
                output_fields=output_fields,
            )
            # 将 pymilvus 结果转为字典列表
            hits: list[dict[str, Any]] = []
            if results and len(results) > 0:
                for hit in results[0]:
                    hits.append({
                        "id": hit.id,
                        "distance": hit.distance,
                        "entity": hit.entity.to_dict(),
                    })
            logger.debug("Milvus 搜索完成，Collection: %s，返回 %d 条结果", full_name, len(hits))
            return hits
        except MilvusException as e:
            logger.error("Milvus 向量搜索失败: %s", e)
            raise
