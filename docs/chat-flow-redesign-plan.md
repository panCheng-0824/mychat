# 聊天流程全局重设计与优化步骤

> 当前处于开发阶段，可以优先追求架构清晰、边界明确、行为可观测。本文档用于指导后续重构，不要求一次性全部完成。
>
> **实施进度（2026-07-13）：** Phase 0–5 已全部落地。
> - Phase 0：`chat_type`、`sender_name`、主路径日志
> - Phase 1：`run_id`、checkpoint 隔离、SSE 幂等
> - Phase 2：`message_id` 拆分、DB id 回填、`turn_index`
> - Phase 3：`private_chat` 快路径图
> - Phase 4：reflect 失败默认结束、私聊 prompt
> - Phase 5：recover 生成中追尾、Summary/Memory 失败隔离、ChatRun 状态条 + 可重试 UI
>
> **增强优先级（bot_agent 三件套，同日落地）：**
> 1. 人物记忆：`inject_detail` + chat_type 上下文 + Top-N/budget + `memory_refs` SSE + cite
> 2. 按需联网：角色 tags（联网/search）+ 话术意图 → MCP `web_search` → `web_sources` SSE
> 3. 聊天触发采集：意图识别 → `POST /api/groups/{id}/enhance/scrape` 异步 → 「采集助手」回灌消息

## 1. 重设计目标

当前聊天链路已经能跑通，但群聊、私聊、流式恢复、消息持久化、Agent 图状态之间存在较多隐式耦合。后续优化应围绕以下目标展开：

1. **聊天模式显式化**：群聊、私聊不再依赖 `topic === "自由对话"` 这种约定判断。
2. **一次用户消息一次独立执行**：每条用户消息都有独立的执行 ID，避免 LangGraph checkpoint 串状态。
3. **消息 ID 语义清晰**：区分用户消息、AI 消息、流式执行、数据库主键。
4. **群聊和私聊复用基础设施，但不复用决策语义**：消息存储、SSE、模型调用可复用；路由、多角色决策、多轮讨论不应强行套到私聊。
5. **全链路可观测**：关键节点必须有结构化日志，日志能还原一次聊天请求的完整路径。
6. **有兜底行为**：任一非核心增强能力失败时，主回复尽量继续完成。
7. **低耦合、易替换**：前端、Java Server、Python Agent 之间通过明确 DTO/事件协议通信，避免互相猜字段。
8. **多写注释，但注释解释意图**：注释用于说明“为什么这么做”和“边界条件”，不要重复代码表面含义。

## 2. 目标架构概览

建议把一次聊天拆成四个层次：

```text
Chat UI
  -> Chat API Gateway（Java）
    -> Conversation Service（消息、会话、权限、幂等）
    -> Context Builder（历史、角色、摘要、记忆）
    -> Agent Runtime Client（调用 Python Agent）
      -> Agent Runtime（按 chat_type 选择图）
        -> group_chat graph / private_chat graph
```

其中：

- **Java Server** 负责会话语义、用户身份、消息持久化、幂等、SSE、上下文组装。
- **Python Agent** 负责推理流程、发言人选择、模型调用、流式输出。
- **Frontend** 负责输入交互、流式渲染、重连恢复、用户体验，不负责猜测后端内部状态。

## 3. 核心领域模型调整

### 3.1 会话类型显式化

新增或补齐会话字段：

```text
chat_type: group | private
```

建议短期仍复用 `groups` 表，避免大拆：

- `group`：多角色群聊。
- `private`：用户与单个 Agent 的一对一聊天。

后续如果产品形态明确，再考虑抽象成 `conversations` 表。

注意：

- 不再用 `topic === "自由对话"` 作为业务判断依据。
- `topic` 只保留展示和语义用途。
- 老数据可迁移：`topic = "自由对话"` 且成员数为 1 的记录设为 `private`。

### 3.2 ID 语义拆分

必须明确以下 ID：

```text
conversation_id     会话 ID，目前可继续使用 group_id
user_message_id     用户消息 DB ID 或业务 UUID
agent_message_id    AI 回复消息 ID
run_id              本次 Agent 执行 ID，一条用户消息对应一个 run
stream_id           SSE 流 ID，可与 run_id 相同
trace_id            请求链路追踪 ID
```

建议：

- 前端发送消息时生成 `client_message_id`。
- Java 保存用户消息后返回 `user_message_id` 和 `run_id`。
- SSE 使用 `run_id` 恢复流，不再重新触发 Agent。
- Agent 输出 AI 回复时使用 `agent_message_id`，不要被 `run_id` 覆盖。

### 3.3 Round 语义统一

建议定义：

