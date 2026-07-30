"""
FastAPI 路由模块

提供 JSON-RPC 2.0 端点和健康检查端点。
/health: 健康检查，返回服务状态
/rpc: JSON-RPC 2.0 主端点，接收 chat_server 的群聊请求并返回流式响应

JSON-RPC 2.0 请求格式：
    POST /rpc
    {
      "jsonrpc": "2.0",
      "method": "group_chat",
      "params": {
        "thread_id": "...",
        "group_context": {...},
        "agents": [{"name":"...", "system_prompt":"...", "tags":[...]}],
        "user_message": "...",
        "history_messages": [...],
        "summary_context": {...}
      },
      "id": "req_001"
    }

支持的 method 值：
  - "group_chat": 执行群聊工作流（主流程），流式返回角色回复
  - "generate_summary": 生成 L2 话题摘要（chat_server 发起，FP11）
  - "generate_overview": 生成 L3 全局综述（chat_server 异步发起，FP11）
"""

import asyncio
import json
import logging
from typing import Any, AsyncIterator, Dict

from fastapi import APIRouter, Request, HTTPException

from src.agents.base import BaseAgent
from src.config import BOT_AGENT_URL
from src.graph.builder import build_graph
from src.server.stream_handler import StreamingJSONLResponse
from src.middleware.trace_middleware import get_trace_id, trace_id_var, TRACE_ID_HEADER
from src.server.session_manager import get_session_manager

logger = logging.getLogger(__name__)

# 创建路由
router = APIRouter()

# 实例化流式响应处理器 + Session 管理器
_stream_handler = StreamingJSONLResponse()
_session_manager = get_session_manager()

# ============================================================================
# JSON-RPC 2.0 请求模型（Pydantic）
# ============================================================================

from pydantic import BaseModel, Field


class JSONRPCRequest(BaseModel):
    """
    JSON-RPC 2.0 请求体模型。

    字段说明：
      - jsonrpc: 协议版本，固定 "2.0"
      - method: 调用的方法名（group_chat | generate_summary）
      - params: 方法参数
      - id: 请求标识，响应中需原样返回
    """
    jsonrpc: str = "2.0"
    method: str
    params: Dict[str, Any] = Field(default_factory=dict)
    id: str = ""


# ============================================================================
# LLM 客户端获取（从 app.state 或新建）
# ============================================================================

def _resolve_llm_client(request: Request, default_model: Dict[str, Any] = None) -> BaseAgent:
    """
    获取 LLM 客户端实例。
    优先使用请求中的 DB 默认模型配置，无配置时回退到 app.state 缓存的空客户端。

    Args:
        request: FastAPI Request 对象
        default_model: 数据库默认模型 {"model", "base_url", "api_key", "provider"}

    Returns:
        BaseAgent: LLM 客户端实例
    """
    # 每次请求优先用 DB 默认模型创建新实例，不使用启动时的空缓存
    if default_model and default_model.get("api_key"):
        return BaseAgent(
            api_key=default_model.get("api_key", ""),
            base_url=default_model.get("base_url", ""),
            model=default_model.get("model", ""),
            provider=default_model.get("provider", ""),
        )

    app_state = request.app.state
    llm_client = getattr(app_state, "llm_client", None)
    if llm_client is None:
        logger.warning("无 LLM 配置，创建空客户端（仅角色绑定模型可用）")
        llm_client = BaseAgent()
    return llm_client


# ============================================================================
# 群聊工作流执行器（真实 LangGraph 调用，替代 Mock）
# ============================================================================

