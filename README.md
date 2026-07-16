# 智能聊天群 (mychat)

支持**多智能体（Multi-Agent）群聊 / 私聊**的全栈系统：用户可在一个群里同时与多个 AI 角色对话，由 Agent 引擎负责角色分发、流式回复、话题守护与对话总结；通过 **Memory Agent Platform** 提供长期记忆；并扩展了**数字人形象驱动、语音对话（TTS/ASR）、网页抓取（Scrapling）与聊天增强（联网检索）**。

## 核心特性

- **多角色群聊**：Router 自动分发由谁回复，支持 `@` 提及；可配置全员自主判断发言。
- **私聊快路径**：显式 `chat_type: group | private`，私聊走独立图（`entry → agent_response → END`），避免群聊 reflect 自问自答。
- **流式回复**：基于 SSE 的逐字流式输出，前端可渲染过程态（思考 / TTS 等）。
- **话题守护 / 反思**：Topic Guard 检测偏离，Reflect 决定继续或总结，自动生成 L1/L2 摘要。
- **长期记忆（Memory Agent Platform）**：MCP 对外暴露；LightRAG（语义 + 图谱）与 GrepRAG（关键词 + FTS5）；多租户隔离。
- **数字人**：角色卡管理（LiteAvatar / Live2D）；聊天舞台驱动形象；可选对接 **OpenAvatarChat** 口型同步。
- **语音能力**：角色可绑定 ASR / TTS 模型配置；流式回复后分段 TTS，支持舞台口型注入。
- **网页抓取（Scrapling）**：任务配置、站点登录态、http / 动态 / 隐身模式；管理页操作，聊天侧可按需触发。
- **聊天增强**：记忆注入优化、按需联网检索、抓取结果回灌对话（bot 挂掉时主聊天仍可用）。
- **可配置模型**：LLM / Embedding / ASR / TTS，兼容 OpenAI 协议；连通性探测。
- **文件上传**：预览图等走 MinIO 对象存储。
- **沉浸式前端**：Vue 3 + GSAP + Lenis；数字人管理、抓取台、语音工具条等。

## 系统架构

调用链：前端 → 业务中台 → Agent 引擎 → 外挂增强（记忆 / 抓取）→ 存储。数字人渲染（OpenAvatarChat）为可选侧车。

```mermaid
flowchart TD
    Web["chat_web<br/>Vue 3 · :3000 / :5173"]
    Server["chat_server<br/>Spring Boot 3.4 / Java 17 · :8080"]
    Agent["chat_agent<br/>FastAPI + LangGraph · :5001<br/>群聊/私聊 · TTS · 增强编排"]
    Bot["chat_bot_agent<br/>FastAPI · :5002<br/>Memory MCP · Scrapling"]
    OAC["OpenAvatarChat<br/>LiteAvatar · :8282<br/>（可选，本地独立启动）"]

    Redis[("Redis · :6379")]
    Neo4j[("Neo4j · :7474/7687")]
    Milvus[("Milvus · :19530")]
    MinIO[("MinIO · :9000")]
    SQLite[("SQLite<br/>业务 / FTS5")]

    Web -->|REST + SSE| Server
    Server -->|JSON-RPC / 流式| Agent
    Agent -->|MCP memory / scrape| Bot
    Server -->|代理 scrapling / memory| Bot
    Server --> MinIO
    Agent -.->|音频注入口型| OAC
    Web -.->|LiteAvatar iframe| OAC
    Server --> SQLite
    Agent --> Redis
    Bot --> Redis
    Bot --> Neo4j
    Bot --> Milvus
    Bot --> SQLite
```

> Milvus standalone 依赖 `etcd` + `minio`。资源受限时可跳过 Milvus，降级为 GrepRAG + Neo4j（见 `docker-compose.yml` 注释）。  
> **OpenAvatarChat 不在本仓库 Docker Compose 内**：体积极大且含模型，请本地单独 clone / 启动，通过 `.env` 的 `OAC_BASE_URL` / `VITE_OAC_URL` 对接。

