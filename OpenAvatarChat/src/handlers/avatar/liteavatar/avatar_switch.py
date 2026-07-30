"""LiteAvatar 运行时切换形象（支持按 worker / 按数字人实例）。"""

from __future__ import annotations

from typing import Optional

from loguru import logger

_worker_manager = None


def register_worker_manager(manager) -> None:
    global _worker_manager
    _worker_manager = manager
    logger.info("LiteAvatar worker manager registered for avatar switch")
    try:
        from handlers.external_injector.avatar_instance_registry import set_max_instances
        limit = getattr(manager, "cocurrent_limit", None) or getattr(manager, "concurrent_limit", 2)
        set_max_instances(int(limit or 2))
    except Exception as e:
        logger.warning("set_max_instances failed: {}", e)


def get_worker_manager():
    return _worker_manager


def switch_worker_avatar(worker, avatar_name: str) -> bool:
    """只切换指定 worker。失败抛异常。"""
    name = (avatar_name or "").strip()
    if not name or worker is None:
        return False
    if _worker_manager is None:
        logger.warning("LiteAvatar worker manager 未注册，无法切换形象: {}", name)
        return False
    _worker_manager.switch_worker_avatar(worker, name)
    return True


def warm_runtime_avatar(avatar_name: str, preferred_index: Optional[int] = None) -> int:
    """预热指定形象到一个 idle worker，返回 worker 下标。"""
    name = (avatar_name or "").strip()
    if not name:
        raise ValueError("avatar_name 不能为空")
    if _worker_manager is None:
        raise RuntimeError("LiteAvatar worker manager 未注册，无法预热")
    return _worker_manager.warm_avatar(name, preferred_index=preferred_index)


def switch_runtime_avatar(avatar_name: str) -> bool:
    """兼容旧接口：切换所有 worker。多实例场景请勿再调用。"""
    name = (avatar_name or "").strip()
    if not name:
        return False
    if _worker_manager is None:
        logger.warning("LiteAvatar worker manager 未注册，无法切换形象: {}", name)
        return False
    logger.warning("switch_runtime_avatar(all workers) is deprecated for multi-DH; avatar={}", name)
    _worker_manager.switch_avatar(name)
    return True


def get_runtime_avatar() -> Optional[str]:
    if _worker_manager is None:
        return None
    return getattr(getattr(_worker_manager, "config", None), "avatar_name", None)
