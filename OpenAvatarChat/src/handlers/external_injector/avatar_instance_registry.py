"""
数字人实例表（按 digital_human_id 维护）。

上线 = 在表中注册实例；下线 = 注销实例。
WebRTC session / 注入路由都挂在对应编号上，替代全局单一 active_avatar。
"""

from __future__ import annotations

import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from loguru import logger

_LOCK_ATTR = "_oac_avatar_instance_lock"
_REG_ATTR = "_oac_avatar_instance_registry"
_SESS_ATTR = "_oac_avatar_session_index"
_MAX_ATTR = "_oac_avatar_instance_max"


def _lock() -> threading.Lock:
    lock = getattr(sys, _LOCK_ATTR, None)
    if lock is None:
        lock = threading.Lock()
        setattr(sys, _LOCK_ATTR, lock)
    return lock


def _registry() -> Dict[str, "AvatarInstance"]:
    reg = getattr(sys, _REG_ATTR, None)
    if reg is None:
        reg = {}
        setattr(sys, _REG_ATTR, reg)
    return reg


def _session_index() -> Dict[str, str]:
    idx = getattr(sys, _SESS_ATTR, None)
    if idx is None:
        idx = {}
        setattr(sys, _SESS_ATTR, idx)
    return idx


def set_max_instances(limit: int) -> None:
    """与 LiteAvatar concurrent_limit 对齐。"""
    n = max(1, int(limit or 1))
    setattr(sys, _MAX_ATTR, n)
    logger.info("Avatar instance max set to {}", n)


def get_max_instances() -> int:
    return int(getattr(sys, _MAX_ATTR, 2) or 2)


def is_avatar_loaded_on_workers(avatar_name: str) -> bool:
    """任一 LiteAvatar worker 已加载该形象（含会话加载或常驻预热）。"""
    name = (avatar_name or "").strip()
    if not name:
        return False
    try:
        from handlers.avatar.liteavatar.avatar_switch import get_worker_manager

        mgr = get_worker_manager()
        if mgr is None:
            return False
        loaded = getattr(mgr, "_loaded_avatars", None) or []
        return any(x == name for x in loaded)
    except Exception as e:
        logger.debug("is_avatar_loaded_on_workers failed: {}", e)
        return False


def resolve_memory_status(inst: "AvatarInstance") -> Dict[str, Any]:
    """
    在线实例的驻内存状态（与是否勾选常驻无关）：
    - loaded: 模型已在 worker 内存中
    - loading: 常驻预热进行中
    - unloaded: 已上线但尚未加载到 worker
    """
    warmed = inst.warm_worker_index is not None
    loaded_on_worker = is_avatar_loaded_on_workers(inst.avatar_name)
    if warmed or loaded_on_worker:
        status = "loaded"
        label = "已驻内存"
    elif inst.cache_in_memory:
        status = "loading"
        label = "驻入中"
    else:
        status = "unloaded"
        label = "未驻内存"
    return {
        "loaded_in_memory": status == "loaded",
        "memory_status": status,
        "memory_label": label,
    }


@dataclass
class AvatarInstance:
    digital_human_id: str
    avatar_name: str
    session_ids: Set[str] = field(default_factory=set)
    created_at: float = field(default_factory=time.time)
    last_active_at: float = field(default_factory=time.time)
    cache_in_memory: bool = False
    warm_worker_index: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        mem = resolve_memory_status(self)
        cache_status = (
            "warm" if mem["memory_status"] == "loaded"
            else ("pending" if mem["memory_status"] == "loading" else "none")
        )
        return {
            "digital_human_id": self.digital_human_id,
            "avatar_name": self.avatar_name,
            "online": True,
            "session_ids": sorted(self.session_ids),
            "session_count": len(self.session_ids),
            "created_at": self.created_at,
            "last_active_at": self.last_active_at,
            "inject_ready": len(self.session_ids) > 0,
            "cache_in_memory": self.cache_in_memory,
            "warm_worker_index": self.warm_worker_index,
            "cache_status": cache_status,
            **mem,
        }


def normalize_dh_id(digital_human_id: Optional[str]) -> str:
    return (digital_human_id or "").strip()


def parse_dh_from_session_id(session_id: Optional[str]) -> Optional[str]:
    """
    display 约定 webrtc_id / session_id 格式：
      dh__{digital_human_id}__{random}
    digital_human_id 中若含 '__' 会在编码时被替换，正常 UUID 无此问题。
    """
    sid = (session_id or "").strip()
    if not sid.startswith("dh__"):
        return None
    rest = sid[4:]
    if "__" not in rest:
        return None
    dh_id = rest.rsplit("__", 1)[0].strip()
    return dh_id or None


