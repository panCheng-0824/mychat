"""LiteAvatar 运行时切换当前形象。"""

from __future__ import annotations

from typing import Optional

from loguru import logger

_worker_manager = None


def register_worker_manager(manager) -> None:
    global _worker_manager
    _worker_manager = manager
    logger.info("LiteAvatar worker manager registered for avatar switch")


def switch_runtime_avatar(avatar_name: str) -> bool:
    """通知所有 worker 切换到指定 avatar_name。失败抛异常。"""
    name = (avatar_name or "").strip()
    if not name:
        return False
    if _worker_manager is None:
        logger.warning("LiteAvatar worker manager 未注册，无法切换形象: {}", name)
        return False
    _worker_manager.switch_avatar(name)
    return True


def get_runtime_avatar() -> Optional[str]:
    if _worker_manager is None:
        return None
    return getattr(getattr(_worker_manager, "config", None), "avatar_name", None)
