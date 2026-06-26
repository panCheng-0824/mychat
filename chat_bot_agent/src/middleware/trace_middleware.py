"""
trace_middleware: 全链路 traceId 中间件（chat_bot_agent 版本）

与 chat_agent 的 trace_middleware 功能一致：
从 HTTP 请求头 X-Trace-Id 提取 traceId，设置到 contextvars 中。
"""

import logging
import uuid
from contextvars import ContextVar

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger(__name__)

trace_id_var: ContextVar[str] = ContextVar("trace_id", default="unknown")
TRACE_ID_HEADER = "X-Trace-Id"


def get_trace_id() -> str:
    """获取当前协程的 traceId"""
    return trace_id_var.get()


class TraceMiddleware(BaseHTTPMiddleware):
    """traceId 中间件 —— 从请求头提取或生成 traceId，注入 contextvars"""

    async def dispatch(self, request: Request, call_next) -> Response:
        trace_id = request.headers.get(TRACE_ID_HEADER, "")
        if not trace_id:
            trace_id = uuid.uuid4().hex[:8]

        trace_id_var.set(trace_id)

        response = await call_next(request)
        response.headers[TRACE_ID_HEADER] = trace_id
        return response


class TraceIdLogFilter(logging.Filter):
    """日志过滤器 —— 将 trace_id 注入到 log record"""

    def filter(self, record: logging.LogRecord) -> bool:
        record.trace_id = get_trace_id()
        return True


def install_trace_id_log_filter() -> None:
    """为 root logger 及其 handlers 安装 trace_id 过滤器。

    子 logger 的日志不会经过 root logger 的 filter，只会交给 root 的 handler 处理，
    因此必须同时挂到 handler 上，否则 %(trace_id)s 格式化会失败。
    """
    trace_filter = TraceIdLogFilter()
    root = logging.getLogger()
    root.addFilter(trace_filter)
    for handler in root.handlers:
        handler.addFilter(trace_filter)
