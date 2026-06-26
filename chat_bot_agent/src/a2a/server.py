"""
A2A 服务端（Agent-to-Agent Protocol）

提供 A2A 协议端点，供 chat_agent 通过 A2A 客户端派发异步任务。
挂载到 /a2a 路径下。

A2A 协议交互方式：
  1. Agent Card 查询：
     GET /a2a/agent-card
     → 返回 Agent Card JSON（能力声明）

  2. 任务提交：
     POST /a2a/tasks
     Body: { "taskId": "...", "skill": "agentic_search", "input": {...} }
     → 返回 { "taskId": "...", "status": "accepted" }
     → 后台异步执行任务

  3. 任务进度查询：
     GET /a2a/tasks/{taskId}
     → 返回 { "taskId": "...", "status": "processing|completed", "progress": "..." }

任务存储说明：
  当前使用内存字典存储任务状态（单进程模式），后续可扩展为 Redis 持久化。
"""

import json
import logging
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src.a2a.tasks.agentic_search import AgenticSearchTask

logger = logging.getLogger(__name__)

# 创建 A2A 路由器，所有 A2A 端点挂载在 /a2a 前缀下
router = APIRouter(prefix="/a2a", tags=["A2A"])

# Agent Card JSON 文件路径
_AGENT_CARD_PATH = Path(__file__).parent / "agent_card.json"

# 内存任务存储：task_id → BaseTask 实例
# 后续可扩展为 Redis 或数据库存储
_tasks_store: dict[str, Any] = {}

# 任务结果存储：task_id → 执行结果字典
_task_results: dict[str, dict[str, Any]] = {}


def _load_agent_card() -> dict[str, Any]:
    """
    加载 Agent Card JSON 文件

    每次请求时从文件读取，确保修改 agent_card.json 后无需重启服务。

    Returns:
        dict: Agent Card 内容
    """
    try:
        with open(_AGENT_CARD_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"加载 agent_card.json 失败: {e}")
        return {"error": "Agent Card 加载失败", "detail": str(e)}


@router.get("/agent-card")
async def get_agent_card() -> JSONResponse:
    """
    获取 Agent Card（能力声明）

    返回 chat_bot_agent 的能力描述，包括：
      - 基本信息（name, description, version）
      - 能力声明（streaming, push_notifications）
      - 技能列表（agentic_search, deep_research）
      - 端点信息（tasks, agent_card）

    供 chat_agent 的 A2A 客户端发现服务能力。

    Returns:
        JSONResponse: Agent Card JSON
    """
    logger.info("A2A Agent Card 请求")
    agent_card = _load_agent_card()
    return JSONResponse(content=agent_card)


