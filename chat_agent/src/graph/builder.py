"""
LangGraph 图构建模块

使用 LangGraph 的 StateGraph 构建群聊工作流程图。
定义节点之间的连接关系和条件分支逻辑。
编译时注入 Checkpointer 以支持跨请求状态持久化与恢复。

FP17 工作流拓扑更新（全员自主判断发言）：

    entry（入口，初始化状态）
       │
    router（解析 @mention，决定候选人列表 + forced_responders + 模式）
       │
    ┌──┴──────────────────┐
    │ route_to_agents     │
    │ 有候选人→decision   │
    │ 无候选人→summary    │
    └──┬──────────────────┘
       │ (有候选人时)
    agent_decision（FP17：全员自主判断发言意愿，筛选最终发言人，沉默语料）
       │
    agent_response（为最终发言人调用 LLM 流式生成回复）
       │
    collect（合并本轮所有回复，去重整理）
       │
    topic_guard（FP11：话题偏离检测）
       │
    ┌──┴──────────────────────┐
    │ check_topic_switch      │
    │ need_switch→summarize   │（生成L2话题摘要）
    │ no_switch→reflect       │
    └──┬──────────────────────┘
       │
    summarize_topic（FP11：L2 话题摘要生成 + 话题切换）
       │
       ├──────────────────────┐
       │                      │
    reflect（判断讨论是否充分 + 生成 L1 轮次笔记）
       │
    ┌──┴──────────────────┐
    │ decide_next         │
    │ continue→router     │（回到路由，开始下一轮）
    │ summarize→summary   │（输出最终总结 + L3 全局综述）
    └──┬──────────────────┘
       │
    summary（生成最终学习总结 + FP11 L3 全局综述）
       │
      END
"""

import logging
from typing import Optional

from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from src.graph.state import GroupChatState
from src.graph.nodes import (
    entry_node,
    router_node,
    agent_decision_node,
    agent_node,
    collect_node,
    topic_guard_node,
    summarize_topic_node,
    reflect_node,
    summary_node,
    route_to_agents,
    check_topic_switch,
    decide_next,
)

logger = logging.getLogger(__name__)

# 模块级编译单例：图拓扑无状态，全局只编译一次
_compiled_graph = None


# ============================================================================
# 图构建函数
# ============================================================================