### 四层职责

| 模块 | 职责 |
|------|------|
| `chat_web` | UI：登录、群聊/私聊、角色、数字人、记忆、抓取、SSE、语音舞台 |
| `chat_server` | 业务中台：鉴权、持久化、上下文组装、调 agent、代理 scrapling/memory、数字人/上传 |
| `chat_agent` | 对话编排：私聊/群聊图、路由、流式、摘要、TTS、可选增强 |
| `chat_bot_agent` | Worker：长期记忆引擎 + Scrapling 执行 + MCP 宿主 |

原则：bot / OAC 是增强，不是生命线——挂了之后文本群聊仍应可用。

## 技术栈

| 模块 | 角色 | 技术 | 端口 |
|------|------|------|------|
| `chat_web` | 前端 | Vue 3 · Vite · TypeScript · Pinia · Vue Router · GSAP · Lenis · Live2D Cubism | 3000 / 5173 |
| `chat_server` | 业务层 | Spring Boot 3.4 · Java 17 · SQLite · MinIO SDK | 8080 |
| `chat_agent` | Agent 引擎 | Python 3.11 · FastAPI · LangGraph | 5001 |
| `chat_bot_agent` | 记忆 / 抓取 | Python 3.11 · FastAPI · MCP · Scrapling / Playwright | 5002 |
| OpenAvatarChat | 数字人渲染（可选） | 独立仓库，本地启动 | 8282 |
| 存储 | 基础设施 | Redis 7 · Neo4j 5 · Milvus 2.4 · MinIO · SQLite | — |

## 目录结构

```
mychat/
├── chat_web/                 # 前端（Vue 3）
│   ├── scripts/              #   copy-live2d 等构建脚本
│   └── src/
│       ├── views/            #   聊天 / 角色 / 数字人 / 抓取 / 记忆 / 模型 …
│       ├── components/       #   舞台、语音条、LiteAvatar、Live2D …
│       ├── composables/      #   SSE、语音、抓取任务 …
│       └── live2d/           #   Cubism 运行时封装
├── chat_server/              # 业务层（Spring Boot + SQLite）
│   └── src/main/java/.../    #   digital human / scrapling / voice / upload / enhance
├── chat_agent/               # 主 Agent 引擎（LangGraph）
│   └── src/
│       ├── graph/            #   群聊 / 私聊节点
│       ├── enhance/          #   记忆注入、联网、抓取客户端
│       └── services/         #   TTS、OAC 客户端
├── chat_bot_agent/           # Memory + Scrapling Worker
│   └── src/
│       ├── memory/           #   Memory Agent Platform
│       ├── scrape_service/   #   抓取服务（含站点适配）
│       └── mcp/tools/        #   MCP 工具（含 scrapling）
├── CubismSdkForWeb-5-r.5/    # Live2D Cubism SDK（第三方，构建时复制到 public）
├── docs/                     # 设计文档（如聊天流改造计划）
├── docker-compose.yml        # 一键编排（不含 OpenAvatarChat）
├── .env.example              # 环境变量模板
└── README.md
```

本地可选目录（**已在 `.gitignore`，勿提交**）：

- `OpenAvatarChat/` — LiteAvatar 渲染服务（约数 GB，含模型）
- `virtual_streamer/` — 相关实验 / 镜像目录
- `chat_web/public/live2d/` — 由 `npm run copy-live2d` 生成

## 快速开始

### 前置依赖

- Docker & Docker Compose（推荐一键起中间件 + 四服务）
- 本地开发另需：Node.js 18+、Python 3.11、JDK 17、Maven
- 兼容 OpenAI 协议的 LLM（`LLM_BASE_URL` + `LLM_API_KEY`）
- （可选）OpenAvatarChat：需要数字人舞台 / 口型时再装

