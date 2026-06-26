"""
MCP 网络搜索工具

使用 httpx 发送 HTTP 请求到 DuckDuckGo HTML 搜索，
解析返回的 HTML 页面提取标题、摘要、URL，返回格式化的搜索结果文本。

特性：
  - 超时保护：8 秒超时，失败返回错误文本而非抛异常
  - 日志记录：每次搜索记录 query、耗时、结果数
  - 优雅降级：网络错误时返回友好错误信息
"""

import logging
import time
from typing import Any

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# DuckDuckGo HTML 搜索地址
DUCKDUCKGO_SEARCH_URL: str = "https://html.duckduckgo.com/html/"

# 请求超时时间（秒）
REQUEST_TIMEOUT: float = 8.0

# 默认 User-Agent，避免被搜索引擎拒绝
USER_AGENT: str = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)


async def web_search(query: str, max_results: int = 5) -> str:
    """
    执行网络搜索，返回格式化的搜索结果文本

    使用 DuckDuckGo HTML 搜索接口，解析返回页面中的搜索结果条目。
    每个结果条目包含标题、摘要文本和 URL。

    Args:
        query: 搜索关键词
        max_results: 最大返回结果数，默认 5

    Returns:
        str: 格式化的搜索结果文本，格式为：
            搜索结果: <query>
            1. **标题**
               摘要文本
               URL: https://...
            2. ...
        若搜索失败则返回错误说明文本
    """
    start_time = time.time()

    # 输入校验
    if not query or not query.strip():
        logger.warning("web_search 收到空查询")
        return "搜索失败：查询关键词不能为空"

    query = query.strip()
    # 限制 max_results 范围
    max_results = max(1, min(max_results, 20))

    logger.info(f"开始网络搜索，query='{query}'，max_results={max_results}")

    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            response = await client.post(
                DUCKDUCKGO_SEARCH_URL,
                data={"q": query},
                headers={"User-Agent": USER_AGENT},
                follow_redirects=True,
            )
            response.raise_for_status()

        elapsed = time.time() - start_time
        logger.info(f"搜索请求完成，耗时: {elapsed:.2f}s，状态码: {response.status_code}")

        # 解析 HTML 提取搜索结果
        results = _parse_search_results(response.text, max_results)

        elapsed = time.time() - start_time
        logger.info(f"搜索解析完成，总耗时: {elapsed:.2f}s，结果数: {len(results)}")

        if not results:
            return f"未找到与 '{query}' 相关的结果，请尝试更换搜索关键词。"

        # 格式化输出
        output_lines = [f"搜索结果: {query}\n"]
        for i, item in enumerate(results, 1):
            output_lines.append(f"{i}. **{item['title']}**")
            output_lines.append(f"   {item['snippet']}")
            output_lines.append(f"   URL: {item['url']}")
            output_lines.append("")

        return "\n".join(output_lines)

    except httpx.TimeoutException:
        elapsed = time.time() - start_time
        logger.error(f"搜索超时，query='{query}'，耗时: {elapsed:.2f}s")
        return f"搜索超时（{REQUEST_TIMEOUT}秒）：请稍后重试或缩短查询关键词。当前查询：'{query}'"

    except httpx.HTTPStatusError as e:
        elapsed = time.time() - start_time
        logger.error(f"搜索请求 HTTP 错误，query='{query}'，状态码: {e.response.status_code}，耗时: {elapsed:.2f}s")
        return f"搜索服务暂时不可用（HTTP {e.response.status_code}），请稍后重试。"

    except httpx.RequestError as e:
        elapsed = time.time() - start_time
        logger.error(f"搜索请求网络错误，query='{query}'，错误: {e}，耗时: {elapsed:.2f}s")
        return f"搜索请求失败：网络连接异常，请检查网络后重试。错误详情：{e}"

    except Exception as e:
        elapsed = time.time() - start_time
        logger.error(f"搜索过程发生未知异常，query='{query}'，错误: {e}，耗时: {elapsed:.2f}s", exc_info=True)
        return f"搜索过程发生未知错误，请稍后重试。错误详情：{e}"


def _parse_search_results(html: str, max_results: int) -> list[dict[str, str]]:
    """
    解析 DuckDuckGo HTML 搜索结果页面

    提取每个搜索结果的标题、摘要和 URL。
    使用 BeautifulSoup4 解析 HTML，选择 .result 类元素。

    Args:
        html: DuckDuckGo 搜索结果页的 HTML 文本
        max_results: 最多解析的结果数量

    Returns:
        list[dict]: 搜索结果列表，每项包含 title、snippet、url 三个字段
    """
    soup = BeautifulSoup(html, "html.parser")

    # DuckDuckGo HTML 版本的搜索结果位于 .result 类元素中
    result_elements = soup.select(".result")

    if not result_elements:
        logger.warning("HTML 解析未找到 .result 元素，可能页面结构已变更或搜索结果为空")
        # 尝试备用选择器
        result_elements = soup.select(".web-result")
        if not result_elements:
            # 再尝试 links 类型的通用选择器
            result_elements = soup.select("a.result__a")

    results: list[dict[str, str]] = []

    for element in result_elements:
        if len(results) >= max_results:
            break

        # 提取标题：优先从 .result__a 或直接 a 标签中获取
        title_elem = (
            element.select_one(".result__a")
            or element.select_one("a.result__a")
            or element.find("a")
        )
        title = title_elem.get_text(strip=True) if title_elem else "无标题"

        # 提取摘要：从 .result__snippet 或 .snippet 类元素中获取
        snippet_elem = element.select_one(".result__snippet") or element.select_one(".snippet")
        snippet = snippet_elem.get_text(strip=True) if snippet_elem else "无摘要"

        # 提取 URL：从标题链接的 href 属性中获取
        url = ""
        if title_elem and title_elem.get("href"):
            href = title_elem["href"]
            # DuckDuckGo 的链接是重定向格式，需要提取真实 URL
            # 格式通常是 //duckduckgo.com/l/?uddg=<encoded_url>
            if "uddg=" in href:
                from urllib.parse import parse_qs, urlparse

                parsed = urlparse(href)
                params = parse_qs(parsed.query)
                if "uddg" in params:
                    from urllib.parse import unquote

                    url = unquote(params["uddg"][0])
                else:
                    url = href
            else:
                url = href
        # 确保 URL 以 http:// 或 https:// 开头
        if url and not url.startswith(("http://", "https://")):
            if url.startswith("//"):
                url = "https:" + url
            else:
                url = "https://" + url.lstrip("/")

        # 跳过无有效 URL 的结果
        if not url:
            logger.debug(f"跳无有效 URL 的搜索结果: title='{title}'")
            continue

        results.append({
            "title": title,
            "snippet": snippet,
            "url": url,
        })

    return results
