"""
A2A 任务基类

定义 A2A 协议中所有任务必须实现的抽象接口。
每个具体任务需继承 BaseTask 并实现 execute() 方法。

任务生命周期：
  1. 接收任务 → 返回 accepted
  2. 后台执行 → 更新进度
  3. 完成 → 返回结果

进度信息格式：
  {"taskId": "...", "status": "processing", "progress": "第1轮搜索中..."}
  {"taskId": "...", "status": "completed", "output": "..."}
"""

import logging
from abc import ABC, abstractmethod
from typing import Any

logger = logging.getLogger(__name__)


class BaseTask(ABC):
    """
    A2A 任务抽象基类

    所有 A2A 任务（AgenticSearch、DeepResearch 等）必须继承此类，
    并实现 execute() 和 get_progress() 方法。

    属性：
      task_id: 任务唯一标识
      status: 当前状态（"accepted" | "processing" | "completed" | "failed"）
      progress_message: 当前进度描述文本
    """

    def __init__(self, task_id: str) -> None:
        """
        初始化任务实例

        Args:
            task_id: 任务唯一标识，由调用方（chat_agent）生成
        """
        self.task_id: str = task_id
        self.status: str = "accepted"
        self.progress_message: str = "任务已接收，等待执行"

        logger.info(f"创建 A2A 任务: task_id={task_id}, type={self.__class__.__name__}")

    @abstractmethod
    async def execute(self, input_data: dict[str, Any]) -> dict[str, Any]:
        """
        执行任务，返回结果字典

        子类必须实现此方法，完成具体的任务逻辑。
        在执行过程中应更新 self.status 和 self.progress_message。

        Args:
            input_data: 任务输入参数，结构由具体任务定义

        Returns:
            dict: 任务执行结果，必须包含以下字段：
              - output: 任务输出内容
              - sources/references: 引用来源列表（可选）
              - 其他任务特定字段
        """
        ...

    def get_progress(self) -> dict[str, str]:
        """
        获取当前任务进度

        返回包含 taskId、status、progress 字段的字典，
        用于向调用方推送进度通知。

        Returns:
            dict: 进度信息
              - taskId: 任务 ID
              - status: 当前状态
              - progress: 进度描述文本
        """
        return {
            "taskId": self.task_id,
            "status": self.status,
            "progress": self.progress_message,
        }

    def _update_progress(self, status: str, message: str) -> None:
        """
        更新任务状态和进度消息（内部方法）

        Args:
            status: 新状态值
            message: 进度描述文本
        """
        self.status = status
        self.progress_message = message
        logger.info(f"任务 {self.task_id} 进度更新: status={status}, progress={message}")
