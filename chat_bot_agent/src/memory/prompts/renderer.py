"""
Jinja2 Prompt 渲染器

提供模板渲染与语法验证能力，不依赖文件系统 loader。
所有模板以字符串形式传入，适用于多租户 Prompt 覆盖场景。
"""

from __future__ import annotations

import logging
from typing import Any

from jinja2 import BaseLoader, Environment, Template, TemplateSyntaxError

logger = logging.getLogger(__name__)


class PromptRenderer:
    """
    Jinja2 模板渲染器。

    使用 BaseLoader 构造 Environment，模板以字符串形式传入，
    无需文件系统间接层。每个实例复用同一个 Environment，
    避免重复创建。

    用法::

        renderer = PromptRenderer()
        result = renderer.render("Hello {{ name }}", {"name": "World"})
        ok, err = renderer.validate("Hello {{ name }}")
    """

    def __init__(self) -> None:
        self.env = Environment(
            loader=BaseLoader(),
            autoescape=False,          # Prompt 场景不需要 HTML 转义
            trim_blocks=True,          # 去掉 Jinja2 block 后的首空行
            lstrip_blocks=True,        # 去掉 Jinja2 block 前的空白
        )

    # -----------------------------------------------------------------
    # 渲染
    # -----------------------------------------------------------------

    def render(self, template_str: str, variables: dict[str, Any]) -> str:
        """
        渲染 Jinja2 模板字符串。

        Args:
            template_str: Jinja2 模板源文本。
            variables: 模板变量键值对。

        Returns:
            渲染后的文本。

        Raises:
            jinja2.TemplateSyntaxError: 模板语法错误。
            jinja2.UndefinedError: 使用了未定义的变量。
        """
        template = self._compile(template_str)
        rendered = template.render(**variables)
        return rendered

    # -----------------------------------------------------------------
    # 验证
    # -----------------------------------------------------------------

    def validate(self, template_str: str) -> tuple[bool, str]:
        """
        验证模板语法是否合法。

        仅检查语法（编译阶段），不检查变量是否齐全。
        变量缺失应通过 render() 的异常捕获。

        Args:
            template_str: 待验证的模板字符串。

        Returns:
            (是否有效, 错误信息)。有效时错误信息为空字符串。
        """
        try:
            self._compile(template_str)
            return True, ""
        except TemplateSyntaxError as e:
            logger.warning("模板语法验证失败: %s", e)
            return False, str(e)

    # -----------------------------------------------------------------
    # 内部方法
    # -----------------------------------------------------------------

    def _compile(self, template_str: str) -> Template:
        """
        将字符串编译为 Jinja2 Template 对象。

        提取独立方法便于统一错误处理。
        """
        if not isinstance(template_str, str):
            raise TypeError(
                f"template_str 必须为 str 类型，当前类型: {type(template_str).__name__}"
            )
        return self.env.from_string(template_str)
