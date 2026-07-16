"""
MCP 服务端（Model Context Protocol）

提供 JSON-RPC 风格的 MCP 协议端点，供 chat_agent 通过 MCP 客户端调用工具。
挂载到 /mcp 路径下。

已注册工具：
  - web_search：网络搜索
  - calculator：数学计算
  - memory_ingest：会话内容写入长期记忆存储
  - memory_search：双引擎记忆搜索 + LLM 精排
  - memory_inject：会话启动时注入历史记忆到上下文
  - memory_cite：Agent 显式引用记忆，更新引用计数
  - memory_status：查询会话/租户记忆状态
  - scrapling_fetch：抓取网页内容
  - scrapling_select：CSS 结构化提取

MCP 协议交互方式（JSON-RPC 风格）：
  请求：
    POST /mcp
    Content-Type: application/json
    {
      "method": "tools/list" | "tools/call",
      "params": { ... }
    }

  响应（tools/list）：
    {
      "tools": [ { "name": "...", "description": "...", "parameters": {...} }, ... ]
    }

  响应（tools/call）：
    {
      "content": [ { "type": "text", "text": "工具执行结果" } ]
    }
"""

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src.mcp.tools import TOOLS
from src.mcp.tools.web_search import web_search
from src.mcp.tools.calculator import calculate

logger = logging.getLogger(__name__)

# 创建 MCP 路由器，所有 MCP 端点挂载在 /mcp 前缀下
router = APIRouter(prefix="/mcp", tags=["MCP"])


@router.post("")
async def mcp_endpoint(request: Request) -> JSONResponse:
    """
    MCP JSON-RPC 风格统一端点

    接收 JSON 请求体，根据 method 字段分发到对应处理逻辑：
      - method="tools/list"：返回所有已注册工具的元数据（名称、描述、参数 schema）
      - method="tools/call"：根据 params.name 查找工具并执行，返回执行结果

    请求体格式：
      {
        "method": "tools/list" | "tools/call",
        "params": { ... }
      }

    Args:
        request: FastAPI Request 对象，通过 await request.json() 获取 JSON 请求体

    Returns:
        JSONResponse: JSON 格式的响应，包含工具列表或工具执行结果
    """
    try:
        body: dict[str, Any] = await request.json()
    except Exception as e:
        logger.error(f"MCP 请求 JSON 解析失败: {e}")
        return JSONResponse(
            status_code=400,
            content={"error": "请求体 JSON 解析失败", "detail": str(e)},
        )

    method = body.get("method", "")
    params = body.get("params", {})

    logger.info(f"MCP 请求: method={method}")

    if method == "tools/list":
        # 返回工具注册表中的所有工具元数据
        return await _handle_tools_list()

    elif method == "tools/call":
        # 执行指定工具
        return await _handle_tool_call(params)

    else:
        logger.warning(f"MCP 收到未知方法: {method}")
        return JSONResponse(
            status_code=400,
            content={"error": f"未知的 MCP 方法: {method}，支持的方法: tools/list, tools/call"},
        )


async def _handle_tools_list() -> JSONResponse:
    """
    处理 tools/list 方法：返回所有已注册工具

    将 TOOLS 字典中的工具元数据转换为列表格式返回。
    每个工具包含 name（名称）、description（描述）、parameters（参数 JSON Schema）。

    Returns:
        JSONResponse: tools 列表
    """
    logger.info("处理 MCP tools/list 请求")

    tools_list: list[dict[str, Any]] = []
    for tool_name, tool_meta in TOOLS.items():
        tools_list.append({
            "name": tool_meta["name"],
            "description": tool_meta["description"],
            "parameters": tool_meta["parameters"],
        })

    logger.info(f"MCP tools/list 返回 {len(tools_list)} 个工具")
    return JSONResponse(content={"tools": tools_list})


