"""
LangGraph 工作流节点模块

定义群聊工作流中的 7 个核心节点函数，每个节点负责一个明确的处理阶段。
同时包含条件边判定函数 route_to_agents / decide_next，供 builder.py 使用。

FP17 更新节点流程：
    entry → router → agent_decision → agent_response → collect → topic_guard → reflect → summary

并发/顺序控制：router 决定发言人和模式，agent_decision 负责全员自主判断发言意愿，
agent_response 内部根据 response_mode 使用 asyncio.gather（parallel）或 for 循环（sequential）执行多角色回复生成。

流式输出机制：
    使用 contextvars 传递 stream_queue（asyncio.Queue），agent_decision 推送 silence 事件，
    agent_response 节点在生成回复时将每个 LLM chunk 推入队列，由 routes.py 中的流式生成器读取并
    通过 StreamingJSONLResponse 推送给客户端。
"""

import asyncio
import base64 as b64
import io
import json
import logging
import random
import re
import uuid
import wave
from typing import Any, Dict, List, Optional

import httpx
from src.agents.base import BaseAgent
from src.graph.state import GroupChatState
from src.config.silence_corpus import get_silence_phrase

logger = logging.getLogger(__name__)

# ============================================================================
# 常量定义
# ============================================================================

# 线性（顺序）发言模式触发关键词列表
# 用户消息包含以下任一模式时，response_mode 设为 "sequential"
SEQUENTIAL_KEYWORDS = [
    r"先.*再",       # "先让A说再让B补充"
    r"接着让",       # "接着让B来回答"
    r"然后让",       # "然后让C说两句"
    r".*说完.*再",   # "A说完B再说"
    r"逐个",         # "逐个回答"
    r"依次",         # "依次发言"
    r"按顺序",       # "按顺序来"
]

# ============================================================================
# contextvars：跨节点传递 LLM 客户端和流式队列
# LangGraph 节点的 state 参数无法传递额外对象，使用 contextvars 绕过。
# ============================================================================

import contextvars

# _llm_client_ctx: 全局 LLM 客户端引用，由 routes.py 在每次请求时设置
_llm_client_ctx: contextvars.ContextVar[Optional[BaseAgent]] = (
    contextvars.ContextVar("llm_client", default=None)
)

# _stream_queue_ctx: 流式事件队列，agent_node 向其中推送 chunk，routes.py 从中读取
_stream_queue_ctx: contextvars.ContextVar[Optional[asyncio.Queue]] = (
    contextvars.ContextVar("stream_queue", default=None)
)

# _redis_client_ctx: Redis 客户端引用，由 routes.py 在每次请求时设置
# 用于从 Redis 读取/写入群聊历史消息（与 Java chat_server 共享同一 Redis）
_redis_client_ctx: contextvars.ContextVar[Optional[Any]] = (
    contextvars.ContextVar("redis_client", default=None)
)


def set_llm_client(client: BaseAgent) -> None:
    """设置当前请求上下文的 LLM 客户端实例。"""
    _llm_client_ctx.set(client)


def set_redis_client(client: Any) -> None:
    """设置当前请求上下文的 Redis 客户端实例（redis.asyncio.Redis）。"""
    _redis_client_ctx.set(client)


def _get_redis_client() -> Optional[Any]:
    """获取当前请求上下文的 Redis 客户端，可能为 None（Redis 未连接）。"""
    return _redis_client_ctx.get()


# Redis Key 格式：与 Java chat_server RedisService 保持一致
# chat:group:{groupId}:messages → 群聊消息 List
GROUP_CHAT_MSG_KEY = "chat:group:%s:messages"


def set_stream_queue(queue: asyncio.Queue) -> None:
    """设置当前请求上下文的流式事件队列。"""
    _stream_queue_ctx.set(queue)


def _get_llm_client() -> BaseAgent:
    """
    获取当前请求上下文的 LLM 客户端。
    若未设置则创建一个新的（独立请求场景的降级策略）。
    """
    client = _llm_client_ctx.get()
    if client is None:
        client = BaseAgent()
        _llm_client_ctx.set(client)
    return client


def _get_stream_queue() -> Optional[asyncio.Queue]:
    """获取当前请求上下文的流式事件队列，可能为 None（非流式场景）。"""
    return _stream_queue_ctx.get()


async def emit_process(
    *,
    phase: str,
    content: str,
    level: str = "info",
    agent_name: str = "system",
    round_index: int = 0,
    extra: Optional[Dict[str, Any]] = None,
) -> None:
    """转发到 process_trace（舞台「内部动态」滚屏）。"""
    from src.enhance.process_trace import emit_process as _emit

    await _emit(
        _get_stream_queue(),
        phase=phase,
        content=content,
        level=level,
        agent_name=agent_name,
        round_index=round_index,
        extra=extra,
    )


# ============================================================================
# 辅助函数：角色查找
# ============================================================================

def _find_agent(agents: List[dict], agent_name: str) -> Optional[dict]:
    """
    在 agents 列表中按名称查找角色定义。

    Args:
        agents: 角色定义列表，每项含 name、system_prompt、tags
        agent_name: 要查找的角色名

    Returns:
        Optional[dict]: 匹配的角色定义，未找到返回 None
    """
    for agent in agents:
        if agent.get("name") == agent_name:
            return agent
    return None


def _find_host(agents: List[dict]) -> Optional[str]:
    """
    查找主持人角色名称。

    查找优先级（从高到低）：
      1. 检查 agent 的 is_host 字段是否为 true/1（数据库 group_members 表显式标记）
      2. name 中含"主持"字样
      3. tags 中含"host"标签
      4. 兜底：返回第一个角色的名称

    注意：is_host 可能来自数据库 INTEGER 类型（0/1）或 bool 类型，
    因此统一用 truthy 判断（排除 0 和 False），兼容多种数据源。

    Args:
        agents: 角色定义列表

    Returns:
        Optional[str]: 主持人角色名，agents 为空时返回 None
    """
    # 优先级 1：检查 is_host 字段（来自 group_members 表的显式标记）
    for agent in agents:
        is_host = agent.get("is_host", 0)
        # 兼容 int(1) 和 bool(True) 两种格式，排除 0 和 False
        if is_host and is_host != 0:
            name = agent.get("name", "")
            if name:
                logger.debug("_find_host：通过 is_host 字段找到主持人=%s", name)
                return name

    # 优先级 2：name 中含"主持"
    for agent in agents:
        name = agent.get("name", "")
        if "主持" in name:
            logger.debug("_find_host：通过名称'主持'找到主持人=%s", name)
            return name

    # 优先级 3：tags 中含"host"
    for agent in agents:
        tags = agent.get("tags", [])
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        if "host" in tags:
            name = agent.get("name", "")
            logger.debug("_find_host：通过 host 标签找到主持人=%s", name)
            return name

    # 优先级 4：兜底取第一个角色
    if agents:
        fallback_name = agents[0].get("name", "")
        logger.debug("_find_host：未找到明确主持人，兜底使用第一个角色=%s", fallback_name)
        return fallback_name
    return None


async def _refresh_history_from_redis(
    group_id: str, k: int = 20
) -> List[dict]:
    """
    从 Redis 读取群聊最近 K 条消息，作为 history_messages。

    Redis Key: chat:group:{group_id}:messages（与 Java chat_server 一致）
    消息格式: {"sender_type": "AGENT/USER", "sender_name": "...", "content": "...", "round": N, "created_at": "..."}

    Args:
        group_id: 群聊 ID（对应 thread_id）
        k: 获取最近 K 条消息

    Returns:
        List[dict]: 最近 K 条群聊消息列表（时间正序），Redis 不可用时返回空列表
    """
    redis_client = _get_redis_client()
    if redis_client is None:
        return []

    key = GROUP_CHAT_MSG_KEY % group_id
    try:
        size = await redis_client.llen(key)
        if not size or size == 0:
            return []

        start = max(0, size - k)
        items = await redis_client.lrange(key, start, size - 1)
        if not items:
            return []

        result: List[dict] = []
        for item in items:
            parsed = None
            if isinstance(item, dict):
                parsed = item
            elif isinstance(item, (str, bytes)):
                try:
                    parsed = json.loads(item if isinstance(item, str) else item.decode("utf-8"))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue
            if not isinstance(parsed, dict) or "content" not in parsed:
                continue
            result.append(parsed)

        # 归一化为内部格式（sender_type → role），与 _normalize_history 保持一致
        normalized = _normalize_history(result)
        logger.debug(
            "[redis] 从 Redis 读取群聊消息: key=%s, limit=%d, found=%d (原始=%d)",
            key, k, len(normalized), len(result),
        )
        return normalized
    except Exception as e:
        logger.warning("[redis] 读取群聊消息失败: key=%s, error=%s", key, str(e))
        return []


def _is_transient_error(error: Exception) -> bool:
    """判断是否为可重试的网络瞬时错误（连接中断、超时等）。"""
    msg = str(error).lower()
    return any(kw in msg for kw in (
        "peer closed connection",
        "incomplete chunked read",
        "remoteprotocolerror",
        "connection reset",
        "timeout",
        "read operation timed out",
    ))


def _now_iso() -> str:
    """返回当前时间的 ISO 8601 字符串（精确到秒）。"""
    from datetime import datetime, timezone, timedelta
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%dT%H:%M:%S+08:00")


def _extract_json(text: str) -> Optional[dict]:
    """
    从 LLM 返回文本中提取 JSON 对象。支持多种策略降级：

    策略 1: 整个文本就是合法 JSON → 直接解析
    策略 2: 匹配 ```json ... ``` 代码块
    策略 3: 匹配 ``` ... ``` 无语言标记代码块
    策略 4: 嵌套花括号匹配（支持多层嵌套）
    策略 5: 简单花括号匹配（兼容旧行为，匹配最深一层）

    Args:
        text: LLM 返回的原始文本

    Returns:
        Optional[dict]: 解析成功的 JSON 字典，失败返回 None
    """
    if not text or not text.strip():
        return None

    text = text.strip()

    # 策略 1：整个文本就是 JSON
    try:
        result = json.loads(text)
        if isinstance(result, dict):
            return result
    except json.JSONDecodeError:
        pass

    # 策略 2：```json ... ``` 代码块
    m = re.search(r"```json\s*([\s\S]*?)```", text)
    if m:
        try:
            result = json.loads(m.group(1).strip())
            if isinstance(result, dict):
                return result
        except json.JSONDecodeError:
            pass

    # 策略 3：``` ... ``` 无语言标记代码块
    m = re.search(r"```\s*([\s\S]*?)```", text)
    if m:
        try:
            result = json.loads(m.group(1).strip())
            if isinstance(result, dict):
                return result
        except json.JSONDecodeError:
            pass

    # 策略 4：嵌套花括号匹配（支持多层）
    # 找到第一个 { ，然后逐字符跟踪深度，找到匹配的 }
    start = text.find("{")
    if start >= 0:
        depth = 0
        in_string = False
        escape = False
        for i in range(start, len(text)):
            ch = text[i]
            if escape:
                escape = False
                continue
            if ch == '\\':
                escape = True
                continue
            if ch == '"' and not escape:
                in_string = not in_string
                continue
            if in_string:
                continue
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    candidate = text[start:i + 1]
                    try:
                        result = json.loads(candidate)
                        if isinstance(result, dict):
                            return result
                    except json.JSONDecodeError:
                        pass
                    break

    # 策略 5：简单花括号匹配兜底（兼容旧行为）
    m = re.search(r"\{[^{}]*\}", text)
    if m:
        try:
            result = json.loads(m.group())
            if isinstance(result, dict):
                return result
        except json.JSONDecodeError:
            pass

    return None


def _normalize_history(raw_history: List[dict]) -> List[dict]:
    """
    将 Java 后端发送的消息格式转换为 chat_agent 内部统一格式。

    Java 端消息格式（来自 ContextBuilder Redis/SQLite 查询）：
      {"sender_name": "物理学教授", "sender_type": "AGENT", "content": "...", "round": 1}
    前端直传格式：
      {"role": "user", "content": "..."}

    归一化后统一保留 role + content + sender_name 三个字段，
    role 由 sender_type 映射而来（USER→user, AGENT→assistant），
    sender_name 保留用于 agent_node 过滤自身消息。

    Args:
        raw_history: 原始历史消息列表（可能混有两种格式）

    Returns:
        List[dict]: 归一化后的消息列表，每项含 role、content、sender_name
    """
    normalized: List[dict] = []
    for m in raw_history:
        if not isinstance(m, dict) or "content" not in m:
            continue
        content = m.get("content", "")
        if not content or not str(content).strip():
            continue

        # 已有 role 字段 → 直接使用（来自前端或其他兼容源）
        if "role" in m:
            normalized.append({
                "role": m["role"],
                "content": content,
                "sender_name": m.get("sender_name", m.get("sender", "")),
            })
        else:
            # Java 后端格式：sender_type + sender_name → 映射为 role
            sender_type = str(m.get("sender_type", "")).upper()
            role = "assistant" if sender_type == "AGENT" else "user"
            normalized.append({
                "role": role,
                "content": content,
                "sender_name": str(m.get("sender_name", "")),
            })
    return normalized


def _build_enriched_system_prompt(agent_def: dict) -> str:
    """
    将角色档案字段拼装到 system_prompt 末尾，确保 AI 严格围绕人设扮演。

    从 agent_def 中提取 nickname、gender、birth_date、personality、hobbies，
    构建角色档案块并追加到原始 system_prompt 后。
    若所有档案字段均为空，直接返回原始 system_prompt。

    Args:
        agent_def: 角色定义字典，包含 system_prompt 及可选档案字段

    Returns:
        str: 拼装后的完整 system_prompt
    """
    base_prompt = agent_def.get("system_prompt", "")
    profile_parts: list[str] = []
    nickname = agent_def.get("nickname", "")
    gender = agent_def.get("gender", "")
    personality = agent_def.get("personality", "")
    hobbies = agent_def.get("hobbies", "")
    birth_date = agent_def.get("birth_date", "")
    if nickname:
        profile_parts.append(f"昵称：{nickname}")
    if gender:
        profile_parts.append(f"性别：{gender}")
    if birth_date:
        profile_parts.append(f"出生日期：{birth_date}")
    if personality:
        profile_parts.append(f"性格：{personality}")
    if hobbies:
        profile_parts.append(f"爱好：{hobbies}")
    if not profile_parts:
        return base_prompt
    profile_text = "\n".join(profile_parts)
    return (
        f"{base_prompt}\n\n"
        f"[你的角色档案，请严格据此扮演，不得偏离]\n"
        f"{profile_text}"
    )


# ============================================================================
#  TTS 格式重写节点：在 LLM 输出后、TTS 合成前执行
# ============================================================================

# 中方括号动作描写：[双手叉腰] / [星星眼] 等
_RE_BRACKET_ACTION = re.compile(r"\[[^\[\]]{2,80}]")
# Unicode 表情符号
_RE_EMOJI = re.compile(
    r"[\U0001F300-\U0001F9FF\U0001FA00-\U0001FA6F\U00002600-\U000027BF"
    r"\U0001F600-\U0001F64F\U0001F680-\U0001F6FF\u200D\uFE0F]"
)
# Markdown 代码块
_RE_CODE_BLOCK = re.compile(r"```[\s\S]*?```")
# 思考标签  response / thinking
_RE_THINKING_TAG = re.compile(r"</?thinking>", re.IGNORECASE)
# Markdown 格式标记
_RE_MD_BOLD = re.compile(r"\*\*(.+?)\*\*")
_RE_MD_ITALIC = re.compile(r"\*(.+?)\*")
_RE_MD_HEADING = re.compile(r"^#{1,6}\s+", re.MULTILINE)
# 多余空格
_RE_MULTI_SPACE = re.compile(r"[ ]{2,}")
# 句末无标点的行 → 补句号
_RE_NO_SENTENCE_END = re.compile(r"([^。！？！？\n])$")


def _rewrite_for_tts(raw_text: str, agent_nickname: str = "AI") -> str:
    """
    LLM 输出 → TTS 可播报纯文本的重写节点。

    处理策略（与 prompt 解耦）：
    1. 移除思考标签、代码块
    2. 移除中括号动作描写 [...]  
    3. 移除 emoji
    4. 移除 Markdown 格式标记（保留内容）
    5. 确保每句话以中文标点结尾
    6. 按换行输出，一行一句话
    """
    text = (raw_text or "").strip()
    if not text:
        return ""

    # 1. 移除思考标签和代码块
    text = _RE_THINKING_TAG.sub("", text)
    text = _RE_CODE_BLOCK.sub("", text)

    # 2. 移除中括号动作
    text = _RE_BRACKET_ACTION.sub("", text)

    # 3. 移除 emoji
    text = _RE_EMOJI.sub("", text)

    # 4. 移除 Markdown 格式标记（保留内容）
    text = _RE_MD_BOLD.sub(r"\1", text)
    text = _RE_MD_ITALIC.sub(r"\1", text)
    text = _RE_MD_HEADING.sub("", text)

    # 5. 按行处理，每行确保以中文标点结尾
    lines = text.split("\n")
    rewritten: list[str] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        line = _RE_MULTI_SPACE.sub(" ", line)
        # 如果行末没有中文句号/感叹号/问号，补句号
        if not _RE_NO_SENTENCE_END.search(line):
            line += "。"
        rewritten.append(line)

    logger.info(
        "[tts-rewrite] %s 回复已重写: %d→%d 字",
        agent_nickname, len(raw_text), len("".join(rewritten)),
    )
    return "\n".join(rewritten)


# ============================================================================
# Node 1: 入口节点（entry）
# ============================================================================

