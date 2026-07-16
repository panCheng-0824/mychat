"""
MCP 工具注册表

定义所有可供 chat_agent 调用的工具元数据。
每个工具包含 name（工具名）、description（用途描述）、parameters（参数 schema）。

工具列表：
  - web_search：网络搜索工具，通过 DuckDuckGo 搜索互联网获取最新信息
  - calculator：数值计算工具，安全执行数学表达式求值
  - memory_ingest：将滑动窗口溢出的会话内容写入长期记忆存储
  - memory_search：从长期记忆中搜索相关信息（双引擎+精排）
  - memory_inject：会话启动时在 token 预算内自动注入历史记忆
  - memory_cite：Agent 显式告知采纳了某条记忆，更新引用计数
  - memory_status：查询当前会话/租户的记忆状态
  - scrapling_fetch：抓取网页内容（HTTP / 动态 / 隐身模式）
  - scrapling_select：按 CSS 选择器从网页提取结构化字段
"""

# TOOLS 字典：注册所有工具的元数据
# key 为工具名称，value 为包含 name、description、parameters 的字典
# 与 MCP 协议的 tools/list 响应格式对齐
TOOLS: dict[str, dict] = {
    "web_search": {
        "name": "web_search",
        "description": "搜索互联网获取最新信息，返回结构化结果。可用于查找实时资讯、百科知识、技术文档等。",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "搜索关键词，建议使用精确的搜索短语以提高结果质量",
                },
                "max_results": {
                    "type": "integer",
                    "description": "返回的最大结果数量，默认为 5",
                    "default": 5,
                },
            },
            "required": ["query"],
        },
    },
    "calculator": {
        "name": "calculator",
        "description": "执行数学计算，返回精确数值结果。支持基本运算、math 模块函数（如 sqrt、sin、log 等）。",
        "parameters": {
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "数学表达式，例如 '2 + 3 * 4' 或 'sqrt(16) + log(100)'",
                },
            },
            "required": ["expression"],
        },
    },
    "memory_ingest": {
        "name": "memory_ingest",
        "description": "将滑动窗口溢出的会话内容写入长期记忆存储。自动提取摘要、人物画像、项目知识和关联事实，并合并到已有记忆中。",
        "parameters": {
            "type": "object",
            "properties": {
                "tenant_id": {"type": "string", "description": "租户标识（= group_id）"},
                "content": {"type": "string", "description": "会话文本内容"},
                "session_id": {"type": "string", "description": "会话标识"},
                "window_info": {
                    "type": "object",
                    "description": "窗口信息，如 {\"round_range\": \"2-5\", \"token_count\": 12000}",
                    "default": {},
                },
                "force": {"type": "boolean", "description": "是否强制重新处理（跳过幂等检查）", "default": False},
            },
            "required": ["tenant_id", "content", "session_id"],
        },
    },
    "memory_search": {
        "name": "memory_search",
        "description": "从长期记忆中搜索相关信息。双引擎（语义图谱+关键词倒排）并行检索后 LLM 精排。",
        "parameters": {
            "type": "object",
            "properties": {
                "tenant_id": {"type": "string", "description": "租户标识"},
                "query": {"type": "string", "description": "搜索查询词"},
                "top_k": {"type": "integer", "description": "返回结果数（默认 5，最大 20）", "default": 5},
                "score_threshold": {"type": "number", "description": "最低相关性分数 0-10（默认 3.0）", "default": 3.0},
            },
            "required": ["tenant_id", "query"],
        },
    },
    "memory_inject": {
        "name": "memory_inject",
        "description": "会话启动时在 token 预算内自动注入最相关的历史记忆。按人物画像(40%)+项目知识(40%)+近期摘要(20%)选择。",
        "parameters": {
            "type": "object",
            "properties": {
                "tenant_id": {"type": "string", "description": "租户标识"},
                "session_id": {"type": "string", "description": "会话标识"},
                "project": {"type": "string", "description": "项目名", "default": ""},
                "context": {"type": "string", "description": "当前会话上下文", "default": ""},
                "budget_tokens": {"type": "integer", "description": "Token 预算上限（默认 2000）", "default": 2000},
            },
            "required": ["tenant_id", "session_id"],
        },
    },
    "memory_cite": {
        "name": "memory_cite",
        "description": "Agent 显式告知采纳了某条记忆。即时更新引用计数，影响记忆的重要性和排序权重。",
        "parameters": {
            "type": "object",
            "properties": {
                "tenant_id": {"type": "string", "description": "租户标识"},
                "memory_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "被采纳的记忆 ID 列表",
                },
                "session_id": {"type": "string", "description": "会话标识"},
            },
            "required": ["tenant_id", "memory_ids", "session_id"],
        },
    },
    "memory_status": {
        "name": "memory_status",
        "description": "查询当前会话/租户的记忆状态（记忆总数、资产统计、最近更新）。",
        "parameters": {
            "type": "object",
            "properties": {
                "tenant_id": {"type": "string", "description": "租户标识"},
                "session_id": {"type": "string", "description": "会话标识（可选）", "default": ""},
            },
            "required": ["tenant_id"],
        },
    },
    "scrapling_fetch": {
        "name": "scrapling_fetch",
        "description": (
            "使用 Scrapling 抓取网页内容。支持 http（静态页）、dynamic（JS 渲染）、"
            "stealthy（反检测/Cloudflare）三种模式。适合获取页面正文、文档、商品信息等。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "目标 URL，必须以 http:// 或 https:// 开头"},
                "mode": {
                    "type": "string",
                    "enum": ["http", "dynamic", "stealthy"],
                    "description": "抓取模式，默认 http",
                    "default": "http",
                },
                "output": {
                    "type": "string",
                    "enum": ["text", "markdown", "html"],
                    "description": "输出格式，默认 text",
                    "default": "text",
                },
                "css_selector": {
                    "type": "string",
                    "description": "可选 CSS 选择器，仅提取匹配区域",
                },
                "headless": {"type": "boolean", "description": "浏览器模式是否 headless", "default": True},
                "solve_cloudflare": {
                    "type": "boolean",
                    "description": "stealthy 模式是否尝试绕过 Cloudflare",
                    "default": False,
                },
                "network_idle": {
                    "type": "boolean",
                    "description": "dynamic/stealthy 是否等待网络空闲",
                    "default": True,
                },
                "timeout": {"type": "integer", "description": "超时秒数（5-120）", "default": 30},
                "max_length": {"type": "integer", "description": "返回内容最大字符数", "default": 12000},
                "cookies": {
                    "description": "Cookie，支持 {\"name\":\"value\"} 或 [{\"name\":\"...\",\"value\":\"...\",\"domain\":\"...\"}]",
                },
                "storage_state": {
                    "type": "object",
                    "description": "Playwright storage_state（含 cookies 与 localStorage）",
                },
                "real_chrome": {
                    "type": "boolean",
                    "description": "使用本机 Chrome，免下载 Patchright 浏览器（macOS 默认 true）",
                },
            },
            "required": ["url"],
        },
    },
    "scrapling_select": {
        "name": "scrapling_select",
        "description": (
            "使用 Scrapling 抓取网页并按 CSS 选择器提取结构化字段。"
            "selectors 为字段名到 CSS 选择器的映射，如 {\"title\": \"h1::text\", \"price\": \".price::text\"}。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "目标 URL"},
                "selectors": {
                    "type": "object",
                    "description": "字段名 -> CSS 选择器映射",
                    "additionalProperties": {"type": "string"},
                },
                "mode": {
                    "type": "string",
                    "enum": ["http", "dynamic", "stealthy"],
                    "description": "抓取模式，默认 http",
                    "default": "http",
                },
                "multiple": {
                    "type": "boolean",
                    "description": "每个选择器是否返回全部匹配项（getall）",
                    "default": False,
                },
                "headless": {"type": "boolean", "default": True},
                "solve_cloudflare": {"type": "boolean", "default": False},
                "network_idle": {"type": "boolean", "default": True},
                "timeout": {"type": "integer", "description": "超时秒数（5-120）", "default": 30},
                "cookies": {
                    "description": "Cookie，支持 {\"name\":\"value\"} 或 [{\"name\":\"...\",\"value\":\"...\",\"domain\":\"...\"}]",
                },
                "storage_state": {
                    "type": "object",
                    "description": "Playwright storage_state（含 cookies 与 localStorage）",
                },
                "real_chrome": {
                    "type": "boolean",
                    "description": "使用本机 Chrome，免下载 Patchright 浏览器",
                },
            },
            "required": ["url", "selectors"],
        },
    },
}
