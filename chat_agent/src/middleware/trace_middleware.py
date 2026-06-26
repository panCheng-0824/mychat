"""
trace_middleware: 全链路 traceId 中间件

从 HTTP 请求头 X-Trace-Id 提取 traceId，设置到 Python contextvars 中，
确保同一请求的所有协程日志都能带上 traceId。

使用方式：
  from src.middleware.trace_middleware import get_trace_id, trace_id_var

  trace_id = get_trace_id()  # 获取当前请求的 traceId
  logger.info("[%s] 处理请求", trace_id)
"""

import logging
import uuid
from contextvars import ContextVar

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger(__name__)

# 协程安全的 traceId 上下文变量
trace_id_var: ContextVar[str] = ContextVar("trace_id", default="unknown")

# HTTP 请求头名称
TRACE_ID_HEADER = "X-Trace-Id"


def get_trace_id() -> str:
    """获取当前协程的 traceId"""
    return trace_id_var.get()


class TraceMiddleware(BaseHTTPMiddleware):
    """
    traceId 中间件 —— 从请求头提取或生成 traceId，注入 contextvars。

    优先级：请求头 X-Trace-Id 存在 → 复用；不存在 → 生成短 UUID。
    响应头 X-Trace-Id 返回最终 traceId。
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        # 1. 提取或生成 traceId
        trace_id = request.headers.get(TRACE_ID_HEADER, "")
        if not trace_id:
            trace_id = uuid.uuid4().hex[:8]

        # 2. 设置到 contextvars（协程安全）
        trace_id_var.set(trace_id)

        # 3. 注：traceId 日志注入由 TraceIdLogFilter 完成（见 config.py）
        # dispatch 中仅设置 contextvars

        # 4. 处理请求
        response = await call_next(request)

        # 5. 响应头返回 traceId
        response.headers[TRACE_ID_HEADER] = trace_id

        return response


class TraceIdLogFilter(logging.Filter):
    """
    日志过滤器 —— 将 contextvars 中的 trace_id 注入到 log record。

    配置方式（basicConfig 之后挂到 Handler，而非 Logger）：
      trace_filter = TraceIdLogFilter()
      for handler in logging.getLogger().handlers:
          handler.addFilter(trace_filter)

    注意：挂在 root Logger 上无效，子 logger 传播日志时不会触发父级 filter。

    日志格式中可使用 %(trace_id)s：
      '[%(asctime)s] [%(trace_id)s] [%(name)s] %(levelname)s - %(message)s'
    """

    def filter(self, record: logging.LogRecord) -> bool:
        record.trace_id = get_trace_id()
        return True
