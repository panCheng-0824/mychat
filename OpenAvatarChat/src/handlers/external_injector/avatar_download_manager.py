"""
LiteAvatar 资源异步下载任务管理 —— 调用 scripts/download_avatar_model.py。
"""

from __future__ import annotations

import os
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, Optional

from loguru import logger

from engine_utils.directory_info import DirectoryInfo

AVATAR_NAME_RE = re.compile(r"^\d{8}/[A-Za-z0-9_\-]+$")


@dataclass
class DownloadJob:
    avatar_name: str
    status: str = "queued"  # queued | downloading | ready | error
    message: str = ""
    resource_path: str = ""
    started_at: float = field(default_factory=time.time)
    finished_at: Optional[float] = None
    error: str = ""


_jobs: Dict[str, DownloadJob] = {}
_lock = threading.Lock()
_active_avatar: Optional[str] = None


def get_avatar_dir() -> str:
    return os.path.join(DirectoryInfo.get_project_dir(), "resource", "avatar", "liteavatar")


def resolve_avatar_path(avatar_name: str) -> str:
    return os.path.join(get_avatar_dir(), avatar_name)


def resource_exists(avatar_name: str) -> bool:
    path = resolve_avatar_path(avatar_name)
    return os.path.isdir(path)


def get_job(avatar_name: str) -> Optional[DownloadJob]:
    with _lock:
        return _jobs.get(avatar_name)


def get_active_avatar() -> Optional[str]:
    """兼容旧接口：返回任一已上线实例的 avatar_name。"""
    try:
        from handlers.external_injector.avatar_instance_registry import get_active_avatars
        avatars = get_active_avatars()
        return avatars[0] if avatars else None
    except Exception:
        with _lock:
            return _active_avatar


def set_active_avatar(avatar_name: Optional[str]) -> None:
    """兼容旧接口：不再维护全局单槽，请改用实例表 register/unregister。"""
    global _active_avatar
    with _lock:
        _active_avatar = avatar_name
    logger.info("Active avatar (legacy) set to: {} — prefer avatar_instance_registry", avatar_name)


def job_to_dict(job: DownloadJob) -> dict:
    return {
        "avatar_name": job.avatar_name,
        "status": job.status,
        "message": job.message,
        "resource_path": job.resource_path,
        "error": job.error,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "resource_exists": resource_exists(job.avatar_name),
    }


def start_download(avatar_name: str) -> DownloadJob:
    """启动异步下载；已存在则直接 ready；进行中则返回现有任务。"""
    if not AVATAR_NAME_RE.match(avatar_name):
        raise ValueError(f"avatar_name 格式无效: {avatar_name}")

    with _lock:
        existing = _jobs.get(avatar_name)
        if existing and existing.status in ("queued", "downloading"):
            return existing

        if resource_exists(avatar_name):
            job = DownloadJob(
                avatar_name=avatar_name,
                status="ready",
                message="本地资源已存在",
                resource_path=resolve_avatar_path(avatar_name),
                finished_at=time.time(),
            )
            _jobs[avatar_name] = job
            return job

        job = DownloadJob(
            avatar_name=avatar_name,
            status="downloading",
            message="正在从 ModelScope 下载",
            resource_path=resolve_avatar_path(avatar_name),
        )
        _jobs[avatar_name] = job

    thread = threading.Thread(
        target=_run_download,
        args=(avatar_name,),
        name=f"oac-download-{avatar_name.replace('/', '_')}",
        daemon=True,
    )
    thread.start()
    return job


def _run_download(avatar_name: str) -> None:
    logger.info("Download job started: {}", avatar_name)
    try:
        # 延迟导入，避免控制面加载时强依赖脚本路径
        import sys
        scripts_dir = os.path.join(DirectoryInfo.get_project_dir(), "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from download_avatar_model import AvatarModelDownloader

        downloader = AvatarModelDownloader(project_root=DirectoryInfo.get_project_dir())
        path = downloader.download_avatar_model(avatar_name, generate_musetalk_compat=True)

        with _lock:
            job = _jobs.get(avatar_name)
            if job:
                job.status = "ready"
                job.message = "下载完成"
                job.resource_path = path
                job.finished_at = time.time()
                job.error = ""
        logger.info("Download job finished: {} -> {}", avatar_name, path)
    except Exception as e:
        logger.exception("Download job failed: {}", avatar_name)
        with _lock:
            job = _jobs.get(avatar_name)
            if job:
                job.status = "error"
                job.message = "下载失败"
                job.error = str(e)
                job.finished_at = time.time()


def get_download_status(avatar_name: str) -> dict:
    job = get_job(avatar_name)
    exists = resource_exists(avatar_name)
    if job is None:
        return {
            "avatar_name": avatar_name,
            "status": "ready" if exists else "missing",
            "message": "本地资源已存在" if exists else "尚未下载",
            "resource_path": resolve_avatar_path(avatar_name),
            "error": "",
            "resource_exists": exists,
            "active_avatar": get_active_avatar(),
        }
    result = job_to_dict(job)
    result["active_avatar"] = get_active_avatar()
    # 磁盘已有但 job 还是旧状态时纠正
    if exists and result["status"] not in ("downloading", "queued"):
        result["status"] = "ready"
        result["resource_exists"] = True
    return result