def sanitize_dh_id(digital_human_id: str) -> str:
    dh = normalize_dh_id(digital_human_id) or "default"
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in dh)


def get_instance_fuzzy(digital_human_id: str) -> Optional[AvatarInstance]:
    """精确匹配失败时，按 sanitize 后的编号匹配（兼容 session_id 编码）。"""
    dh_id = normalize_dh_id(digital_human_id)
    if not dh_id:
        return None
    with _lock():
        reg = _registry()
        inst = reg.get(dh_id)
        if inst is not None:
            return inst
        token = sanitize_dh_id(dh_id)
        for item in reg.values():
            if sanitize_dh_id(item.digital_human_id) == token or item.digital_human_id == token:
                return item
    return None


def encode_session_id(digital_human_id: str, suffix: Optional[str] = None) -> str:
    safe = sanitize_dh_id(digital_human_id)
    rand = (suffix or "").strip() or f"{int(time.time() * 1000) % 10_000_000:x}"
    return f"dh__{safe}__{rand}"


def register_instance(
    digital_human_id: str,
    avatar_name: str,
    *,
    cache_in_memory: bool = False,
) -> AvatarInstance:
    """上线：注册或刷新实例。超出上限则抛 ValueError。"""
    dh_id = normalize_dh_id(digital_human_id)
    name = (avatar_name or "").strip()
    if not dh_id:
        raise ValueError("digital_human_id 不能为空")
    if not name:
        raise ValueError("avatar_name 不能为空")

    with _lock():
        reg = _registry()
        existing = reg.get(dh_id)
        if existing is not None:
            existing.avatar_name = name
            existing.cache_in_memory = bool(cache_in_memory)
            existing.last_active_at = time.time()
            logger.info(
                "Avatar instance refreshed: dh={} avatar={} sessions={} cache={}",
                dh_id, name, len(existing.session_ids), cache_in_memory,
            )
            return existing

        if len(reg) >= get_max_instances():
            raise ValueError(
                f"数字人实例已达上限 ({get_max_instances()})，"
                f"请先下线其他数字人再上线。当前在线: {sorted(reg.keys())}"
            )

        inst = AvatarInstance(
            digital_human_id=dh_id,
            avatar_name=name,
            cache_in_memory=bool(cache_in_memory),
        )
        reg[dh_id] = inst
        logger.info(
            "Avatar instance registered: dh={} avatar={} cache={}",
            dh_id, name, cache_in_memory,
        )
        return inst


def set_warm_worker(digital_human_id: str, worker_index: Optional[int]) -> Optional[AvatarInstance]:
    dh_id = normalize_dh_id(digital_human_id)
    if not dh_id:
        return None
    with _lock():
        inst = _registry().get(dh_id)
        if inst is None:
            return None
        inst.warm_worker_index = worker_index
        inst.last_active_at = time.time()
        return inst


def unregister_instance(digital_human_id: str) -> Optional[AvatarInstance]:
    """下线：注销实例并清理 session 索引。"""
    dh_id = normalize_dh_id(digital_human_id)
    if not dh_id:
        return None
    with _lock():
        reg = _registry()
        inst = reg.pop(dh_id, None)
        if inst is None:
            return None
        idx = _session_index()
        for sid in list(inst.session_ids):
            if idx.get(sid) == dh_id:
                idx.pop(sid, None)
        inst.session_ids.clear()
        logger.info("Avatar instance unregistered: dh={} avatar={}", dh_id, inst.avatar_name)
        return inst


def get_instance(digital_human_id: str) -> Optional[AvatarInstance]:
    dh_id = normalize_dh_id(digital_human_id)
    if not dh_id:
        return None
    with _lock():
        return _registry().get(dh_id)


def list_instances() -> List[Dict[str, Any]]:
    with _lock():
        return [inst.to_dict() for inst in _registry().values()]


def is_online(digital_human_id: str) -> bool:
    return get_instance(digital_human_id) is not None