async def _handle_tool_call(params: dict[str, Any]) -> JSONResponse:
    """
    处理 tools/call 方法：根据工具名查找并执行工具

    从 params 中提取：
      - name: 工具名称（必填）
      - arguments: 工具参数字典（必填）

    工具执行结果格式：
      {
        "content": [
          {
            "type": "text",
            "text": "工具执行结果文本"
          }
        ]
      }

    Args:
        params: 工具调用参数，格式为 {"name": "工具名", "arguments": {...}}

    Returns:
        JSONResponse: 包含 content 数组的响应，或错误信息
    """
    tool_name = params.get("name", "")
    arguments = params.get("arguments", {})

    # 输入校验
    if not tool_name:
        logger.error("MCP tools/call 缺少工具名称")
        return JSONResponse(
            status_code=400,
            content={"error": "缺少工具名称 (name)"},
        )

    # 校验工具名是否为字符串
    if not isinstance(tool_name, str):
        logger.error(f"MCP tools/call 工具名类型错误: {type(tool_name)}")
        return JSONResponse(
            status_code=400,
            content={"error": "工具名称必须是字符串类型"},
        )

    # 校验工具是否在注册表中
    if tool_name not in TOOLS:
        logger.warning(f"MCP tools/call 请求未知工具: {tool_name}")
        return JSONResponse(
            status_code=404,
            content={"error": f"未知工具: {tool_name}，可用工具: {', '.join(TOOLS.keys())}"},
        )

    logger.info(f"MCP tools/call 执行工具: {tool_name}，参数: {arguments}")

    try:
        # 根据工具名分发到具体执行逻辑
        if tool_name == "web_search":
            query = arguments.get("query", "")
            max_results = arguments.get("max_results", 5)

            # 参数校验
            if not query:
                return JSONResponse(
                    status_code=400,
                    content={"error": "web_search 工具缺少必填参数 query"},
                )
            # max_results 类型校验和范围限制
            if not isinstance(max_results, int):
                try:
                    max_results = int(max_results)
                except (ValueError, TypeError):
                    max_results = 5
            max_results = max(1, min(max_results, 20))

            result_text = await web_search(query=query, max_results=max_results)

        elif tool_name == "calculator":
            expression = arguments.get("expression", "")

            # 参数校验
            if not expression:
                return JSONResponse(
                    status_code=400,
                    content={"error": "calculator 工具缺少必填参数 expression"},
                )
            if not isinstance(expression, str):
                expression = str(expression)

            # 同步计算（calculator 是 CPU 密集型操作）
            result_text = await asyncio.to_thread(calculate, expression)

        elif tool_name == "memory_ingest":
            from src.memory.mcp_tools import memory_ingest
            tenant_id = arguments.get("tenant_id", "")
            content = arguments.get("content", "")
            session_id = arguments.get("session_id", "")
            window_info = arguments.get("window_info", {})
            force = arguments.get("force", False)
            result_text = await memory_ingest(tenant_id, content, session_id, window_info, force)

        elif tool_name == "memory_search":
            from src.memory.mcp_tools import memory_search
            tenant_id = arguments.get("tenant_id", "")
            query = arguments.get("query", "")
            top_k = arguments.get("top_k", 5)
            score_threshold = arguments.get("score_threshold", 3.0)
            result_text = await memory_search(tenant_id, query, top_k, score_threshold)

        elif tool_name == "memory_inject":
            from src.memory.mcp_tools import memory_inject
            tenant_id = arguments.get("tenant_id", "")
            session_id = arguments.get("session_id", "")
            project = arguments.get("project", "")
            context = arguments.get("context", "")
            budget_tokens = arguments.get("budget_tokens", 2000)
            result_text = await memory_inject(tenant_id, session_id, project, context, budget_tokens)

        elif tool_name == "memory_cite":
            from src.memory.mcp_tools import memory_cite
            tenant_id = arguments.get("tenant_id", "")
            memory_ids = arguments.get("memory_ids", [])
            session_id = arguments.get("session_id", "")
            result_text = await memory_cite(tenant_id, memory_ids, session_id)

        elif tool_name == "memory_status":
            from src.memory.mcp_tools import memory_status
            tenant_id = arguments.get("tenant_id", "")
            session_id = arguments.get("session_id", "")
            result_text = await memory_status(tenant_id, session_id)

        elif tool_name == "scrapling_fetch":
            from src.mcp.tools.scrapling import scrapling_fetch

            url = arguments.get("url", "")
            if not url:
                return JSONResponse(
                    status_code=400,
                    content={"error": "scrapling_fetch 工具缺少必填参数 url"},
                )
            result_text = await scrapling_fetch(
                url=url,
                mode=arguments.get("mode"),
                output=arguments.get("output", "text"),
                css_selector=arguments.get("css_selector"),
                headless=arguments.get("headless", True),
                solve_cloudflare=arguments.get("solve_cloudflare", False),
                network_idle=arguments.get("network_idle", True),
                timeout=arguments.get("timeout"),
                max_length=arguments.get("max_length"),
                cookies=arguments.get("cookies"),
                storage_state=arguments.get("storage_state"),
                real_chrome=arguments.get("real_chrome"),
            )

        elif tool_name == "scrapling_select":
            from src.mcp.tools.scrapling import scrapling_select

            url = arguments.get("url", "")
            selectors = arguments.get("selectors", {})
            if not url:
                return JSONResponse(
                    status_code=400,
                    content={"error": "scrapling_select 工具缺少必填参数 url"},
                )
            if not selectors or not isinstance(selectors, dict):
                return JSONResponse(
                    status_code=400,
                    content={"error": "scrapling_select 工具缺少必填参数 selectors（对象）"},
                )
            result_text = await scrapling_select(
                url=url,
                selectors=selectors,
                mode=arguments.get("mode"),
                multiple=arguments.get("multiple", False),
                headless=arguments.get("headless", True),
                solve_cloudflare=arguments.get("solve_cloudflare", False),
                network_idle=arguments.get("network_idle", True),
                timeout=arguments.get("timeout"),
                cookies=arguments.get("cookies"),
                storage_state=arguments.get("storage_state"),
                real_chrome=arguments.get("real_chrome"),
            )

        else:
            # 兜底：理论上不会走到这里（已在上面校验）
            logger.error(f"MCP tools/call 未实现的工具: {tool_name}")
            return JSONResponse(
                status_code=501,
                content={"error": f"工具 {tool_name} 已注册但未实现"},
            )

        logger.info(f"MCP tools/call 工具 {tool_name} 执行完成，结果长度: {len(result_text)} 字符")

        # 返回 MCP 标准格式的执行结果
        return JSONResponse(
            content={
                "content": [
                    {
                        "type": "text",
                        "text": result_text,
                    }
                ]
            }
        )

    except Exception as e:
        # 捕获所有工具执行异常，返回友好错误信息
        # 不静默吞异常 —— 必须记录完整日志
        logger.error(f"MCP tools/call 工具 {tool_name} 执行异常: {e}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={
                "error": f"工具 {tool_name} 执行失败",
                "detail": str(e),
            },
        )
