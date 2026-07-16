"""
Memory MCP 工具调用封装

提供 Memory Agent Platform 五个工具的高层 Python 接口，
封装 MCP 协议细节，调用方只需传入业务参数。
"""

import json
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)


class MemoryClient:
    """
    Memory MCP 工具的高层封装。

    封装 MCPClient 的调用细节，返回 Python 对象而非 JSON 字符串。
    所有方法在 chat_bot_agent 不可达时返回安全默认值。

    用法:
        mcp = MCPClient("http://localhost:5002")
        mem = MemoryClient(mcp, tenant_id="group-123")
        results = await mem.search("PostgreSQL 优化")
    """

    def __init__(self, mcp_client, tenant_id: str):
        """
        Args:
            mcp_client: MCPClient 实例
            tenant_id: 当前租户 ID（= group_id），每次调用自动携带
        """
        self._mcp = mcp_client
        self.tenant_id = tenant_id

    # ------------------------------------------------------------------
    # memory_ingest
    # ------------------------------------------------------------------

    async def ingest(
        self,
        content: str,
        session_id: str,
        window_info: Optional[dict] = None,
        force: bool = False,
    ) -> dict:
        """
        将会话内容写入记忆存储。

        Args:
            content: 会话文本内容
            session_id: 会话标识
            window_info: 窗口信息，如 {"round_range": "2-5", "token_count": 12000}
            force: 是否强制重新处理

        Returns:
            dict: {"ingest_id": "...", "status": "completed", "memory_ids_created": [...], ...}
            失败返回 {"error": "..."}
        """
        try:
            result_text = await self._mcp.call_tool("memory_ingest", {
                "tenant_id": self.tenant_id,
                "content": content,
                "session_id": session_id,
                "window_info": window_info or {},
                "force": force,
            })
            return json.loads(result_text)
        except json.JSONDecodeError:
            logger.error(
                "memory_ingest 响应 JSON 解析失败，原始文本前100字符: %s",
                result_text[:100],
            )
            return {"error": "响应格式异常"}
        except Exception as e:
            logger.error("memory_ingest 调用异常: %s", e)
            return {"error": f"memory_ingest 异常: {str(e)}"}

    # ------------------------------------------------------------------
    # memory_search
    # ------------------------------------------------------------------

    async def search(
        self,
        query: str,
        top_k: int = 5,
        score_threshold: float = 3.0,
    ) -> list[dict]:
        """
        搜索相关记忆。

        Args:
            query: 搜索查询文本
            top_k: 最大返回条数
            score_threshold: 最低相关度阈值

        Returns:
            list[dict]: 精排记忆列表，失败返回空列表
        """
        try:
            result_text = await self._mcp.call_tool("memory_search", {
                "tenant_id": self.tenant_id,
                "query": query,
                "top_k": top_k,
                "score_threshold": score_threshold,
            })
            data = json.loads(result_text)
            if isinstance(data, dict):
                return data.get("results", [])
            logger.warning("memory_search 返回非 dict 类型: %s", type(data).__name__)
            return []
        except json.JSONDecodeError:
            logger.error("memory_search 响应 JSON 解析失败")
            return []
        except Exception as e:
            logger.error("memory_search 调用异常: %s", e)
            return []

    # ------------------------------------------------------------------
    # memory_inject
    # ------------------------------------------------------------------

    async def inject(
        self,
        session_id: str,
        project: str = "",
        context: str = "",
        budget_tokens: int = 2000,
    ) -> str:
        """
        注入记忆到 Agent 上下文（兼容旧接口，只返回文本）。

        新代码请优先使用 inject_detail，以拿到 memory_ids 做引用展示。
        """
        detail = await self.inject_detail(
            session_id=session_id,
            project=project,
            context=context,
            budget_tokens=budget_tokens,
        )
        return detail.get("injected_text", "") if isinstance(detail, dict) else ""

    async def inject_detail(
        self,
        session_id: str,
        project: str = "",
        context: str = "",
        budget_tokens: int = 2000,
    ) -> dict:
        """
        注入记忆并返回完整结构。

        Returns:
            {
              "injected_text": str,
              "memory_ids": list[str],
              "status": "ok"|"cold_start"|"error",
            }
        """
        fallback = {"injected_text": "", "memory_ids": [], "status": "error"}
        try:
            logger.info(
                "memory_inject 调用开始: tenant=%s, session=%s, project=%s, "
                "context_len=%d, budget_tokens=%d",
                self.tenant_id, session_id, project or "-",
                len(context or ""), budget_tokens,
            )
            result_text = await self._mcp.call_tool("memory_inject", {
                "tenant_id": self.tenant_id,
                "session_id": session_id,
                "project": project,
                "context": context,
                "budget_tokens": budget_tokens,
            })
            data = json.loads(result_text)
            if not isinstance(data, dict):
                logger.warning("memory_inject 返回非 dict: %s", type(data).__name__)
                return fallback
            ids = data.get("memory_ids") or []
            if not isinstance(ids, list):
                ids = []
            status = data.get("status") or "ok"
            text = data.get("injected_text") or ""
            logger.info(
                "memory_inject 完成: tenant=%s, status=%s, ids=%d, text_len=%d",
                self.tenant_id, status, len(ids), len(text),
            )
            return {
                "injected_text": text,
                "memory_ids": [str(x) for x in ids if x],
                "status": status,
            }
        except json.JSONDecodeError:
            logger.error("memory_inject 响应 JSON 解析失败")
            return fallback
        except Exception as e:
            logger.error("memory_inject 调用异常: %s", e, exc_info=True)
            return {**fallback, "error": str(e)}

    # ------------------------------------------------------------------
    # memory_cite
    # ------------------------------------------------------------------

    async def cite(self, memory_ids: list[str], session_id: str) -> bool:
        """
        告知采纳了某条记忆。

        Args:
            memory_ids: 被采纳的记忆 ID 列表
            session_id: 会话标识

        Returns:
            bool: 是否成功
        """
        try:
            result_text = await self._mcp.call_tool("memory_cite", {
                "tenant_id": self.tenant_id,
                "memory_ids": memory_ids,
                "session_id": session_id,
            })
            data = json.loads(result_text)
            return isinstance(data, dict) and data.get("status") == "ok"
        except json.JSONDecodeError:
            logger.error("memory_cite 响应 JSON 解析失败")
            return False
        except Exception as e:
            logger.error("memory_cite 调用异常: %s", e)
            return False

    # ------------------------------------------------------------------
    # memory_status
    # ------------------------------------------------------------------

    async def status(self, session_id: str = "") -> dict:
        """
        查询记忆状态。

        Args:
            session_id: 会话标识（可选，不传则查询租户级别状态）

        Returns:
            dict: 状态信息，失败返回 {"error": "..."}
        """
        try:
            result_text = await self._mcp.call_tool("memory_status", {
                "tenant_id": self.tenant_id,
                "session_id": session_id,
            })
            return json.loads(result_text)
        except json.JSONDecodeError:
            logger.error("memory_status 响应 JSON 解析失败，原始文本前100字符: %s",
                         result_text[:100])
            return {"error": "响应格式异常"}
        except Exception as e:
            logger.error("memory_status 调用异常: %s", e)
            return {"error": f"memory_status 异常: {str(e)}"}