async def entry_node(state: GroupChatState) -> Dict[str, Any]:
    """
    入口节点：接收 JSON-RPC 传入的上下文，初始化工作流状态。

    职责：
      1. 从 state 提取 group_context、agents、user_message、history_messages
      2. 初始化 round_index：若 history 为空则为 1，否则为 history 最大轮次 + 1
      3. 初始化 current_topic 为 group_context.topic
      4. 将所有必填字段补全默认值（空列表/字典/False）
      5. 打 log.info 记录 thread_id 和 agents 数量，标记本轮正式开始

    Args:
        state: 当前状态字典（由 routes.py 从 JSON-RPC params 构造）

    Returns:
        Dict[str, Any]: 补全初始化字段后的状态更新字典
    """
    thread_id = state.get("thread_id", "unknown")
    agents = state.get("agents", [])
    group_context = state.get("group_context", {})
    # chat_server (Java) v2 发送分层结构 {"group_chat": [...], "private_chat": [...]}
    # v1 发送扁平 list。此处归一化为扁平消息列表，同时做格式兼容转换。
    raw_history = state.get("history_messages", [])
    if isinstance(raw_history, dict):
        merged: list[dict] = []
        merged.extend(raw_history.get("group_chat", []))
        merged.extend(raw_history.get("private_chat", []))
        raw_history = merged
    history_messages = _normalize_history(raw_history)
    user_message = state.get("user_message", "")
    logger.info(
        "[entry] 入口节点：接收请求参数，初始化工作流状态 | "
        "thread_id=%s, agents=%s, topic=%s, user_msg='%s', history=%d 条, max_rounds=%d",
        thread_id,
        [a.get("name", "?") for a in agents],
        group_context.get("topic", "") if group_context else "",
        user_message[:100] if user_message else "（空）",
        len(history_messages),
        state.get("max_rounds", 5),
    )
    await emit_process(
        phase="entry",
        content=f"收到请求 · {len(agents)} 角色 · 历史 {len(history_messages)} 条",
        agent_name="system",
        round_index=int(state.get("round_index") or 1),
    )
    # ---- 计算起始轮次 ----
    # 若 history 中存在 round 字段，取最大值 + 1（断点恢复场景）
    # 否则从 1 开始（全新会话）
    round_index = 1
    if history_messages:
        max_history_round = 0
        for msg in history_messages:
            if not isinstance(msg, dict):
                continue
            msg_round = msg.get("round", 0)
            if isinstance(msg_round, (int, float)) and msg_round > max_history_round:
                max_history_round = int(msg_round)
        if max_history_round > 0:
            round_index = max_history_round + 1
            logger.info(
                "入口节点：检测到历史轮次 max=%d，起始轮次设为 %d",
                max_history_round,
                round_index,
            )

    # ---- 初始化当前话题 ----
    # 优先从 group_context.topic 提取，若无则使用"未命名话题"
    current_topic = group_context.get("topic", "") if group_context else ""
    if not current_topic:
        current_topic = "未命名话题"

    # ---- 确定 max_rounds：优先传入值，默认 5 ----
    max_rounds = state.get("max_rounds", 5)
    if not isinstance(max_rounds, int) or max_rounds < 1:
        max_rounds = 5

    # 一对一 / 自由对话：禁止多轮群聊讨论，否则同一角色会连续发言（自问自答）
    chat_type = str(state.get("chat_type") or (group_context or {}).get("chat_type") or "group")
    if chat_type == "private" or len(agents) <= 1 or current_topic == "自由对话":
        max_rounds = 1
        logger.info(
            "[entry] 私聊/单角色，强制 max_rounds=1（避免自问自答）| chat_type=%s, agents=%d, topic=%s",
            chat_type,
            len(agents),
            current_topic,
        )

    logger.info(
        "[entry] 入口节点完成 | round_index=%d, topic=%s, max_rounds=%d, agents=%d 人 → router",
        round_index,
        current_topic,
        max_rounds,
        len(agents),
    )

    # ---- Memory 注入（人物记忆增强：chat_type + Top-N + memory_ids）----
    # 原则：任何失败只打日志，不阻断主回复；注入文本有字符预算。
    group_id = (
        (group_context or {}).get("group_id")
        or state.get("group_id")
        or thread_id
        or ""
    )
    scenario = group_context.get("scenario", "") if group_context else ""
    topic = group_context.get("topic", "") if group_context else ""
    run_id = str(state.get("run_id") or "")

    memory_context = ""
    memory_ids: list[str] = []
    stream_queue = _get_stream_queue()

    if group_id and thread_id:
        try:
            from src.config import BOT_AGENT_URL
            from src.enhance import build_memory_inject_context, trim_injected_text
            from src.mcp_client.client import MCPClient
            from src.mcp_client.memory import MemoryClient

            mcp = MCPClient(base_url=BOT_AGENT_URL)
            mem = MemoryClient(mcp, tenant_id=group_id)

            # 私聊强调人物偏好；群聊带角色标签，便于检索相关记忆
            inject_context = build_memory_inject_context(
                chat_type=chat_type,
                topic=topic,
                scenario=scenario,
                agents=agents,
                user_message=user_message,
                run_id=run_id,
            )
            # 私聊给略高预算（人物连续性更重要）；群聊保持默认
            budget = 2800 if chat_type == "private" else 2000

            detail = await mem.inject_detail(
                session_id=thread_id,
                project=group_id,
                context=inject_context,
                budget_tokens=budget,
            )
            raw_text = (detail or {}).get("injected_text") or ""
            memory_ids = list((detail or {}).get("memory_ids") or [])
            status = (detail or {}).get("status") or "unknown"
            memory_context = trim_injected_text(raw_text, budget_chars=int(budget * 1.5))

            logger.info(
                "[entry] Memory 注入完成 | group=%s, session=%s, status=%s, "
                "ids=%d, text_len=%d, run_id=%s",
                group_id, thread_id, status, len(memory_ids),
                len(memory_context), run_id or "-",
            )
            await emit_process(
                phase="memory",
                content=(
                    f"记忆注入完成 · status={status} · "
                    f"{len(memory_ids)} 条 · {len(memory_context)} 字"
                    if memory_context or memory_ids
                    else f"记忆注入完成 · status={status} · 无命中"
                ),
                level="info" if (memory_context or memory_ids or status == "ok") else "warn",
                agent_name="system",
                round_index=round_index,
            )

            # 向前端推送记忆引用（不写入消息正文，避免污染气泡）
            if stream_queue and memory_ids:
                await stream_queue.put({
                    "agent_name": "system",
                    "type": "memory_refs",
                    "content": "",
                    "memory_ids": memory_ids,
                    "round": round_index,
                    "run_id": run_id,
                })
        except Exception as e:
            logger.error(
                "[entry] Memory 注入失败（不影响主流程）: group=%s, error=%s",
                group_id, e, exc_info=True,
            )
            await emit_process(
                phase="memory",
                content=f"记忆注入失败（已降级）: {str(e)[:160]}",
                level="error",
                agent_name="system",
                round_index=round_index,
            )

    # ---- 聊天触发采集：命中意图则异步提交，绝不阻塞 SSE 图 ----
    scrape_triggered = False
    try:
        from src.enhance import (
            extract_scrape_keyword,
            needs_scrape_job,
            scrape_ack_text,
            trigger_scrape_job,
        )

        if needs_scrape_job(user_message):
            kw = extract_scrape_keyword(user_message)
            logger.info(
                "[entry] 命中采集意图，异步提交任务 | keyword='%s', group=%s, run_id=%s",
                kw, group_id, run_id or "-",
            )
            scrape_result = await trigger_scrape_job(
                group_id=str(group_id),
                keyword=kw,
                run_id=run_id,
                session_id=thread_id,
                source="xhs",
            )
            scrape_triggered = bool(scrape_result.get("accepted"))
            await emit_process(
                phase="scrape",
                content=(
                    f"已提交采集任务 · 关键词「{kw}」"
                    if scrape_triggered
                    else f"采集未接受 ·「{kw}」: {str(scrape_result.get('error') or 'unknown')[:120]}"
                ),
                level="info" if scrape_triggered else "warn",
                agent_name="system",
                round_index=round_index,
                extra={"keyword": kw, "accepted": scrape_triggered},
            )
            # 系统提醒事件：前端可展示状态条；正式结果由 server 回灌消息
            if stream_queue:
                await stream_queue.put({
                    "agent_name": "system",
                    "type": "scrape_job",
                    "content": scrape_ack_text(
                        kw,
                        scrape_triggered,
                        error=str(scrape_result.get("error") or ""),
                    ),
                    "accepted": scrape_triggered,
                    "keyword": kw,
                    "round": round_index,
                    "run_id": run_id,
                })
    except Exception as e:
        logger.error("[entry] 采集任务提交异常（已降级）: %s", e, exc_info=True)
        await emit_process(
            phase="scrape",
            content=f"采集提交异常（已降级）: {str(e)[:160]}",
            level="error",
            agent_name="system",
            round_index=round_index,
        )

    # ---- 返回完整的状态更新 ----
    # LangGraph 会将返回的字典合并到状态中，已有字段保留传入值
    return {
        "thread_id": thread_id,
        "run_id": run_id,
        "group_context": group_context,
        "agents": agents,
        "user_message": user_message,
        "sender_name": state.get("sender_name", ""),  # 防自问自答：保留消息发送者
        "chat_type": str(state.get("chat_type") or (group_context or {}).get("chat_type") or "group"),
        "avatar_drive": bool(state.get("avatar_drive", False)),
        "history_messages": history_messages,
        "summary_context": state.get("summary_context", {}),
        # 路由区初始值（空列表，router 会填充）
        "responders": [],
        "response_mode": "parallel",
        # 回复收集区初始值（空列表，agent_node 会填充）
        "agent_responses": [],
        # 话题区初始值
        "current_topic": current_topic,
        "topic_key_points": state.get("topic_key_points", []),
        "topic_open_questions": state.get("topic_open_questions", []),
        "need_topic_switch": False,
        "new_topic_label": "",
        "switch_type": "",
        "system_reminder": "",
        # 控制区初始值
        "round_index": round_index,
        "max_rounds": max_rounds,
        "should_continue": True,
        # FP17 发言决策区初始值（agent_decision 会填充）
        "forced_responders": state.get("forced_responders", []),
        "agent_decisions": state.get("agent_decisions", []),
        "silence_messages": state.get("silence_messages", []),
        # 摘要区初始值
        "l1_notes": state.get("l1_notes", {}),
        "l1_history": state.get("l1_history", []),
        "l2_summaries": state.get("l2_summaries", []),
        "l3_overview": state.get("l3_overview", ""),
        "final_summary": state.get("final_summary", ""),
        # 记忆 / 增强区
        "memory_context": memory_context,
        "memory_ids": memory_ids,
        "web_search_context": "",
        "scrape_triggered": scrape_triggered,
    }


async def private_entry_node(state: GroupChatState) -> Dict[str, Any]:
    """
    私聊入口节点：复用 entry 初始化，但强制单角色一问一答。

    跳过群聊 router / agent_decision / reflect 多轮语义：
    直接把唯一 agent 设为 responders，max_rounds=1。
    """
    base = await entry_node(state)
    agents = state.get("agents", []) or []
    agent_names = [a.get("name", "") for a in agents if a.get("name")]
    if not agent_names:
        logger.error("[private_entry] 私聊无可用角色，responders 为空")
        responders: list[str] = []
    else:
        if len(agent_names) > 1:
            logger.warning(
                "[private_entry] 私聊检测到多个角色 %s，兜底仅使用第一个",
                agent_names,
            )
        responders = [agent_names[0]]

    base["responders"] = responders
    base["forced_responders"] = list(responders)
    base["max_rounds"] = 1
    base["should_continue"] = False
    base["response_mode"] = "sequential"
    logger.info(
        "[private_entry] 私聊入口完成 | responders=%s, max_rounds=1 → agent_response",
        responders,
    )
    return base


# ============================================================================
# Node 2: 路由节点（router）—— FP17 简化版
# ============================================================================

async def router_node(state: GroupChatState) -> Dict[str, Any]:
    """
    路由节点（Router）：解析 @mention，决定候选发言人列表和发言模式。

    FP17 简化策略：
      a. 正则解析 @mention（不区分大小写，支持 @所有人/@all）
         → @特定人 → forced_responders = 被@的人，candidates = 仅被@的人
         → @所有人/@all → forced_responders = []，candidates = 全部角色
      b. 无 @mention → candidates = 全部角色（全员自主判断）
      c. 扫描 agent_responses 中的 @mention，补充到 forced_responders
         （AI 角色可用 @ 指向其他角色，被@者在下一轮强制发言）
      d. 防自问自答：如果 sender_name 是某个角色，从 candidates 中排除
      e. 防自回复：排除 agent_responses 中已发言角色，优先未发言者
      f. mode 判断：检测 SEQUENTIAL_KEYWORDS → sequential，否则 parallel

    注意：不再做标签预过滤、LLM匹配、主持人兜底。这些逻辑移到 agent_decision_node。

    输入依赖：
      - state["user_message"]: 用户输入的消息文本
      - state["sender_name"]: 消息发送者名称（防自问自答）
      - state["agents"]: 可参与回答的角色列表
      - state["agent_responses"]: 已发言角色列表（防自回复 + 扫描 @mention）

    输出字段：
      - state["responders"]: 候选发言人名称列表（喂给 agent_decision）
      - state["forced_responders"]: 被 @ 强制发言的角色列表
      - state["response_mode"]: "parallel" 或 "sequential"

    Args:
        state: 当前状态字典

    Returns:
        Dict[str, Any]: 更新了 responders、forced_responders、response_mode 的状态
    """
    user_message = state.get("user_message", "")
    agents: List[dict] = state.get("agents", [])
    agent_names = [a.get("name", "") for a in agents]

    # ---- 合并 history_messages：state 已有 + Redis 补充，去重 ----
    state_history = state.get("history_messages", [])
    group_id = state.get("thread_id", "")
    redis_history = await _refresh_history_from_redis(group_id, k=20)

    # 以 (sender_name, content 前100字, round) 为去重键
    seen: set = set()
    merged: List[dict] = []

    def _dedup_key(msg: dict) -> str:
        sender = str(msg.get("sender_name", ""))
        content_preview = str(msg.get("content", ""))[:100]
        rnd = str(msg.get("round", "0"))
        return f"{sender}|{content_preview}|{rnd}"

    for msg in state_history + redis_history:
        if not isinstance(msg, dict) or "content" not in msg:
            continue
        key = _dedup_key(msg)
        if key not in seen:
            seen.add(key)
            merged.append(msg)

    if merged:
        history_messages = merged
        logger.info(
            "[router] history_messages 合并完成: state=%d + redis=%d → merged=%d (去重)",
            len(state_history),
            len(redis_history),
            len(merged),
        )
    else:
        history_messages = state_history
        logger.debug("[router] history_messages 为空，使用 state 原始值")

    # ---- 构建不区分大小写的角色名映射表 ----
    name_lower_map: Dict[str, str] = {}
    for agent in agents:
        name = agent.get("name", "")
        if name:
            name_lower_map[name.lower()] = name
    logger.info(
        "[router] 路由节点：解析 @mention，决定候选发言人列表和发言模式 | "
        "user_msg='%s', 可用角色=%s, 已发言=%s",
        user_message[:80],
        agent_names,
        [r.get("agent_name", "") for r in state.get("agent_responses", [])] or "（无）",
    )

    forced_responders: List[str] = []
    candidates: List[str] = []
    response_mode = "parallel"
    match_strategy = "ALL_CANDIDATES"  # FP17 默认为全员候选

    # ================================================================
    # 第一步：@mention 解析（纯规则，不走 LLM）
    # 同时扫描 user_message 和上轮 agent_responses 中的 @mention
    # ================================================================
    mention_pattern = r"@(\S+)"
    mentions = re.findall(mention_pattern, user_message)

    # ---- 辅助函数：从文本中提取被@的角色名 ----
    def _extract_mentions(text: str) -> List[str]:
        """从文本中提取被 @ 的有效角色名列表"""
        result: List[str] = []
        raw_mentions = re.findall(mention_pattern, text)
        seen_mention: set = set()
        for m in raw_mentions:
            ml = m.lower()
            if ml in ("所有人", "all"):
                continue  # @所有人 在此处忽略，仅用于 user_message
            if ml in name_lower_map and ml not in seen_mention:
                actual = name_lower_map[ml]
                if actual not in seen_mention:
                    result.append(actual)
                    seen_mention.add(actual)
                    seen_mention.add(ml)
        return result

    if mentions:
        # ---- @所有人 或 @all → 全员候选，无人强制 ----
        if any(m.lower() in ("所有人", "all") for m in mentions):
            candidates = list(agent_names)
            match_strategy = "ALL_MENTION"
            logger.info("路由节点：检测到 @所有人/@all，全部 %d 个角色为候选人", len(candidates))
        else:
            # ---- @特定人 → 被@者强制发言 ----
            for actual_name in _extract_mentions(user_message):
                if actual_name not in forced_responders:
                    forced_responders.append(actual_name)

            if forced_responders:
                candidates = list(forced_responders)
                match_strategy = "RULE_MATCH"
                logger.info(
                    "路由节点：@mention 命中，forced_responders=%s，仅被@者为候选人",
                    forced_responders,
                )
            else:
                # @mention 全部未命中 → 回退全员候选
                candidates = list(agent_names)
                match_strategy = "ALL_CANDIDATES"
                logger.info("路由节点：@mention 全部未命中，回退全员候选")
    else:
        # ---- 无 @mention → 全员候选 ----
        candidates = list(agent_names)
        logger.info("路由节点：无 @mention，全部 %d 个角色为候选人", len(candidates))

    # ---- 扫描上轮 agent_responses 中的 @mention，补充到 forced_responders ----
    agent_responses_for_scan = state.get("agent_responses", [])
    if agent_responses_for_scan:
        for resp in agent_responses_for_scan:
            content = resp.get("content", "")
            if content:
                for mentioned_name in _extract_mentions(content):
                    if mentioned_name not in forced_responders:
                        forced_responders.append(mentioned_name)
                        logger.info(
                            "路由节点：从 agent_response 中检测到 @%s，添加强制发言",
                            mentioned_name,
                        )
        # 如果 user_message 没有 @mention（candidates 是全员），补充 forced_responders
        # 不改变 candidates（agent 间的 @ 不影响其他角色的发言权）
        if forced_responders and match_strategy not in ("RULE_MATCH", "ALL_MENTION"):
            logger.info(
                "路由节点：从 agent_responses 补充 forced_responders=%s，candidates 保持全员",
                forced_responders,
            )

    # ================================================================
    # 第二步：防自问自答 —— 排除消息发送者自身
    # ================================================================
    sender_name = state.get("sender_name", "").strip()
    if sender_name and candidates:
        sender_lower = sender_name.lower()
        excluded_sender = name_lower_map.get(sender_lower, "")
        if excluded_sender and excluded_sender in candidates:
            candidates = [c for c in candidates if c != excluded_sender]
            logger.info(
                "路由节点：[防自问自答] 排除消息发送者 '%s'，候选人剩余 %s",
                excluded_sender,
                candidates if candidates else "（空）",
            )
        elif not excluded_sender:
            logger.debug("路由节点：[防自问自答] sender_name='%s' 不在角色列表中，无需排除", sender_name)

    # ================================================================
    # 第三步：防自回复过滤（FP16 保留）—— 排除已发言角色
    # ================================================================
    if candidates:
        agent_responses = state.get("agent_responses", [])
        spoken_names: set = set()
        for resp in agent_responses:
            name = resp.get("agent_name", "")
            if name:
                spoken_names.add(name)

        if spoken_names:
            unspoken = [r for r in candidates if r not in spoken_names]
            if unspoken:
                logger.info(
                    "路由节点：[防自回复] 排除已发言角色 %s，保留未发言角色 %s",
                    sorted(spoken_names),
                    unspoken,
                )
                # 强制发言者不过滤（被@的人即使已发言也保留）
                forced_set = set(forced_responders)
                final_candidates = []
                for r in candidates:
                    if r in forced_set or r in unspoken:
                        final_candidates.append(r)
                candidates = final_candidates
            else:
                logger.info(
                    "路由节点：[防自回复] 所有候选角色均已发言 %s，重置轮换",
                    sorted(spoken_names),
                )

    # ================================================================
    # 第四步：检测线性模式触发词，决定 response_mode
    # ================================================================

    if candidates and response_mode == "parallel":
        for keyword in SEQUENTIAL_KEYWORDS:
            if re.search(keyword, user_message):
                response_mode = "sequential"
                logger.info(
                    "路由节点：检测到顺序关键词模式 '%s'，设置为 sequential 模式",
                    keyword,
                )
                break

    # ================================================================
    # 第五步：结果日志
    # ================================================================
    logger.info(
        "[router] 路由完成 | strategy=%s, candidates=%s, forced=%s, mode=%s → route_to_agents",
        match_strategy,
        candidates if candidates else "（空）",
        forced_responders if forced_responders else "（无）",
        response_mode,
    )

    return {
        "responders": candidates,
        "forced_responders": forced_responders,
        "response_mode": response_mode,
        "history_messages": history_messages,  # 刷新后的历史消息（从 Redis 读取）
    }


