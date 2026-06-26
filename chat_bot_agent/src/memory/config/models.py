"""
Memory Agent Platform 配置数据模型

基于 Pydantic v2 的完整配置模型定义，覆盖租户、存储、LLM、摄入、检索、
排序、合并、过期、注入、GrepRAG 等所有配置域。所有字段均提供合理的 Field 默认值，
确保不传任何参数也能正常构建出可用的配置实例。

配置结构对应 YAML 拓扑：
  tenant:
    id / name
  storage:     neo4j / milvus / redis / sqlite
  llm:         provider + fallback + tasks (6 个任务模型)
  ingest:      滑动窗口参数 + 合并策略
  search:      召回数
  rerank:      排序参数 + 权重
  merge:       合并阈值
  expiry:      TTL + 衰减 + 清理间隔
  injection:   注入预算 + 优先级权重
  greprag:     LLM 频道开关
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


# ============================================================
# 子域模型 —— LLM 任务配置
# ============================================================


class LLMTaskConfig(BaseModel):
    """
    单个 LLM 任务的模型选择与参数配置。

    每个 Memory 任务（摘要、合并判断、重排序等）可独立配置所用模型
    及推理参数，实现成本与精度的精细化控制。
    """

    model: str = Field(
        default="claude-haiku-4-5",
        description="任务使用的模型名称，支持 Anthropic / 兼容协议模型",
    )
    max_tokens: int = Field(
        default=1024,
        ge=1,
        description="该任务单次调用的最大输出 token 数",
    )
    temperature: float | None = Field(
        default=None,
        ge=0.0,
        le=2.0,
        description="模型温度参数；None 表示使用模型默认值",
    )


class LLMTasksConfig(BaseModel):
    """
    六项 Memory 核心任务的 LLM 配置集合。

    每个字段对应一种 Memory 操作，可从全局 LLM 提供方继承，
    也可单独覆盖模型与 max_tokens。
    """

    summarize: LLMTaskConfig = Field(
        default_factory=lambda: LLMTaskConfig(model="claude-haiku-4-5", max_tokens=2048),
        description="对话摘要任务：将长对话压缩为结构化摘要",
    )
    merge_judge: LLMTaskConfig = Field(
        default_factory=lambda: LLMTaskConfig(model="claude-sonnet-4-6", max_tokens=4096),
        description="合并判断任务：判断新旧记忆是否可合并",
    )
    rerank: LLMTaskConfig = Field(
        default_factory=lambda: LLMTaskConfig(model="claude-sonnet-4-6", max_tokens=4096),
        description="重排序任务：用 LLM 精细校准记忆相关性排序",
    )
    inject_select: LLMTaskConfig = Field(
        default_factory=lambda: LLMTaskConfig(model="claude-haiku-4-5", max_tokens=1024),
        description="注入选择任务：从候选记忆中挑选最相关条目",
    )
    expiry_review: LLMTaskConfig = Field(
        default_factory=lambda: LLMTaskConfig(model="claude-haiku-4-5", max_tokens=2048),
        description="过期审查任务：审查过期记忆是否需要保留",
    )
    sanitize: LLMTaskConfig = Field(
        default_factory=lambda: LLMTaskConfig(model="claude-haiku-4-5", max_tokens=512),
        description="脱敏清洗任务：检测并移除记忆中的敏感信息",
    )


# ============================================================
# 子域模型 —— LLM 提供商配置
# ============================================================


class LLMConfig(BaseModel):
    """
    LLM 提供商全局配置。

    支持主提供商 + 降级提供商双通道，当主提供商不可用时自动切换。
    tasks 字段定义各任务的具体模型参数。
    """

    provider: str = Field(
        default="anthropic",
        description="主 LLM 提供商名称（anthropic / openai / deepseek 等）",
    )
    api_key: str = Field(
        default="",
        description="主 LLM API 密钥；留空则从环境变量 LLM_API_KEY 自动注入",
    )
    base_url: str = Field(
        default="http://127.0.0.1:15721",
        description="主 LLM API 基础 URL",
    )
    fallback_provider: str = Field(
        default="deepseek",
        description="降级 LLM 提供商名称，主提供商不可用时使用",
    )
    fallback_api_key: str = Field(
        default="",
        description="降级 LLM API 密钥；留空则从环境变量 FALLBACK_API_KEY 自动注入",
    )
    fallback_base_url: str = Field(
        default="https://api.deepseek.com/anthropic",
        description="降级 LLM API 基础 URL",
    )
    tasks: LLMTasksConfig = Field(
        default_factory=LLMTasksConfig,
        description="各 Memory 任务独立的模型配置",
    )


# ============================================================
# 子域模型 —— 存储配置
# ============================================================


class StorageConfig(BaseModel):
    """
    多存储后端配置。

    覆盖 Neo4j（图库）、Milvus（向量库）、Redis（缓存/前缀）、
    SQLite（本地关系库），每个租户通过前缀/路径隔离数据。
    """

    neo4j_uri: str = Field(
        default="bolt://localhost:7687",
        description="Neo4j 图数据库连接 URI",
    )
    neo4j_user: str = Field(
        default="neo4j",
        description="Neo4j 认证用户名",
    )
    neo4j_password: str = Field(
        default="",
        description="Neo4j 认证密码；留空则从环境变量 NEO4J_PASSWORD 自动注入",
    )
    milvus_host: str = Field(
        default="localhost",
        description="Milvus 向量数据库主机地址",
    )
    milvus_port: str = Field(
        default="19530",
        description="Milvus 向量数据库端口",
    )
    redis_prefix: str = Field(
        default="memory",
        description="Redis Key 前缀，用于租户间数据隔离",
    )
    sqlite_path: str = Field(
        default="/data/memory/memory.db",
        description="SQLite 数据库文件路径，每个租户使用独立文件",
    )


# ============================================================
# 子域模型 —— 摄入配置
# ============================================================


class IngestConfig(BaseModel):
    """
    记忆摄入管道配置。

    控制对话如何被切分为窗口、合并策略、以及滑动窗口参数。
    """

    max_tokens: int = Field(
        default=64000,
        ge=1,
        description="单次摄入的最大 token 数，超出部分将被截断或分轮",
    )
    max_rounds: int = Field(
        default=15,
        ge=1,
        description="单次摄入最多处理的对话轮数",
    )
    max_age: int = Field(
        default=300,
        ge=0,
        description="单条消息的最大保留年龄（秒），超过此时间的消息将被裁剪",
    )
    overlap: int = Field(
        default=2,
        ge=0,
        description="滑动窗口重叠轮数，相邻窗口间共享的对话轮数",
    )
    auto_ingest: bool = Field(
        default=True,
        description="是否在新消息到达时自动触发摄入流水线",
    )
    merge_mode: Literal["default", "combined"] = Field(
        default="default",
        description="记忆合并模式：'default' 逐条判断合并；'combined' 先聚合再统一合并",
    )
    merge_candidate_limit: int = Field(
        default=20,
        ge=1,
        description="合并候选记忆的最大数量，超出部分按相似度截断",
    )


# ============================================================
# 子域模型 —— 检索配置
# ============================================================


class SearchConfig(BaseModel):
    """
    记忆检索配置。

    控制每次检索从向量库和图库中召回的记忆条目数。
    """

    recall_count: int = Field(
        default=20,
        ge=1,
        description="每次检索返回的候选记忆数量（召回后进入 rerank 阶段）",
    )


# ============================================================
# 子域模型 —— 重排序配置
# ============================================================


class RerankWeights(BaseModel):
    """
    重排序阶段的权重分配。

    对召回的记忆按多维度打分：相关性、新鲜度、权威性，
    各维度权重之和不需要为 1（内部会自动归一化）。
    """

    relevance: float = Field(
        default=0.6,
        ge=0.0,
        description="相关性权重：记忆内容与当前查询的语义匹配度",
    )
    freshness: float = Field(
        default=0.2,
        ge=0.0,
        description="新鲜度权重：记忆创建/更新时间的影响",
    )
    authority: float = Field(
        default=0.2,
        ge=0.0,
        description="权威性权重：记忆来源的可靠程度",
    )


class RerankConfig(BaseModel):
    """
    记忆重排序配置。

    对召回阶段返回的候选记忆进行精细化排序，结合权重打分和 LLM 校准。
    """

    top_k: int = Field(
        default=5,
        ge=1,
        description="重排序后保留的最终记忆数量",
    )
    score_threshold: float = Field(
        default=3.0,
        ge=0.0,
        description="最低分数阈值：分数低于此值的记忆将被丢弃",
    )
    weights: RerankWeights = Field(
        default_factory=RerankWeights,
        description="各评分维度的权重分配",
    )


# ============================================================
# 子域模型 —— 合并配置
# ============================================================


class MergeConfig(BaseModel):
    """
    记忆合并配置。

    控制新旧记忆的合并策略：何时合并、是否自动执行。
    """

    similarity_threshold: float = Field(
        default=0.75,
        ge=0.0,
        le=1.0,
        description="相似度阈值：两段记忆余弦相似度超过此值时触发合并判断",
    )
    auto_merge: bool = Field(
        default=True,
        description="是否在相似度达标时自动执行合并，False 时仅标记待人工审核",
    )


# ============================================================
# 子域模型 —— 过期策略配置
# ============================================================


class ExpiryConfig(BaseModel):
    """
    记忆过期与清理配置。

    定义记忆的生命周期策略：默认存活天数、保留条件、引用衰减、清理频率。
    """

    default_ttl_days: int = Field(
        default=90,
        ge=1,
        description="记忆默认存活天数，超过后将被标记为过期候选",
    )
    min_importance_to_keep: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="最低重要性阈值：重要性高于此值的记忆即使过期也会保留",
    )
    citation_decay_days: int = Field(
        default=30,
        ge=1,
        description="引用衰减天数：记忆在多长时间未被引用后开始降低重要性",
    )
    cleanup_interval_hours: int = Field(
        default=24,
        ge=1,
        description="过期清理任务的执行间隔（小时）",
    )


# ============================================================
# 子域模型 —— 注入配置
# ============================================================


class InjectionPriorities(BaseModel):
    """
    注入优先级权重配置。

    决定不同类别记忆在上下文窗口中的分配比例。
    """

    persona: float = Field(
        default=0.4,
        ge=0.0,
        description="角色人设记忆的预算权重",
    )
    knowledge: float = Field(
        default=0.4,
        ge=0.0,
        description="知识类记忆的预算权重",
    )
    recent_summary: float = Field(
        default=0.2,
        ge=0.0,
        description="近期摘要记忆的预算权重",
    )


class InjectionConfig(BaseModel):
    """
    记忆注入配置。

    控制在每次对话时将多少记忆注入到 LLM 上下文中，
    以及各类记忆的预算分配比例。
    """

    budget_tokens: int = Field(
        default=2000,
        ge=1,
        description="每次注入的总 token 预算",
    )
    priorities: InjectionPriorities = Field(
        default_factory=InjectionPriorities,
        description="各类记忆的优先级权重分配",
    )


# ============================================================
# 子域模型 —— GrepRAG 配置
# ============================================================


class GrepRAGConfig(BaseModel):
    """
    GrepRAG 引擎配置。

    GrepRAG 是一种基于文本匹配+图遍历的轻量 RAG 方式，
    作为向量检索的补充通道。
    """

    enable_llm_channel: bool = Field(
        default=True,
        description="是否启用 GrepRAG 的 LLM 频道（通过 LLM 生成关键词再匹配）",
    )


# ============================================================
# 顶层模型 —— 租户配置与全局配置
# ============================================================


class TenantInfo(BaseModel):
    """
    租户基础标识信息。
    """

    id: str = Field(
        default="default",
        description="租户唯一标识符",
        min_length=1,
    )
    name: str = Field(
        default="默认租户",
        description="租户可读名称，用于界面展示与日志区分",
    )


class TenantConfig(BaseModel):
    """
    单个租户的完整配置。

    包含 tenant 标识、所有功能域配置、以及可选的自定义 Prompt 模板。
    任何字段留空均使用其 Field 默认值。

    prompt 字段允许租户覆盖系统默认的 Prompt 模板，key 为模板名
    （如 "summarize", "merge_judge"），value 为自定义模板字符串。
    """

    tenant: TenantInfo = Field(
        default_factory=TenantInfo,
        description="租户基础标识",
    )
    storage: StorageConfig = Field(
        default_factory=StorageConfig,
        description="存储后端配置",
    )
    llm: LLMConfig = Field(
        default_factory=LLMConfig,
        description="LLM 提供商及任务模型配置",
    )
    ingest: IngestConfig = Field(
        default_factory=IngestConfig,
        description="记忆摄入管道配置",
    )
    search: SearchConfig = Field(
        default_factory=SearchConfig,
        description="记忆检索配置",
    )
    rerank: RerankConfig = Field(
        default_factory=RerankConfig,
        description="记忆重排序配置",
    )
    merge: MergeConfig = Field(
        default_factory=MergeConfig,
        description="记忆合并配置",
    )
    expiry: ExpiryConfig = Field(
        default_factory=ExpiryConfig,
        description="记忆过期与清理配置",
    )
    injection: InjectionConfig = Field(
        default_factory=InjectionConfig,
        description="记忆注入配置",
    )
    greprag: GrepRAGConfig = Field(
        default_factory=GrepRAGConfig,
        description="GrepRAG 引擎配置",
    )
    prompts: dict[str, str] = Field(
        default_factory=dict,
        description="租户自定义 Prompt 模板：key 为模板名，value 为模板字符串；"
        "留空的模板将使用系统默认值",
    )


class MemoryConfig(BaseModel):
    """
    Memory Agent Platform 全局配置。

    包含全局默认配置和所有租户的配置列表。
    全局默认用于填充租户未显式设置的字段；
    运行时参数（如 HTTP 请求传入）优先级最高。
    """

    global_defaults: TenantConfig = Field(
        default_factory=TenantConfig,
        description="全局默认配置，所有租户的兜底值",
    )
    tenants: dict[str, TenantConfig] = Field(
        default_factory=dict,
        description="租户配置字典：key 为 tenant_id，value 为租户配置",
    )