```text
conversation_turn = 一条用户消息触发的一次完整对话回合
discussion_round  = Agent 内部多角色讨论轮次，仅群聊使用
```

落地建议：

- DB 里的 `round` 改成或新增 `turn_index`。
- 同一个用户消息触发的多个 AI 回复共享同一个 `turn_index`。
- Agent 内部 `round_index` 不再直接从 DB 消息自增值推导。

## 4. Agent 图重新设计

### 4.1 按 chat_type 分图

建议拆成两个图，而不是一个图里大量 if：

```text
private_chat:
  entry
  -> single_agent_response
  -> optional_light_summary
  -> end

group_chat:
  entry
  -> router
  -> agent_decision
  -> agent_response
  -> collect
  -> topic_guard
  -> reflect
  -> summary / next round
```

复用的能力：

- 模型选择。
- 人设 prompt 构建。
- 历史消息格式化。
- 流式 chunk 输出。
- 错误兜底。

不要复用的语义：

- 私聊不需要多角色发言决策。
- 私聊不需要 `@mention` 路由。
- 私聊不需要“群聊是否继续讨论”的 reflect。
- 私聊默认一问一答，不主动开第二轮。

### 4.2 私聊图行为

私聊图建议行为：

1. 校验只有一个 Agent；如果有多个，记录 warning，并选择第一个或返回可恢复错误。
2. 构建私聊 prompt，避免出现“群聊信息”“其他群成员”等措辞。
3. 直接调用该 Agent 回复。
4. 输出流式 chunk 和 done。
5. 摘要、记忆写入可异步或降级执行，不阻塞主回复。

兜底：

- Agent 配置缺失：使用默认模型和基础 system prompt。
- 模型调用失败：返回友好错误事件，并记录完整异常。
- 历史加载失败：降级为只使用当前用户消息。

### 4.3 群聊图行为

群聊图继续保留多角色能力，但需要加强边界：

1. `router` 只负责候选人解析，不做太多上下文拼装。
2. `agent_decision` 只负责判断谁发言。
3. `reflect` 只用于多人讨论，且默认失败时应偏向结束，而不是继续。
4. 多轮上限必须来自配置，并有硬上限保护。
5. 没有人愿意发言时，要有明确兜底角色或系统提示。

兜底建议：

- `router` 未命中 `@mention`：群聊进入全员候选；私聊不使用 router。
- `agent_decision` 全员沉默：选择 host，或选择第一个可用 Agent。
- `reflect` 解析失败：默认 `should_continue=false`，避免死循环和自问自答。
- topic guard 失败：记录 warning，继续主回复链路。

## 5. Java Server 优化步骤

### 阶段 1：定义请求执行模型

新增统一对象概念：

```text
ChatRun
  run_id
  conversation_id
  chat_type
  user_id
  user_message_id
  status: pending | generating | completed | failed | cancelled
  created_at
  updated_at
```

短期可以先存在 Redis，后续再入 DB。

用途：

- SSE 重连根据 `run_id` 找已有输出。
- 防止同一条消息重复触发 Agent。
- 记录生成状态，便于调试。

### 阶段 2：拆清 POST 与 SSE 职责

推荐流程：

```text
POST /api/conversations/{id}/messages
  -> 保存用户消息
  -> 创建 ChatRun
  -> 返回 user_message_id + run_id

GET /api/chat-runs/{run_id}/stream
  -> 如果 run 正在生成，订阅现有流
  -> 如果 run 未开始，启动 Agent
  -> 如果 run 已完成，回放缓存
```

当前可以兼容旧接口，但新逻辑按 `run_id` 设计。

不要让前端每次重连都携带 `message` 再触发一次 `/stream`。

### 阶段 3：ContextBuilder 解耦

`ContextBuilder` 建议只做“读数据 + 组 DTO”，不要承担业务判断。

输入：

```text
conversation_id
chat_type
user_message_id
user_id
mention_targets
history_limit
```

输出：

```text
AgentRequestContext
  run_id
  conversation_id
  chat_type
  user
  message
  agents
  conversation_context
  history
  summaries
  default_model
```

注意：

- `sender_name` 必须明确传给 Agent。
- `mention_targets` 最好由前端结构化传入，不要后端用正则猜。
- 历史加载失败时返回空历史，并记录 warning，不阻断生成。

## 6. Frontend 优化步骤

### 6.1 发送流程

目标流程：

```text
用户输入
  -> 前端生成 client_message_id
  -> POST 保存用户消息
  -> 用后端返回的 user_message_id 替换乐观消息
  -> 使用 run_id 打开 SSE
```

注意：