async def _execute_group_chat(
    params: Dict[str, Any],
    llm_client: BaseAgent,
) -> AsyncIterator[Dict[str, Any]]:
    """
    执行群聊工作流：构造初始状态 → 编译 LangGraph 图 → 流式执行。

    流式输出机制：
      1. 创建 asyncio.Queue 作为 LLM chunk 的流式通道
      2. 通过 contextvars 将 llm_client 和 queue 注入到工作流节点中
      3. 在后台任务中运行 graph.astream(state)，节点内部会向 queue 推送 chunk
      4. 主协程从 queue 读取 chunk 并逐条 yield
      5. 图执行完成后，从最终 state 中提取 round_end 和 final_summary 事件

    Args:
        params: JSON-RPC 请求中的 params 字典，包含 thread_id、agents 等
        llm_client: LLM 客户端实例

    Yields:
        Dict: 流式事件（chunk / done / round_end / summary）
    """
    thread_id = params.get("thread_id", "unknown")
    # run_id：一次用户消息的独立执行 ID。checkpoint 必须用 run_id，
    # 不能只用 groupId(thread_id)，否则连续两条消息会串状态。
    run_id = params.get("run_id") or params.get("_messageId") or thread_id
    chat_type = params.get("chat_type", "group")
    agents = params.get("agents", [])
    user_message = params.get("user_message", "")
    trace_id = get_trace_id()
    message_id = params.get("_messageId", "")

    # Session 复用：同一 thread_id 返回同一 sessionId（会话级）
    session_id = _session_manager.get_or_create_session(thread_id)
    _session_manager.update_session_state(session_id, {"state": "generating"})

    logger.info(
        "[%s] group_chat 开始 —— thread_id=%s, run_id=%s, chat_type=%s, session_id=%s, "
        "message_id=%s, agents=%s, sender_name=%s, user_message_len=%d, history_count=%d, max_rounds=%d",
        trace_id, thread_id, run_id, chat_type, session_id, message_id,
        [a.get("name", "?") for a in agents],
        params.get("sender_name", ""),
        len(user_message),
        len(params.get("history_messages", [])),
        params.get("max_rounds", 5),
    )

    # ---- 从 params 构造 GroupChatState 初始状态 ----
    initial_state: Dict[str, Any] = {
        "thread_id": params.get("thread_id", ""),
        "run_id": str(run_id),
        "group_context": params.get("group_context", {}),
        "agents": params.get("agents", []),
        "user_message": params.get("user_message", ""),
        "sender_name": params.get("sender_name", ""),  # 防自问自答：消息发送者
        "history_messages": params.get("history_messages", []),
        "summary_context": params.get("summary_context", {}),
        "chat_type": params.get("chat_type", "group"),
        # 舞台打开才驱动 OAC；关闭时 agent 不 inject，交由前端浏览器 TTS
        "avatar_drive": bool(params.get("avatar_drive", False)),
        "liveact_mode": str(params.get("liveact_mode", "api")),
        "memory_context": "",
        "memory_ids": [],
        "web_search_context": "",
        "scrape_triggered": False,
        # 以下字段由 entry_node 初始化，此处提供空默认值
        "responders": [],
        "response_mode": "parallel",
        "agent_responses": [],
        "current_topic": "",
        "topic_key_points": [],
        "topic_open_questions": [],
        "need_topic_switch": False,
        "new_topic_label": "",    # FP11 新增
        "switch_type": "",        # FP11 新增
        "system_reminder": "",    # FP11 新增
        "round_index": 1,
        "max_rounds": params.get("max_rounds", 5),
        "should_continue": True,
        "l1_notes": {},
        "l1_history": [],          # FP11 新增
        "l2_summaries": [],        # FP11 新增
        "l3_overview": "",         # FP11 L3 全局综述
        "final_summary": "",
        "memory_context": "",         # I13 Memory 注入历史记忆文本
        "window_overflow": False,     # I12 窗口溢出触发标志
        "ingested_rounds": [],        # I12 已被 ingest 的轮次列表
        "last_ingest_id": "",         # I12 最近一次 ingest ID
    }
    logger.info(
        "[%s] 初始状态构造完成，字段数=%d，graph 编译中...",
        trace_id, len(initial_state),
    )
    logger.info(
        "[%s] LiveAct 参数: avatar_drive=%s, liveact_mode=%s",
        trace_id, initial_state.get("avatar_drive"), initial_state.get("liveact_mode"),
    )

    # ---- 创建流式队列，用于 agent_node 向本生成器推送 LLM chunk ----
    stream_queue: asyncio.Queue = asyncio.Queue()

    # 导入 contextvars 设置函数并注入当前请求上下文
    from src.graph.nodes import set_llm_client, set_stream_queue
    set_llm_client(llm_client)
    set_stream_queue(stream_queue)

    # ---- 编译 LangGraph 图 ----
    from src.graph.builder import build_graph, build_private_graph
    use_private = str(params.get("chat_type", "group")).lower() == "private"
    graph = build_private_graph() if use_private else build_graph()
    logger.info(
        "[%s] graph 编译完成（%s），开始流式执行, run_id=%s",
        trace_id,
        "private_chat" if use_private else "group_chat",
        run_id,
    )

    # 用于收集最终 state 的容器
    final_state: Dict[str, Any] = {}

    async def _run_graph() -> None:
        """
        后台任务：执行 LangGraph 图的 astream。
        - 若有历史 checkpoint 则从断点续传
        - 若无则从 initial_state 全新开始
        """
        nonlocal final_state
        node_order: list[str] = []

        # ---- checkpoint key = run_id（一次用户消息一次独立执行）----
        # 不再用 groupId 作为 checkpoint thread_id，避免跨消息状态串线。
        config = {"configurable": {"thread_id": str(run_id)}}
        last_state = await graph.aget_state(config)
        has_checkpoint = last_state is not None and last_state.values

        # 正常聊天发送：始终用完整 initial_state 开跑。
        # 仅当明确需要断点续跑且 next 非空时才 resume（当前产品路径默认全新）。
        if has_checkpoint and last_state.next:
            cp_values = last_state.values
            logger.info(
                "[%s] 🔄 检测到未完成 checkpoint，从断点续传 | run_id=%s, "
                "resume_from=%s, round=%s/%s, topic=%s",
                trace_id,
                run_id,
                last_state.next or "?",
                cp_values.get("round_index", "?"),
                cp_values.get("max_rounds", "?"),
                cp_values.get("current_topic", "?"),
            )
            final_state = dict(cp_values)
            input_data = {"user_message": user_message}
        else:
            if has_checkpoint:
                logger.info(
                    "[%s] ♻️ 存在已结束 checkpoint，忽略并全新启动 | run_id=%s",
                    trace_id, run_id,
                )
            logger.info(
                "[%s] 🆕 全新启动 | thread_id=%s, run_id=%s, chat_type=%s, agents=%s, "
                "topic=%s, max_rounds=%d, history=%d 条, sender_name=%s",
                trace_id,
                thread_id,
                run_id,
                chat_type,
                [a.get("name", "?") for a in agents],
                params.get("group_context", {}).get("topic", ""),
                params.get("max_rounds", 5),
                len(params.get("history_messages", [])),
                params.get("sender_name", ""),
            )
            input_data = initial_state

        try:
            async for chunk in graph.astream(
                input_data,
                config=config,
            ):
                # chunk 是 {node_name: state_dict} 格式
                if isinstance(chunk, dict):
                    for node_name, node_output in chunk.items():
                        node_order.append(node_name)
                        if isinstance(node_output, dict):
                            final_state.update(node_output)
            logger.info(
                "[%s] graph.astream 完成 | mode=%s, 节点: %s | final_round=%s, "
                "responses=%d 条, should_continue=%s",
                trace_id,
                "续传" if has_checkpoint else "全新",
                " → ".join(node_order),
                final_state.get("round_index", "?"),
                len(final_state.get("agent_responses", [])),
                final_state.get("should_continue", "?"),
            )
            logger.info(
                "[%s] LangGraph 图执行完成，thread_id=%s, session_id=%s",
                trace_id, thread_id, session_id,
            )
        except Exception as e:
            logger.error(
                "[%s] LangGraph 图执行失败: thread_id=%s, error=%s",
                trace_id, thread_id, str(e),
                exc_info=True,
            )
            _session_manager.mark_failed(session_id)
            # 推送错误事件到流式队列，通知客户端
            await stream_queue.put({
                "type": "error",
                "message": f"工作流执行失败: {str(e)}",
            })
        finally:
            # 推送哨兵值，通知主协程队列已结束
            await stream_queue.put(None)

    # ---- 启动后台任务执行图 ----
    graph_task = asyncio.create_task(_run_graph())

    # ---- 主协程：从队列读取 LLM chunk 并逐条 yield ----
    # 带心跳：超过 15 秒无数据则推送 ping 事件，防止代理层读超时断开
    _yield_seq = 0
    try:
        while True:
            try:
                item = await asyncio.wait_for(stream_queue.get(), timeout=15)
            except asyncio.TimeoutError:
                yield {"type": "ping", "content": ""}
                continue

            # 检查哨兵值（None 表示图执行完成）
            if item is None:
                break

            # 逐条 yield LLM chunk / done 事件给客户端
            _yield_seq += 1
            logger.info(
                "[TRACE-CHUNK] YIELD #%d | type=%s | agent=%s | content=%r",
                _yield_seq,
                item.get("type", "?"),
                item.get("agent_name", "?"),
                item.get("content", "")[:40] if item.get("type") == "chunk" else "-",
            )
            yield item
            stream_queue.task_done()

        # ---- 图执行完成，等待后台任务 ----
        await graph_task

        # ---- 从最终 state 中提取 round_end 和 final_summary 事件 ----
        round_index = final_state.get("round_index", 1)
        l1_notes = final_state.get("l1_notes", {})
        l1_history = final_state.get("l1_history", [])
        l2_summaries = final_state.get("l2_summaries", [])
        l3_overview = final_state.get("l3_overview", "")
        final_summary = final_state.get("final_summary", "")
        system_reminder = final_state.get("system_reminder", "")

        # FP11：如果存在系统提醒消息（drift 跑题），推送给客户端
        if system_reminder:
            yield {
                "type": "system_reminder",
                "content": system_reminder,
            }

        # 推送最终总结事件（含 L2 摘要 + L3 综述）
        # 注意：L1 笔记已由 reflect_node 每轮即时推送，此处只发 final_summary
        if final_summary:
            yield {
                "type": "summary",
                "content": final_summary,
                "l2_summaries": l2_summaries,
                "l3_overview": l3_overview,
            }
        else:
            logger.warning(
                "group_chat 完成但 final_summary 为空，thread_id=%s",
                thread_id,
            )

        _session_manager.mark_completed(session_id)

        logger.info(
            "[%s] group_chat 流式响应完成 —— thread_id=%s, session_id=%s, 轮次=%d",
            trace_id, thread_id, session_id, round_index,
        )

    except asyncio.CancelledError:
        # 客户端断开连接：取消后台任务，标记 session 为 interrupted
        logger.warning(
            "[%s] group_chat 流式响应被取消（客户端断开），thread_id=%s",
            trace_id, thread_id,
        )
        _session_manager.update_session_state(session_id, {"state": "interrupted"})
        graph_task.cancel()
        try:
            await graph_task
        except asyncio.CancelledError:
            pass
        raise
    except Exception as e:
        logger.error(
            "[%s] group_chat 流式响应异常: thread_id=%s, error=%s",
            trace_id, thread_id, str(e),
            exc_info=True,
        )
        _session_manager.mark_failed(session_id)
        # 确保取消后台任务
        if not graph_task.done():
            graph_task.cancel()
            try:
                await graph_task
            except asyncio.CancelledError:
                pass
        yield {
            "type": "error",
            "message": f"流式响应异常: {str(e)}",
        }


