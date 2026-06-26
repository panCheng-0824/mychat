"""
Memory Agent Platform —— Prompt 模板体系

提供六类核心 Prompt 模板的管理、覆盖与 Jinja2 渲染能力。

模块组成:
    - PromptManager: 模板加载、默认+租户覆盖合并、渲染入口
    - PromptRenderer: Jinja2 字符串模板渲染器，支持语法验证

六类模板:
    - summarize     : 对话摘要 + 资产 + 锚点提取
    - merge_judge   : 合并判断（新旧记忆关系决策）
    - rerank        : 精排打分（相关性/新鲜度/权威性三维评分）
    - inject_select : 注入选择（Token 预算内挑选最相关记忆）
    - expiry_review : 过期审查（判断过期记忆是否保留）
    - sanitize      : 脱敏检查（识别并清理敏感信息）

用法::

    from memory.prompts import PromptManager

    pm = PromptManager()
    prompt = pm.render("summarize", {"content": "...", "current_time": "..."})
"""

from .manager import PromptManager
from .renderer import PromptRenderer

__all__ = [
    "PromptManager",
    "PromptRenderer",
]
