# 潼潼的工作室 (mychat)

支持**多智能体（Multi-Agent）群聊 / 私聊**的全栈系统：用户可在一个群里同时与多个 AI 角色对话，由 Agent 引擎负责角色分发、流式回复、话题守护与对话总结；通过 **Memory Agent Platform** 提供长期记忆；并集成 **OpenAvatarChat 数字人渲染（WebRTC + Live2D）、实时语音对话（WebSocket ASR/TTS）、网页抓取（Scrapling）与聊天增强（联网检索）**。

> **数据库**：主库已从 SQLite 迁移至 **PostgreSQL**，兼容 Docker 或宿主直连。

> **运行环境**：本仓库全部业务模块按 **macOS（含 Apple Silicon）本地开发** 维护与验证。中间件可用 Docker；应用服务（`chat_web` / `chat_server` / `chat_agent` / `chat_bot_agent` / `OpenAvatarChat`）均在 Mac 上启动。

## 核心特性

- **多角色群聊**：Router 自动分发由谁回复，支持 `@` 提及；可配置全员自主判断发言。
- **私聊快路径**：显式 `chat_type: group | private`，私聊走独立图（`entry → agent_response → END`），避免群聊 reflect 自问自答。
- **流式回复**：基于 SSE 的逐字流式输出，前端可渲染过程态（思考 / 工具调用 / 增强注入 / TTS 等）。
- **话题守护 / 反思**：Topic Guard 检测偏离，Reflect 决定继续或总结，自动生成 L1/L2 摘要。
- **长期记忆（Memory Agent Platform）**：MCP 对外暴露；LightRAG（语义 + 图谱）与 GrepRAG（关键词 + FTS5）；多租户隔离。
- **数字人**：角色卡管理（LiteAvatar / Live2D）；Live2D Cubism Framework 已 vendored 至 `chat_web/vendor/`，运行时资源在 `chat_web/public/live2d/`；聊天舞台驱动形象；对接仓库内 **OpenAvatarChat**（WebRTC / ExternalInjector / 口型同步）。
- **实时语音**：支持 WebSocket 实时 ASR 识别与 TTS 合成；角色可绑定语音配置（参考音频、音色）；流式回复后分段 TTS，自动注入数字人舞台口型时间戳。
- **音乐管理**：内置音乐库管理，支持角色绑定背景音乐（`MusicView`）。
- **网页抓取（Scrapling）**：任务配置、站点登录态、http / 动态 / 隐身模式；浏览器会话自动保活（`session_keeper`）；管理页操作，聊天侧可按需触发。
- **聊天增强**：记忆注入优化、按需联网检索、抓取结果回灌对话；前端 ProcessTrace 组件可视化增强过程。
- **文件上传**：预览图等走 MinIO 对象存储。
- **沉浸式前端**：Vue 3 + GSAP + Lenis；数字人管理、抓取台、语音工具条等。

## 系统架构

调用链：前端 → 业务中台 → Agent 引擎 → 外挂增强（记忆 / 抓取）→ 存储；数字人由本仓库 `OpenAvatarChat` 在 Mac 本地渲染。

```mermaid
flowchart TD
    Web["chat_web<br/>Vue 3 · Mac :5173 / Docker :3000"]
    Server["chat_server<br/>Spring Boot · Mac :8080"]
    Agent["chat_agent<br/>FastAPI + LangGraph · Mac :5001"]
    Bot["chat_bot_agent<br/>Memory + Scrapling · Mac :5002"]
    OAC["OpenAvatarChat<br/>LiteAvatar streamer · Mac :8282"]

    Redis[("Redis · Docker :6379")]
    Neo4j[("Neo4j · Docker")]
    Milvus[("Milvus · Docker")]
    MinIO[("MinIO · Docker")]
    PostgreSQL[("PostgreSQL")]

    Web -->|REST + SSE| Server
    Server -->|JSON-RPC / 流式| Agent
    Agent -->|MCP memory / scrape| Bot
    Server -->|代理 scrapling / memory| Bot
    Server --> MinIO
    Agent -->|音频注入口型| OAC
    Web -->|LiteAvatar iframe / WebRTC| OAC
    Server --> PostgreSQL
    Agent --> Redis
    Bot --> Redis
    Bot --> Neo4j
    Bot --> Milvus
```

> Milvus standalone 依赖 `etcd` + `minio`。资源受限时可跳过 Milvus，降级为 GrepRAG + Neo4j（见 `docker-compose.yml` 注释）。

### 四层职责 + OpenAvatarChat