# ============================================================================
# Node 3: 发言决策节点（agent_decision）—— FP17 新增
# ============================================================================

async def agent_decision_node(state: GroupChatState) -> Dict[str, Any]:
    """
    发言决策节点（Agent Decision）：让每个候选角色用自己的 system_prompt 自主判断是否发言。

    FP17 核心逻辑：
      1. 从 state["responders"]（router 产出的候选列表）获取候选人
      2. 从 group_context 读取 max_parallel_responders 和 history_message_limit
      3. 对每个候选人并发调用 LLM，询问发言意愿（轻量调用，max_tokens=80）
      4. 收集愿意发言的角色 → 按 mode 筛选最终发言人
         - parallel：forced 优先 + 愿意者按序取前 max_parallel_responders 个
         - sequential：全部愿意者按序排列
      5. 不愿发言 / 未被选中的角色 → 推送 silence 事件
      6. 全员沉默兜底：至少主持人发言

    输入依赖：
      - state["responders"]: 候选发言人名单（router 产出）
      - state["forced_responders"]: 被 @ 强制发言的角色
      - state["agents"]: 角色定义（含 system_prompt）
      - state["group_context"]: 含 max_parallel_responders、history_message_limit
      - state["history_messages"]: 历史消息（含 sender_name）
      - state["user_message"]: 当前用户消息

    输出字段：
      - state["responders"]: 最终发言人列表（覆盖 router 的候选列表）
      - state["agent_decisions"]: 每个候选角色的发言意愿
      - state["silence_messages"]: 沉默角色语料列表

    Args:
        state: 当前状态字典

    Returns:
        Dict[str, Any]: 更新了 responders、agent_decisions、silence_messages 的状态
    """
    candidates: List[str] = state.get("responders", [])
    forced_responders: List[str] = state.get("forced_responders", [])
    agents: List[dict] = state.get("agents", [])
    group_context = state.get("group_context", {})
    user_message = state.get("user_message", "")
    history_messages = state.get("history_messages", [])
    response_mode = state.get("response_mode", "parallel")

    # ---- 从 group_context 读取配置，提供默认值 ----
    max_parallel = group_context.get("max_parallel_responders", 3)
    if not isinstance(max_parallel, int) or max_parallel < 1:
        max_parallel = 3
    history_limit = group_context.get("history_message_limit", 10)
    if not isinstance(history_limit, int) or history_limit < 1:
        history_limit = 10

    logger.info(
        "[agent_decision] 发言决策节点：让每个候选人用自身 system_prompt 自主判断是否发言 | "
        "candidates=%s, forced=%s, mode=%s, max_parallel=%d, history_limit=%d",
        candidates,
        forced_responders if forced_responders else "（无）",
        response_mode,
        max_parallel,
        history_limit,
    )
    await emit_process(
        phase="decision",
        content=f"开始发言决策 · 候选 {len(candidates)} 人 · mode={response_mode}",
        agent_name="system",
        round_index=int(state.get("round_index") or 1),
    )

    # ---- 若无候选人，直接返回空 ----
    if not candidates:
        logger.warning("决策节点：candidates 为空，跳过决策")
        return {
            "responders": [],
            "agent_decisions": [],
            "silence_messages": [],
        }

    llm_client = _get_llm_client()
    stream_queue = _get_stream_queue()
    forced_set = set(forced_responders)

    # ---- 构建群成员列表描述 ----
    member_names = [a.get("name", "") for a in agents if a.get("name")]
    member_list_str = "、".join(member_names)
    group_name = group_context.get("name", "群聊")
    group_topic = group_context.get("topic", "未命名话题")

    # ---- 构建历史消息摘要（受 history_limit 控制） ----
    recent_history = history_messages[-history_limit:] if history_messages else []

    # ---- 并发调用每个候选人判断发言意愿 ----
    async def _judge_agent(agent_name: str) -> Dict[str, Any]:
        """
        对单个角色进行发言意愿判断（轻量 LLM 调用）。

        Args:
            agent_name: 角色名称

        Returns:
            dict: {"agent_name": str, "willing": bool, "reason": str}
        """
        # 查找角色定义
        agent_def = _find_agent(agents, agent_name)
        if not agent_def:
            logger.error("决策节点：找不到角色定义，agent_name=%s", agent_name)
            return {"agent_name": agent_name, "willing": False, "reason": "角色定义缺失"}

        system_prompt = _build_enriched_system_prompt(agent_def)

        # 组装决策 prompt（消息包含：谁、什么时间、说了什么）
        history_lines: List[str] = []
        for m in recent_history:
            if not isinstance(m, dict) or "content" not in m:
                continue
            sender = m.get("sender_name", m.get("sender", "未知"))
            created_at = m.get("created_at", "")
            time_str = f" [{created_at}]" if created_at else ""
            content = str(m.get("content", ""))[:200]  # 截断过长内容
            history_lines.append(f"{sender}{time_str}：{content}")

        history_text = "\n".join(history_lines) if history_lines else "（暂无历史消息）"

        decision_prompt = (
            f"[决策模式] 群聊「{group_name}」（主题：{group_topic}）。群成员：{member_list_str}。\n"
            f"请判断你是否需要参与本轮发言。\n\n"
            f"发言标准（必须至少满足一项才应发言）：\n"
            f"1. 你能提供他人未提及的新信息、专业知识或独特视角\n"
            f"2. 你需要纠正前序发言中的事实错误或误解\n"
            f"3. 前序发言向你提出了明确的问题，需要你回答\n"
            f"不应发言的情况：礼貌性附和、单纯打招呼、复述他人观点、与话题无关的闲聊。\n\n"
            f"最近对话（每条标注发言人）：\n"
            f"{history_text}\n\n"
            f"当前用户消息：{user_message}\n\n"
            f"请严格按照以下 JSON 格式输出，不得添加任何其他文字：\n"
            f'{{"willing": false, "reason": "不发言原因"}}\n'
            f"willing 为 true 表示愿意发言，false 表示不发言。reason 用中文简短说明（10字以内）。"
        )

        try:
            # 获取角色绑定的模型配置（FP17：每个角色用自己的模型判断发言意愿）
            llm_model = agent_def.get("llm_model", "")
            llm_base_url = agent_def.get("llm_base_url", "")
            llm_api_key = agent_def.get("llm_api_key", "")
            llm_provider = agent_def.get("llm_provider", "")

            messages = [{"role": "user", "content": decision_prompt}]
            decision_schema = {
                "name": "speak_decision",
                "schema": {
                    "type": "object",
                    "properties": {
                        "willing": {"type": "boolean", "description": "是否愿意发言"},
                        "reason": {"type": "string", "description": "简短说明，10字以内"},
                    },
                    "required": ["willing", "reason"],
                    "additionalProperties": False,
                },
            }
            llm_response = await llm_client.chat_sync(
                messages=messages,
                system=system_prompt,
                model=llm_model,
                base_url=llm_base_url,
                api_key=llm_api_key,
                provider=llm_provider,
                json_mode=True,
                json_schema=decision_schema,
            )

            if llm_response:
                parsed = _extract_json(llm_response)
                if parsed and isinstance(parsed, dict):
                    willing = parsed.get("willing", False)
                    reason = parsed.get("reason", "")
                    logger.info(
                        "决策节点：%s 判断结果 —— willing=%s, reason=%s",
                        agent_name,
                        willing,
                        reason,
                    )
                    return {
                        "agent_name": agent_name,
                        "willing": bool(willing),
                        "reason": str(reason),
                    }
                else:
                    logger.error(
                        "决策节点：%s 的 LLM 返回 JSON 解析失败，raw=%s，默认不发言",
                        agent_name,
                        llm_response[:120],
                    )
        except Exception as e:
            logger.error(
                "决策节点：%s 的意愿判断 LLM 调用失败: %s，默认不发言",
                agent_name,
                str(e),
                exc_info=True,
            )

        # 降级默认：不发言
        return {"agent_name": agent_name, "willing": False, "reason": "判断失败，默认为否"}

    # ---- 并发执行所有角色的意愿判断 ----
    if not candidates:
        logger.warning("决策节点：candidates 为空，2nd 检查跳过决策")
        return {
            "responders": [],
            "agent_decisions": [],
            "silence_messages": [],
        }

    tasks = [_judge_agent(name) for name in candidates]
    decisions: List[Dict[str, Any]] = await asyncio.gather(*tasks, return_exceptions=True)

    # 过滤异常结果
    agent_decisions: List[Dict[str, Any]] = []
    for i, d in enumerate(decisions):
        if isinstance(d, Exception):
            agent_name = candidates[i] if i < len(candidates) else f"unknown_{i}"
            logger.error("决策节点：%s 的决策协程异常: %s", agent_name, str(d))
            agent_decisions.append({
                "agent_name": agent_name,
                "willing": False,
                "reason": "决策协程异常",
            })
        else:
            agent_decisions.append(d)

    # ---- 选择最终发言人 ----
    # 强制发言者（被@的）跳过意愿判断，直接标记 willing=true
    for d in agent_decisions:
        if d["agent_name"] in forced_set:
            d["willing"] = True
            d["reason"] = "被@指定发言"

    willing_names = [d["agent_name"] for d in agent_decisions if d["willing"]]

    if response_mode == "parallel":
        # 强制发言者排最前，然后按愿意顺序取
        forced_willing = [n for n in willing_names if n in forced_set]
        other_willing = [n for n in willing_names if n not in forced_set]
        selected = (forced_willing + other_willing)[:max_parallel]
    else:
        # sequential 模式：全部愿意者按序排列
        selected = willing_names
        max_parallel = len(selected)  # sequential 不限制人数

    # ---- 全员沉默兜底：主持人发言 ----
    if not selected:
        host_name = _find_host(agents)
        if host_name:
            # 如果主持人不在候选人中，也加入
            if host_name not in candidates:
                candidates.append(host_name)
                agent_decisions.append({
                    "agent_name": host_name,
                    "willing": True,
                    "reason": "全员沉默，主持人兜底",
                })
            else:
                for d in agent_decisions:
                    if d["agent_name"] == host_name:
                        d["willing"] = True
                        d["reason"] = "全员沉默，主持人兜底"
                        break
            selected = [host_name]
            logger.info("决策节点：全员沉默，主持人 %s 兜底发言", host_name)
        else:
            logger.warning("决策节点：全员沉默且无主持人，无人发言")

    # ---- 沉默消息：不愿发言或未被选中的角色 ----
    silence_messages: List[Dict[str, str]] = []
    for d in agent_decisions:
        name = d["agent_name"]
        if name not in selected:
            # 获取该角色的自定义沉默短语（如有）
            agent_def = _find_agent(agents, name)
            custom_phrases = None
            if agent_def:
                raw = agent_def.get("silence_phrases", "")
                if raw:
                    try:
                        if isinstance(raw, str):
                            custom_phrases = json.loads(raw)
                        elif isinstance(raw, list):
                            custom_phrases = raw
                    except json.JSONDecodeError:
                        pass

            silence_content = get_silence_phrase(name, custom_phrases)
            silence_messages.append({
                "agent_name": name,
                "content": silence_content,
            })
            # 推送 silence 事件到流式队列
            if stream_queue:
                try:
                    await stream_queue.put({
                        "agent_name": name,
                        "content": silence_content,
                        "type": "silence",
                        "round": state.get("round_index", 1),
                    })
                except Exception as e:
                    logger.error("决策节点：推送 silence 事件失败: %s", str(e))

    logger.info(
        "[agent_decision] 决策完成 | 愿发言=%s, 最终=%s, 沉默=%s → agent_response",
        willing_names,
        selected,
        [m["agent_name"] for m in silence_messages],
    )
    await emit_process(
        phase="decision",
        content=(
            f"决策完成 · 发言 {', '.join(selected) or '无'} · "
            f"沉默 {len(silence_messages)} 人"
        ),
        agent_name="system",
        round_index=int(state.get("round_index") or 1),
        extra={"selected": selected, "willing": willing_names},
    )
    await emit_process(
        phase="decision",
        content=(
            f"决策完成 · 发言 {', '.join(selected) or '无'}"
            + (f" · 沉默 {len(silence_messages)} 人" if silence_messages else "")
        ),
        agent_name="system",
        round_index=int(state.get("round_index") or 1),
        extra={"selected": selected, "willing": willing_names},
    )

    # ---- 返回更新 ----
    return {
        "responders": selected,
        "agent_decisions": agent_decisions,
        "silence_messages": silence_messages,
    }


# ============================================================================
# LiteAvatar 同步 TTS 辅助
# ============================================================================

def _is_liveact_agent(agent_def: Dict[str, Any]) -> bool:
    """检测当前角色是否为 LiveAct 数字人（绑定了 digital_human_id 且 engine=liveact）"""
    engine = (agent_def.get("avatar_engine") or "").strip().lower()
    dh_id = (agent_def.get("digital_human_id") or "").strip()
    return engine == "liveact" and bool(dh_id)


def _wav_base64_from_pcm(pcm: bytes, sample_rate: int = 24000, channels: int = 1) -> str:
    """将 PCM s16le 原始字节转为 WAV 文件的 base64 编码"""
    buf = io.BytesIO()
    sample_width = 2  # 16-bit
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sample_width)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return b64.b64encode(buf.getvalue()).decode("ascii")


# ============================================================================
# LiveAct 分段提交 helper（Path B 内嵌）
# ============================================================================