# ============================================================================
# 摘要生成执行器
# ============================================================================

async def _execute_generate_summary(
    params: Dict[str, Any],
    llm_client: BaseAgent,
) -> AsyncIterator[Dict[str, Any]]:
    """
    chat_server 发起的 L2 话题摘要生成请求（FP11）。

    将多个轮次的 L1 笔记合并，调用 LLM 生成结构化 L2 话题摘要 JSON。
    此方法为独立调用，不走完整 LangGraph 工作流。

    L2 输出格式（JSON）：
      {
        "topic": "量子隧穿基本原理",
        "round_range": "2-5",
        "summary": "一段连贯的段落总结该话题的讨论过程与结论",
        "conclusions": ["结论1", "结论2"],
        "disagreements_resolved": ["已解决的争议"],
        "disagreements_open": []
      }

    Args:
        params: 包含 group_id、topic、l1_notes[] 等摘要参数
        llm_client: LLM 客户端实例

    Yields:
        Dict: 包含 L2 摘要的事件
    """
    group_id = params.get("group_id", "")
    topic = params.get("topic", "未指定话题")
    l1_notes_list = params.get("l1_notes", [])
    round_range = params.get("round_range", "")

    logger.info(
        "generate_summary 开始执行 —— group_id=%s，topic=%s，L1 笔记数=%d",
        group_id,
        topic,
        len(l1_notes_list),
    )

    # 若无 L1 笔记，直接返回空摘要
    if not l1_notes_list:
        logger.warning("generate_summary：无 L1 笔记，返回空摘要")
        yield {
            "type": "summary",
            "topic": topic,
            "content": json.dumps({
                "topic": topic,
                "round_range": round_range,
                "summary": "（无 L1 笔记）",
                "conclusions": [],
                "disagreements_resolved": [],
                "disagreements_open": [],
            }, ensure_ascii=False),
            "round_range": round_range,
        }
        return

    # ---- 计算 round_range（若未传入） ----
    if not round_range:
        round_numbers = [n.get("round", 0) for n in l1_notes_list if n.get("round")]
        if round_numbers:
            round_range = f"{min(round_numbers)}-{max(round_numbers)}"
        else:
            round_range = "?"

    # ---- 构建 L1 笔记文本供 LLM 使用 ----
    l1_text_parts = []
    for note in l1_notes_list:
        r = note.get("round", "?")
        summary = note.get("summary", "")
        key_pts = note.get("key_points", [])
        l1_text_parts.append(
            f"第{r}轮：\n"
            f"  摘要：{summary}\n"
            f"  关键点：{'; '.join(key_pts) if key_pts else '无'}"
        )
    l1_combined = "\n".join(l1_text_parts)

    try:
        # 注入 LLM 客户端到上下文
        from src.graph.nodes import set_llm_client, set_stream_queue, _extract_json
        set_llm_client(llm_client)
        set_stream_queue(None)

        l2_prompt = (
            f"请基于以下关于「{topic}」的多轮讨论笔记，生成 L2 话题摘要。\n\n"
            f"## 各轮次 L1 笔记\n\n{l1_combined}\n\n"
            "请用 JSON 格式输出话题摘要。"
        )

        l2_schema = {
            "name": "l2_topic_summary",
            "schema": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string"},
                    "round_range": {"type": "string"},
                    "summary": {"type": "string"},
                    "conclusions": {"type": "array", "items": {"type": "string"}},
                    "disagreements_resolved": {"type": "array", "items": {"type": "string"}},
                    "disagreements_open": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["topic", "round_range", "summary", "conclusions", "disagreements_resolved", "disagreements_open"],
                "additionalProperties": False,
            },
        }

        messages = [{"role": "user", "content": l2_prompt}]
        l2_response = await llm_client.chat_sync(
            messages=messages,
            max_tokens=800,
            json_mode=True,
            json_schema=l2_schema,
        )

        if l2_response:
            parsed = _extract_json(l2_response)
            if parsed and isinstance(parsed, dict):
                l2_json = parsed
            else:
                logger.error("generate_summary：未找到 JSON，使用原始文本")
                l2_json = {
                    "topic": topic,
                    "round_range": round_range,
                    "summary": l2_response[:500],
                    "conclusions": [],
                    "disagreements_resolved": [],
                    "disagreements_open": [],
                }
        else:
            logger.warning("generate_summary：LLM 返回空内容")
            l2_json = {
                "topic": topic,
                "round_range": round_range,
                "summary": f"关于「{topic}」的讨论总结",
                "conclusions": [],
                "disagreements_resolved": [],
                "disagreements_open": [],
            }

        l2_content = _json_l2.dumps(l2_json, ensure_ascii=False)
        logger.info(
            "generate_summary 完成 —— topic=%s，内容长度=%d",
            topic,
            len(l2_content),
        )

        yield {
            "type": "summary",
            "topic": topic,
            "content": l2_content,
            "round_range": round_range,
        }

    except Exception as e:
        logger.error(
            "generate_summary 执行失败: %s",
            str(e),
            exc_info=True,
        )
        yield {
            "type": "error",
            "topic": topic,
            "message": f"L2 摘要生成失败: {str(e)}",
        }


