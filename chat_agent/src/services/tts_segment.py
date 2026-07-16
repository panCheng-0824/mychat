"""
TTS 文本分段 —— 按句切分，避免单次合成过长被上游截断。
"""

from __future__ import annotations

import re
from typing import List

# 单段软上限：多数中文 TTS 网关对单次 input 较敏感
DEFAULT_MAX_CHARS = 80
# 过短片段合并，减少碎请求
MIN_CHARS = 8

_SENTENCE_END = re.compile(r"(?<=[。！？；!?;\n…])")
_SOFT_BREAK = re.compile(r"(?<=[，、,：:])")


def split_tts_segments(text: str, max_chars: int = DEFAULT_MAX_CHARS) -> List[str]:
    """
    将长文本切成适合 TTS 的短句列表。

    规则：
      1. 先按句末标点切开
      2. 仍超长则按逗号等软断点再切，必要时硬切
      3. 过短片段向后合并
    """
    raw = (text or "").strip()
    if not raw:
        return []
    max_chars = max(20, int(max_chars or DEFAULT_MAX_CHARS))

    pieces = [p.strip() for p in _SENTENCE_END.split(raw) if p and p.strip()]
    if not pieces:
        pieces = [raw]

    chunks: List[str] = []
    for piece in pieces:
        if len(piece) <= max_chars:
            chunks.append(piece)
            continue
        soft = [p.strip() for p in _SOFT_BREAK.split(piece) if p and p.strip()]
        buf = ""
        for part in soft or [piece]:
            if not buf:
                buf = part
            elif len(buf) + len(part) <= max_chars:
                buf += part
            else:
                chunks.extend(_hard_cut(buf, max_chars))
                buf = part
        if buf:
            chunks.extend(_hard_cut(buf, max_chars))

    return _merge_short(chunks, max_chars)


def _hard_cut(text: str, max_chars: int) -> List[str]:
    if len(text) <= max_chars:
        return [text]
    return [text[i : i + max_chars] for i in range(0, len(text), max_chars)]


def _merge_short(chunks: List[str], max_chars: int) -> List[str]:
    if not chunks:
        return []
    merged: List[str] = []
    buf = chunks[0]
    for nxt in chunks[1:]:
        if len(buf) < MIN_CHARS and len(buf) + len(nxt) <= max_chars:
            buf += nxt
        else:
            merged.append(buf)
            buf = nxt
    merged.append(buf)
    return merged