async def _submit_liveact_segment(
    *,
    pcm: bytes,
    seg_index: int,
    seg_total: int,
    agent_name: str,
    agent_def: Dict[str, Any],
    round_index: int,
    message_id: str,
    stream_queue: Optional[asyncio.Queue],
) -> None:
    """
    将单段 PCM 提交给 LiveAct GPU 服务，轮询直到满足 liveact_play_threshold 配置的播放条件。
    """
    from src.config import CHAT_SERVER_URL, INTERNAL_SERVICE_TOKEN

    dh_id = agent_def.get("digital_human_id", "").strip()
    preview_url = (agent_def.get("preview_url") or agent_def.get("previewUrl") or "").strip()
    fps = int(agent_def.get("liveact_fps") or 20)
    main_prompt = (agent_def.get("liveact_main_prompt") or "一个人在说话").strip()
    prompt_json = (agent_def.get("liveact_prompt_json") or "").strip()
    stream_audio = str(agent_def.get("liveact_stream_audio", "true")).lower() in ("true", "1")
    sample_rate = 24000

    # ★ 诊断：推送到前端 log
    await emit_process(
        phase="liveact",
        content=f"段 {seg_index + 1}/{seg_total} 就绪 · dh_id={dh_id[:16] if dh_id else '无'} · preview={'有' if preview_url else '无'}",
        agent_name=agent_name, round_index=round_index,
    )

    # ★ preview_url 兜底：agent_def 缺失时从 Java API 拉取
    if dh_id and not preview_url:
        try:
            logger.info("[liveact] %s preview_url 缺失，从 Java API 拉取 | dh_id=%s", agent_name, dh_id)
            chat_srv = CHAT_SERVER_URL.rstrip("/")
            _ah: dict = {}
            if INTERNAL_SERVICE_TOKEN:
                _ah["Authorization"] = f"Bearer {INTERNAL_SERVICE_TOKEN}"
            async with httpx.AsyncClient(timeout=10.0) as client:
                _resp = await client.get(f"{chat_srv}/api/digital-humans/{dh_id}", headers=_ah)
                _resp.raise_for_status()
                _result = _resp.json()
                _data = (_result.get("data") or _result) if isinstance(_result, dict) else {}
                preview_url = (_data.get("previewUrl") or _data.get("preview_url") or "").strip()
            logger.info("[liveact] %s API 拉取 preview_url: %s", agent_name, "有" if preview_url else "无")
        except Exception as _e:
            logger.error("[liveact] %s preview_url API 拉取失败: %s", agent_name, _e)

    if not dh_id or not preview_url:
        logger.warning("[liveact] %s 段 %d/%d 缺少 digital_human_id 或 preview_url，跳过",
                       agent_name, seg_index + 1, seg_total)
        await emit_process(
            phase="liveact",
            content=f"段 {seg_index + 1}/{seg_total} 跳过 · 缺少 dh_id 或 preview_url",
            level="warn", agent_name=agent_name, round_index=round_index,
        )
        return

    wav_b64 = _wav_base64_from_pcm(pcm, sample_rate)

    chat_server = CHAT_SERVER_URL.rstrip("/")
    auth_headers = {}
    if INTERNAL_SERVICE_TOKEN:
        auth_headers["Authorization"] = f"Bearer {INTERNAL_SERVICE_TOKEN}"
    auth_headers["Content-Type"] = "application/json"

    body = {
        "image_url": preview_url,
        "audio_base64": wav_b64,
        "fps": fps,
        "main_prompt": main_prompt,
        "prompt_json": prompt_json,
        "stream_with_audio": "true" if stream_audio else "false",
    }

    start_url = f"{chat_server}/api/digital-humans/{dh_id}/liveact/start-stream"
    task_id = ""
    logger.info(
        "[liveact:api] %s ▶ 提交 GPU 任务: dh_id=%s, fps=%d, pcm=%d字节, audio_b64=%d字符, prompt=%s",
        agent_name, dh_id, fps, len(pcm), len(wav_b64), main_prompt[:50],
    )
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(start_url, json=body, headers=auth_headers)
            resp.raise_for_status()
            result = resp.json()
            data = result.get("data", result)
            task_id = str(data.get("task_id", ""))
            # ★ 检查 status：GPU 过载时 Java 返回 status=error 且 task_id 为空
            _status = str(data.get("status", "")).lower()
            if _status == "error":
                _msg = data.get("message", "GPU 繁忙")
                logger.warning("[liveact] %s 段 %d/%d GPU 返回错误: %s",
                               agent_name, seg_index + 1, seg_total, _msg)
                await emit_process(
                    phase="liveact",
                    content=f"段 {seg_index + 1}/{seg_total} GPU 繁忙 · 跳过",
                    agent_name=agent_name, round_index=round_index, level="warn",
                    extra={"liveact_stage": "gpu_busy", "segment": seg_index + 1},
                )
                return
    except Exception as e:
        logger.error("[liveact] %s 段 %d/%d start-stream 失败: %s",
                     agent_name, seg_index + 1, seg_total, e)
        return

    if not task_id:
        logger.error("[liveact] %s 段 %d/%d start-stream 未返回 task_id",
                     agent_name, seg_index + 1, seg_total)
        return

    logger.info("[liveact] %s 段 %d/%d 已提交 · task_id=%s",
                agent_name, seg_index + 1, seg_total, task_id)

    # ★ 推送提交状态到前端（照片右侧展示"生成中"进度条）
    await emit_process(
        phase="liveact",
        content=f"段 {seg_index + 1}/{seg_total} 已提交 · task={task_id[:12]}…",
        agent_name=agent_name, round_index=round_index,
        extra={"liveact_stage": "submitted", "segment": seg_index + 1,
               "task_id": task_id, "generated_chunks": 0, "total_chunks": 0},
    )

    # ★ 从数字人配置读取播放阈值（0=全部生成后播放，>0=生成该百分比后播放）
    play_threshold = int(agent_def.get("liveact_play_threshold") or 0)
    logger.info("[liveact] %s 段 %d/%d 播放阈值=%d%%",
                agent_name, seg_index + 1, seg_total, play_threshold)

    # ── 轮询状态 ──
    # GPU 每 chunk 约 8 秒，首次等 6s 避免空转，之后每 4s 轮一次
    status_url = f"{chat_server}/api/digital-humans/{dh_id}/liveact/task-status/{task_id}"
    max_poll_secs = 120
    first_wait = 6.0
    poll_interval = 4.0
    elapsed = 0.0
    stream_pushed = False
    _last_progress_emit = 0.0  # 节流：最多每 3s 推送一次进度

    logger.info(
        "[liveact:api] %s 🔄 开始轮询 task=%s, threshold=%d%%, max=%ds, first_wait=%ds, interval=%ds",
        agent_name, task_id, play_threshold, max_poll_secs, int(first_wait), int(poll_interval),
    )

    # 首次等待 6s，让 GPU 有时间生成第一个 chunk
    await asyncio.sleep(first_wait)
    elapsed = first_wait

    while elapsed < max_poll_secs:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(status_url, headers=auth_headers)
                resp.raise_for_status()
                result = resp.json()
                data = result.get("data", result)
        except Exception as e:
            _err_msg = str(e)
            # ★ 404 / 400 表示任务不存在（GPU 拒绝或任务已过期），立即退出
            _is_404 = any(s in _err_msg for s in ("404", "not_found", "不存在", "400"))
            if _is_404:
                logger.warning("[liveact] %s 段 %d/%d 任务不存在(404)，放弃轮询: %s",
                               agent_name, seg_index + 1, seg_total, _err_msg)
                break
            logger.warning("[liveact] %s 段 %d/%d 轮询失败: %s",
                           agent_name, seg_index + 1, seg_total, e)
            await asyncio.sleep(poll_interval)
            elapsed += poll_interval
            continue

        generated = int(data.get("generated_chunks") or 0)
        total = data.get("total_chunks")
        is_done = bool(data.get("is_done", False))
        stream_ready = bool(data.get("stream_ready", False))

        total_num = int(total) if total is not None else 0

        logger.debug(
            "[liveact:api] %s 段 %d/%d 轮询 · gen=%d total=%s done=%s ready=%s elapsed=%.1fs",
            agent_name, seg_index + 1, seg_total, generated,
            total_num if total_num else "?", is_done, stream_ready, elapsed,
        )

        # ★ 节流推送进度（间隔 >= 3s 或首次拿到 total_chunks）
        if elapsed - _last_progress_emit >= 3.0 or (total_num > 0 and _last_progress_emit < 0.1):
            _last_progress_emit = elapsed
            await emit_process(
                phase="liveact",
                content=f"段 {seg_index + 1}/{seg_total} · {generated}{'/' + str(total_num) if total_num else ''} 帧 · {elapsed:.0f}s",
                agent_name=agent_name, round_index=round_index,
                extra={"liveact_stage": "submitted", "segment": seg_index + 1,
                       "generated_chunks": generated, "total_chunks": total_num},
            )

        # ★ 规则：从 liveact_play_threshold 配置读取播放时机
        #   0 或未设置 → 等 is_done（全部生成后再播）
        #   >0 → generated >= ceil(total * threshold / 100) 时推送
        should_stream = False
        if play_threshold <= 0:
            should_stream = is_done
        elif total_num > 0 and generated >= max(1, int(total_num * play_threshold / 100 + 0.5)):
            should_stream = True

        if not stream_pushed and should_stream:
            stream_pushed = True
            logger.info(
                "[liveact:api] 🎬 %s 段 %d/%d 推流: should_stream=%s stream_ready=%s gen=%d/%s",
                agent_name, seg_index + 1, seg_total, should_stream, stream_ready, generated,
                total_num if total_num else "?",
            )
            if stream_ready and stream_queue:
                proxy_url = f"/api/digital-humans/{dh_id}/liveact/stream/{task_id}/live.m3u8"
                await stream_queue.put({
                    "agent_name": agent_name,
                    "type": "liveact_stream",
                    "stream_url": proxy_url,
                    "round": round_index,
                    "message_id": message_id,
                    "segment_index": seg_index,
                    "segment_total": seg_total,
                    "generated_chunks": generated,
                    "total_chunks": total_num,
                })
                await emit_process(
                    phase="liveact",
                    content=f"视频流就绪 · 段 {seg_index + 1}/{seg_total} · {generated}/{total_num} 帧",
                    agent_name=agent_name, round_index=round_index,
                    extra={"liveact_stage": "streaming", "segment": seg_index + 1,
                           "generated_chunks": generated, "total_chunks": total_num},
                )

        if is_done:
            logger.info("[liveact] %s 段 %d/%d 生成完成 · %d 帧",
                        agent_name, seg_index + 1, seg_total, generated)
            if stream_queue and stream_pushed:
                await stream_queue.put({
                    "agent_name": agent_name,
                    "type": "liveact_stream_done",
                    "round": round_index,
                    "message_id": message_id,
                    "segment_index": seg_index,
                    "segment_total": seg_total,
                    "generated_chunks": generated,
                })
            return

        await asyncio.sleep(poll_interval)
        elapsed += poll_interval

    logger.warning("[liveact] %s 段 %d/%d 轮询超时 (%ds)",
                   agent_name, seg_index + 1, seg_total, max_poll_secs)
    await emit_process(
        phase="liveact",
        content=f"段 {seg_index + 1}/{seg_total} 超时 · >{max_poll_secs}s 放弃等待",
        agent_name=agent_name, round_index=round_index,
        level="warn",
        extra={"liveact_stage": "timeout", "segment": seg_index + 1,
               "generated_chunks": stream_pushed and generated or 0, "total_chunks": total_num},
    )


# ============================================================================
# LiveAct 本地模式：根据 PCM 时长调 Java 拼合本地 TS 视频
# ============================================================================

async def _submit_liveact_local_segment(
    *,
    pcm: bytes,
    seg_index: int,
    seg_total: int,
    agent_name: str,
    agent_def: Dict[str, Any],
    round_index: int,
    message_id: str,
    stream_queue: Optional[asyncio.Queue],
) -> None:
    """
    本地模式：根据 PCM 音频时长，调用 Java build-local-segment 接口，
    用本地缓存的 TS 分片循环拼合视频，推 liveact_stream 事件到前端。
    """
    from src.config import CHAT_SERVER_URL, INTERNAL_SERVICE_TOKEN

    dh_id = agent_def.get("digital_human_id", "").strip()
    if not dh_id:
        logger.warning("[liveact:local] %s 段 %d/%d 缺少 digital_human_id，跳过",
                       agent_name, seg_index + 1, seg_total)
        return

    fps = int(agent_def.get("liveact_fps") or 20)
    sample_rate = 24000

    # 计算 PCM 时长（秒）：16bit mono PCM
    pcm_len = len(pcm)
    duration_sec = pcm_len / (sample_rate * 2)  # 2 bytes per sample, 1 channel

    segment_id = f"seg_{round_index}_{seg_index}"
    logger.info("[liveact:local] %s 段 %d/%d · dh_id=%s · pcm=%d字节 · duration=%.2fs · seg_id=%s",
                agent_name, seg_index + 1, seg_total, dh_id, pcm_len, duration_sec, segment_id)

    await emit_process(
        phase="liveact",
        content=f"段 {seg_index + 1}/{seg_total} 本地拼合 · {duration_sec:.1f}s · seg={segment_id}",
        agent_name=agent_name, round_index=round_index,
        extra={"liveact_stage": "submitted", "segment": seg_index + 1},
    )

    chat_server = CHAT_SERVER_URL.rstrip("/")
    auth_headers = {}
    if INTERNAL_SERVICE_TOKEN:
        auth_headers["Authorization"] = f"Bearer {INTERNAL_SERVICE_TOKEN}"
    auth_headers["Content-Type"] = "application/json"

    body = {
        "duration_sec": duration_sec,
        "fps": fps,
        "segment_id": segment_id,
    }

    build_url = f"{chat_server}/api/digital-humans/{dh_id}/liveact/build-local-segment"
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(build_url, json=body, headers=auth_headers)
            resp.raise_for_status()
            result = resp.json()
            data = (result.get("data") or result) if isinstance(result, dict) else {}
            stream_url = data.get("stream_url", "")
            ts_count = data.get("ts_count", 0)
    except Exception as e:
        logger.error("[liveact:local] %s 段 %d/%d build-local-segment 失败: %s",
                     agent_name, seg_index + 1, seg_total, e)
        await emit_process(
            phase="liveact",
            content=f"段 {seg_index + 1}/{seg_total} 本地拼合失败: {str(e)[:120]}",
            agent_name=agent_name, round_index=round_index,
            level="warn",
            extra={"liveact_stage": "error", "segment": seg_index + 1},
        )
        return

    if not stream_url:
        logger.error("[liveact:local] %s 段 %d/%d 未返回 stream_url",
                     agent_name, seg_index + 1, seg_total)
        return

    logger.info("[liveact:local] %s 段 %d/%d 本地视频就绪 · %d ts · url=%s",
                agent_name, seg_index + 1, seg_total, ts_count, stream_url)

    # 推送 liveact_stream 事件，前端播放该视频（配合 TTS 音频）
    if stream_queue:
        await stream_queue.put({
            "agent_name": agent_name,
            "type": "liveact_stream",
            "stream_url": stream_url,
            "generated": ts_count,
            "total": ts_count,
            "round": round_index,
            "message_id": message_id,
        })

    await emit_process(
        phase="liveact",
        content=f"段 {seg_index + 1}/{seg_total} 本地视频就绪 · {ts_count} ts · {duration_sec:.1f}s",
        agent_name=agent_name, round_index=round_index,
        extra={"liveact_stage": "streaming", "segment": seg_index + 1,
               "generated_chunks": ts_count, "total_chunks": ts_count},
    )


# ============================================================================
# Path B 流式 TTS（唯一的 TTS 路径，含 LiveAct 内嵌）
# ============================================================================

async def _publish_stream_tts(
    *,
    agent_name: str,
    agent_def: Dict[str, Any],
    full_text: str,
    round_index: int,
    message_id: str,
    stream_queue: Optional[asyncio.Queue],
    liveact_enabled: bool = False,
    liveact_mode: str = "api",
) -> None:
    """
    流式 TTS：使用 TtsDispatcher 逐段合成并 SSE 推送。

    LLM 完整文本 → Dispatcher 内部切分、入队、Worker 串行消费 → 逐段 tts_segment SSE 事件。
    前端收到后顺序入播放队列，保证字幕与语音严格同步。

    LiveAct 模式（api）：
      - tts_segment 不含音频（视频流自带音轨）
      - 每段 PCM 提交 LiveAct GPU 服务 → 轮询至 generated>=total/2 → 推 liveact_stream

    LiveAct 模式（local）：
      - tts_segment 含音频（视频无音轨，前端分开播放）
      - 每段 PCM 调 Java build-local-segment → 推 liveact_stream
    """
    from src.services.tts_dispatcher import build_tts_dispatcher

    _on_tts_done = None
    if liveact_enabled:
        logger.info(
            "[liveact:tts] %s LiveAct 启用, mode=%s, 将%s",
            agent_name, liveact_mode,
            "逐段本地拼合视频" if liveact_mode == "local" else "提交 GPU 实时生成"
        )
        if liveact_mode == "local":
            async def _on_segment_done(pcm: bytes, idx: int, tot: int):
                await _submit_liveact_local_segment(
                    pcm=pcm, seg_index=idx, seg_total=tot,
                    agent_name=agent_name, agent_def=agent_def,
                    round_index=round_index, message_id=message_id,
                    stream_queue=stream_queue,
                )
        else:
            async def _on_segment_done(pcm: bytes, idx: int, tot: int):
                await _submit_liveact_segment(
                    pcm=pcm, seg_index=idx, seg_total=tot,
                    agent_name=agent_name, agent_def=agent_def,
                    round_index=round_index, message_id=message_id,
                    stream_queue=stream_queue,
                )
        _on_tts_done = _on_segment_done

    dispatcher = build_tts_dispatcher(
        agent_name=agent_name,
        agent_def=agent_def,
        stream_queue=stream_queue,
        emit_process=emit_process,
        liveact_enabled=liveact_enabled,
        liveact_mode=liveact_mode,
        on_segment_tts_done=_on_tts_done,
    )
    if not dispatcher.is_configured():
        logger.warning("[tts-stream] %s 未配置 TTS，跳过流式合成", agent_name)
        if stream_queue:
            await stream_queue.put({
                "agent_name": agent_name,
                "type": "done",
                "round": round_index,
                "message_id": message_id,
            })
        return

    await dispatcher.dispatch(full_text, round_index=round_index, message_id=message_id)


# ============================================================================
# Node 4: Agent 回复节点（agent_response）
# ============================================================================

