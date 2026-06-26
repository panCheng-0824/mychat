"""
沉默语料库模块

为群聊中不愿发言或未被选中发言的角色提供默认沉默短语。
每个角色可在 agents 表中配置 silence_phrases 字段（JSON数组），
若未配置则使用此默认语料库。
"""

import random

# 默认沉默语料库（角色未配置时使用）
# {name} 会被替换为角色名称
DEFAULT_SILENCE_PHRASES = [
    "{name} 正在忙，没有注意到群消息",
    "{name} 看了看消息，觉得不需要发言",
    "{name} 默默围观中...",
    "{name} 对当前话题不太了解，选择潜水",
    "{name} 正在处理其他事情，暂时离开",
]


def get_silence_phrase(agent_name: str, custom_phrases: list = None) -> str:
    """
    获取一条沉默短语。

    优先使用角色的自定义沉默短语列表，若未配置则从默认语料库随机选取。
    {name} 占位符会被替换为实际角色名称。

    Args:
        agent_name: 角色名称
        custom_phrases: 角色自定义沉默短语列表（可选）

    Returns:
        str: 替换了 {name} 的沉默短语
    """
    pool = custom_phrases if custom_phrases and isinstance(custom_phrases, list) and len(custom_phrases) > 0 else DEFAULT_SILENCE_PHRASES
    phrase = random.choice(pool)
    return phrase.replace("{name}", agent_name)
