"""
Prompt 管理器

负责默认模板加载、租户覆盖合并以及 Jinja2 渲染分发。
六类核心 Prompt（summarize / merge_judge / rerank / inject_select /
expiry_review / sanitize）各有一个默认 .j2 模板文件，租户可通过
TenantConfig.prompts 字典按模板名覆盖。

支持的模板变量说明：
    {content}            - 原始对话内容
    {new_summary}        - 新生成的摘要
    {new_assets}         - 新提取的数据资产
    {candidates}         - 搜索召回的候选记忆列表
    {query}              - 用户搜索查询词
    {budget_tokens}      - Token 预算上限
    {score_threshold}    - 最低分阈值
    {current_time}       - 当前时间
    {session_context}    - 当前会话上下文
    {memory_pool}        - 可用记忆池
    {memories}           - 待审查的记忆列表
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from .renderer import PromptRenderer

logger = logging.getLogger(__name__)

# -----------------------------------------------------------------
# 默认模板目录 (相对于本模块)
# -----------------------------------------------------------------
_DEFAULTS_DIR = Path(__file__).resolve().parent / "defaults"

# -----------------------------------------------------------------
# 六类核心 Prompt 模板名
# -----------------------------------------------------------------
ALL_PROMPT_NAMES = [
    "summarize",
    "merge_judge",
    "rerank",
    "inject_select",
    "expiry_review",
    "sanitize",
]


class PromptManager:
    """
    Prompt 模板管理器。

    负责：
    1. 从 defaults/ 目录加载 .j2 默认模板到内存
    2. 合并租户自定义覆盖（TenantConfig.prompts）
    3. 通过 PromptRenderer 渲染最终 Prompt

    用法::

        pm = PromptManager()
        # 获取默认 summarize 模板
        tpl = pm.get_prompt("summarize")
        # 使用租户覆盖
        tpl = pm.get_prompt("summarize", tenant_overrides={"summarize": "..."})
        # 渲染
        result = pm.render("summarize", {"content": "...", "current_time": "..."})
    """

    def __init__(self, defaults: dict[str, str] | None = None) -> None:
        """
        初始化管理器并加载默认模板。

        Args:
            defaults: 可选的自定义默认模板字典。若传入，则跳过文件加载，
                      直接使用提供的模板。适用于测试或无文件系统的场景。
                      若为 None，则从 defaults/ 目录加载 .j2 文件。
        """
        self._defaults: dict[str, str] = {}
        self._renderer = PromptRenderer()

        if defaults is not None:
            # 直接使用传入的模板（跳过文件加载）
            self._defaults.update(defaults)
            logger.info("PromptManager 初始化完成，使用传入的 %d 个默认模板", len(defaults))
        else:
            self._load_default_templates()

    # -----------------------------------------------------------------
    # 模板获取
    # -----------------------------------------------------------------

    def get_prompt(
        self,
        name: str,
        tenant_overrides: dict[str, str] | None = None,
    ) -> str:
        """
        获取最终 Prompt 模板字符串。

        规则：
        1. 先取默认模板
        2. 若 tenant_overrides 中存在同名 key，则覆盖默认值
        3. 若默认模板不存在且租户覆盖也不存在，抛出 KeyError

        Args:
            name: 模板名，如 "summarize"。
            tenant_overrides: 租户级别的模板覆盖字典，key 为模板名。

        Returns:
            合并后的最终模板字符串。
        """
        overrides = tenant_overrides or {}

        if name in overrides:
            logger.debug("使用租户覆盖模板: %s", name)
            return overrides[name]

        if name in self._defaults:
            return self._defaults[name]

        # 模板不存在
        raise KeyError(
            f"Prompt 模板 '{name}' 不存在，可用模板: {self.list_prompts()}"
        )

    # -----------------------------------------------------------------
    # 渲染
    # -----------------------------------------------------------------

    def render(
        self,
        name: str,
        variables: dict[str, Any],
        tenant_overrides: dict[str, str] | None = None,
    ) -> str:
        """
        获取模板并使用 Jinja2 渲染。

        等同于先调用 get_prompt() 再调用 PromptRenderer.render()。

        Args:
            name: 模板名。
            variables: 模板变量键值对。
            tenant_overrides: 租户级别的模板覆盖字典。

        Returns:
            渲染后的最终 Prompt 文本。
        """
        template_str = self.get_prompt(name, tenant_overrides)
        try:
            result = self._renderer.render(template_str, variables)
            logger.debug("模板 %s 渲染成功", name)
            return result
        except Exception:
            logger.exception("模板 %s 渲染失败", name)
            raise

    # -----------------------------------------------------------------
    # 租户覆盖
    # -----------------------------------------------------------------

    def set_custom_prompt(self, name: str, template: str) -> None:
        """
        设置自定义模板（租户级覆盖）。

        注意：此方法不持久化，仅影响当前实例。实际使用时应由
        调用方管理覆盖字典并传入 get_prompt / render。

        主要用于开发测试或单个租户的独立管理器实例。

        Args:
            name: 模板名。
            template: 自定义模板字符串。
        """
        if not isinstance(template, str) or not template.strip():
            raise ValueError(f"模板 '{name}' 不能为空")
        valid, err = self._renderer.validate(template)
        if not valid:
            raise ValueError(f"模板 '{name}' 语法验证失败: {err}")
        self._defaults[name] = template
        logger.info("已设置自定义模板: %s", name)

    # -----------------------------------------------------------------
    # 查询
    # -----------------------------------------------------------------

    def list_prompts(self) -> list[str]:
        """列出当前所有可用的 Prompt 模板名（默认加载的）。"""
        return sorted(self._defaults.keys())

    def preview(
        self,
        name: str,
        variables: dict[str, Any],
        tenant_overrides: dict[str, str] | None = None,
    ) -> str:
        """
        预览渲染结果，等价于 render() 但增加 INFO 日志。

        方便开发调试时确认模板效果。

        Args:
            name: 模板名。
            variables: 模板变量键值对。
            tenant_overrides: 租户级别的模板覆盖字典。

        Returns:
            渲染后的最终 Prompt 文本。
        """
        logger.info(
            "预览模板 [%s] (变量数=%d, 有租户覆盖=%s)",
            name,
            len(variables),
            bool(tenant_overrides),
        )
        result = self.render(name, variables, tenant_overrides)
        # 截断长文本避免日志爆炸
        preview_text = result if len(result) <= 200 else result[:200] + "..."
        logger.info("预览结果: %s", preview_text)
        return result

    # -----------------------------------------------------------------
    # 内部：从文件加载默认模板
    # -----------------------------------------------------------------

    def _load_default_templates(self) -> None:
        """从 defaults/ 目录加载所有 .j2 文件作为默认模板。"""
        if not _DEFAULTS_DIR.is_dir():
            raise FileNotFoundError(
                f"默认 Prompt 模板目录不存在: {_DEFAULTS_DIR}"
            )

        loaded = 0
        for name in ALL_PROMPT_NAMES:
            file_path = _DEFAULTS_DIR / f"{name}.j2"
            if not file_path.is_file():
                logger.warning("默认模板文件缺失: %s", file_path)
                continue
            try:
                template_str = file_path.read_text(encoding="utf-8")
                # 验证语法
                valid, err = self._renderer.validate(template_str)
                if not valid:
                    logger.error("默认模板 %s 语法无效: %s", name, err)
                    raise ValueError(f"默认模板 {name}.j2 语法错误: {err}")
                self._defaults[name] = template_str
                loaded += 1
            except Exception:
                logger.exception("加载默认模板失败: %s", file_path)
                raise

        if loaded == 0:
            raise RuntimeError(
                f"未能加载任何默认模板，请检查目录: {_DEFAULTS_DIR}"
            )

        logger.info(
            "PromptManager 从 %s 加载了 %d 个默认模板",
            _DEFAULTS_DIR,
            loaded,
        )