async def agent_node(state: GroupChatState) -> Dict[str, Any]:
    """
    Agent 回复节点：为每个最终发言人独立调用 LLM，流式生成回复内容。

    FP17 适配：接收 agent_decision 筛选后的 final responders，
    不再处理候选人筛选逻辑。

    执行策略：
      - response_mode == "parallel"：使用 asyncio.gather 并发调用所有发言人
      - response_mode == "sequential"：按 responders 列表顺序逐一调用

    流式输出机制：
      每个发言人的 LLM 回复以逐 token 方式产生，每收到一个 text delta 就
      封装为 chunk 事件推入 stream_queue（若存在），供 routes.py 实时推送给客户端。
      发言结束后推送 done 事件。

    错误处理：
      单个角色 LLM 调用失败不阻塞其他角色。记录 error 日志后继续，
      该角色的 done 事件仍然发送（保证前端不会卡住等待）。

    输入依赖：
      - state["responders"]: 发言人名单
      - state["agents"]: 角色定义（含 system_prompt）
      - state["user_message"] / state["history_messages"]: 对话上下文
      - state["round_index"]: 当前轮次编号
      - state["response_mode"]: "parallel" 或 "sequential"

    输出字段：
      - state["agent_responses"]: 本轮所有角色的完整回复列表

    Args:
        state: 当前状态字典

    Returns:
        Dict[str, Any]: 更新了 agent_responses 的状态
    """
    responders = state.get("responders", [])
    agents = state.get("agents", [])
    response_mode = state.get("response_mode", "parallel")
    round_index = state.get("round_index", 1)
    user_message = state.get("user_message", "")
    history_messages = state.get("history_messages", [])

    logger.info(
        "[agent_response] Agent 回复节点：为每个发言人调用 LLM 流式生成回复 | "
        "speakers=%s, mode=%s, round=%d, history=%d 条",
        responders,
        response_mode,
        round_index,
        len(history_messages),
    )

    # 若无发言人，直接返回空列表
    if not responders:
        logger.warning("Agent 节点：responders 为空，跳过回复生成")
        return {"agent_responses": []}

    llm_client = _get_llm_client()
    stream_queue = _get_stream_queue()

    # 收集本轮新生成的回复（不跨轮累积）
    collected_responses: List[Dict[str, Any]] = []

    async def _generate_for_agent(agent_name: str) -> Optional[Dict[str, Any]]:
        """
        为单个角色生成流式回复。

        流程：
          1. 查找角色定义获取 system_prompt
          2. 组装 messages = [system, ...history, user]
          3. 调用 LLM 流式生成，逐个 chunk 推入 queue
          4. 收集完整文本，结束时推送 done 事件

        Args:
            agent_name: 角色名称

        Returns:
            Optional[Dict]: {"agent_name", "content", "round"}，失败返回 None
        """
        # 查找角色定义
        agent_def = _find_agent(agents, agent_name)
        if not agent_def:
            logger.error(
                "Agent 节点：找不到角色定义，agent_name=%s，跳过该角色",
                agent_name,
            )
            await emit_process(
                phase="error",
                content=f"找不到角色定义，跳过",
                level="error",
                agent_name=agent_name,
                round_index=round_index,
            )
            return None

        # ---- 生成消息唯一 ID（贯穿回答→总结→持久化） ----
        message_id = f"msg_{uuid.uuid4().hex[:12]}"
        logger.info("Agent 节点：为 %s 生成消息 ID=%s", agent_name, message_id)
        await emit_process(
            phase="llm",
            content=f"准备生成回复 · id={message_id}",
            agent_name=agent_name,
            round_index=round_index,
        )

        system_prompt = _build_enriched_system_prompt(agent_def)

        # I13：注入 Memory 历史记忆到 system_prompt 开头
        memory_context = state.get("memory_context", "")
        if memory_context:
            system_prompt = (
                "## 历史相关记忆\n\n"
                f"{memory_context}\n\n"
                "---\n\n"
                f"{system_prompt}"
            )
            logger.info(
                "Agent 节点：%s 已注入 Memory 历史记忆，长度=%d 字符, ids=%s",
                agent_name, len(memory_context),
                (state.get("memory_ids") or [])[:5],
            )

        # ---- 按需联网：角色 tags 允许 + 用户意图命中才调用 MCP web_search ----
        web_search_text = ""
        web_sources: List[Dict[str, Any]] = []
        try:
            from src.enhance import extract_search_query, needs_web_search, run_web_search

            if needs_web_search(user_message, agent_def):
                query = extract_search_query(user_message)
                await emit_process(
                    phase="search",
                    content=f"联网搜索：{query}",
                    agent_name=agent_name,
                    round_index=round_index,
                )
                if stream_queue:
                    await stream_queue.put({
                        "agent_name": agent_name,
                        "type": "tool_call",
                        "content": f"⏳ 正在联网搜索：{query}",
                        "tool": "web_search",
                        "round": round_index,
                        "message_id": message_id,
                    })
                search_result = await run_web_search(query, max_results=5)
                if search_result.get("ok") and search_result.get("text"):
                    web_search_text = str(search_result["text"])
                    web_sources = list(search_result.get("sources") or [])
                    logger.info(
                        "[agent_response] 联网结果已就绪 | agent=%s, sources=%d, text_len=%d",
                        agent_name, len(web_sources), len(web_search_text),
                    )
                    await emit_process(
                        phase="search",
                        content=f"搜索完成 · {len(web_sources)} 条来源 · {len(web_search_text)} 字",
                        agent_name=agent_name,
                        round_index=round_index,
                    )
                    if stream_queue:
                        await stream_queue.put({
                            "agent_name": agent_name,
                            "type": "web_sources",
                            "content": "",
                            "sources": web_sources,
                            "round": round_index,
                            "message_id": message_id,
                        })
                else:
                    logger.warning(
                        "[agent_response] 联网未得到有效结果 | agent=%s, error=%s",
                        agent_name, search_result.get("error"),
                    )
                    await emit_process(
                        phase="search",
                        content=f"搜索无有效结果: {str(search_result.get('error') or 'empty')[:160]}",
                        level="warn",
                        agent_name=agent_name,
                        round_index=round_index,
                    )
                    if stream_queue:
                        await stream_queue.put({
                            "agent_name": agent_name,
                            "type": "tool_result",
                            "content": "",
                            "tool": "web_search",
                            "ok": False,
                            "round": round_index,
                            "message_id": message_id,
                        })
        except Exception as e:
            logger.error(
                "[agent_response] 联网增强异常（已降级）: agent=%s, error=%s",
                agent_name, e, exc_info=True,
            )
            await emit_process(
                phase="search",
                content=f"联网异常（已降级）: {str(e)[:160]}",
                level="error",
                agent_name=agent_name,
                round_index=round_index,
            )

        # ---- 组装消息（群信息 + 总结 + 历史 + 当前） ----
        messages: List[Dict[str, str]] = []

        # 注入群聊场景 + 成员角色信息
        group_context = state.get("group_context", {})
        group_name = group_context.get("name", "群聊")
        group_topic = group_context.get("topic", "未命名话题")
        group_scenario = group_context.get("scenario", "")

        member_intros: List[str] = []

        # 人类用户：从 history_messages 中提取 USER 身份
        user_names: set = set()
        for m in history_messages:
            if isinstance(m, dict) and m.get("role") == "user":
                uname = m.get("sender_name", "")
                if uname and uname not in [a.get("name", "") for a in agents]:
                    user_names.add(uname)
        for uname in sorted(user_names):
            member_intros.append(f"  {uname}（群成员/用户）")

        for a in agents:
            name = a.get("name", "")
            if not name:
                continue
            parts: List[str] = [f"  {name}"]
            nickname = a.get("nickname", "")
            gender = a.get("gender", "")
            birth_date = a.get("birth_date", "")
            personality = a.get("personality", "")
            hobbies = a.get("hobbies", "")
            tags = a.get("tags", [])
            if isinstance(tags, str):
                tags = [t.strip() for t in tags.split(",") if t.strip()]
            identity_bits = []
            if nickname and nickname != name:
                identity_bits.append(f"昵称「{nickname}」")
            if gender:
                identity_bits.append(gender)
            if birth_date:
                identity_bits.append(f"生于{birth_date}")
            if identity_bits:
                parts.append("（" + "，".join(identity_bits) + "）")
            if personality:
                parts.append(f"—— {personality}")
            if hobbies:
                parts.append(f"，{hobbies}")
            if tags:
                parts.append(f" 标签：{'/'.join(tags)}")
            member_intros.append("".join(parts))

        group_intro = (
            f"===== 群聊信息 =====\n"
            f"群名：「{group_name}」\n"
            f"讨论主题：{group_topic}\n"
            f"群成员（共 {len(member_intros)} 人）：\n" + "\n".join(member_intros) + "\n"
        )
        if group_scenario:
            group_intro += f"\n场景：{group_scenario}\n"
        group_intro += (
            f"\n===== 你的身份 =====\n"
            f"你是「{agent_name}」，以上群成员之一。请严格按照你的角色设定发言，"
            f"不要扮演其他角色，不要替其他成员说话。"
        )
        # 私聊模式：避免「群聊讨论」措辞，强调一问一答
        chat_type = str(state.get("chat_type") or group_context.get("chat_type") or "group")
        if chat_type == "private" or group_topic == "自由对话" or len(agents) <= 1:
            group_intro = (
                f"===== 一对一对话 =====\n"
                f"对话主题：{group_topic or '自由对话'}\n"
                f"你是「{agent_name}」，正在与用户单独聊天。\n"
                f"请以角色身份直接回应用户，不要自问自答，不要开启多角色讨论。"
            )
            if group_scenario:
                group_intro += f"\n场景：{group_scenario}\n"
        messages.append({"role": "user", "content": group_intro})

        # FP11：将 summary_context（L1/L2/L3 摘要）注入上下文
        summary_context = state.get("summary_context", {})
        if summary_context:
            summary_lines: List[str] = []
            l1_notes_raw = summary_context.get("l1_notes", "")
            if l1_notes_raw and l1_notes_raw.strip():
                summary_lines.append(f"📝 上次讨论要点：{l1_notes_raw}")
            l2_list = summary_context.get("l2_summaries", [])
            if l2_list:
                l2_parts = []
                for l2 in l2_list:
                    if isinstance(l2, dict):
                        topic = l2.get("topic", "")
                        s = l2.get("summary", "")
                        if s:
                            l2_parts.append(f"【{topic}】{s}")
                if l2_parts:
                    summary_lines.append("📋 历史话题摘要：\n" + "\n".join(l2_parts))
            l3 = summary_context.get("l3_overview", "")
            if l3 and l3.strip():
                summary_lines.append(f"🗺️ 全局综述：{l3}")
            if summary_lines:
                summary_text = "以下是以往往讨论的总结，可作为回答参考：\n\n" + "\n\n".join(summary_lines)
                messages.append({"role": "user", "content": summary_text})

        # ---- 历史消息（完整记录，包含角色自己的发言） ----
        if history_messages:
            for m in history_messages:
                if not isinstance(m, dict) or "content" not in m:
                    continue
                messages.append(m)

        # 联网结果作为独立上下文注入，避免写进最终气泡正文
        if web_search_text:
            messages.append({
                "role": "user",
                "content": (
                    "以下是刚才联网检索到的参考资料，请结合角色身份合理引用，"
                    "不要编造未出现的事实；可简要标注来源标题：\n\n"
                    f"{web_search_text}"
                ),
            })
            logger.info(
                "[agent_response] 已将联网资料注入 messages | agent=%s, len=%d",
                agent_name, len(web_search_text),
            )

        messages.append({"role": "user", "content": user_message})

        full_content_parts: List[str] = []

        try:
            logger.info(
                "Agent 节点：开始为 %s 生成回复（system_prompt 长度=%d, web=%s）",
                agent_name,
                len(system_prompt),
                "yes" if web_search_text else "no",
            )
            await emit_process(
                phase="llm",
                content=(
                    f"开始调用 LLM"
                    f"{' · 已注入联网结果' if web_search_text else ''}"
                ),
                agent_name=agent_name,
                round_index=round_index,
            )

            # ---- 流式调用 LLM（网络异常自动重试一次） ----
            llm_model = agent_def.get("llm_model", "")
            llm_base_url = agent_def.get("llm_base_url", "")
            llm_api_key = agent_def.get("llm_api_key", "")
            llm_provider = agent_def.get("llm_provider", "")

            last_error = None
            for attempt in range(2):
                try:
                    async for text in llm_client.chat(
                        messages=messages,
                        system=system_prompt,
                        stream=True,
                        model=llm_model,
                        base_url=llm_base_url,
                        api_key=llm_api_key,
                        provider=llm_provider,
                    ):
                        if text:
                            full_content_parts.append(text)
                            if stream_queue:
                                _chunk_n = len(full_content_parts)
                                logger.info(
                                    "[TRACE-CHUNK] PUSH chunk #%d | agent=%s | content=%r",
                                    _chunk_n, agent_name, text,
                                )
                                await stream_queue.put({
                                    "agent_name": agent_name,
                                    "content": text,
                                    "type": "chunk",
                                    "round": round_index,
                                    "message_id": message_id,
                                })
                    break  # 成功，跳出重试循环
                except Exception as e:
                    last_error = e
                    if attempt == 0 and _is_transient_error(e):
                        logger.warning(
                            "Agent 节点：%s 流式调用中断（%s），1秒后重试...",
                            agent_name, str(e)[:100],
                        )
                        await emit_process(
                            phase="llm",
                            content=f"瞬时错误，重试中: {str(e)[:140]}",
                            level="warn",
                            agent_name=agent_name,
                            round_index=round_index,
                        )
                        full_content_parts.clear()
                        await asyncio.sleep(1)
                        continue
                    raise

            full_text = "".join(full_content_parts)

            # ★ 重写节点：将 LLM 输出转为 TTS 可播报格式（移除动作/emoji/markdown，补标点）
            agent_nickname = agent_def.get("nickname") or agent_name
            raw_text = full_text
            full_text = _rewrite_for_tts(full_text, agent_nickname)

            logger.info("[llm] %s LLM 完成 | raw=%d字 | tts重写后=%d字 | raw[0:100]: %s",
                        agent_name, len(raw_text), len(full_text), raw_text[:100])
            await emit_process(
                phase="llm",
                content=f"LLM 完成 · {len(full_text)} 字（原始 {len(raw_text)} 字）",
                agent_name=agent_name,
                round_index=round_index,
            )

            # ★ 统一走 Path B 流式 TTS（LiveAct 内嵌为回调）
            liveact = _is_liveact_agent(agent_def) and bool(state.get("avatar_drive", False))
            liveact_mode = state.get("liveact_mode") or "api"
            logger.info(
                "[liveact] %s 准备 TTS: liveact=%s, mode=%s, dh_id=%s, fps=%s",
                agent_name, liveact, liveact_mode,
                agent_def.get("digital_human_id", ""),
                agent_def.get("liveact_fps", "20"),
            )
            await _publish_stream_tts(
                agent_name=agent_name,
                agent_def=agent_def,
                full_text=full_text,
                round_index=round_index,
                message_id=message_id,
                stream_queue=stream_queue,
                liveact_enabled=liveact,
                liveact_mode=liveact_mode,
            )

            logger.info(
                "Agent 节点：%s 回复完成 —— 长度=%d 字符，轮次=%d, message_id=%s",
                agent_name,
                len(full_text),
                round_index,
                message_id,
            )
            await emit_process(
                phase="done",
                content=f"本轮回复结束 · {len(full_text)} 字",
                agent_name=agent_name,
                round_index=round_index,
            )

            # 软反馈：告知 Memory 引擎本轮引用了哪些记忆（失败不影响回复）
            memory_ids = list(state.get("memory_ids") or [])
            if memory_ids and full_text.strip():
                try:
                    from src.config import BOT_AGENT_URL
                    from src.mcp_client.client import MCPClient
                    from src.mcp_client.memory import MemoryClient

                    group_id = (state.get("group_context") or {}).get("group_id") or state.get("thread_id") or ""
                    if group_id:
                        mem = MemoryClient(MCPClient(base_url=BOT_AGENT_URL), tenant_id=str(group_id))
                        ok = await mem.cite(memory_ids, session_id=str(state.get("thread_id") or ""))
                        logger.info(
                            "[agent_response] memory_cite %s | agent=%s, ids=%d",
                            "成功" if ok else "失败", agent_name, len(memory_ids),
                        )
                except Exception as cite_err:
                    logger.warning(
                        "[agent_response] memory_cite 异常（已忽略）: %s", cite_err,
                    )

            return {
                "agent_name": agent_name,
                "content": full_text,
                "round": round_index,
                "message_id": message_id,
                "web_sources": web_sources,
            }

        except Exception as e:
            # 红线规则：不静默异常，必须记录日志并有降级策略
            logger.error(
                "Agent 节点：%s LLM 调用失败: %s",
                agent_name,
                str(e),
                exc_info=True,
            )
            await emit_process(
                phase="error",
                content=f"回复失败: {str(e)[:200]}",
                level="error",
                agent_name=agent_name,
                round_index=round_index,
            )
            if stream_queue:
                await stream_queue.put({
                    "agent_name": agent_name,
                    "type": "done",
                    "round": round_index,
                    "message_id": message_id,
                })
            return None

    # ================================================================
    # 根据 response_mode 选择并发或顺序执行
    # ================================================================
    if response_mode == "sequential":
        logger.info("Agent 节点：顺序执行模式，按序生成 %d 个角色的回复", len(responders))
        for agent_name in responders:
            result = await _generate_for_agent(agent_name)
            if result is not None:
                collected_responses.append(result)
    else:
        logger.info("Agent 节点：并发执行模式，同时生成 %d 个角色的回复", len(responders))
        tasks = [_generate_for_agent(name) for name in responders]
        # return_exceptions=True：单个任务失败不影响其他任务
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.error(
                    "Agent 节点：并发任务异常，角色=%s: %s",
                    responders[i] if i < len(responders) else "unknown",
                    str(result),
                )
            elif result is not None:
                collected_responses.append(result)

    logger.info(
        "[agent_response] 回复生成完成 | 收集 %d 条有效回复 → collect",
        len(collected_responses),
    )

    return {"agent_responses": collected_responses}