def bind_session(digital_human_id: str, session_id: str) -> Optional[AvatarInstance]:
    """把 WebRTC session 挂到已上线的数字人实例上。"""
    dh_id = normalize_dh_id(digital_human_id)
    sid = (session_id or "").strip()
    if not dh_id or not sid:
        return None
    with _lock():
        reg = _registry()
        inst = reg.get(dh_id)
        if inst is None:
            logger.warning("bind_session failed: instance not online dh={} session={}", dh_id, sid)
            return None
        idx = _session_index()
        old_dh = idx.get(sid)
        if old_dh and old_dh != dh_id:
            old = reg.get(old_dh)
            if old is not None:
                old.session_ids.discard(sid)
        idx[sid] = dh_id
        inst.session_ids.add(sid)
        inst.last_active_at = time.time()
        logger.info(
            "Session bound: dh={} session={} sessions={}",
            dh_id, sid, sorted(inst.session_ids),
        )
        return inst


def unbind_session(session_id: str) -> None:
    sid = (session_id or "").strip()
    if not sid:
        return
    with _lock():
        idx = _session_index()
        dh_id = idx.pop(sid, None)
        if not dh_id:
            return
        inst = _registry().get(dh_id)
        if inst is not None:
            inst.session_ids.discard(sid)
            inst.last_active_at = time.time()
            logger.info("Session unbound: dh={} session={}", dh_id, sid)


def resolve_dh_id(
    *,
    digital_human_id: Optional[str] = None,
    session_id: Optional[str] = None,
    avatar_name: Optional[str] = None,
) -> Optional[str]:
    """注入/查询时解析数字人编号。"""
    dh = normalize_dh_id(digital_human_id)
    if dh:
        return dh
    sid = (session_id or "").strip()
    if sid:
        with _lock():
            mapped = _session_index().get(sid)
            if mapped:
                return mapped
        parsed = parse_dh_from_session_id(sid)
        if parsed:
            return parsed
    name = (avatar_name or "").strip()
    if name:
        with _lock():
            for inst in _registry().values():
                if inst.avatar_name == name:
                    return inst.digital_human_id
    return None


def resolve_session_id_for_inject(
    *,
    digital_human_id: Optional[str] = None,
    session_id: Optional[str] = None,
    avatar_name: Optional[str] = None,
) -> Optional[str]:
    """
    为 inject 选择目标 session。
    优先显式 session_id；否则按数字人实例上的会话（取最近一个）。
    """
    sid = (session_id or "").strip()
    if sid:
        return sid

    dh = resolve_dh_id(
        digital_human_id=digital_human_id,
        session_id=None,
        avatar_name=avatar_name,
    )
    if not dh:
        return None
    with _lock():
        inst = _registry().get(dh)
        if inst is None or not inst.session_ids:
            return None
        # 稳定取最后一个登记的 session
        return sorted(inst.session_ids)[-1]


def instance_inject_status(digital_human_id: str) -> Dict[str, Any]:
    """单个数字人的注入就绪状态（供 chat_server status 使用）。"""
    dh_id = normalize_dh_id(digital_human_id)
    inst = get_instance(dh_id) if dh_id else None
    if inst is None:
        return {
            "digital_human_id": dh_id,
            "online": False,
            "avatar_name": None,
            "session_ids": [],
            "session_count": 0,
            "inject_state": "offline",
            "inject_hint": "数字人未上线，请先在数字人模块上线",
            "inject_ready": False,
        }
    count = len(inst.session_ids)
    if count <= 0:
        state = "waiting_webrtc"
        hint = "实例已注册，等待展示页 WebRTC 连接"
    else:
        state = "ready"
        hint = f"可注入 · {count} 个会话"
    mem = resolve_memory_status(inst)
    return {
        "digital_human_id": dh_id,
        "online": True,
        "avatar_name": inst.avatar_name,
        "session_ids": sorted(inst.session_ids),
        "session_count": count,
        "inject_state": state,
        "inject_hint": hint,
        "inject_ready": state == "ready",
        "cache_in_memory": inst.cache_in_memory,
        "warm_worker_index": inst.warm_worker_index,
        "cache_status": (
            "warm" if mem["memory_status"] == "loaded"
            else ("pending" if mem["memory_status"] == "loading" else "none")
        ),
        **mem,
    }


def get_active_avatars() -> List[str]:
    """兼容旧字段：返回所有已上线实例的 avatar_name（去重保序）。"""
    with _lock():
        seen = set()
        out: List[str] = []
        for inst in _registry().values():
            if inst.avatar_name not in seen:
                seen.add(inst.avatar_name)
                out.append(inst.avatar_name)
        return out