- 乐观 UI 可以保留，但必须能用 `client_message_id` 对齐服务端返回。
- 不要使用 `Date.now()` 作为最终消息 ID。
- 失败时要能把乐观消息标记为 failed，允许重试。

### 6.2 重连恢复

目标：

- SSE 断开后只用 `run_id` 恢复。
- recover 失败时显示“生成中断，可重试”，不要自动重新生成同一条消息。
- 如果用户主动点重试，应创建新的 `run_id`，并标记原 run 失败或取消。

### 6.3 mention 结构化

前端应发送结构化 mention：

```json
{
  "content": "请 @小明 回答",
  "mentions": [
    { "agent_id": 1, "name": "小明" }
  ]
}
```

后端和 Agent 不再用脆弱的 `@(\S+)` 猜测。

## 7. 日志规范

### 7.1 必须贯穿的字段

所有关键日志建议包含：

```text
trace_id
run_id
conversation_id
chat_type
user_id
user_message_id
agent_message_id（如果有）
node_name（Agent 内部）
```

### 7.2 Java 日志点

必须打印：

1. 收到用户消息：长度、conversation、chat_type。
2. 创建 run：run_id、user_message_id。
3. 构建 context：history 条数、agents 数量、summary 是否存在。
4. 调用 Agent：method、run_id、超时配置。
5. 接收 Agent chunk/done/error：agent_name、message_id。
6. 持久化成功/失败：DB ID、Redis key。
7. SSE 完成/断开/恢复。

### 7.3 Python Agent 日志点

必须打印：

1. 收到 RPC：run_id、chat_type、agents 数量。
2. 选择图：private_chat 或 group_chat。
3. 每个节点开始/结束：node_name、耗时、关键状态。
4. 模型调用：agent_name、model、prompt 长度、history 条数。
5. 兜底触发：原因、采用的 fallback。
6. 输出 done：agent_message_id、token/字符长度。
7. 图结束：状态、总耗时、是否异常。

### 7.4 日志级别建议

- `INFO`：一次请求的主路径、节点完成、关键决策。
- `WARN`：使用兜底、历史为空、配置缺失、recover 未命中。
- `ERROR`：模型调用失败、持久化失败、协议解析失败。
- `DEBUG`：完整 context、prompt 预览、详细内部状态。生产环境默认关闭。

## 8. 注释规范

多写注释，但要写在关键边界处：

应该注释：

- 为什么私聊不能走群聊 reflect。
- 为什么 checkpoint 不能只用 conversation_id。
- 为什么 `run_id` 和 `message_id` 必须分开。
- 兜底行为的触发条件和取舍。
- 协议字段的兼容期说明。

不建议注释：

- 简单 getter/setter。
- 变量名已经表达清楚的赋值。
- 重复描述代码做了什么。

示例风格：

```text
// run_id 表示一次 Agent 执行，不等同于 conversation_id。
// 同一会话下的多条用户消息必须使用不同 run_id，避免 LangGraph checkpoint 串状态。
```

## 9. 兜底策略

### 9.1 用户消息保存失败

- 不启动 Agent。
- 前端显示发送失败。
- 可重试同一个 `client_message_id`。

### 9.2 历史上下文加载失败

- 降级为空历史。
- 继续生成当前回复。
- 日志 `WARN`，记录 conversation_id 和异常摘要。

### 9.3 Agent 配置缺失

- 私聊：若无 Agent，返回可读错误；若模型缺失，使用默认模型。
- 群聊：过滤不可用 Agent；若全部不可用，返回错误事件。

### 9.4 模型调用失败

- 单个 Agent 失败不应拖垮整个群聊。
- 群聊中其他 Agent 可继续。
- 私聊中返回友好失败消息，例如“当前角色暂时无法回复，请稍后重试”。

### 9.5 Summary / Memory 失败

- 不影响主回复。
- 记录 warning。
- 标记后台任务失败，后续可补偿。

### 9.6 SSE 中断

- 使用 `run_id` recover。
- recover 只能恢复已有 run，不能隐式新建 run。
- 如果 run 已失败，返回失败状态和可重试建议。

## 10. 分阶段实施计划

### Phase 0：协议冻结与日志补齐

目标：先让问题可观测，不急着大改。

任务：

1. 梳理并固定字段：`chat_type`、`run_id`、`stream_id`、`user_message_id`、`agent_message_id`。
2. 给 Java 和 Python 主路径补齐日志。
3. 在 Agent RPC params 中补齐 `sender_name`。
4. 在日志中打印 `chat_type` 和 `run_id`。

验收：

- 看一组日志能完整还原一次聊天。
- 私聊和群聊在日志里能明确区分。
- `sender_name` 能到达 `router_node`。