# ============================================================================
# Node 4: 汇总收集节点（collect）
# ============================================================================

async def collect_node(state: GroupChatState) -> Dict[str, Any]:
    """
    汇总收集节点（Collect）：合并本轮所有 Agent 回复，按角色去重整理。

    职责：
      1. 收集 state.agent_responses 中的所有回复
      2. 按 agent_name 去重合并（若同一角色多条回复，拼接内容）
      3. 过滤内容为空的回复
      4. 打 log.info 记录本轮收集到几个角色的有效回复

    输入依赖：
      - state["agent_responses"]: 各 Agent 的原始回复列表
      - state["round_index"]: 当前轮次编号

    输出字段：
      - state["agent_responses"]: 去重合并后的回复列表

    Args:
        state: 当前状态字典

    Returns:
        Dict[str, Any]: 整理后的 agent_responses
    """
    agent_responses = state.get("agent_responses", [])
    round_index = state.get("round_index", 1)

    logger.info(
        "[collect] 汇总收集节点：合并去重本轮所有回复 | round=%d, responses=%d 条, speakers=%s",
        round_index,
        len(agent_responses),
        [r.get("agent_name", "?") for r in agent_responses],
    )

    if not agent_responses:
        logger.warning("汇总收集节点：agent_responses 为空，第 %d 轮无回复", round_index)
        return {"agent_responses": []}

    # ---- 按 agent_name 合并回复 ----
    # 使用字典保持插入顺序（Python 3.7+），同时实现去重合并
    merged: Dict[str, Dict[str, Any]] = {}
    empty_count = 0

    for resp in agent_responses:
        name = resp.get("agent_name", "unknown")
        content = resp.get("content", "")
        resp_round = resp.get("round", round_index)

        # 过滤空内容
        if not content or not content.strip():
            empty_count += 1
            continue

        if name in merged:
            # 同一角色多条回复，拼接内容，保留第一个 message_id
            merged[name]["content"] += "\n\n" + content
            logger.debug("汇总收集节点：合并角色 %s 的多条回复", name)
        else:
            merged[name] = {
                "agent_name": name,
                "content": content,
                "round": resp_round,
                "message_id": resp.get("message_id", ""),
            }

    collected = list(merged.values())

    if empty_count > 0:
        logger.info("汇总收集节点：过滤 %d 条空回复", empty_count)

    logger.info(
        "[collect] 汇总完成 | round=%d, %d 角色有效回复（过滤 %d 条空） → topic_guard",
        round_index,
        len(collected),
        empty_count,
    )

    return {"agent_responses": collected}


# ============================================================================
# Node 4.5: Topic Guard 话题偏离检测节点（FP11 新增）
# ============================================================================

async def topic_guard_node(state: GroupChatState) -> Dict[str, Any]:
    """
    Topic Guard 节点：在 collect 之后、reflect 之前插入，检测本轮回复是否偏离话题。

    FP11 职责：
      1. 收集本轮 agent_responses、current_topic、topic_key_points
      2. 调用 guard/topic_guard.py 的 detect_topic_shift() 进行语义判断
      3. 如果检测到偏离（need_switch=True）：
         - 设置 need_topic_switch = True
         - 记录 new_topic_label（新话题标签）和 switch_type（extension/drift）
         - 如果是 drift（跑题）：生成一条系统提醒消息
      4. 如果未偏离：返回空操作，状态不变
      5. 打 log.info 记录检测结果，便于追踪话题流转

    输入依赖：
      - state["agent_responses"]: 本轮角色回复
      - state["current_topic"]: 当前话题标签
      - state["topic_key_points"]: 当前话题知识点积累

    输出字段：
      - state["need_topic_switch"]: bool
      - state["new_topic_label"]: str（偏离时的新话题）
      - state["switch_type"]: str（"extension" / "drift"）
      - state["system_reminder"]: str（drift 时的系统提醒）

    Args:
        state: 当前状态字典

    Returns:
        Dict[str, Any]: 话题偏离检测结果
    """
    responses = state.get("agent_responses", [])
    current_topic = state.get("current_topic", "未命名话题")
    key_points = state.get("topic_key_points", [])
    round_index = state.get("round_index", 1)

    logger.info(
        "[topic_guard] Topic Guard 话题偏离检测：判断本轮回复是否偏离当前话题 | "
        "round=%d, topic='%s', responses=%d 条, key_points=%s",
        round_index,
        current_topic,
        len(responses),
        key_points if key_points else "（无）",
    )

    # 若无有效回复，跳过检测
    if not responses:
        logger.info("Topic Guard 节点：无有效回复，跳过话题偏离检测")
        return {
            "need_topic_switch": False,
            "new_topic_label": "",
            "switch_type": "",
            "system_reminder": "",
        }

    llm_client = _get_llm_client()

    # ---- 调用 topic_guard.py 的 detect_topic_shift 进行语义判断 ----
    try:
        from src.guard.topic_guard import detect_topic_shift

        need_switch, new_topic, switch_type = await detect_topic_shift(
            responses=responses,
            current_topic=current_topic,
            key_points=key_points,
            llm_client=llm_client,
        )
    except Exception as e:
        # 红线规则：不静默异常，降级为未偏离
        logger.error(
            "Topic Guard 节点：detect_topic_shift 调用失败: %s，默认未偏离",
            str(e),
            exc_info=True,
        )
        return {
            "need_topic_switch": False,
            "new_topic_label": "",
            "switch_type": "",
            "system_reminder": "",
        }

    # ---- 生成系统提醒消息（仅 drift 跑题时） ----
    system_reminder = ""
    if need_switch and switch_type == "drift":
        system_reminder = (
            f"[系统提示] 话题似乎偏离了「{current_topic}」，"
            f"已切换到新话题「{new_topic}」。"
            f"如需回到原话题，请发送 @主持人 回归话题。"
        )
        logger.info(
            "Topic Guard 节点：生成跑题提醒消息=%s",
            system_reminder[:100],
        )
    elif need_switch and switch_type == "extension":
        logger.info(
            "Topic Guard 节点：检测到自然延伸，旧话题=%s → 新话题=%s",
            current_topic,
            new_topic,
        )

    logger.info(
        "[topic_guard] 检测完成 | need_switch=%s, switch_type=%s → %s",
        need_switch,
        switch_type if switch_type else "无偏离",
        "summarize_topic" if need_switch else "reflect",
    )

    return {
        "need_topic_switch": need_switch,
        "new_topic_label": new_topic if new_topic else "",
        "switch_type": switch_type if switch_type else "",
        "system_reminder": system_reminder,
    }

# ============================================================================

async def summarize_topic_node(state: GroupChatState) -> Dict[str, Any]:
    """
    L2 话题摘要生成节点：在话题切换时生成 L2 话题摘要，收尾旧话题。

    触发条件：topic_guard_node 检测到 need_topic_switch=True 时进入本节点。

    FP11 职责：
      1. 收集当前话题下所有 L1 轮次笔记（从 state.l1_history）
      2. 调用 LLM 生成 L2 话题摘要 JSON
      3. 将 L2 追加到 state.l2_summaries 列表
      4. 更新 current_topic 为新话题、清空 l1_history（准备积累新话题笔记）
      5. 打 log.info 记录摘要生成结果

    L2 输出格式（JSON）：
      {
        "topic": "量子隧穿基本原理",
        "round_range": "2-5",
        "summary": "一段连贯的段落总结该话题的讨论过程与结论",
        "conclusions": ["结论1", "结论2"],
        "disagreements_resolved": ["已解决的争议"],
        "disagreements_open": []
      }

    输入依赖：
      - state["l1_history"]: 当前话题下所有轮次的 L1 笔记
      - state["current_topic"]: 旧话题标签
      - state["new_topic_label"]: 新话题标签
      - state["round_index"]: 当前讨论轮次

    输出字段：
      - state["l2_summaries"]: 追加一条 L2 摘要
      - state["current_topic"]: 更新为新话题
      - state["l1_history"]: 清空（新话题重新积累）
      - state["topic_key_points"]: 清空（新话题重新积累）

    Args:
        state: 当前状态字典

    Returns:
        Dict[str, Any]: L2 摘要 + 话题切换状态更新
    """
    l1_history = state.get("l1_history", [])
    current_topic = state.get("current_topic", "未命名话题")
    new_topic_label = state.get("new_topic_label", "")
    round_index = state.get("round_index", 1)

    logger.info(
        "[summarize_topic] L2 话题摘要生成：话题切换时收尾旧话题，生成结构化摘要 | "
        "old_topic='%s', new_topic='%s', l1_history=%d 条, switch_type=%s",
        current_topic,
        new_topic_label,
        len(l1_history),
        state.get("switch_type", ""),
    )

    # ---- 计算 round_range ----
    # 从 L1 记录中提取最小和最大轮次，用于摘要的覆盖范围标注
    round_numbers = [
        n.get("round", round_index) for n in l1_history if n.get("round")
    ]
    if round_numbers:
        round_range = f"{min(round_numbers)}-{max(round_numbers)}"
    else:
        round_range = str(round_index)

    # ---- 构建 L1 笔记文本供 LLM 使用 ----
    l1_text_parts = []
    for note in l1_history:
        r = note.get("round", "?")
        summary = note.get("summary", "")
        key_pts = note.get("key_points", [])
        l1_text_parts.append(
            f"第{r}轮：\n"
            f"  摘要：{summary}\n"
            f"  关键点：{'; '.join(key_pts) if key_pts else '无'}"
        )

    if not l1_text_parts:
        logger.warning("L2 摘要节点：无 L1 历史笔记，生成降级摘要")
        l2_json: Dict[str, Any] = {
            "topic": current_topic,
            "round_range": round_range,
            "summary": f"关于「{current_topic}」的讨论（第{round_range}轮）",
            "conclusions": [],
            "disagreements_resolved": [],
            "disagreements_open": [],
        }
    else:
        l1_combined = "\n".join(l1_text_parts)

        try:
            llm_client = _get_llm_client()

            l2_prompt = (
                f"请基于以下关于「{current_topic}」的多轮讨论笔记，生成 L2 话题摘要。\n\n"
                f"## 各轮次 L1 笔记\n\n{l1_combined}\n\n"
                "请用 JSON 格式输出话题摘要。"
            )

            l2_schema = {
                "name": "l2_topic_summary",
                "schema": {
                    "type": "object",
                    "properties": {
                        "topic": {"type": "string", "description": "话题名称"},
                        "round_range": {"type": "string", "description": "覆盖的轮次范围，如 1-3"},
                        "summary": {"type": "string", "description": "一段连贯段落总结该话题的讨论过程、核心发现和最终结论"},
                        "conclusions": {"type": "array", "items": {"type": "string"}, "description": "该话题达成的具体结论"},
                        "disagreements_resolved": {"type": "array", "items": {"type": "string"}, "description": "讨论中已解决的分歧"},
                        "disagreements_open": {"type": "array", "items": {"type": "string"}, "description": "讨论中未解决的争议或开放问题"},
                    },
                    "required": ["topic", "round_range", "summary", "conclusions", "disagreements_resolved", "disagreements_open"],
                    "additionalProperties": False,
                },
            }

            messages = [{"role": "user", "content": l2_prompt}]
            l2_response = await llm_client.chat_sync(
                messages=messages,

                json_mode=True,
                json_schema=l2_schema,
            )

            if l2_response:
                l2_parsed = _extract_json(l2_response)
                if l2_parsed and isinstance(l2_parsed, dict):
                    l2_json = l2_parsed
                    logger.info(
                        "L2 摘要节点：话题摘要生成成功 —— topic=%s，round_range=%s",
                        l2_json.get("topic", ""),
                        l2_json.get("round_range", ""),
                    )
                else:
                    logger.error("L2 摘要节点：未找到 JSON，使用降级摘要")
                    l2_json = {
                        "topic": current_topic,
                        "round_range": round_range,
                        "summary": l2_response[:500],
                        "conclusions": [],
                        "disagreements_resolved": [],
                        "disagreements_open": [],
                    }
            else:
                logger.warning("L2 摘要节点：LLM 返回空内容，使用降级摘要")
                l2_json = {
                    "topic": current_topic,
                    "round_range": round_range,
                    "summary": f"关于「{current_topic}」的讨论总结（覆盖第{round_range}轮）",
                    "conclusions": [],
                    "disagreements_resolved": [],
                    "disagreements_open": [],
                }

        except Exception as e:
            # 红线规则：不静默异常，降级输出
            logger.error(
                "L2 摘要节点：LLM 调用失败: %s，使用降级摘要",
                str(e),
                exc_info=True,
            )
            l2_json = {
                "topic": current_topic,
                "round_range": round_range,
                "summary": f"关于「{current_topic}」的讨论总结（降级生成）",
                "conclusions": [],
                "disagreements_resolved": [],
                "disagreements_open": [],
            }

    # ---- 追加 L2 到已有列表 ----
    existing_l2 = list(state.get("l2_summaries", []))
    existing_l2.append(l2_json)

    # ---- 话题切换：更新话题、清空 L1 历史、重置切换标志 ----
    new_topic = new_topic_label if new_topic_label else current_topic
    logger.info(
        "[summarize_topic] L2 摘要完成 | %s → %s, l2_total=%d → reflect",
        current_topic,
        new_topic,
        len(existing_l2),
    )

    return {
        "l2_summaries": existing_l2,
        "current_topic": new_topic,
        "l1_history": [],           # 新话题重新积累 L1 笔记
        "topic_key_points": [],     # 新话题重新积累知识点
        "need_topic_switch": False,  # 重置切换标志
    }


# ============================================================================
# 辅助函数：角色主动插话审阅
# ============================================================================

async def _review_for_interjection(
    state: GroupChatState,
    llm_client: BaseAgent,
) -> List[Dict[str, Any]]:
    """
    让非本轮发言的角色审阅本轮回复，如有需要则主动插话。

    此函数在 reflect_node 判断 should_continue=true 后调用。
    每个非发言人获得一次审阅机会，如果回复不是 [PASS] 则追加到 agent_responses。

    控制规则（来自 FP09 规格）：
      - 每个角色每轮最多插话 1 次
      - 插话不计算在 max_rounds 内（不增加 round_index）
      - 审阅 prompt 告知角色：有补充/纠正就简短回复，无则回复 [PASS]

    实现细节：
      - 从 agent_responses 中检查该角色是否已有回复（本轮发言或已插话）
      - 如果已有回复则跳过（每轮最多插话 1 次）

    Args:
        state: 当前状态字典（含 agents、agent_responses、responders、round_index）
        llm_client: LLM 客户端实例

    Returns:
        List[Dict]: 插话列表 [{"agent_name": str, "content": str, "round": int}, ...]
    """
    responders: List[str] = state.get("responders", [])
    agents: List[dict] = state.get("agents", [])
    agent_responses: List[dict] = state.get("agent_responses", [])
    round_index = state.get("round_index", 1)

    # ---- 排查哪些角色已有回复（包括本轮发言和已追加的插话） ----
    already_responded: set = set()
    for resp in agent_responses:
        name = resp.get("agent_name", "")
        if name:
            already_responded.add(name)

    # ---- 构建本轮回复文本（供审阅 prompt 使用） ----
    responses_text = ""
    for resp in agent_responses:
        name = resp.get("agent_name", "")
        content = resp.get("content", "")
        # 只展示本轮回复
        if resp.get("round") == round_index:
            responses_text += f"【{name}】：{content}\n\n"

    if not responses_text.strip():
        logger.debug(
            "插话审阅：本轮无有效回复文本，跳过审阅"
        )
        return []

    interjections: List[Dict[str, Any]] = []

    # ---- 遍历所有角色，非发言且未插话的角色获得审阅机会 ----
    for agent in agents:
        agent_name = agent.get("name", "")

        # 跳过本轮已发言或已插话的角色
        if not agent_name or agent_name in already_responded:
            continue

        system_prompt = _build_enriched_system_prompt(agent)

        # ---- 组装审阅 prompt ----
        review_prompt = (
            "以下是本轮其他角色的发言，请审阅是否需要插话。\n\n"
            "插话标准（必须至少满足一项）：\n"
            "1. 你有重要的补充信息或不同观点，能实质推动讨论\n"
            "2. 前序发言中存在事实错误需要纠正\n"
            "3. 讨论遗漏了关键角度，不说会导致讨论片面\n\n"
            "不应插话的情况：礼貌性附和、单纯认同、'补充得不错'等空洞评价、"
            "与你的领域无关的补充。\n"
            "如有实质性贡献，请简短回复（控制在2-3句话以内）。如无，回复 [PASS]。\n\n"
            f"本轮讨论内容：\n{responses_text}"
        )

        try:
            logger.info(
                "插话审阅：角色 %s 正在审阅本轮发言（第 %d 轮）",
                agent_name,
                round_index,
            )

            messages = [{"role": "user", "content": review_prompt}]
            llm_model = agent.get("llm_model", "")
            llm_base_url = agent.get("llm_base_url", "")
            llm_api_key = agent.get("llm_api_key", "")
            llm_provider = agent.get("llm_provider", "")
            review_response = await llm_client.chat_sync(
                messages=messages,
                system=system_prompt,

                model=llm_model,
                base_url=llm_base_url,
                api_key=llm_api_key,
                provider=llm_provider,
            )

            if not review_response:
                logger.warning(
                    "插话审阅：角色 %s LLM 返回空内容，视为 [PASS]",
                    agent_name,
                )
                continue

            # ---- 判断是否插话 ----
            if "[PASS]" in review_response:
                logger.debug(
                    "插话审阅：角色 %s 选择不插话（回复含 [PASS]）",
                    agent_name,
                )
            else:
                logger.info(
                    "插话审阅：角色 %s 主动插话 —— 内容长度=%d 字符",
                    agent_name,
                    len(review_response),
                )
                interjection_content = review_response.strip()
                interjections.append({
                    "agent_name": agent_name,
                    "content": interjection_content,
                    "round": round_index,
                })
                # 标记为已发言（防止同轮重复插话）
                already_responded.add(agent_name)

                # ---- 推送插话到 SSE 流，前端可立即展示 ----
                stream_queue = _get_stream_queue()
                if stream_queue:
                    try:
                        # 模拟流式：整段插话拆成若干 chunk 推送
                        chunk_size = 20
                        for k in range(0, len(interjection_content), chunk_size):
                            await stream_queue.put({
                                "agent_name": agent_name,
                                "content": interjection_content[k:k + chunk_size],
                                "type": "chunk",
                                "round": round_index,
                            })
                        await stream_queue.put({
                            "agent_name": agent_name,
                            "type": "done",
                            "round": round_index,
                        })
                        logger.info(
                            "插话审阅：已推送 SSE 事件: agent=%s, round=%d",
                            agent_name, round_index,
                        )
                    except Exception as e:
                        logger.error(
                            "插话审阅：推送 SSE 失败: agent=%s, error=%s",
                            agent_name, str(e),
                        )

        except Exception as e:
            # 红线规则：不静默异常，记录错误但继续检查其他角色
            logger.error(
                "插话审阅：角色 %s 审阅调用失败: %s",
                agent_name,
                str(e),
                exc_info=True,
            )

    if interjections:
        logger.info(
            "插话审阅：本轮共 %d 个角色主动插话 —— %s",
            len(interjections),
            [i["agent_name"] for i in interjections],
        )
    else:
        logger.info("插话审阅：本轮无角色主动插话")

    return interjections


