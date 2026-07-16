"""
chat_agent 配置管理模块

所有配置项从环境变量读取，提供合理的默认值。
严禁在代码中硬编码敏感信息（API Key、密码等）。
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# 加载项目根目录 .env（本地开发时统一读取 mychat/.env）
# 路径：src/config/__init__.py → parents[3] = mychat/
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(_PROJECT_ROOT / ".env")

# ============================================================================
# Redis 配置（LangGraph Checkpointer 后端）
# ============================================================================

REDIS_HOST: str = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT: int = int(os.getenv("REDIS_PORT", "6379"))
REDIS_PASSWORD: str = os.getenv("REDIS_PASSWORD", "pc0824tq")
REDIS_DATABASE: int = int(os.getenv("REDIS_DATABASE", os.getenv("REDIS_DB", "0")))
REDIS_TIMEOUT: float = float(os.getenv("REDIS_TIMEOUT", "5"))

# ============================================================================
# 外部服务地址
# ============================================================================

BOT_AGENT_URL: str = os.getenv("BOT_AGENT_URL", "http://localhost:5002")

# chat_server：采集任务回灌等需要回调业务中台
CHAT_SERVER_URL: str = os.getenv("CHAT_SERVER_URL", "http://localhost:8080")

# 与 chat_server enhance.internal-token 对齐；为空则本地开发可不校验
INTERNAL_SERVICE_TOKEN: str = os.getenv("INTERNAL_SERVICE_TOKEN", "")

# OpenAvatarChat 控制面（LiteAvatar 音频注入）
OAC_BASE_URL: str = os.getenv("OAC_BASE_URL", "http://localhost:8282")

# ============================================================================
# LLM / ASR / TTS 超时与 TTS 分段（秒 / 字符）
# ============================================================================

# LLM 流式 HTTP 超时（本地大模型首 token 可能很慢）
LLM_HTTP_TIMEOUT: float = float(os.getenv("LLM_HTTP_TIMEOUT", "300"))
# 单次 TTS HTTP 超时（按句合成后单段通常较短，但仍放宽）
TTS_HTTP_TIMEOUT: float = float(os.getenv("TTS_HTTP_TIMEOUT", "180"))
# OAC inject-audio 超时
OAC_INJECT_TIMEOUT: float = float(os.getenv("OAC_INJECT_TIMEOUT", "60"))
# 单段 TTS 最大字符数（超过则再切）
TTS_SEGMENT_MAX_CHARS: int = int(os.getenv("TTS_SEGMENT_MAX_CHARS", "80"))

# ============================================================================
# 服务自身配置
# ============================================================================

SERVER_PORT: int = int(os.getenv("SERVER_PORT", "5001"))
SERVER_HOST: str = os.getenv("SERVER_HOST", "0.0.0.0")
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

# ============================================================================
# FP17：沉默语料库（从 silence_corpus 子模块导出）
# ============================================================================

from src.config.silence_corpus import DEFAULT_SILENCE_PHRASES, get_silence_phrase

__all__ = [
    "REDIS_HOST",
    "REDIS_PORT",
    "REDIS_PASSWORD",
    "REDIS_DATABASE",
    "REDIS_TIMEOUT",
    "BOT_AGENT_URL",
    "CHAT_SERVER_URL",
    "INTERNAL_SERVICE_TOKEN",
    "OAC_BASE_URL",
    "LLM_HTTP_TIMEOUT",
    "TTS_HTTP_TIMEOUT",
    "OAC_INJECT_TIMEOUT",
    "TTS_SEGMENT_MAX_CHARS",
    "SERVER_PORT",
    "SERVER_HOST",
    "LOG_LEVEL",
    "DEFAULT_SILENCE_PHRASES",
    "get_silence_phrase",
]
