"""
MCP JSON-RPC 客户端

封装对 chat_bot_agent MCP 端点的 HTTP 调用。
使用 httpx 异步客户端，支持超时、重试、错误处理。
"""

import json
import logging
import time
from typing import Any

import httpx

logger = logging.getLogger(__name__)

# 默认超时（秒）
DEFAULT_TIMEOUT = 30.0

# MCP 端点路径
MCP_ENDPOINT = "/mcp"

# 日志中参数值的最大长度
_MAX_LOG_ARG_LEN = 100


def _safe_log_args(arguments: dict[str, Any]) -> dict[str, Any]:
    """生成适合写入日志的参数副本，将长字符串值截断为不超过 100 字符。"""
    safe: dict[str, Any] = {}
    for k, v in arguments.items():
        if isinstance(v, str) and len(v) > _MAX_LOG_ARG_LEN:
            safe[k] = v[:_MAX_LOG_ARG_LEN] + "..."
        else:
            safe[k] = v
    return safe


class MCPClient:
    """
    MCP JSON-RPC 客户端。

    封装对 chat_bot_agent MCP 端点的 tools/list 和 tools/call 调用。
    每次调用不持久化连接（每次创建新的 httpx.AsyncClient），
    保证连接异常后下次调用不受影响。

    用法:
        client = MCPClient("http://localhost:5002")
        tools = await client.list_tools()
        result = await client.call_tool("memory_search", {"tenant_id": "g1", "query": "..."})
    """

    def __init__(self, base_url: str = "http://localhost:5002", timeout: float = DEFAULT_TIMEOUT):
        """
        Args:
            base_url: chat_bot_agent 的基础 URL（不含 /mcp 路径）
            timeout: HTTP 请求超时时间（秒）
        """
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        logger.info("MCPClient 已创建，目标服务: %s%s", self.base_url, MCP_ENDPOINT)

    # ------------------------------------------------------------------
    # 公开方法
    # ------------------------------------------------------------------

    async def list_tools(self) -> list[dict]:
        """
        获取所有可用的 MCP 工具列表。

        Returns:
            list[dict]: 工具元数据列表，连接失败返回空列表
        """
        t0 = time.monotonic()
        logger.info("MCP list_tools 请求")
        try:
            response = await self._request("tools/list", {})
        except Exception as e:
            elapsed = time.monotonic() - t0
            logger.error("MCP list_tools 失败，耗时 %.2fs，错误: %s", elapsed, e)
            return []

        elapsed = time.monotonic() - t0
        tools = response.get("tools", [])
        logger.info("MCP list_tools 成功，耗时 %.2fs，共 %d 个工具", elapsed, len(tools))
        return tools

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> str:
        """
        调用指定的 MCP 工具。

        Args:
            tool_name: 工具名称（如 "memory_search"）
            arguments: 工具参数字典

        Returns:
            str: 工具的响应文本（content[0].text），失败返回 JSON 格式的错误字符串
        """
        if not tool_name:
            return json.dumps({"error": "工具名不能为空"})

        t0 = time.monotonic()
        logger.info("MCP 调用工具: %s，参数: %s", tool_name, _safe_log_args(arguments))

        try:
            response = await self._request("tools/call", {
                "name": tool_name,
                "arguments": arguments,
            })
        except Exception as e:
            elapsed = time.monotonic() - t0
            logger.error("MCP 工具调用失败: %s，耗时 %.2fs，错误: %s", tool_name, elapsed, e)
            return json.dumps({"error": f"MCP 调用失败: {str(e)}"})

        elapsed = time.monotonic() - t0

        # 解析 MCP 响应格式: {"content": [{"type": "text", "text": "..."}]}
        if "error" in response:
            logger.error("MCP 工具 %s 返回错误: %s，耗时 %.2fs", tool_name, response["error"], elapsed)
            return json.dumps({"error": response.get("error", "未知错误")})

        content_list = response.get("content", [])
        if not content_list:
            logger.warning("MCP 工具 %s 返回空 content，耗时 %.2fs", tool_name, elapsed)
            return json.dumps({"error": "工具返回空结果"})

        result_text = content_list[0].get("text", "")
        logger.info("MCP 工具 %s 调用成功，耗时 %.2fs，结果长度: %d", tool_name, elapsed, len(result_text))
        return result_text

    async def health_check(self) -> bool:
        """
        检查 MCP 服务是否可达。

        Returns:
            bool: 可达且工具列表非空返回 True，否则返回 False
        """
        try:
            tools = await self.list_tools()
            return len(tools) > 0
        except Exception:
            return False

    # ------------------------------------------------------------------
    # 内部方法
    # ------------------------------------------------------------------

    async def _request(self, method: str, params: dict) -> dict:
        """
        发送 MCP JSON-RPC 请求的底层方法。

        Args:
            method: JSON-RPC 方法名（如 "tools/list" / "tools/call"）
            params: 方法参数

        Returns:
            dict: 响应 JSON 字典

        Raises:
            httpx.HTTPError: HTTP 层面异常（由调用方捕获处理）
        """
        url = f"{self.base_url}{MCP_ENDPOINT}"
        body = {"method": method, "params": params}

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(url, json=body, headers={"Content-Type": "application/json"})
            resp.raise_for_status()
            return resp.json()
