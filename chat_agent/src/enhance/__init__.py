"""chat_agent 增强能力包（记忆 / 联网 / 采集意图）。"""

from src.enhance.helpers import (
    agent_allows_web_search,
    build_memory_inject_context,
    extract_scrape_keyword,
    extract_search_query,
    needs_scrape_job,
    needs_web_search,
    trim_injected_text,
)
from src.enhance.scrape_client import scrape_ack_text, trigger_scrape_job
from src.enhance.web_search import run_web_search

__all__ = [
    "agent_allows_web_search",
    "build_memory_inject_context",
    "extract_scrape_keyword",
    "extract_search_query",
    "needs_scrape_job",
    "needs_web_search",
    "run_web_search",
    "scrape_ack_text",
    "trigger_scrape_job",
    "trim_injected_text",
]
