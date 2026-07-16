"""
chat_bot_agent 配置管理模块

从环境变量读取 LLM API 配置。
"""

import os
import sys
from pathlib import Path
from dotenv import load_dotenv

# 加载项目根目录 .env（本地开发时统一读取 mychat/.env）
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_PROJECT_ROOT / ".env")

LLM_API_KEY: str = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "http://localhost:8002/v1")
LLM_MODEL: str = os.getenv("LLM_MODEL", "Qwen3.6")
SERVER_PORT: int = int(os.getenv("SERVER_PORT", "5002"))
SERVER_HOST: str = os.getenv("SERVER_HOST", "0.0.0.0")

# Redis 配置（与 chat_server / chat_agent 保持一致，供后续缓存等能力使用）
REDIS_HOST: str = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT: int = int(os.getenv("REDIS_PORT", "6379"))
REDIS_PASSWORD: str = os.getenv("REDIS_PASSWORD", "pc0824tq")
REDIS_DATABASE: int = int(os.getenv("REDIS_DATABASE", os.getenv("REDIS_DB", "0")))
REDIS_TIMEOUT: float = float(os.getenv("REDIS_TIMEOUT", "5"))

# Scrapling 网页抓取配置
SCRAPLING_ENABLED: bool = os.getenv("SCRAPLING_ENABLED", "true").lower() in ("1", "true", "yes")
SCRAPLING_DEFAULT_MODE: str = os.getenv("SCRAPLING_DEFAULT_MODE", "http")
SCRAPLING_DEFAULT_TIMEOUT: int = int(os.getenv("SCRAPLING_DEFAULT_TIMEOUT", "30"))
SCRAPLING_MAX_CONTENT_LENGTH: int = int(os.getenv("SCRAPLING_MAX_CONTENT_LENGTH", "12000"))
# macOS 默认用本机 Chrome，免下载 Patchright/Playwright 浏览器（约 150MB+）
_SCRAPLING_REAL_CHROME_DEFAULT = "true" if sys.platform == "darwin" else "false"
SCRAPLING_REAL_CHROME: bool = os.getenv(
    "SCRAPLING_REAL_CHROME", _SCRAPLING_REAL_CHROME_DEFAULT
).lower() in ("1", "true", "yes")