| 模块 | 职责 | 运行位置 |
|------|------|----------|
| `chat_web` | UI：登录、群聊/私聊、角色、数字人、记忆、抓取、SSE、语音舞台 | Mac |
| `chat_server` | 业务中台：鉴权、持久化、上下文、调 agent、代理 scrapling/memory、数字人/上传 | Mac |
| `chat_agent` | 对话编排：私聊/群聊图、路由、流式、摘要、TTS、可选增强 | Mac |
| `chat_bot_agent` | Worker：长期记忆引擎 + Scrapling 执行 + MCP 宿主 | Mac |
| `OpenAvatarChat` | LiteAvatar 渲染侧车：WebRTC + ExternalInjector（外置 TTS 音频注入） | Mac |
| Redis / Neo4j / Milvus / MinIO | 缓存、图谱、向量、对象存储 | Docker（推荐） |

原则：bot / OAC 挂掉时，纯文本群聊仍应可用。

## 技术栈

| 模块 | 角色 | 技术 | 端口 |
|------|------|------|------|
| `chat_web` | 前端 | Vue 3 · Vite · TypeScript · Pinia · Vue Router · GSAP · Lenis · Live2D Cubism | 3000 / 5173 |
| `chat_server` | 业务层 | Spring Boot 3.4 · Java 17 · PostgreSQL（JPA） · MinIO SDK | 8080 |
| `chat_agent` | Agent 引擎 | Python 3.11 · FastAPI · LangGraph · TTS 多源适配（Edge / CosyVoice / ChatTTS） | 5001 |
| `chat_bot_agent` | 记忆 / 抓取 | Python 3.11 · FastAPI · MCP · Scrapling / Playwright · 浏览器会话保活 | 5002 |
| `OpenAvatarChat` | 数字人渲染 | Python · LiteAvatar · WebRTC · ExternalInjector（本仓库子目录） | 8282 |
| 存储 | 基础设施 | Redis 7 · Neo4j 5 · Milvus 2.4 · MinIO · PostgreSQL | — |

## 目录结构

```
mychat/
├── chat_web/                 # 前端（Vue 3）· Mac
│   ├── vendor/cubism-framework/  # Live2D Cubism Framework（vendored）
│   └── public/live2d/            # Core / Shaders / 示例模型
├── chat_server/              # 业务层（Spring Boot）· Mac
├── chat_agent/               # Agent 引擎（LangGraph）· Mac
├── chat_bot_agent/           # Memory + Scrapling · Mac
├── OpenAvatarChat/           # 数字人渲染（LiteAvatar streamer）· Mac
│   ├── config/
│   │   ├── chat_streamer_only.yaml  # mychat 对接用（外置 TTS 注入）
│   │   └── chat_local_mac.yaml      # Mac 独立全链路调试用
│   ├── launch.sh             # macOS 启动脚本 → streamer_only
│   └── src/                  # 引擎与 handlers（权重/模型不入库）
├── 小潼/                     # 数字人「小潼」素材（封面 + 推介视频）
├── docs/                     # 设计文档
├── docker-compose.yml        # 中间件 + 四服务编排（不含 OAC）
├── .env.example
└── README.md
```

不入库的本地产物（见 `.gitignore`）：

- `OpenAvatarChat/venv`、`models/`、`resource/avatar/*`、LiteAvatar `weights/`（需本机下载）
- `小潼/*.mov`（推介视频约 93MB，过大不入库；封面图已纳入版本管理）
- `virtual_streamer/`（实验目录）

## 快速开始（macOS）

### 前置依赖

- macOS（开发与联调默认环境；Apple Silicon / Intel 均可，OAC LiteAvatar 默认 CPU）
- Docker Desktop（起 Redis / Neo4j / Milvus / MinIO，或整栈 Compose）
- Node.js 18+、Python 3.11、JDK 17、Maven
- 兼容 OpenAI 协议的 LLM（`LLM_BASE_URL` + `LLM_API_KEY`）

### 1. 配置环境变量

```bash
cp .env.example .env
# 至少填入 LLM_API_KEY / LLM_BASE_URL
# PostgreSQL 数据库：
#   POSTGRES_HOST=localhost
#   POSTGRES_PORT=5432
#   POSTGRES_DB=mychat
#   POSTGRES_USER=root
#   POSTGRES_PASSWORD=<your_password>
# 数字人（Mac 本地 OAC）：
#   OAC_BASE_URL=http://localhost:8282
#   VITE_OAC_URL=http://localhost:8282
#   OAC_VERIFY_SSL=false
```

> `.env` 含密钥，已在 `.gitignore` 中排除，请勿提交。

### 2. 中间件 + 业务服务

**方式 A — Docker 起中间件，应用在 Mac 本地跑（推荐开发）：**

```bash
# 启动中间件（可按需选择）
docker-compose --env-file .env up -d redis neo4j etcd minio milvus
# 如果 Docker 起 PostgreSQL：docker-compose --env-file .env up -d postgres
# 或用宿主直装 PostgreSQL（brew install postgresql@16）
# .env 中 REDIS_HOST=localhost、POSTGRES_HOST=localhost 等保持本机地址
```

