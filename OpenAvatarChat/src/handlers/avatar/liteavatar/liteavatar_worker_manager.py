import time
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
    
    def start_worker(self):
        for worker in self.lite_avatar_workers:
            if worker.get_status() == WorkerStatus.IDLE:
                worker.recruit()
                worker.event_in_queue.put_nowait(Tts2FaceEvent.START)
                return worker
        return None

    def switch_avatar(self, avatar_name: str, timeout: float = 180.0) -> None:
        """热切换所有 worker 的 LiteAvatar 形象，并等待完成。"""
        name = (avatar_name or "").strip()
        if not name:
            raise ValueError("avatar_name 不能为空")
        self.config.avatar_name = name
        logger.info("LiteAvatarWorkerManager switch_avatar -> {}", name)
        for worker in self.lite_avatar_workers:
            worker._switch_ack_event.clear()
            worker.event_in_queue.put_nowait({
                "type": "switch_avatar",
                "avatar_name": name,
            })
        for worker in self.lite_avatar_workers:
            if not worker._switch_ack_event.wait(timeout=timeout):
                raise TimeoutError(f"切换数字人超时: {name}")
            try:
                result = worker._switch_result_queue.get(timeout=1)
            except Exception:
                result = {"ok": True}
            if not result.get("ok", True):
                raise RuntimeError(result.get("error") or f"切换数字人失败: {name}")

    def destroy(self):
        logger.info("destroy LiteAvatarWorkerManager")
        for worker in self.lite_avatar_workers:
            worker.destroy()
