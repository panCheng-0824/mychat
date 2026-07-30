"""
LangGraph State 定义模块

定义群聊工作流的 GroupChatState TypedDict，包含完整的状态字段。
State 在 LangGraph 节点间传递，并由 Redis Checkpointer 持久化。
"""

from typing import TypedDict


class GroupChatState(TypedDict):
    """
    群聊工作流状态字典。

    所有字段分为 5 个语义组：输入、路由、回复收集、话题、控制、摘要。
    LangGraph 编译时此 TypedDict 作为图的 State 类型参数。
    """

    # ================================================================
    # 输入区（由 chat_server 通过 JSON-RPC 传入）
    # ================================================================

    # thread_id: 会话线程唯一标识，对应聊天会话 ID
    thread_id: str

    # group_context: 群聊场景信息，包含群名、话题、场景描述等
    group_context: dict

    # agents: 参与角色列表，每个元素为 {"name": str, "system_prompt": str, "tags": list[str]}
    agents: list[dict]

    # user_message: 当前轮用户输入的原始消息文本
    user_message: str

    # sender_name: 消息发送者名称（用于 router_node 防自问自答）
    sender_name: str

    # chat_type: group | private，由 chat_server 显式传入
    chat_type: str

    # avatar_drive: 前端是否打开数字人舞台；True 时 LiteAvatar 走 OAC 口型注入
    avatar_drive: bool

    # liveact_mode: LiveAct 生成模式 — "api"(实时GPU) 或 "local"(本地TS拼合)
    liveact_mode: str

    # history_messages: 最近 K 轮历史消息原文，按时间正序排列
    history_messages: list[dict]

    # summary_context: L1/L2/L3 摘要聚合字典，由 chat_server 的 ContextBuilder 组装
    # 结构: {"l1": {...}, "l2": [...], "l3": {...}}
    summary_context: dict

    # ================================================================
    # 路由区（Router Node 产出）
    # ================================================================

    # responders: 本轮发言人名单，由 Router 解析 @mention 或自动匹配生成
    responders: list[str]

    # response_mode: 回复模式，"parallel" 表示并发，"sequential" 表示按序发言
    response_mode: str

    # ================================================================
    # 回复收集区（Agent Node 产出，由 Collect Node 汇总）
    # ================================================================

    # agent_responses: 本轮所有角色的回复列表
    # 格式: [{"agent_name": str, "content": str, "round": int}, ...]
    agent_responses: list[dict]

    # ================================================================
    # 话题区（Topic Guard Node 管理）
    # ================================================================

    # current_topic: 当前讨论的话题标签
    current_topic: str

    # topic_key_points: 当前话题的关键要点列表（来自 L1 积累）
    topic_key_points: list[str]

    # topic_open_questions: 当前话题中尚未解决的开放问题
    topic_open_questions: list[str]

    # need_topic_switch: 是否检测到话题偏离，需触发话题切换
    need_topic_switch: bool

    # new_topic_label: 检测到偏离时的新话题标签（FP11 Topic Guard 产出）
    new_topic_label: str

    # switch_type: 偏离类型，"extension"（自然延伸）或 "drift"（跑题）（FP11）
    switch_type: str

    # system_reminder: 跑题时生成的系统提醒消息文本（FP11 drift 处理）
    system_reminder: str

    # ================================================================
    # 控制区（Reflect Node 管理循环流程）
    # ================================================================

    # round_index: 当前轮次编号，从 1 开始递增
    round_index: int

    # max_rounds: 最大讨论轮次上限，防止无限循环
    max_rounds: int

    # should_continue: 是否需要继续下一轮讨论，False 时进入 Summary Node
    should_continue: bool

    # ================================================================
    # 发言决策区（Agent Decision Node 产出，FP17 全员自主判断）
    # ================================================================

    # forced_responders: 被 @ 强制发言的角色名称列表（Router 产出）
    forced_responders: list[str]

    # agent_decisions: 每个候选角色的发言意愿判断结果
    # 格式: [{"agent_name": str, "willing": bool, "reason": str}, ...]
    agent_decisions: list[dict]

    # silence_messages: 沉默角色语料列表（不愿发言或未被选中的角色）
    # 格式: [{"agent_name": str, "content": str}, ...]
    silence_messages: list[dict]

    # ================================================================
    # 摘要区（Reflect Node 产出 L1，Summary Node 产出最终总结）
    # ================================================================

    # l1_notes: 本轮轮次笔记，结构化 JSON，含要点、问题、结论等
    l1_notes: dict

    # l1_history: 当前话题下所有轮次的 L1 笔记列表（FP11，供 L2 话题摘要生成用）
    l1_history: list[dict]

    # l2_summaries: 已生成的所有 L2 话题摘要列表（FP11，供 L3 全局综述用）
    l2_summaries: list[dict]

    # l3_overview: L3 全局综述 JSON 字符串，由 Summary 节点在讨论结束时生成
    l3_overview: str

    # final_summary: 最终学习总结，Markdown 格式文本，由 Summary 节点生成
    final_summary: str

    # ================================================================
    # 记忆区（Memory Agent Platform 集成 —— Inject I13）
    # ================================================================

    # memory_context: Memory inject 注入的历史记忆文本，拼接到 system_prompt 中使用
    memory_context: str

    # memory_ids: 本轮注入引用的记忆 ID，供前端展示 / cite
    memory_ids: list[str]

    # web_search_context: 本轮联网检索摘要（按角色注入前使用）
    web_search_context: str

    # run_id: 一次用户消息的独立执行 ID（与 SSE / checkpoint 对齐）
    run_id: str

    # scrape_triggered: entry 是否已异步提交采集任务
    scrape_triggered: bool

    # ================================================================
    # 记忆区（Memory Agent Platform 集成 —— Auto-Ingest I12）
    # ================================================================

    # window_overflow: 是否触发窗口溢出（本轮需要 ingest）
    window_overflow: bool

    # ingested_rounds: 已被 ingest 到长期记忆的轮次编号列表
    ingested_rounds: list[int]

    # last_ingest_id: 最近一次 ingest 的 ID
    last_ingest_id: str