# ============================================================================
# Node 5: 反思节点（reflect）
# ============================================================================

async def reflect_node(state: GroupChatState) -> Dict[str, Any]:
    """
    反思节点（Reflect）：判断本轮讨论是否充分，决定是否继续下一轮。

    职责：
      a. 轮次检查：如果 round_index >= max_rounds → should_continue = false
      b. 讨论质量判断：调用 LLM 判断话题是否已讨论充分
         返回 JSON: {"continue": bool, "reason": str}
      c. 生成 L1 轮次笔记：
         调用 LLM 生成本轮的结构化笔记
         JSON: {"summary": "...", "key_points": [...], "open_questions": [...], "contributors": [...]}

    输入依赖：
      - state["agent_responses"]: 本轮回复内容
      - state["round_index"] / state["max_rounds"]: 轮次控制
      - state["current_topic"]: 当前话题
      - state["history_messages"]: 历史上下文

    输出字段：
      - state["should_continue"]: 是否继续
      - state["l1_notes"]: 本轮轮次笔记 JSON
      - state["round_index"]: 若继续则 +1

    Args:
        state: 当前状态字典

    Returns:
        Dict[str, Any]: 更新了控制字段和摘要字段的状态
    """
    round_index = state.get("round_index", 1)
    max_rounds = state.get("max_rounds", 5)
    agent_responses = state.get("agent_responses", [])
    current_topic = state.get("current_topic", "未命名话题")

    logger.info(
        "[reflect] 反思节点：判断讨论充分度 + 生成 L1 轮次笔记 + 插话审阅 | "
        "round=%d/%d, topic='%s', responses=%d 条, speakers=%s",
        round_index,
        max_rounds,
        current_topic,
        len(agent_responses),
        [r.get("agent_name", "?") for r in agent_responses],
    )

    llm_client = _get_llm_client()

    # ---- 构建本轮回复的文本摘要（供 LLM 分析） ----
    responses_text = ""
    for resp in agent_responses:
        name = resp.get("agent_name", "")
        content = resp.get("content", "")
        responses_text += f"【{name}】：{content}\n\n"

    if not responses_text:
        responses_text = "（本轮无有效回复）"

    # ================================================================
    # 1) 为每个发言人分别生成 L1 轮次笔记
    # ================================================================
    agent_l1_notes: Dict[str, Dict[str, Any]] = {}
    agent_responses_this_round = [
        r for r in agent_responses if r.get("round") == round_index
    ]

    if agent_responses_this_round:
        logger.info(
            "[reflect] 开始为 %d 个发言人生成 L1 笔记: %s",
            len(agent_responses_this_round),
            [r.get("agent_name", "?") for r in agent_responses_this_round],
        )
        async def _gen_l1_for_agent(resp: dict) -> tuple[str, Dict[str, Any]]:
            """为单个角色生成本轮 L1 笔记"""
            agent_name = resp.get("agent_name", "unknown")
            content = resp.get("content", "")

            logger.info("[reflect] 正在为 %s 生成 L1 笔记 (round=%d, content_len=%d)", agent_name, round_index, len(content))

            l1_prompt = (
                f"以下是「{agent_name}」在第{round_index}轮关于「{current_topic}」的发言。\n\n"
                f"发言内容：\n{content}\n\n"
                "请针对这段发言生成该角色的学习笔记。"
                "只输出一个 JSON 对象，字段名必须严格使用：round, agent_name, summary, key_points。\n"
                "不要修改字段名，不要添加其他字段，不要输出任何解释性文字。\n\n"
                "示例输出格式：\n"
                f'{{"round": {round_index}, "agent_name": "{agent_name}", "summary": "核心观点总结", "key_points": ["要点1", "要点2"]}}'
            )

            l1_schema = {
                "name": "l1_note",
                "schema": {
                    "type": "object",
                    "properties": {
                        "round": {"type": "integer"},
                        "agent_name": {"type": "string"},
                        "summary": {"type": "string", "description": "用1-2句话总结该角色的核心观点"},
                        "key_points": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "关键要点列表，1-3条",
                        },
                    },
                    "required": ["round", "agent_name", "summary", "key_points"],
                    "additionalProperties": False,
                },
            }

            try:
                l1_messages = [{"role": "user", "content": l1_prompt}]
                l1_response = await llm_client.chat_sync(
                    messages=l1_messages,

                    json_mode=True,
                    json_schema=l1_schema,
                )
                logger.info("[reflect] %s L1 LLM 返回: len=%d, preview=%s",
                            agent_name, len(l1_response) if l1_response else 0,
                            (l1_response[:80] if l1_response else "空"))
                if l1_response:
                    parsed = _extract_json(l1_response)
                    if parsed and isinstance(parsed, dict):
                        logger.info("[reflect] %s L1 笔记生成成功: summary=%s",
                                    agent_name, parsed.get("summary", "")[:80])
                        return agent_name, parsed
                    else:
                        logger.warning("[reflect] %s L1 LLM 返回无 JSON，使用降级", agent_name)
            except Exception as e:
                logger.error("[reflect] %s L1 笔记生成异常: %s", agent_name, str(e), exc_info=True)

            return agent_name, {
                "round": round_index,
                "agent_name": agent_name,
                "summary": content[:200],
                "key_points": [],
            }

        # 并发为每个发言人生成 L1 笔记
        tasks = [_gen_l1_for_agent(r) for r in agent_responses_this_round]
        logger.info("[reflect] 并发执行 %d 个 L1 笔记生成任务", len(tasks))
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for result in results:
            if isinstance(result, Exception):
                logger.error("[reflect] L1 生成任务异常: %s", str(result))
            elif isinstance(result, tuple):
                name, notes = result
                agent_l1_notes[name] = notes
                logger.info(
                    "[reflect] %s L1 笔记已收集: summary=%s",
                    name, notes.get("summary", "")[:80],
                )
    else:
        logger.info("[reflect] 本轮无发言人回复，跳过 L1 笔记生成")

    # 取第一个角色的 L1 笔记作为兼容字段
    first_l1 = next(iter(agent_l1_notes.values()), {}) if agent_l1_notes else {}
    l1_notes = first_l1

    # ---- FP11：L1 笔记累积 + 每角色推送 round_end ----
    l1_history = list(state.get("l1_history", []))
    for name, notes in agent_l1_notes.items():
        l1_history.append(notes)

    stream_queue = _get_stream_queue()
    if stream_queue:
        for name, notes in agent_l1_notes.items():
            try:
                await stream_queue.put({
                    "type": "round_end",
                    "round": round_index,
                    "agent_name": name,
                    "l1_notes": notes,
                })
                logger.info(
                    "[reflect] round_end 已推送 | round=%d, agent=%s",
                    round_index, name,
                )
            except Exception as e:
                logger.error("[reflect] 推送 round_end 失败: agent=%s, error=%s", name, str(e))

    # ---- FP11：将 L1 的 key_points 合并到 topic_key_points（去重追加） ----
    existing_kps = set(state.get("topic_key_points", []))
    for notes in agent_l1_notes.values():
        new_kps = notes.get("key_points", [])
        if new_kps:
            for kp in new_kps:
                if kp and kp.strip() and kp not in existing_kps:
                    existing_kps.add(kp)
    topic_key_points = list(existing_kps)

    # ================================================================
    # 窗口溢出检测（Memory Agent Platform 集成 —— Auto-Ingest I12）
    # ================================================================
    # 当滑动窗口（max_rounds / max_tokens）溢出时，自动将滑出的旧轮次
    # 通过 MCP memory_ingest 写入长期记忆。保留最后 overlap=2 轮作为上下文衔接。
    #
    # 从 state 读取已有的溢出相关字段，保留历史值
    window_overflow = state.get("window_overflow", False)
    ingested_rounds_val = list(state.get("ingested_rounds", []))
    last_ingest_id_val = state.get("last_ingest_id", "")

    # 获取溢出检测所需的上下文
    _group_context = state.get("group_context", {})
    group_id = _group_context.get("group_id", "")
    thread_id = state.get("thread_id", "")
    _history_messages = state.get("history_messages", [])
    _agent_responses = state.get("agent_responses", [])

    # 溢出判断条件：
    # 1. round_index > max_rounds（轮次超限）
    # 2. 或者累计消息 token 数 > 64000（用字符数估算，1 token ≈ 2 字符 → 128000 字符）
    should_overflow = False
    overflow_reason = ""
    estimated_tokens = 0

    if round_index > max_rounds:
        should_overflow = True
        overflow_reason = f"轮次超限（{round_index}/{max_rounds}）"
    else:
        # 估算总 token 数（字符数 / 2）
        total_chars = sum(len(str(m.get("content", ""))) for m in _history_messages)
        total_chars += sum(len(str(r.get("content", ""))) for r in _agent_responses)
        estimated_tokens = total_chars // 2
        if estimated_tokens > 64000:
            should_overflow = True
            overflow_reason = f"Token 超限（约 {estimated_tokens}/64000）"

    if should_overflow and group_id and thread_id:
        # 计算要 ingest 的轮次范围
        overlap = 2  # 保留最后 2 轮作上下文衔接
        ingest_end_round = max(1, round_index - overlap)
        ingest_start_round = max(1, ingest_end_round - 8)  # 每批最多 8 轮

        # 跳过已 ingest 的轮次（避免重复处理）
        if ingested_rounds_val:
            ingest_start_round = max(ingest_start_round, max(ingested_rounds_val) + 1)

        if ingest_start_round <= ingest_end_round:
            new_ingested = list(range(ingest_start_round, ingest_end_round + 1))

            # 收集要 ingest 的消息内容（从 history_messages 和 agent_responses 中提取）
            overflow_content_parts = []
            for msg in _history_messages:
                msg_round = msg.get("round", 0)
                if ingest_start_round <= msg_round <= ingest_end_round:
                    overflow_content_parts.append(
                        f"[第{msg_round}轮] {msg.get('sender_name', '?')}: {msg.get('content', '')}"
                    )
            for resp in _agent_responses:
                resp_round = resp.get("round", 0)
                if ingest_start_round <= resp_round <= ingest_end_round:
                    overflow_content_parts.append(
                        f"[第{resp_round}轮] {resp.get('agent_name', '?')}: {resp.get('content', '')}"
                    )

            overflow_content = "\n\n".join(overflow_content_parts)

            if overflow_content.strip():
                # 在后台任务中调用 ingest（不阻塞当前回复流）
                async def _do_ingest():
                    """后台任务：调用 MCP memory_ingest 写入长期记忆，失败不崩溃"""
                    try:
                        from src.mcp_client.client import MCPClient
                        from src.mcp_client.memory import MemoryClient
                        from src.config import BOT_AGENT_URL

                        mcp = MCPClient(base_url=BOT_AGENT_URL)
                        mem = MemoryClient(mcp, tenant_id=group_id)

                        window_info = {
                            "round_range": f"{ingest_start_round}-{ingest_end_round}",
                            "token_count": estimated_tokens,
                            "reason": overflow_reason,
                        }

                        result = await mem.ingest(
                            content=overflow_content,
                            session_id=thread_id,
                            window_info=window_info,
                        )
                        logger.info(
                            "窗口溢出 ingest 完成: group=%s, rounds=%s, ingest_id=%s",
                            group_id, window_info["round_range"], result.get("ingest_id", "?"),
                        )
                        return result
                    except Exception as e:
                        logger.error("窗口溢出 ingest 失败: %s", e)
                        return {"error": str(e)}

                # 创建后台任务（不阻塞，不等待）—— 用户等待回复不应被 memory ingest 延迟
                asyncio.create_task(_do_ingest())

                window_overflow = True
                ingested_rounds_val = ingested_rounds_val + new_ingested
                last_ingest_id_val = "pending..."  # 后台任务完成后可更新

                logger.info(
                    "窗口溢出触发 ingest: group=%s, rounds=%d-%d, reason=%s",
                    group_id, ingest_start_round, ingest_end_round, overflow_reason,
                )

    # ================================================================
    # 2) 判断是否达到最大轮次 / 一对一禁止续轮
    # ================================================================
    agents = state.get("agents", [])
    group_context = state.get("group_context", {}) or {}
    topic = group_context.get("topic", "") or current_topic
    chat_type = str(state.get("chat_type") or group_context.get("chat_type") or "group")
    is_private_chat = chat_type == "private" or len(agents) <= 1 or topic == "自由对话"

    if round_index >= max_rounds or is_private_chat:
        logger.info(
            "反思节点：结束本轮讨论 should_continue=false | reason=%s, round=%d/%d, agents=%d, topic=%s, chat_type=%s",
            "单角色/私聊" if is_private_chat else "已达最大轮次",
            round_index,
            max_rounds,
            len(agents),
            topic,
            chat_type,
        )
        return {
            "should_continue": False,
            "l1_notes": l1_notes,
            "l1_history": l1_history,
            "topic_key_points": topic_key_points,
            "window_overflow": window_overflow,
            "ingested_rounds": ingested_rounds_val,
            "last_ingest_id": last_ingest_id_val,
        }

    # ================================================================
    # 3) 调用 LLM 判断是否需要继续讨论
    # ================================================================
    # 注意：解析失败时必须默认 False，避免死循环和单人自问自答
    should_continue = False
    continue_reason = "默认结束本轮"

    try:
        continue_prompt = (
            f"以下是第{round_index}轮关于「{current_topic}」的群聊讨论。\n\n"
            f"讨论内容：\n{responses_text}\n"
            "请基于以上讨论判断是否还需要继续下一轮：\n\n"
            "判断标准：\n"
            "1）本轮是否产生了新的实质性信息（新观点、新论据、新问题）？\n"
            "2）是否有未解决的重要分歧或未回答的明确问题？\n"
            "3）继续讨论是否可能产出有价值的内容，还是只是在重复已有观点？\n\n"
            "如果本轮只是礼节性回应（如打招呼、简单认同）、或讨论已自然结束，应返回 false。\n"
            "是否需要继续下一轮讨论以及判断的简要原因 请务必填写，请严格按照 JSON 格式输出。"
        )

        continue_schema = {
            "name": "continue_decision",
            "schema": {
                "type": "object",
                "properties": {
                    "continue": {"type": "boolean", "description": "是否需要继续下一轮讨论"},
                    "reason": {"type": "string", "description": "判断的简要原因"},
                },
                "required": ["continue", "reason"],
                "additionalProperties": False,
            },
        }
        continue_messages = [{"role": "user", "content": continue_prompt}]
        continue_response = await llm_client.chat_sync(
            messages=continue_messages,
            json_mode=True,
            json_schema=continue_schema,
        )

        if continue_response:
            result = _extract_json(continue_response)
            if result and isinstance(result, dict):
                # 兜底：解析失败时默认结束，避免群聊死循环 / 私聊自问自答
                should_continue = bool(result.get("continue", False))
                continue_reason = result.get("reason", "LLM 未提供原因")
                logger.info(
                    "反思节点是否继续回答===========================：LLM 判断 should_continue=%s，原因=%s",
                    should_continue,
                    continue_reason,
                )
            else:
                logger.error(
                    "反思节点是否继续回答=======================：继续判断响应中未找到 JSON，"
                    "兜底 should_continue=false（避免死循环）"
                )
                should_continue = False
                continue_reason = "LLM 响应格式异常，兜底结束"
        else:
            logger.warning(
                "反思节点是否继续回答：继续判断 LLM 返回空，兜底 should_continue=false"
            )
            should_continue = False
            continue_reason = "LLM 返回空，兜底结束"
    except Exception as e:
        logger.error(
            "反思节点：继续判断 LLM 调用失败: %s，兜底 should_continue=false",
            str(e),
            exc_info=True,
        )
        should_continue = False
        continue_reason = f"LLM 调用异常: {str(e)}"

    # ---- 计算下一轮轮次 ----
    new_round_index = round_index + 1 if should_continue else round_index

    # ================================================================
    # 4) 角色主动插话审阅（FP09 新增）
    # 如果 should_continue=true，让非本轮发言的角色审阅回复并主动插话
    # ================================================================
    interjections: List[Dict[str, Any]] = []
    if should_continue:
        try:
            interjections = await _review_for_interjection(state, llm_client)
            if interjections:
                # 将插话追加到 agent_responses（不增加 round_index）
                updated_responses = list(agent_responses) + interjections
                logger.info(
                    "反思节点：已追加 %d 条插话到 agent_responses，"
                    "总数=%d",
                    len(interjections),
                    len(updated_responses),
                )
                # 更新局部变量，供后续日志和返回使用
                agent_responses = updated_responses
        except Exception as e:
            # 红线规则：插话审阅异常不影响主流程
            logger.error(
                "反思节点：插话审阅流程异常: %s，继续正常流程",
                str(e),
                exc_info=True,
            )

    logger.info(
        "[reflect] 反思完成 | should_continue=%s, reason=%s, next_round=%s, 插话=%d → %s",
        should_continue,
        continue_reason,
        new_round_index if should_continue else "N/A",
        len(interjections),
        "router" if should_continue else "summary",
    )

    # ---- FP11：每轮结束立即推送 round_end（按角色分别推送） ----
    stream_queue = _get_stream_queue()
    logger.info(
        "[reflect] round_end 推送准备: stream_queue=%s, agent_l1_notes=%d 条, keys=%s",
        "存在" if stream_queue else "NULL!",
        len(agent_l1_notes),
        list(agent_l1_notes.keys()),
    )
    if stream_queue:
        if agent_l1_notes:
            for name, notes in agent_l1_notes.items():
                # 从 agent_responses 中找到该角色的 message_id
                resp_msg_id = ""
                for r in agent_responses_this_round:
                    if r.get("agent_name") == name:
                        resp_msg_id = r.get("message_id", "")
                        break
                try:
                    payload = {
                        "type": "round_end",
                        "round": round_index,
                        "agent_name": name,
                        "message_id": resp_msg_id,
                        "l1_notes": notes,
                    }
                    await stream_queue.put(payload)
                    logger.info(
                        "[reflect] round_end 已推送: round=%d, agent=%s, message_id=%s, summary=%s",
                        round_index, name, resp_msg_id, notes.get("summary", "")[:80],
                    )
                except Exception as e:
                    logger.error("[reflect] round_end 推送失败: agent=%s, error=%s", name, str(e))
        else:
            logger.warning("[reflect] agent_l1_notes 为空，无 round_end 推送")
    else:
        logger.warning("[reflect] stream_queue 为 None，round_end 无法推送！")

    # ---- 将本轮 agent 回复追加到 history_messages，供下一轮使用 ----
    # Java chat_server 会在 done 事件时持久化到 Redis/SQLite，
    # 这里只需更新 state 中的 history_messages，避免重复写入 Redis。
    updated_history: List[dict] = list(state.get("history_messages", []))
    if should_continue:
        now = _now_iso()
        for resp in agent_responses_this_round:
            agent_name = resp.get("agent_name", "")
            content = resp.get("content", "")
            if agent_name and content:
                updated_history.append({
                    "role": "assistant",
                    "sender_name": agent_name,
                    "content": content,
                    "round": round_index,
                    "created_at": now,
                })
        logger.info(
            "[reflect] 已将 %d 条回复追加到 history_messages，总计 %d 条 → router",
            len(agent_responses_this_round),
            len(updated_history),
        )

    return {
        "should_continue": should_continue,
        "l1_notes": l1_notes,
        "l1_history": l1_history,
        "topic_key_points": topic_key_points,
        "round_index": new_round_index,
        "agent_responses": agent_responses,
        "history_messages": updated_history,
        "window_overflow": window_overflow,
        "ingested_rounds": ingested_rounds_val,
        "last_ingest_id": last_ingest_id_val,
    }