def build_graph(checkpointer: Optional[MemorySaver] = None) -> StateGraph:
    """
    构建并返回编译后的 LangGraph 工作流程图（模块级单例，仅首次调用时编译）。

    Args:
        checkpointer: LangGraph Checkpointer 实例（默认 MemorySaver）。
                      仅在首次调用时生效，后续调用忽略此参数。

    FP17 节点说明（新增 agent_decision）：
      - entry:           入口节点，初始化状态字段
      - router:          路由节点，@mention 解析 + 防自回复 + 模式检测
      - agent_decision:  FP17 发言决策节点，全员自主判断发言意愿
      - agent_response:  Agent 回复节点，流式生成各角色回复
      - collect:         汇总收集节点，合并去重回复
      - topic_guard:     FP11 Topic Guard 话题偏离检测节点
      - summarize_topic: FP11 L2 话题摘要生成节点（话题切换时触发）
      - reflect:         反思节点，判断是否继续 + 生成 L1 笔记 + 插话审阅
      - summary:         总结节点，生成最终 Markdown 学习总结 + L3 全局综述

    条件边说明：
      - router → route_to_agents → agent_decision（有候选人）/ summary（无候选人）
      - topic_guard → check_topic_switch → summarize_topic（偏离）/ reflect（未偏离）
      - reflect → decide_next → router（继续讨论）/ summary（讨论结束）

    Returns:
        StateGraph: 编译后的 LangGraph 图实例（已注入 Checkpointer）
    """
    global _compiled_graph
    if _compiled_graph is not None:
        return _compiled_graph

    if checkpointer is None:
        checkpointer = MemorySaver()

    # ========================================================================
    # 1. 创建 StateGraph 实例
    # ========================================================================
    # StateGraph 是 LangGraph 的核心容器，泛型参数 GroupChatState 定义了图中
    # 所有节点共享的状态字典结构。每个节点读取 state 中的字段、返回部分更新，
    # LangGraph 自动合并到全局状态中。
    graph = StateGraph(GroupChatState)

    # ========================================================================
    # 2. 注册所有节点
    # ========================================================================
    # 每个节点是一个 async 函数，签名为 (state) -> 部分状态更新字典。
    # 节点本身不持有状态，所有数据通过 state 参数传入、通过返回值传出。

    # entry：入口节点。接收 routes.py 传入的 JSON-RPC 参数（thread_id, agents,
    #   user_message, history_messages 等），初始化 round_index、current_topic、
    #   max_rounds 等控制字段，补全所有必填字段的默认值。
    graph.add_node("entry", entry_node)

    # router：路由节点。正则解析 user_message 中的 @mention，决定本轮候选发言人
    #   列表（candidates）、强制发言人列表（forced_responders）和发言模式
    #   （parallel / sequential）。同时执行防自回复过滤，排除已发言角色。
    graph.add_node("router", router_node)

    # agent_decision：发言决策节点（FP17）。让每个候选人用自己的 system_prompt
    #   自主判断是否愿意发言（轻量 LLM 调用，max_tokens=80）。被 @ 的角色强制
    #   willing=true。最终筛选出实际发言人，不愿发言的生成沉默语料。
    graph.add_node("agent_decision", agent_decision_node)

    # agent_response：Agent 回复节点。为 agent_decision 筛选出的最终发言人
    #   调用 LLM 流式生成回复。根据 response_mode 决定并发（asyncio.gather）
    #   还是顺序（for 循环）执行。每个 chunk 实时推入 stream_queue 供客户端消费。
    graph.add_node("agent_response", agent_node)

    # collect：汇总收集节点。接收 agent_response 产出的多条回复，按 agent_name
    #   去重合并（同一角色多条回复拼接），过滤空内容，输出整洁的回复列表。
    graph.add_node("collect", collect_node)

    # topic_guard：话题偏离检测节点（FP11）。将本轮回复送 LLM 判断是否偏离
    #   当前话题。产出 need_topic_switch 标志 + new_topic_label + switch_type
    #   （extension 自然延伸 / drift 跑题）。drift 时生成 system_reminder。
    graph.add_node("topic_guard", topic_guard_node)

    # summarize_topic：L2 话题摘要节点（FP11）。仅在话题切换时触发。收集当前
    #   话题下所有 L1 笔记，调用 LLM 生成结构化 L2 摘要（topic, summary,
    #   conclusions, disagreements），追加到 l2_summaries，然后切换话题、
    #   清空 l1_history 准备新话题积累。
    graph.add_node("summarize_topic", summarize_topic_node)

    # reflect：反思节点。承担三个职责：
    #   a. 生成 L1 轮次笔记（结构化 JSON：summary, key_points, open_questions）
    #   b. 调用 LLM 判断讨论是否充分（should_continue）
    #   c. 插话审阅：让非发言人审阅本轮内容，有补充则主动插话
    #   若 should_continue=True，round_index+1 进入下一轮。
    graph.add_node("reflect", reflect_node)

    # summary：总结节点。讨论结束时触发，汇总所有轮次的回复 + L1 笔记 + L2 摘要，
    #   调用 LLM 生成 Markdown 格式的最终学习总结。如有 L2 摘要则同时生成
    #   L3 全局综述 JSON（overview + knowledge_graph）。
    graph.add_node("summary", summary_node)

    # ========================================================================
    # 3. 设置入口节点
    # ========================================================================
    # LangGraph 从 entry 节点开始执行，接收 astream(initial_state) 传入的初始状态。
    graph.set_entry_point("entry")

    # ========================================================================
    # 4. 固定边 —— 无分支，确定性地从前一个节点走到后一个节点
    # ========================================================================

    # entry → router：入口初始化完成后，进入路由解析阶段。
    #   数据流转：entry 补全的 thread_id, agents, user_message, history_messages
    #   等字段传入 router，供 @mention 解析使用。
    graph.add_edge("entry", "router")

    # agent_decision → agent_response：发言人确定后，进入 LLM 回复生成阶段。
    #   数据流转：agent_decision 产出的 responders（最终发言人列表）传入
    #   agent_response，后者据此逐一调用 LLM。
    graph.add_edge("agent_decision", "agent_response")

    # agent_response → collect：LLM 生成完成后，进入汇总去重阶段。
    #   数据流转：agent_response 产出的多条 agent_responses（含 content, round）
    #   传入 collect 进行合并整理。
    graph.add_edge("agent_response", "collect")

    # collect → topic_guard：回复整理完毕后，进入话题偏离检测阶段。
    #   数据流转：collect 去重后的整洁 agent_responses 传入 topic_guard，
    #   结合 current_topic 和 topic_key_points 做语义偏离判断。
    graph.add_edge("collect", "topic_guard")

    # summarize_topic → reflect：L2 摘要生成完毕后，进入反思阶段。
    #   数据流转：summarize_topic 更新了 current_topic（新话题）、l2_summaries
    #   （新增一条 L2 摘要），这些更新传入 reflect 用于后续判断。
    #   注意：这是话题切换路径的汇合点，未切换时 topic_guard 直接到 reflect。
    graph.add_edge("summarize_topic", "reflect")

    # ========================================================================
    # 5. 条件边 —— 根据 state 中的标志位动态选择下一节点
    # ========================================================================

    # ---- 条件边 A：Router 之后的分流 ----
    # 路由函数 route_to_agents 检查 state["responders"]（候选人列表）：
    #   - 非空 → "agent_decision"：有候选人，进入发言决策节点继续正常流程
    #   - 为空 → "summary"：无候选人可发言（如所有角色均已发言且无新人），
    #     跳过中间所有节点，直接进入最终总结
    # 这是工作流的第一个分流点，决定了"是否有话可聊"。
    graph.add_conditional_edges(
        "router",
        route_to_agents,
        {
            "agent_decision": "agent_decision",
            "summary": "summary",
        },
    )

    # ---- 条件边 B：Topic Guard 之后的分流 ----
    # 条件函数 check_topic_switch 检查 state["need_topic_switch"]：
    #   - True → "summarize_topic"：检测到话题偏离，进入 L2 摘要节点
    #     收尾旧话题、生成 L2 摘要、切换到新话题
    #   - False → "reflect"：话题未偏离，直接进入反思节点
    # 这是 FP11 的核心分流逻辑，实现了"按需生成话题摘要"。
    graph.add_conditional_edges(
        "topic_guard",
        check_topic_switch,
        {
            "summarize_topic": "summarize_topic",
            "reflect": "reflect",
        },
    )

    # ---- 条件边 C：Reflect 之后的分流 ----
    # 条件函数 decide_next 综合检查两个字段：
    #   - round_index >= max_rounds → 强制 "summary"（安全上限，防止死循环）
    #   - should_continue == True → "router"：讨论不充分，回到路由节点
    #     开始新一轮（round_index 已在 reflect 中 +1）
    #   - should_continue == False → "summary"：讨论充分，进入最终总结
    # 这是工作流的循环枢纽，决定了"继续聊还是收尾"。
    graph.add_conditional_edges(
        "reflect",
        decide_next,
        {
            "router": "router",
            "summary": "summary",
        },
    )

    # ---- 终点边：Summary 之后结束 ----
    # summary 节点是工作流的终点，产出 final_summary（Markdown 文本）和
    # l3_overview（L3 综述 JSON）。之后图执行终止，routes.py 从 final_state
    # 中提取这些结果返回给客户端。
    graph.add_edge("summary", END)

    # ========================================================================
    # 6. 编译图
    # ========================================================================
    # compile() 将上述节点和边编译为可执行的运行时对象。注入 Checkpointer 后，
    # 每个节点执行完成后自动将 state 快照持久化到 checkpointer（当前为
    # InMemorySaver，后续可切换为 RedisSaver），key 为 config 中的 thread_id。
    # 同一 thread_id 多次请求可从上次 checkpoint 恢复，实现断点续跑。
    _compiled_graph = graph.compile(checkpointer=checkpointer)

    logger.info(
        "LangGraph 图构建完成（FP17），共 %d 个节点（含 agent_decision），"
        "checkpointer=%s",
        len(graph.nodes),
        type(checkpointer).__name__,
    )
    return _compiled_graph


# 私聊图单例
_compiled_private_graph = None


def build_private_graph(checkpointer: Optional[MemorySaver] = None) -> StateGraph:
    """
    私聊快路径图：entry → agent_response → END。

    不走 router / agent_decision / topic_guard / reflect 多轮讨论，
    避免一对一场景出现自问自答与多余 LLM 调用。
    """
    global _compiled_private_graph
    if _compiled_private_graph is not None:
        return _compiled_private_graph

    if checkpointer is None:
        checkpointer = MemorySaver()

    from src.graph.nodes import private_entry_node

    graph = StateGraph(GroupChatState)
    graph.add_node("entry", private_entry_node)
    graph.add_node("agent_response", agent_node)
    graph.set_entry_point("entry")
    graph.add_edge("entry", "agent_response")
    graph.add_edge("agent_response", END)

    _compiled_private_graph = graph.compile(checkpointer=checkpointer)
    logger.info(
        "私聊 LangGraph 构建完成：private_entry → agent_response → END, checkpointer=%s",
        type(checkpointer).__name__,
    )
    return _compiled_private_graph
