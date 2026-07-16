"""小红书 API 异常。"""

from __future__ import annotations


class XhsApiError(RuntimeError):
    """小红书 API 返回业务错误。"""

    def __init__(self, message: str, *, code: int | None = None):
        super().__init__(message)
        self.code = code


class XhsAuthError(XhsApiError):
    """登录态无效或已过期。"""