# ============================================================================
# Node 6: 总结节点（summary）
# ============================================================================

async def summary_node(state: GroupChatState) -> Dict[str, Any]:
    """
    总结节点（Summary）：在讨论结束时生成最终学习总结 + L3 全局综述（FP11）。

    FP11 增强职责：
      1. 汇总所有轮次的 agent_responses、本轮的 l1_notes、所有 L2 话题摘要
      2. 调用 LLM 生成结构化最终学习总结（Markdown 格式含 L2 内容）
      3. 如果有 >=1 个 L2 摘要，同时生成 L3 全局综述 JSON
      4. 错误降级：LLM 调用失败时手动拼装基本总结

    FP11 L3 输出格式（JSON）：
      {
        "session_id": "group_xxx",
        "overview": "本次讨论了多个子话题...",
        "knowledge_graph": {"话题A": ["知识点1"], "话题B": ["知识点2"]},
        "updated_at": "ISO 8601"
      }

    输入依赖：
      - state["agent_responses"]: 所有轮次的回复
      - state["l1_notes"]: 最后一轮 L1 笔记
      - state["l1_history"]: 所有 L1 笔记（FP11）
      - state["l2_summaries"]: 所有 L2 话题摘要（FP11）
      - state["current_topic"]: 讨论话题
      - state["group_context"]: 群聊场景信息

    输出字段：
      - state["final_summary"]: Markdown 格式的最终学习总结
      - state["l3_overview"]: L3 全局综述 JSON 字符串（FP11 新增）

    Args:
        state: 当前状态字典

    Returns:
        Dict[str, Any]: 包含 final_summary 和 l3_overview 的状态更新
    """
    agent_responses = state.get("agent_responses", [])
    l1_notes = state.get("l1_notes", {})
    l1_history = state.get("l1_history", [])
    l2_summaries = state.get("l2_summaries", [])
    current_topic = state.get("current_topic", "未命名话题")
    round_index = state.get("round_index", 1)

    logger.info(
        "[summary] 总结节点：讨论结束，生成最终学习总结 + L3 全局综述 | "
        "topic='%s', total_responses=%d, total_rounds=%d, l1_history=%d, l2_summaries=%d",
        current_topic,
        len(agent_responses),
        round_index,
        len(l1_history),
        len(l2_summaries),
    )

    llm_client = _get_llm_client()

    # ---- 构建所有回复的文本 ----
    responses_text = ""
    for resp in agent_responses:
        name = resp.get("agent_name", "")
        content = resp.get("content", "")
        responses_text += f"### {name}\n\n{content}\n\n"

    # ---- 构建 L1 笔记内容 ----
    l1_text = ""
    if l1_notes:
        l1_summary = l1_notes.get("summary", "")
        if l1_summary:
            l1_text += f"本轮笔记摘要：{l1_summary}\n\n"
        key_points = l1_notes.get("key_points", [])
        if key_points:
            l1_text += "关键要点：\n"
            for p in key_points:
                l1_text += f"- {p}\n"
            l1_text += "\n"
        open_questions = l1_notes.get("open_questions", [])
        if open_questions:
            l1_text += "未解决问题：\n"
            for q in open_questions:
                l1_text += f"- {q}\n"
            l1_text += "\n"

    # ---- 构建 L2 摘要内容（FP11） ----
    l2_text = ""
    if l2_summaries:
        l2_text = "## 历史话题摘要\n\n"
        for i, l2 in enumerate(l2_summaries, 1):
            topic = l2.get("topic", "未命名")
            summary = l2.get("summary", "")
            conclusions = l2.get("conclusions", [])
            l2_text += f"### 话题{i}：{topic}\n{summary}\n"
            if conclusions:
                l2_text += "结论：\n"
                for c in conclusions:
                    l2_text += f"- {c}\n"
            l2_text += "\n"

    try:
        summary_prompt = (
            f"请基于以下关于「{current_topic}」的群聊讨论，生成最终学习总结（Markdown 格式）。\n\n"
            f"## 讨论内容\n\n{responses_text}\n"
            f"## L1 轮次笔记\n\n{l1_text}\n"
            f"{l2_text}\n"
            "请按以下 Markdown 结构生成总结：\n\n"
            f"# {current_topic} 学习总结\n\n"
            "## 核心收获\n"
            "（列出 3-5 条最重要的学习收获，每条用 - 开头）\n\n"
            "## 关键讨论点\n"
            "（列出讨论中涉及的核心观点和论证过程）\n\n"
            "## 遗留问题\n"
            "（列出尚未完全解决或值得继续深究的问题）\n\n"
            "## 后续学习建议\n"
            "（给出后续深入学习的具体建议方向）"
        )
        logger.info(f"pc-当前回答需要总结的问题========================:{summary_prompt}")
        messages = [{"role": "user", "content": summary_prompt}]
        summary_text = await llm_client.chat_sync(
            messages=messages,

        )
        logger.info(f"pc-当前回答已经总结的结果========================:{summary_text}")
        if not summary_text:
            # ---- 降级：LLM 调用失败时手动拼装基本总结 ----
            logger.warning("总结节点：LLM 返回空内容，使用降级总结")
            summary_text = (
                f"# {current_topic} 学习总结\n\n"
                f"本次讨论共进行了 {round_index} 轮，收集 {len(agent_responses)} 条角色回复。\n\n"
            )
            for resp in agent_responses:
                name = resp.get("agent_name", "")
                content_short = resp.get("content", "")[:300]
                summary_text += f"## {name}\n\n{content_short}...\n\n"

        # ================================================================
        # FP11 L3 全局综述生成
        # 如果存在 L2 话题摘要，则生成 L3 全局综述 JSON
        # ================================================================
        l3_overview_str = await _generate_l3_overview(
            thread_id=state.get("thread_id", ""),
            l2_summaries=l2_summaries,
            llm_client=llm_client,
        )

        logger.info(
            "[summary] 总结完成 | final_summary 长度=%d 字符, l3_overview=%s → END",
            len(summary_text),
            "已生成" if l3_overview_str else "跳过",
        )

        return {
            "final_summary": summary_text,
            "l3_overview": l3_overview_str,
        }

    except Exception as e:
        # 红线规则：不静默异常，降级输出
        logger.error(
            "总结节点：LLM 调用失败: %s，使用降级总结",
            str(e),
            exc_info=True,
        )
        fallback_summary = (
            f"# {current_topic} 学习总结\n\n"
            f"（LLM 生成失败，以下为原始讨论汇总）\n\n"
            f"{responses_text[:3000]}"
        )
        return {
            "final_summary": fallback_summary,
            "l3_overview": "",
        }


# ============================================================================
# L3 全局综述生成辅助函数（FP11 新增）
# ============================================================================

async def _generate_l3_overview(
    thread_id: str,
    l2_summaries: List[dict],
    llm_client: BaseAgent,
) -> str:
    """
    基于所有 L2 话题摘要生成 L3 全局综述 JSON。

    FP11 规格定义：
      当 L2 摘要数量 >= 1 时，在总结阶段生成 L3 全局综述。
      chat_server 侧会根据 L2 数量 >= 3 的条件异步触发独立的 L3 生成，
      此函数在讨论结束时的 summary_node 中调用，提供即时 L3 输出。

    L3 输出格式：
      {
        "session_id": "group_xxx",
        "overview": "综合概述",
        "knowledge_graph": {"话题A": ["知识点1"], ...},
        "updated_at": "ISO 8601"
      }

    Args:
        thread_id: 会话/群聊 ID
        l2_summaries: L2 话题摘要列表
        llm_client: LLM 客户端实例

    Returns:
        str: L3 全局综述 JSON 字符串，无 L2 摘要或生成失败时返回空字符串
    """
    if not l2_summaries:
        logger.info("L3 综述：无 L2 话题摘要，跳过 L3 生成")
        return ""

    logger.info(
        "L3 综述：开始生成全局综述，L2 摘要数=%d",
        len(l2_summaries),
    )

    # ---- 构建 L2 摘要文本供 LLM 使用 ----
    l2_for_l3_parts = []
    for l2 in l2_summaries:
        topic = l2.get("topic", "未命名")
        summary = l2.get("summary", "")
        conclusions = l2.get("conclusions", [])
        part = f"话题「{topic}」：{summary}"
        if conclusions:
            part += "\n结论：" + "；".join(conclusions)
        l2_for_l3_parts.append(part)

    try:
        l3_prompt = (
            "你是一个知识综述助手。请基于以下多个子话题的讨论摘要，"
            "生成一份全局综述。\n\n"
            "## 子话题摘要\n\n"
            + "\n\n".join(l2_for_l3_parts) + "\n\n"
            "请用 JSON 格式输出全局综述。"
        )

        l3_schema = {
            "name": "l3_overview",
            "schema": {
                "type": "object",
                "properties": {
                    "session_id": {"type": "string", "description": "会话ID"},
                    "overview": {"type": "string", "description": "综合概述本次讨论涉及的所有子话题及其关联"},
                    "knowledge_graph": {
                        "type": "object",
                        "description": "每个话题名映射到该话题得出的知识点列表",
                        "additionalProperties": {"type": "array", "items": {"type": "string"}},
                    },
                    "updated_at": {"type": "string", "description": "ISO 8601 时间戳"},
                },
                "required": ["session_id", "overview", "knowledge_graph", "updated_at"],
                "additionalProperties": False,
            },
        }

        l3_response = await llm_client.chat_sync(
            messages=[{"role": "user", "content": l3_prompt}],

            json_mode=True,
            json_schema=l3_schema,
        )

    except Exception as e:
        logger.error(
            "L3 综述：LLM 调用失败: %s",
            str(e),
            exc_info=True,
        )
        return _build_fallback_l3(thread_id, l2_summaries)

    if l3_response:
        l3_parsed = _extract_json(l3_response)
        if l3_parsed and isinstance(l3_parsed, dict):
            l3_str = json.dumps(l3_parsed, ensure_ascii=False)
            logger.info(
                "L3 综述：生成成功 —— overview=%s",
                l3_parsed.get("overview", "")[:100],
            )
            return l3_str
        else:
            logger.error("L3 综述：未找到 JSON 格式")
    else:
        logger.warning("L3 综述：LLM 返回空")

    return _build_fallback_l3(thread_id, l2_summaries)


def _build_fallback_l3(thread_id: str, l2_summaries: List[dict]) -> str:
    """
    构建降级 L3 综述（当 LLM 调用失败时）。

    Args:
        thread_id: 会话 ID
        l2_summaries: L2 摘要列表

    Returns:
        str: 降级 L3 JSON 字符串
    """
    import datetime
    topics_list = [l2.get("topic", "") for l2 in l2_summaries]
    fallback = {
        "session_id": thread_id,
        "overview": f"本次讨论了 {len(l2_summaries)} 个子话题：{'、'.join(topics_list)}",
        "knowledge_graph": {},
        "updated_at": datetime.datetime.now().isoformat(),
    }
    return json.dumps(fallback, ensure_ascii=False)


# ============================================================================
# 条件边判定函数
# ============================================================================

def route_to_agents(state: GroupChatState) -> str:
    """
    Router 节点后的条件边判定函数（FP17 更新）。

    检查 candidates（responders）列表是否为空：
      - 有候选人 → 返回 "agent_decision"，进入发言决策节点
      - 无候选人 → 返回 "summary"，跳过 Agent 直接进入最终总结

    此函数被 builder.py 中 graph.add_conditional_edges("router", ...) 调用。

    Args:
        state: 当前状态字典

    Returns:
        str: 下一个目标节点名称 ("agent_decision" 或 "summary")
    """
    responders = state.get("responders", [])
    if not responders:
        logger.warning(
            "[route_to_agents] responders 为空 → summary"
        )
        return "summary"
    logger.info(
        "[route_to_agents] candidates=%s → agent_decision",
        responders,
    )
    return "agent_decision"


def check_topic_switch(state: GroupChatState) -> str:
    """
    Topic Guard 节点后的条件边判定函数（FP11 新增）。

    检查 need_topic_switch 标志决定下一步：
      - need_topic_switch == True → 返回 "summarize_topic"，进入 L2 话题摘要生成
      - need_topic_switch == False → 返回 "reflect"，跳过 L2 直接进入反思

    此函数被 builder.py 中 graph.add_conditional_edges("topic_guard", ...) 调用。

    Args:
        state: 当前状态字典

    Returns:
        str: "summarize_topic" 或 "reflect"
    """
    need_switch = state.get("need_topic_switch", False)
    if need_switch:
        logger.info(
            "[check_topic_switch] need_switch=True (type=%s) → summarize_topic",
            state.get("switch_type", "?"),
        )
        return "summarize_topic"
    else:
        logger.info("[check_topic_switch] 未偏离 → reflect")
        return "reflect"


def decide_next(state: GroupChatState) -> str:
    """
    Reflect 节点后的条件边判定函数。

    根据 should_continue 标志和 round_index 决定下一步：
      - round_index >= max_rounds → 强制返回 "summary"（安全上限）
      - should_continue == True → 返回 "router"，回到路由节点开始下一轮
      - should_continue == False → 返回 "summary"，进入最终总结

    此函数被 builder.py 中 graph.add_conditional_edges("reflect", ...) 调用。

    Args:
        state: 当前状态字典

    Returns:
        str: "router" 继续下一轮，或 "summary" 进入总结
    """
    should_continue = state.get("should_continue", False)
    round_index = state.get("round_index", 1)
    max_rounds = state.get("max_rounds", 5)

    # 安全上限：已达到最大轮次，强制结束
    if round_index >= max_rounds:
        logger.info(
            "[decide_next] 已达上限 round=%d/%d → summary",
            round_index,
            max_rounds,
        )
        return "summary"

    if should_continue:
        logger.info(
            "[decide_next] continue=True, round=%d → router",
            round_index,
        )
        return "router"
    else:
        logger.info("[decide_next] continue=False → summary")
        return "summary"
