# 智能聊天群 (mychat)

一个支持**多智能体（Multi-Agent）群聊**的全栈系统：用户可在一个群里同时与多个 AI 角色对话，由 Agent 引擎负责角色分发、流式回复、话题守护与对话总结，并通过 **Memory Agent Platform** 为每个智能体提供持久化、可检索的长期记忆。

## ✨ 核心特性

- **多角色群聊**：一个群聊内多个 AI 角色协同对话，Router 自动分发由谁回复，支持 `@` 提及指定角色。
- **流式回复**：基于 SSE 的逐字流式输出。
- **话题守护 / 反思**：Topic Guard 检测话题偏离，Reflect 判断是否继续或总结，自动生成 L1/L2 摘要。
- **长期记忆（Memory Agent Platform）**：以 MCP 协议对外暴露记忆能力，双引擎检索 —— LightRAG（语义向量 + 知识图谱）与 GrepRAG（关键词 + 倒排索引），支持多租户。
- **可配置模型**：Web 操作台中管理 LLM / Embedding 等模型配置，兼容 OpenAI 协议。
- **人设与角色管理**：自定义"我的人设"与 AI 角色（性格、爱好、头像、系统提示词等）。
- **沉浸式前端**：Vue 3 + GSAP + Lenis 打造的 L3 沉浸式交互体验。

## 🏗️ 系统架构

调用链自上而下：前端 → 业务层 → Agent 引擎 → 外挂 Agent（记忆）→ 数据存储。

```mermaid
flowchart TD
    Web["chat_web<br/>Vue 3 + Nginx · :3000"]
    Server["chat_server<br/>Spring Boot 3.4 / Java 17 · :8080"]
    Agent["chat_agent<br/>FastAPI + LangGraph · :5001<br/>(角色分发/流式回复/话题守护/摘要)"]
    Bot["chat_bot_agent<br/>FastAPI · :5002<br/>(MCP + A2A · Memory Agent Platform)"]

    Redis[("Redis · :6379<br/>缓存 / Checkpoint")]
    Neo4j[("Neo4j · :7474/7687<br/>知识图谱")]
    Milvus[("Milvus · :19530<br/>向量检索")]
    SQLite[("SQLite<br/>业务数据 / FTS5")]

    Web -->|REST + SSE| Server
    Server -->|JSON-RPC| Agent
    Agent -->|MCP / A2A| Bot
    Server --> SQLite
    Agent --> Redis
    Bot --> Redis
    Bot --> Neo4j
    Bot --> Milvus
    Bot --> SQLite
```

> Milvus standalone 依赖 `etcd`（:2379）与 `minio`（:9000/9001）。资源受限时可跳过 Milvus，系统自动降级为 GrepRAG + Neo4j 双引擎检索（详见 `docker-compose.yml` 内注释）。

## 🧱 技术栈

| 模块 | 角色 | 技术 | 端口 |
|------|------|------|------|
| `chat_web` | 前端 | Vue 3 · Vite · TypeScript · Pinia · Vue Router · GSAP · Lenis | 3000 |
| `chat_server` | 业务层 | Spring Boot 3.4.6 · Java 17 · SQLite | 8080 |
| `chat_agent` | Agent 引擎 | Python 3.11 · FastAPI · LangGraph | 5001 |
| `chat_bot_agent` | 外挂 Agent / 记忆 | Python 3.11 · FastAPI · MCP · A2A | 5002 |
| 存储 | 基础设施 | Redis 7 · Neo4j 5 · Milvus 2.4 · SQLite (FTS5) | — |

## 📂 目录结构

```
mychat/
├── chat_web/            # 前端（Vue 3）
│   └── src/views/       #   登录/注册/聊天/建群/角色管理/人设/模型配置/记忆操作台
├── chat_server/         # 业务层（Spring Boot + SQLite）
├── chat_agent/          # 主 Agent 引擎（LangGraph）
│   └── src/             #   agents / graph / guard / mcp_client / storage ...
├── chat_bot_agent/      # 外挂 Agent 服务（MCP + A2A）
│   └── src/memory/      #   Memory Agent Platform：engines / pipeline / storage / mcp_tools
├── CubismSdkForWeb-5-r.5/   # Live2D Cubism SDK（前端虚拟形象，第三方）
├── docker-compose.yml   # 一键编排所有服务 + 中间件
├── .env.example         # 环境变量模板
└── README.md
```

> `PythonProject/` 为独立的学习/实验目录，与核心系统无关。

## 🚀 快速开始

### 前置依赖

- Docker & Docker Compose（推荐的一键启动方式）
- 本地开发另需：Node.js 18+、Python 3.11、JDK 17、Maven
- 一个兼容 OpenAI 协议的 LLM 接口（`LLM_BASE_URL` + `LLM_API_KEY`）

### 1. 配置环境变量

```bash
cp .env.example .env
# 编辑 .env，至少填入 LLM_API_KEY / LLM_BASE_URL
```

> ⚠️ `.env` 含密钥，请勿提交到版本库（已在 `.gitignore` 中排除）。

### 2. Docker 一键启动（推荐）

```bash
docker-compose --env-file .env up -d
```

启动后访问前端：<http://localhost:3000>

依赖启动顺序：`Redis → Neo4j/Milvus → chat_bot_agent → chat_agent → chat_server → chat_web`。

### 3. 本地分服务启动（开发调试）

先用 Docker 起中间件（Redis / Neo4j / Milvus），再逐个本地启动各服务：

```bash
# 前端
cd chat_web && npm install && npm run dev      # http://localhost:5173 (Vite)

# 业务层
cd chat_server && ./mvnw spring-boot:run        # :8080

# Agent 引擎
cd chat_agent && pip install -r requirements.txt && python -m uvicorn src.main:app --port 5001

# 外挂 Agent / 记忆
cd chat_bot_agent && pip install -r requirements.txt && python -m uvicorn src.main:app --port 5002
```

> 本地运行时，注意将 `.env` 中的 `REDIS_HOST` 等改为 `localhost`（模板中已附说明）。

## 🌐 服务端口速查

| 服务 | 地址 |
|------|------|
| 前端 chat_web | http://localhost:3000 |
| 业务层 chat_server | http://localhost:8080 |
| Agent 引擎 chat_agent | http://localhost:5001 |
| 外挂 Agent chat_bot_agent | http://localhost:5002 |
| Neo4j 浏览器 | http://localhost:7474 |
| MinIO 控制台 | http://localhost:9001 |

## 🧠 Memory Agent Platform

为智能体提供持久化长期记忆（人设 / 知识 / 事实），通过 MCP 协议对外暴露，特性：

- **双引擎检索**：LightRAG（语义向量 + Neo4j 图谱）与 GrepRAG（SQLite FTS5 关键词倒排）。
- **多租户**：以租户隔离不同记忆空间。
- **Ingest Pipeline**：抽取、入库、去重、过期管理。

前端「记忆操作台」（`MemoryView`）可创建租户、写入记忆、查看结构化检索结果。

## 🧪 测试

```bash
cd chat_bot_agent && pytest          # 记忆模块单元/集成测试
cd chat_web && npm run build         # 前端类型检查 + 生产构建
```

## 📄 许可

私有项目，未公开许可。第三方组件（如 Live2D Cubism SDK）遵循其各自的许可协议。
