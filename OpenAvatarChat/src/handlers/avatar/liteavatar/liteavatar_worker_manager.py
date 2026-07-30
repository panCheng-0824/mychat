import threading
import time
from typing import Optional, Tuple

from loguru import logger

from handlers.avatar.liteavatar.liteavatar_worker import LiteAvatarWorker, \
    Tts2FaceConfigModel, Tts2FaceEvent, WorkerStatus


class LiteAvatarWorkerManager:
    
    def __init__(self, concurrent_limit: int, handler_root: str, config: Tts2FaceConfigModel):
        self.cocurrent_limit = concurrent_limit
        self.handler_root = handler_root
        self.config = config
        self.lite_avatar_workers = []
        for _ in range(concurrent_limit):
            self.lite_avatar_workers.append(LiteAvatarWorker(handler_root, config))
            time.sleep(5)
        # 父进程侧跟踪：每个 worker 当前已加载形象；切换必须串行，避免 _switch_ack_event 被并发 clear
        self._alloc_lock = threading.Lock()
        self._switch_locks = [threading.Lock() for _ in self.lite_avatar_workers]
        self._loaded_avatars: list[Optional[str]] = [None] * len(self.lite_avatar_workers)
        self._warm_reserved: set[int] = set()
    
    def start_worker(self):
        worker, _ = self.recruit_idle_worker(preferred_index=None)
        if worker is None:
            return None
        self.begin_session(worker)
        return worker

    def start_worker_at(self, index: int):
        """优先招用指定下标的 idle worker；不可用时回退到任意 idle（兼容旧调用）。"""
        worker, _ = self.recruit_idle_worker(preferred_index=index, strict_preferred=False)
        if worker is None:
            return None
        self.begin_session(worker)
        return worker

    def recruit_idle_worker(
        self,
        preferred_index: Optional[int] = None,
        *,
        strict_preferred: bool = False,
    ) -> Tuple[Optional[LiteAvatarWorker], int]:
        """
        只 recruit，不发 START。调用方应先 switch 形象，再 begin_session。
        strict_preferred=True 时：preferred 不可用则返回 (None, -1)，禁止静默落到别的 worker。
        """
        n = len(self.lite_avatar_workers)
        with self._alloc_lock:
            def _try(i: int, *, allow_reserved: bool = False) -> Optional[LiteAvatarWorker]:
                if i < 0 or i >= n:
                    return None
                if i in self._warm_reserved and not allow_reserved:
                    return None
                w = self.lite_avatar_workers[i]
                if w.get_status() != WorkerStatus.IDLE:
                    return None
                w.recruit()
                return w

            if preferred_index is not None:
                # 预热中的 worker 允许被「指定下标」会话抢走（switch 有锁串行）
                worker = _try(preferred_index, allow_reserved=True)
                if worker is not None:
                    return worker, preferred_index
                if strict_preferred:
                    logger.warning(
                        "preferred worker[{}] unavailable (busy), strict mode",
                        preferred_index,
                    )
                    return None, -1

            for i in range(n):
                worker = _try(i, allow_reserved=False)
                if worker is not None:
                    return worker, i
        return None, -1

    def begin_session(self, worker: LiteAvatarWorker) -> None:
        """在已 recruit 的 worker 上启动 session（发 START）。"""
        if worker is None:
            raise ValueError("worker 不能为空")
        worker.event_in_queue.put_nowait(Tts2FaceEvent.START)

    def abort_recruit(self, worker: LiteAvatarWorker) -> None:
        """recruit 后尚未 START 就失败时，直接还回 IDLE，不走 STOP 等待。"""
        if worker is None:
            return
        worker.worker_status = WorkerStatus.IDLE
        logger.info("Avatar worker recruit aborted, back to IDLE")

    def get_loaded_avatar(self, index: int) -> Optional[str]:
        if index is None or index < 0 or index >= len(self._loaded_avatars):
            return None
        return self._loaded_avatars[index]

    def _pick_warm_worker(
        self,
        avatar_name: str,
        preferred_index: Optional[int],
    ) -> tuple[LiteAvatarWorker, int]:
        """
        选择预热 worker（一 DH 一 worker，不因同 avatar 共享）：
        1) preferred_index（若 idle 且未被占用）
        2) 尚未加载形象的 idle worker
        3) 任意空闲 worker
        """
        n = len(self.lite_avatar_workers)

        def _idle_free(i: int) -> bool:
            w = self.lite_avatar_workers[i]
            return w.get_status() == WorkerStatus.IDLE and i not in self._warm_reserved

        if preferred_index is not None and 0 <= preferred_index < n and _idle_free(preferred_index):
            return self.lite_avatar_workers[preferred_index], preferred_index

        for i in range(n):
            if _idle_free(i) and self._loaded_avatars[i] is None:
                return self.lite_avatar_workers[i], i

        for i in range(n):
            if _idle_free(i):
                return self.lite_avatar_workers[i], i

        raise RuntimeError("无空闲 LiteAvatar worker 可供预热，请先关闭多余会话或下线其他数字人")

    def warm_avatar(self, avatar_name: str, preferred_index: Optional[int] = None, timeout: float = 180.0) -> int:
        """
        预热：在某个 IDLE worker 上加载指定形象，worker 仍保持 IDLE，供后续会话快速招用。
        返回 worker 下标；无可用 idle 时抛异常。
        """
        name = (avatar_name or "").strip()
        if not name:
            raise ValueError("avatar_name 不能为空")

        with self._alloc_lock:
            worker, index = self._pick_warm_worker(name, preferred_index)
            if self._loaded_avatars[index] == name:
                logger.info(
                    "LiteAvatarWorkerManager warm_avatar skip(already loaded): avatar={} worker_index={}",
                    name, index,
                )
                return index
            self._warm_reserved.add(index)

        try:
            self.switch_worker_avatar(worker, name, timeout=timeout)
            logger.info("LiteAvatarWorkerManager warm_avatar ok: avatar={} worker_index={}", name, index)
            return index
        finally:
            with self._alloc_lock:
                self._warm_reserved.discard(index)

    def switch_worker_avatar(
        self,
        worker: LiteAvatarWorker,
        avatar_name: str,
        timeout: float = 180.0,
    ) -> None:
        """热切换单个 worker 的 LiteAvatar 形象（多数字人实例场景）。"""
        name = (avatar_name or "").strip()
        if not name:
            raise ValueError("avatar_name 不能为空")
        if worker is None:
            raise ValueError("worker 不能为空")

        try:
            index = self.lite_avatar_workers.index(worker)
        except ValueError:
            index = -1

        lock = self._switch_locks[index] if index >= 0 else threading.Lock()
        with lock:
            if index >= 0 and self._loaded_avatars[index] == name:
                logger.info(
                    "LiteAvatarWorkerManager switch_worker_avatar skip(already loaded): "
                    "avatar={} worker_index={}",
                    name, index,
                )
                return

            logger.info("LiteAvatarWorkerManager switch_worker_avatar -> {} (worker_index={})", name, index)
            worker._switch_ack_event.clear()
            worker.event_in_queue.put_nowait({
                "type": "switch_avatar",
                "avatar_name": name,
            })
            if not worker._switch_ack_event.wait(timeout=timeout):
                raise TimeoutError(f"切换数字人超时: {name}")
            try:
                result = worker._switch_result_queue.get(timeout=1)
            except Exception:
                result = {"ok": True}
            if not result.get("ok", True):
                raise RuntimeError(result.get("error") or f"切换数字人失败: {name}")
            if index >= 0:
                self._loaded_avatars[index] = name

    def switch_avatar(self, avatar_name: str, timeout: float = 180.0) -> None:
        """兼容旧接口：逐个切换所有 worker（新路径请用 switch_worker_avatar）。"""
        name = (avatar_name or "").strip()
        if not name:
            raise ValueError("avatar_name 不能为空")
        self.config.avatar_name = name
        logger.info("LiteAvatarWorkerManager switch_avatar(all) -> {}", name)
        for worker in self.lite_avatar_workers:
            self.switch_worker_avatar(worker, name, timeout=timeout)

    def destroy(self):
        logger.info("destroy LiteAvatarWorkerManager")
        for worker in self.lite_avatar_workers:
            worker.destroy()