async def _execute_generate_overview(
    params: Dict[str, Any],
    llm_client: BaseAgent,
) -> AsyncIterator[Dict[str, Any]]:
    """
    chat_server 异步发起的 L3 全局综述生成请求（FP11）。

    将所有 L2 话题摘要合并，调用 LLM 生成 L3 全局综述 JSON。
    此方法由 chat_server 的 SummaryService.maybeTriggerL3() 异步调用。

    L3 输出格式（JSON）：
      {
        "session_id": "chat_001",
        "overview": "本次讨论了三个子话题...",
        "knowledge_graph": {"话题A": ["知识点1"], "话题B": ["知识点2"]},
        "updated_at": "ISO 8601"
      }

    Args:
        params: 包含 group_id、l2_summaries[] 等摘要参数
        llm_client: LLM 客户端实例

    Yields:
        Dict: 包含 L3 综述的事件
    """
    group_id = params.get("group_id", "")
    thread_id = params.get("thread_id", group_id)
    l2_summaries = params.get("l2_summaries", [])

    logger.info(
        "generate_overview 开始执行 —— group_id=%s，L2 摘要数=%d",
        group_id,
        len(l2_summaries),
    )

    if not l2_summaries:
        logger.warning("generate_overview：无 L2 摘要，返回空综述")
        yield {
            "type": "overview",
            "content": "",
            "message": "无 L2 摘要，无法生成 L3 综述",
        }
        return

    # ---- 构建 L2 摘要文本 ----
    l2_text_parts = []
    for l2 in l2_summaries:
        topic_name = l2.get("topic", "未命名")
        summary = l2.get("summary", "")
        conclusions = l2.get("conclusions", [])
        part = f"话题「{topic_name}」：{summary}"
        if conclusions:
            part += "\n结论：" + "；".join(conclusions)
        l2_text_parts.append(part)
    l2_combined = "\n\n".join(l2_text_parts)

    try:
        from src.graph.nodes import set_llm_client, set_stream_queue, _extract_json
        set_llm_client(llm_client)
        set_stream_queue(None)

        import json as _json_l3

        l3_prompt = (
            "你是一个知识综述助手。请基于以下多个子话题的讨论摘要，"
            "生成一份全局综述。\n\n"
            "## 子话题摘要\n\n"
            f"{l2_combined}\n\n"
            "请用 JSON 格式输出全局综述。"
        )

        l3_schema = {
            "name": "l3_overview",
            "schema": {
                "type": "object",
                "properties": {
                    "session_id": {"type": "string"},
                    "overview": {"type": "string"},
                    "knowledge_graph": {
                        "type": "object",
                        "additionalProperties": {"type": "array", "items": {"type": "string"}},
                    },
                    "updated_at": {"type": "string"},
                },
                "required": ["session_id", "overview", "knowledge_graph", "updated_at"],
                "additionalProperties": False,
            },
        }

        messages = [{"role": "user", "content": l3_prompt}]
        l3_response = await llm_client.chat_sync(
            messages=messages,
            max_tokens=1000,
            json_mode=True,
            json_schema=l3_schema,
        )

        if l3_response:
            parsed = _extract_json(l3_response)
            if parsed and isinstance(parsed, dict):
                l3_content = _json_l3.dumps(parsed, ensure_ascii=False)
                logger.info(
                    "generate_overview 完成 —— overview=%s",
                    parsed.get("overview", "")[:100],
                )
            else:
                logger.error("generate_overview：未找到 JSON，使用降级")
                l3_content = _json_l3.dumps({
                    "session_id": thread_id,
                    "overview": "（L3 综述生成格式异常）",
                    "knowledge_graph": {},
                    "updated_at": "",
                }, ensure_ascii=False)
        else:
            logger.warning("generate_overview：LLM 返回空")
            l3_content = _json_l3.dumps({
                "session_id": thread_id,
                "overview": f"本次讨论了 {len(l2_summaries)} 个子话题",
                "knowledge_graph": {},
                "updated_at": "",
            }, ensure_ascii=False)

        yield {
            "type": "overview",
            "group_id": group_id,
            "content": l3_content,
        }

    except Exception as e:
        logger.error(
            "generate_overview 执行失败: %s",
            str(e),
            exc_info=True,
        )
        yield {
            "type": "error",
            "group_id": group_id,
            "message": f"L3 综述生成失败: {str(e)}",
        }