### 1. 配置环境变量

```bash
cp .env.example .env
# 至少填入 LLM_API_KEY / LLM_BASE_URL
# 数字人：配置 OAC_BASE_URL、VITE_OAC_URL
# 上传：MinIO 相关变量默认与 docker-compose 对齐
```

> `.env` 含密钥，已在 `.gitignore` 中排除，请勿提交。

### 2. Docker 一键启动（推荐）

```bash
docker-compose --env-file .env up -d
```

启动后访问前端：<http://localhost:3000>

依赖顺序：`Redis → Neo4j/Milvus → chat_bot_agent → chat_agent → chat_server → chat_web`。

### 3. 本地分服务启动（开发调试）

先用 Docker 起中间件（Redis / Neo4j / Milvus / MinIO），再本地启动各服务：

```bash
# 前端（会自动 copy Live2D 资源）
cd chat_web && npm install && npm run dev      # http://localhost:5173

# 业务层
cd chat_server && ./mvnw spring-boot:run        # :8080

# Agent 引擎
cd chat_agent && pip install -r requirements.txt && python -m uvicorn src.main:app --port 5001

# 外挂 Agent / 记忆 / 抓取
cd chat_bot_agent && pip install -r requirements.txt
# 若启用动态抓取，需安装浏览器：bash scripts/install_browsers.sh
python -m uvicorn src.main:app --port 5002
```

本地运行时将 `.env` 中的 `REDIS_HOST` 等改为 `localhost`（模板已附说明）。

### 4. （可选）OpenAvatarChat

1. 将 OpenAvatarChat 克隆到本仓库旁或任意路径（勿提交进本 git）。
2. 按该项目 README 安装依赖并启动（默认常见端口 `8282`）。
3. 确认 `.env`：`OAC_BASE_URL`、`VITE_OAC_URL`、`OAC_VERIFY_SSL`。
4. 在 Web「数字人」页配置角色卡并上线，聊天中打开舞台即可驱动。

## 服务端口速查

| 服务 | 地址 |
|------|------|
| 前端 chat_web（Docker） | http://localhost:3000 |
| 前端 Vite 开发 | http://localhost:5173 |
| 业务层 chat_server | http://localhost:8080 |
| Agent 引擎 chat_agent | http://localhost:5001 |
| 外挂 Agent chat_bot_agent | http://localhost:5002 |
| OpenAvatarChat（可选） | http://localhost:8282 |
| Neo4j 浏览器 | http://localhost:7474 |
| MinIO API / 控制台 | http://localhost:9000 / http://localhost:9001 |

## 功能模块速览

### Memory Agent Platform

持久化人设 / 知识 / 事实；MCP 工具注入对话；前端「记忆操作台」管理租户与检索。

### 数字人与语音

- **数字人角色卡**：引擎、形象、FPS、上下线、绑定 Agent。
- **Live2D**：基于仓库内 Cubism SDK，构建前复制到 `public/live2d`。
- **LiteAvatar + OAC**：音频注入驱动口型；需单独启动 OpenAvatarChat。
- **TTS**：按句分段合成，SSE 过程事件；可与舞台联动。

### Scrapling 抓取

- 管理页配置任务与登录 profile。
- bot 执行 http / 浏览器动态抓取；支持 storage_state。
- chat_server 代理 API；chat_agent 可在增强路径中按需调用。

### 聊天流设计文档

更细的群聊/私聊拆分、SSE 幂等与改造阶段见 [`docs/chat-flow-redesign-plan.md`](docs/chat-flow-redesign-plan.md)。

## 测试

```bash
cd chat_bot_agent && pytest          # 记忆 / scrapling 等
cd chat_web && npm run typecheck && npm run build
```

## 许可

私有项目，未公开许可。第三方组件（Live2D Cubism SDK、OpenAvatarChat 等）遵循其各自许可协议。