### Phase 1：修正执行幂等和 checkpoint

目标：避免重复回复和状态串线。

任务：

1. 每条用户消息创建独立 `run_id`。
2. LangGraph checkpoint key 改为 `run_id`，不再单独使用 `groupId`。
3. SSE recover 基于 `run_id`。
4. 禁止前端断线后自动重新调用带 `message` 的 `/stream`。

验收：

- 同一个用户消息断线重连不会生成第二遍回复。
- 连续发送两条消息时，第二条不会继承第一条的图状态。

### Phase 2：消息 ID 与 round 语义统一

目标：让持久化、前端渲染、摘要关联一致。

任务：

1. 明确 `run_id`、`stream_id`、`agent_message_id` 字段。
2. `AgentRpcClient` 不再覆盖 Agent 输出的 `message_id`。
3. MessageRepository 插入后返回真实 DB ID。
4. 前端乐观消息用后端返回值替换。
5. 定义 `turn_index`，避免 DB 每条消息自增 round 污染 Agent 轮次。

验收：

- 刷新后消息不重复。
- L1/round summary 能关联到正确 AI 消息。
- 多 Agent 同一轮回复属于同一个用户 turn。

### Phase 3：私聊图独立化

目标：从根上去掉私聊对群聊图的依赖。

任务：

1. 新增 `private_chat` graph 或 `private_chat` method。
2. Java 根据 `chat_type` 调用对应 Agent method。
3. 私聊 prompt 去掉群聊措辞。
4. 私聊跳过 router、agent_decision、reflect、topic_guard。
5. 私聊 summary/memory 改为异步或轻量同步。

验收：

- 私聊只发生一问一答。
- 日志显示选择 `private_chat`。
- 私聊延迟低于当前群聊图短路方案。

### Phase 4：群聊图清理

目标：让群聊多角色讨论更可控。

任务：

1. `router` 只做候选解析。
2. `agent_decision` 失败时默认 host 或第一个可用 Agent。
3. `reflect` 解析失败默认结束，不默认继续。
4. 多轮讨论增加硬上限和日志。
5. 结构化 mentions 替代正则解析。

验收：

- 群聊不会因为 reflect 异常无限续轮。
- `@mention` 命中更稳定。
- 没人发言时有明确兜底。

### Phase 5：恢复、摘要、记忆后台化

目标：提升稳定性和体验。

任务：

1. recover 支持正在生成中的增量追尾。
2. Summary / Memory 写入失败不影响主回复。
3. 后台任务增加失败状态和重试机制。
4. 前端展示 run 状态：生成中、已完成、失败、可重试。

验收：

- 网络中断恢复后不会丢 chunk。
- Summary 失败不会导致聊天失败。
- 用户能明确看到失败和重试入口。

## 11. 推荐优先级

### 必须先做

1. `run_id` 与 checkpoint 隔离。
2. SSE recover 幂等。
3. `sender_name` 透传。
4. `message_id` 字段拆清楚。

### 第二批做

1. 私聊独立图。
2. `round` / `turn_index` 统一。
3. 前端乐观消息对齐服务端 ID。

### 第三批做

1. structured mention。
2. recover 追尾。
3. Summary / Memory 后台补偿。
4. 群聊图节点职责清理。

## 12. 验收测试清单

### 私聊

- 连续发送 5 条消息，不出现自问自答。
- 每条用户消息只触发一次 Agent run。
- 断网重连不会重复生成。
- Agent 配置缺失时返回可读错误。

### 群聊

- 无 `@` 时可由多个角色自主发言。
- `@某角色` 时只强制目标角色发言。
- `@all` 时全员候选。
- `agent_decision` 全员沉默时有兜底角色。
- `reflect` 异常时结束本轮，不进入死循环。

### 消息一致性

- 刷新页面后消息不重复。
- 用户消息和 AI 消息都有稳定 ID。
- 同一个 run 的 chunk、done、summary 能正确关联。
- 多 Agent 同一轮回复的 turn 一致。

### 可观测性

- 通过 `run_id` 能查到前端请求、Java 日志、Python Agent 日志。
- 每次兜底都有 `WARN` 日志。
- 每次失败都有明确错误事件和 `ERROR` 日志。

## 13. 开发约定

后续改动建议遵循：

1. 先补协议字段和日志，再改行为。
2. 每次只改变一个层面的语义，避免前后端和 Agent 同时大范围变更。
3. 新字段保留兼容期，日志提示旧字段路径。
4. 对跨服务字段写清楚注释，避免后续再次混用。
5. 任何自动重试都必须有幂等 ID。
6. 任何失败都要有用户可理解的结果，不能静默失败。