# ============================================================================
# 路由定义
# ============================================================================

@router.get("/health")
async def health_check() -> Dict[str, str]:
    """
    健康检查端点。

    GET /health 返回服务运行状态，用于 Docker 健康检查或负载均衡探测。

    Returns:
        Dict: {"status": "ok"} 表示服务正常运行
    """
    logger.debug("健康检查请求")
    return {"status": "ok"}


@router.post("/rpc")
async def rpc_handler(request: Request):
    """
    JSON-RPC 2.0 主端点。

    接收 chat_server 发来的 JSON-RPC 请求，根据 method 字段路由到对应的处理函数。
    返回流式 JSONL 响应（StreamingJSONLResponse）。

    支持的 method:
      - "group_chat": 群聊主流程（执行完整 LangGraph 工作流，流式输出）
      - "generate_summary": L2 摘要生成（独立调用 summary_node）

    Args:
        request: FastAPI Request 对象

    Returns:
        StreamingResponse: 流式 JSONL 响应

    Raises:
        HTTPException 400: JSON 解析失败或协议格式错误
    """
    # ---- 解析请求体 ----
    try:
        body = await request.json()
        logger.info(f"pc-解析body========================:{body}")
    except json.JSONDecodeError as e:
        logger.error("JSON-RPC 请求体解析失败: %s", str(e))
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {str(e)}")

    # ---- 从请求头提取 traceId ----
    trace_id = request.headers.get(TRACE_ID_HEADER, "")
    if not trace_id:
        # 从 JSON-RPC params 中尝试获取
        params_preview = body.get("params", {})
        if isinstance(params_preview, dict):
            trace_id = params_preview.get("_traceId", "")
    if not trace_id:
        import uuid
        trace_id = uuid.uuid4().hex[:8]
    trace_id_var.set(trace_id)

    # ---- 验证 JSON-RPC 协议字段 ----
    jsonrpc_version = body.get("jsonrpc", "")
    if jsonrpc_version != "2.0":
        logger.error("[%s] JSON-RPC 协议版本错误: %s", trace_id, jsonrpc_version)
        raise HTTPException(
            status_code=400,
            detail="Invalid JSON-RPC version, expected '2.0'",
        )

    method = body.get("method", "")
    if not method:
        logger.error("[%s] JSON-RPC method 字段为空", trace_id)
        raise HTTPException(status_code=400, detail="Missing 'method' field")

    params = body.get("params", {})
    request_id = body.get("id", "")

    logger.info("[%s] JSON-RPC 请求: method=%s, id=%s", trace_id, method, request_id)

    # ---- 获取 LLM 客户端（优先使用 DB 默认模型配置） ----
    default_model = params.get("default_model", {})
    llm_client = _resolve_llm_client(request, default_model if default_model else None)

    # ---- 根据 method 路由到对应处理函数 ----
    if method == "group_chat":
        from src.graph.nodes import set_redis_client
        redis_client = getattr(request.app.state, "redis_client", None)
        if redis_client:
            set_redis_client(redis_client)
        # 兼容：若 context 已标 private，仍走同一执行器（内部选私聊图）
        event_generator = _execute_group_chat(params, llm_client)
    elif method == "private_chat":
        from src.graph.nodes import set_redis_client
        redis_client = getattr(request.app.state, "redis_client", None)
        if redis_client:
            set_redis_client(redis_client)
        # 强制私聊语义：独立 method，便于日志与观测
        params = dict(params) if isinstance(params, dict) else {}
        params["chat_type"] = "private"
        params["max_rounds"] = 1
        logger.info("[%s] 路由 private_chat → 私聊快路径图", trace_id)
        event_generator = _execute_group_chat(params, llm_client)
    elif method == "generate_summary":
        event_generator = _execute_generate_summary(params, llm_client)
    elif method == "generate_overview":
        event_generator = _execute_generate_overview(params, llm_client)
    else:
        logger.error("不支持的 JSON-RPC method: %s", method)
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported method: {method}",
        )

    # ---- 返回流式 JSONL 响应 ----
    return _stream_handler.response(event_generator)
