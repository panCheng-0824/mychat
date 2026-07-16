"""
ExternalInjector 会话注册表（进程级单例）。

handler_search_path 会把 `src/handlers` 加入 sys.path，导致同一文件可能被
import 成 `external_injector.*` 与 `handlers.external_injector.*` 两份模块。
注册表若放在模块全局变量里会分裂：WebRTC 登记在 A，inject API 读的是空的 B。

因此把状态挂在 sys 模块属性上，保证全进程唯一。
"""

from __future__ import annotations

import sys
import threading
from typing import Any, Dict, List, Optional

_LOCK_ATTR = "_oac_ei_registry_lock"
_REG_ATTR = "_oac_ei_context_registry"
_LOADED_ATTR = "_oac_ei_handler_loaded"


def _lock() -> threading.Lock:
    lock = getattr(sys, _LOCK_ATTR, None)
    if lock is None:
        lock = threading.Lock()
        setattr(sys, _LOCK_ATTR, lock)
    return lock


def _registry() -> Dict[str, Any]:
    reg = getattr(sys, _REG_ATTR, None)
    if reg is None:
        reg = {}
        setattr(sys, _REG_ATTR, reg)
    return reg


def mark_handler_loaded(loaded: bool = True) -> None:
    setattr(sys, _LOADED_ATTR, bool(loaded))


def is_handler_loaded() -> bool:
    return bool(getattr(sys, _LOADED_ATTR, False))


def register_context(session_id: str, ctx: Any) -> None:
    with _lock():
        _registry()[session_id] = ctx


def unregister_context(session_id: str) -> None:
    with _lock():
        _registry().pop(session_id, None)


def get_registered_session_ids() -> List[str]:
    with _lock():
        return list(_registry().keys())


def resolve_inject_context(session_id: Optional[str] = None) -> Any:
    with _lock():
        reg = _registry()
        if session_id:
            return reg.get(session_id)
        if len(reg) == 1:
            return next(iter(reg.values()))
        if reg:
            return next(reversed(list(reg.values())))
    return None


def inject_status() -> Dict[str, Any]:
    """供 /control/health 与前端状态面板使用。"""
    sessions = get_registered_session_ids()
    loaded = is_handler_loaded()
    if not loaded:
        state = "injector_missing"
        hint = "当前配置未加载 ExternalInjector，重启 OAC 并确认 yaml 含 ExternalInjector"
    elif not sessions:
        state = "waiting_webrtc"
        hint = "请打开数字人展示页并等待 WebRTC 连上（面板应变为可注入）"
    else:
        state = "ready"
        hint = f"可注入 · {len(sessions)} 个会话"
    return {
        "injector_loaded": loaded,
        "session_count": len(sessions),
        "sessions": sessions,
        "inject_state": state,
        "inject_hint": hint,
    }
