"""
Session 管理器 —— 管理 MCP Streamable HTTP 的 session 复用。

同一 thread_id 的多次请求返回同一 sessionId，避免重复创建会话。
session 与 LangGraph state 关联，支持断点续流恢复。
"""

import logging
import uuid
from typing import Any, Dict, Optional
import time

logger = logging.getLogger(__name__)


class SessionManager:
    """
    MCP Streamable HTTP Session 管理器。

    职责：
      - 同一 thread_id → 同一 sessionId（会话复用）
      - 存储 session 关联的元数据（当前状态、最后活跃时间等）
      - 过期清理（TTL 24h）
    """

    # Session TTL：24 小时
    SESSION_TTL_SECONDS = 24 * 60 * 60

    def __init__(self):
        # 内存存储：session_id → {thread_id, created_at, last_active, state}
        self._sessions: Dict[str, Dict[str, Any]] = {}
        # thread_id → session_id 映射
        self._thread_to_session: Dict[str, str] = {}

    def get_or_create_session(self, thread_id: str) -> str:
        """
        获取或创建 session。

        同一 thread_id 返回同一 sessionId（会话复用），
        防止多窗口重复创建 LangGraph 会话。
        """
        # 清理过期 session
        self._cleanup_expired()

        # 已有 thread_id 的 session → 复用
        existing = self._thread_to_session.get(thread_id)
        if existing and existing in self._sessions:
            self._sessions[existing]["last_active"] = time.time()
            logger.info("Session 复用: thread_id=%s → session_id=%s", thread_id, existing)
            return existing

        # 新建 session
        session_id = f"session_{uuid.uuid4().hex[:8]}"
        self._sessions[session_id] = {
            "thread_id": thread_id,
            "created_at": time.time(),
            "last_active": time.time(),
            "state": "active",
        }
        self._thread_to_session[thread_id] = session_id
        logger.info("Session 创建: thread_id=%s → session_id=%s", thread_id, session_id)
        return session_id

    def get_session_state(self, session_id: str) -> Optional[Dict[str, Any]]:
        """获取 session 的完整状态"""
        session = self._sessions.get(session_id)
        if session:
            session["last_active"] = time.time()
            return session
        return None

    def update_session_state(self, session_id: str, updates: Dict[str, Any]):
        """更新 session 状态字段"""
        session = self._sessions.get(session_id)
        if session:
            session.update(updates)
            session["last_active"] = time.time()

    def mark_completed(self, session_id: str):
        """标记 session 完成"""
        self.update_session_state(session_id, {"state": "completed"})

    def mark_failed(self, session_id: str):
        """标记 session 失败"""
        self.update_session_state(session_id, {"state": "failed"})

    def cleanup_session(self, session_id: str):
        """清理指定 session"""
        session = self._sessions.pop(session_id, None)
        if session:
            thread_id = session.get("thread_id")
            if thread_id:
                self._thread_to_session.pop(thread_id, None)
            logger.info("Session 已清理: session_id=%s, thread_id=%s", session_id, thread_id)

    def _cleanup_expired(self):
        """清理过期 session"""
        now = time.time()
        expired = [
            sid for sid, s in self._sessions.items()
            if now - s.get("last_active", 0) > self.SESSION_TTL_SECONDS
        ]
        for sid in expired:
            self.cleanup_session(sid)
        if expired:
            logger.info("清理 %d 个过期 session", len(expired))


# 全局单例
_session_manager: Optional[SessionManager] = None


def get_session_manager() -> SessionManager:
    """获取全局 SessionManager 单例"""
    global _session_manager
    if _session_manager is None:
        _session_manager = SessionManager()
    return _session_manager