@router.post("/tasks")
async def create_task(request: Request) -> JSONResponse:
    """
    接收并创建 A2A 任务

    请求体格式：
      {
        "taskId": "task_001",          // 可选，不提供则自动生成
        "skill": "agentic_search",     // 技能 ID
        "input": {                     // 技能输入参数
          "topic": "量子纠缠实验验证",
          "depth": 2
        }
      }

    处理流程：
      1. 解析请求体，校验必填字段
      2. 根据 skill 字段创建对应的任务实例
      3. 立即返回 accepted 响应
      4. 将任务放入后台执行（asyncio.create_task）

    Returns:
        JSONResponse: { "taskId": "...", "status": "accepted" }
    """
    try:
        body: dict[str, Any] = await request.json()
    except Exception as e:
        logger.error(f"A2A 任务创建 JSON 解析失败: {e}")
        return JSONResponse(
            status_code=400,
            content={"error": "请求体 JSON 解析失败", "detail": str(e)},
        )

    # 提取并校验必填字段
    skill = body.get("skill", "")
    input_data = body.get("input", {})
    task_id = body.get("taskId", str(uuid.uuid4()))

    # 校验 skill
    if not skill:
        logger.error("A2A 任务创建缺少 skill 字段")
        return JSONResponse(
            status_code=400,
            content={"error": "缺少必填字段 skill"},
        )

    # 校验 input
    if not isinstance(input_data, dict):
        logger.error(f"A2A 任务创建 input 类型错误: {type(input_data)}")
        return JSONResponse(
            status_code=400,
            content={"error": "input 必须是 JSON 对象"},
        )

    logger.info(f"A2A 任务创建: task_id={task_id}, skill={skill}")

    # 根据 skill 创建对应的任务实例
    if skill == "agentic_search":
        task = AgenticSearchTask(task_id=task_id)
    elif skill == "deep_research":
        # deep_research 暂未实现，返回提示
        logger.warning(f"A2A 请求未实现的技能: {skill}")
        return JSONResponse(
            status_code=501,
            content={
                "error": f"技能 '{skill}' 尚未实现，当前支持的技能: agentic_search",
            },
        )
    else:
        logger.warning(f"A2A 请求未知技能: {skill}")
        return JSONResponse(
            status_code=400,
            content={
                "error": f"未知技能: {skill}，支持的技能: agentic_search, deep_research",
            },
        )

    # 存储任务实例
    _tasks_store[task_id] = task

    # 将任务放入后台执行（不阻塞当前请求）
    import asyncio

    asyncio.create_task(_execute_task_background(task))

    logger.info(f"A2A 任务 {task_id} 已接受并放入后台执行队列")

    return JSONResponse(
        content={
            "taskId": task_id,
            "status": "accepted",
        }
    )


@router.get("/tasks/{task_id}")
async def get_task_status(task_id: str) -> JSONResponse:
    """
    查询任务进度和结果

    根据 taskId 返回任务的当前状态和进度信息。

    Args:
        task_id: 任务唯一标识

    Returns:
        JSONResponse:
          如果任务存在：{ "taskId": "...", "status": "...", "progress": "...", "output": "..." (如果已完成) }
          如果任务不存在：HTTP 404
    """
    logger.info(f"A2A 任务进度查询: task_id={task_id}")

    # 先检查结果存储
    if task_id in _task_results:
        result = _task_results[task_id]
        return JSONResponse(content=result)

    # 再检查运行中的任务
    task = _tasks_store.get(task_id)
    if task is None:
        logger.warning(f"A2A 任务查询失败: task_id={task_id} 不存在")
        return JSONResponse(
            status_code=404,
            content={"error": f"任务 {task_id} 不存在"},
        )

    progress = task.get_progress()

    # 如果任务已完成且有结果，移入结果存储
    if task.status in ("completed", "failed") and task_id in _task_results:
        result = _task_results[task_id]
        return JSONResponse(content=result)

    return JSONResponse(content=progress)


async def _execute_task_background(task: Any) -> None:
    """
    后台执行 A2A 任务

    由 create_task 端点通过 asyncio.create_task 调用，
    在后台异步执行任务并将结果存入 _task_results。

    Args:
        task: BaseTask 实例
    """
    try:
        logger.info(f"后台开始执行任务: task_id={task.task_id}")

        # 执行任务
        result = await task.execute(task.input_data if hasattr(task, 'input_data') else {})

        # 如果 execute 已完成（agentic_search 内部管理状态）
        # 统一设置状态
        if task.status != "completed" and task.status != "failed":
            task._update_progress("completed", "任务执行完成")

        # 存储结果
        progress = task.get_progress()
        progress["output"] = result

        _task_results[task.task_id] = progress

        logger.info(f"后台任务执行完成: task_id={task.task_id}")

    except Exception as e:
        logger.error(f"后台任务执行异常: task_id={task.task_id}, 错误: {e}", exc_info=True)

        # 存储错误信息
        error_result = {
            "taskId": task.task_id,
            "status": "failed",
            "progress": f"任务执行失败: {e}",
            "error": str(e),
        }
        _task_results[task.task_id] = error_result