```bash
# 前端
cd chat_web && npm install && npm run dev      # http://localhost:5173

# 业务层
cd chat_server && ./mvnw spring-boot:run        # :8080

# Agent 引擎
cd chat_agent && pip install -r requirements.txt && python -m uvicorn src.main:app --port 5001

# 外挂 Agent / 记忆 / 抓取
cd chat_bot_agent && pip install -r requirements.txt
# 动态抓取：bash scripts/install_browsers.sh
python -m uvicorn src.main:app --port 5002
```

**方式 B — Compose 一键起四服务 + 中间件：**

```bash
docker-compose --env-file .env up -d
# 前端 http://localhost:3000
```

> Compose **不包含** OpenAvatarChat（依赖本机 Python / 模型权重），请按下一节在 Mac 启动。

### 3. OpenAvatarChat（Mac）

仓库已包含适配 mychat 的配置与启动脚本：

| 配置 | 用途 |
|------|------|
| `config/chat_streamer_only.yaml` | **对接 mychat**：关闭内置 ASR/LLM/TTS，启用 ExternalInjector |
| `config/chat_local_mac.yaml` | 本机独立调试全链路（SenseVoice + Edge TTS + LiteAvatar CPU） |

```bash
cd OpenAvatarChat

# 1) 虚拟环境与依赖（首次）
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
# 按上游文档拉取 LiteAvatar 权重、avatar 资源、SenseVoice 等（写入 models/ 与 weights/，不入库）

# 2) 启动（默认 streamer_only，供 chat_agent 注入口型）
chmod +x launch.sh
./launch.sh
# 监听 http://localhost:8282
```

然后在 Web「数字人」页配置角色卡并上线，聊天中打开舞台即可驱动。

上游说明与组件表见 [`OpenAvatarChat/README.md`](OpenAvatarChat/README.md)。基于 [HumanAIGC-Engineering/OpenAvatarChat](https://github.com/HumanAIGC-Engineering/OpenAvatarChat)，本仓库内维护了 Mac / mychat 对接改动。

## 服务端口速查

| 服务 | 地址 | 运行位置 |
|------|------|----------|
| 前端 Vite | http://localhost:5173 | Mac |
| 前端 Docker | http://localhost:3000 | Docker |
| chat_server | http://localhost:8080 | Mac / Docker |
| chat_agent | http://localhost:5001 | Mac / Docker |
| chat_bot_agent | http://localhost:5002 | Mac / Docker |
| OpenAvatarChat | http://localhost:8282 | Mac |
| Neo4j | http://localhost:7474 | Docker |
| MinIO | http://localhost:9000 / :9001 | Docker |
| PostgreSQL | localhost:5432 | Docker / 宿主 |

## 功能模块速览

### Memory Agent Platform

持久化人设 / 知识 / 事实；MCP 工具注入对话；前端「记忆操作台」管理租户与检索。

### 数字人与语音

- **数字人角色卡**：引擎（LiteAvatar / Live2D）、形象资源、FPS、上下线状态、绑定 Agent。
- **Live2D**：Cubism Framework vendored 至 `chat_web/vendor/cubism-framework`（TypeScript 源码，含渲染器、物理引擎、表情/动作系统），运行时资源（Core JS、Shader、示例模型 Haru/Hiyori/Mao 等）在 `chat_web/public/live2d/`。已加入版本管理，无需额外构建步骤。
- **LiteAvatar + OpenAvatarChat**：Mac 本地 `:8282`；支持 WebRTC 实时流 + ExternalInjector 外置 TTS 音频注入；`chat_agent` 分段 TTS 后自动注入口型时间戳，驱动数字人舞台。
- **TTS 语音**：多源适配（Edge TTS / CosyVoice / ChatTTS 等）；按句分段合成，SSE 过程事件推送；`RealtimeVoiceView` 支持 WebSocket 实时语音对话。
- **音乐**：`MusicView` 管理曲库，角色可绑定背景音乐，聊天中自动播放。

### Scrapling 抓取

- 管理页（`ScraplingView`）配置任务：目标 URL、选择器、登录 profile。
- bot 执行 http / 浏览器动态抓取；`session_keeper` 自动保活浏览器会话，支持长时间任务。
- 支持 storage_state 持久化登录态。
- chat_server 代理 API；chat_agent 可在增强（Enhance）路径中按需调用，结果回灌对话。

### 聊天流设计文档

见 [`docs/chat-flow-redesign-plan.md`](docs/chat-flow-redesign-plan.md)。

## 测试

```bash
cd chat_bot_agent && pytest
cd chat_web && npm run typecheck && npm run build
```

## 许可

私有项目，未公开许可。第三方组件（Live2D Cubism SDK、OpenAvatarChat 及其子组件）遵循其各自许可协议。
