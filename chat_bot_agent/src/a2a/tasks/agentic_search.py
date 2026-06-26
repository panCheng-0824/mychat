"""
Agentic Search 任务实现

多步搜索与综合分析任务：接收 topic + depth 参数，执行多轮搜索，
每轮由 LLM 分析结果并识别知识缺口，针对缺口补充搜索，最后综合生成
Markdown 研究报告。

处理流程：
  1. 接收任务 → 状态设为 processing
  2. 第1轮搜索：针对 topic 执行网络搜索
  3. LLM 分析第1轮结果 → 提取关键信息和知识缺口
  4. 第2轮搜索（如有缺口）：针对缺口进行补充搜索
  5. LLM 综合所有搜索结果 → 生成结构化 Markdown 报告
  6. 返回报告 + 引用来源列表

注意：
  - 每轮搜索之间需要 LLM 分析，因此依赖 ExpertEngine
  - 搜索失败不中断流程，继续使用已有结果
  - 所有异常记录详细中文日志
"""

import logging
from typing import Any

from src.a2a.tasks.base import BaseTask
from src.mcp.tools.web_search import web_search

logger = logging.getLogger(__name__)

# LLM 分析系统提示词：用于分析搜索结果并提取关键信息和知识缺口
ANALYSIS_SYSTEM_PROMPT: str = """你是一个专业的研究分析助手。请分析以下搜索结果，完成两项任务：

1. **提取关键信息**：从搜索结果中提取与主题最相关的核心信息点（3-5条），每条简要概括。
2. **识别知识缺口**：指出搜索结果中缺失或不够深入的部分，生成 2-3 个补充搜索的关键词。

请以 JSON 格式返回，格式如下：
{
  "key_findings": ["发现1", "发现2", ...],
  "knowledge_gaps": ["缺口关键词1", "缺口关键词2", ...]
}

只返回 JSON，不要包含其他内容。"""

# LLM 综合系统提示词：用于最终综合所有搜索结果生成报告
SYNTHESIS_SYSTEM_PROMPT: str = """你是一个专业的研究分析助手。请基于以下所有搜索轮次的结果，生成一份结构化的综合研究报告。

报告格式要求（Markdown）：

## 研究报告：{topic}

### 一、概述
（2-3句话概括研究主题和主要发现）

### 二、核心发现
（按重要性列出 3-5 条核心发现，每条要有具体的论据支撑）

### 三、详细分析
（对每个核心发现展开详细分析，引用具体数据和事实）

### 四、不同观点 / 争议
（如果搜索结果中存在不同观点，列出并分析）

### 五、知识缺口与展望
（指出当前信息仍未覆盖的方面，以及未来研究方向）

### 六、参考来源
（列出所有引用的来源标题和URL）

请严格按照以上格式生成报告。"""


class AgenticSearchTask(BaseTask):
    """
    多步搜索与综合分析任务

    通过多轮搜索和 LLM 分析，生成结构化的研究综合报告。

    属性：
      topic: 搜索研究主题
      depth: 搜索深度（轮次），默认 2
      all_sources: 所有轮次收集的引用来源汇总
      all_search_results: 所有轮次的搜索结果汇总
    """

    def __init__(self, task_id: str) -> None:
        """
        初始化 Agentic Search 任务

        Args:
            task_id: 任务唯一标识
        """
        super().__init__(task_id)
        self.topic: str = ""
        self.depth: int = 2
        self.all_sources: list[dict[str, Any]] = []
        self.all_search_results: list[dict[str, Any]] = []

    async def execute(self, input_data: dict[str, Any]) -> dict[str, Any]:
        """
        执行 Agentic Search 任务的主流程

        流程：
          1. 参数校验和提取
          2. 第1轮搜索
          3. LLM 分析第1轮 → 提取缺口
          4. 第2轮搜索（针对缺口）
          5. LLM 综合 → 生成报告

        Args:
            input_data: 任务输入
              - topic (str): 搜索研究主题（必填）
              - depth (int): 搜索深度，默认 2

        Returns:
            dict: 任务执行结果
              - report (str): Markdown 格式的研究报告
              - sources (list): 引用来源列表
              - search_rounds (int): 实际执行的搜索轮数
        """
        # 第一步：参数提取与校验
        self.topic = input_data.get("topic", "")
        self.depth = input_data.get("depth", 2)

        if not self.topic or not self.topic.strip():
            logger.error(f"任务 {self.task_id}: AgenticSearch 缺少必填参数 topic")
            self._update_progress("failed", "缺少必填参数 topic")
            return {"error": "缺少必填参数 topic", "report": "", "sources": []}

        # 校验 depth 范围
        if not isinstance(self.depth, int) or self.depth < 1:
            self.depth = 2
        self.depth = min(self.depth, 3)  # 最多 3 轮，防止过度搜索

        self.topic = self.topic.strip()

        logger.info(
            f"任务 {self.task_id}: 开始 Agentic Search，topic='{self.topic}'，depth={self.depth}"
        )

        try:
            # 第二步：第1轮搜索
            self._update_progress("processing", f"第1轮搜索中：正在搜索 '{self.topic}' ...")
            round1_results = await web_search(query=self.topic, max_results=5)
            self.all_search_results.append({
                "round": 1,
                "query": self.topic,
                "results": round1_results,
            })
            logger.info(f"任务 {self.task_id}: 第1轮搜索完成")

            # 第三步：LLM 分析第1轮结果，提取关键信息和知识缺口
            self._update_progress("processing", "正在分析第1轮搜索结果，识别知识缺口...")
            analysis_result = await self._analyze_results(
                round_number=1,
                topic=self.topic,
                search_results=round1_results,
            )

            key_findings = analysis_result.get("key_findings", [])
            knowledge_gaps = analysis_result.get("knowledge_gaps", [])

            logger.info(
                f"任务 {self.task_id}: 第1轮分析完成，"
                f"关键发现: {len(key_findings)} 条，知识缺口: {len(knowledge_gaps)} 个"
            )

            # 第四步：第2轮搜索（如有缺口）
            if knowledge_gaps and self.depth >= 2:
                gap_query = " ".join(knowledge_gaps[:2])  # 取前2个缺口作为搜索关键词
                # 将缺口查询与原始 topic 结合以获得更相关的补充搜索
                combined_query = f"{self.topic} {gap_query}"

                self._update_progress("processing", f"第2轮搜索中：补充搜索 '{gap_query}' ...")
                round2_results = await web_search(query=combined_query, max_results=5)
                self.all_search_results.append({
                    "round": 2,
                    "query": combined_query,
                    "results": round2_results,
                })
                logger.info(f"任务 {self.task_id}: 第2轮搜索完成")
            else:
                logger.info(f"任务 {self.task_id}: 无知识缺口或 depth<2，跳过第2轮搜索")

            # 第五步：LLM 综合所有搜索结果，生成最终报告
            self._update_progress("processing", "正在综合所有搜索结果，生成研究报告...")
            report = await self._synthesize_report()

            self._update_progress("completed", "研究报告生成完成")

            logger.info(
                f"任务 {self.task_id}: Agentic Search 完成，"
                f"报告长度: {len(report)} 字符，搜索轮数: {len(self.all_search_results)}"
            )

            return {
                "report": report,
                "sources": self.all_sources,
                "search_rounds": len(self.all_search_results),
                "topic": self.topic,
            }

        except Exception as e:
            logger.error(f"任务 {self.task_id}: Agentic Search 执行异常: {e}", exc_info=True)
            self._update_progress("failed", f"任务执行失败: {e}")
            return {
                "error": str(e),
                "report": f"## 研究报告生成失败\n\n主题: {self.topic}\n\n错误: {e}",
                "sources": self.all_sources,
            }

    async def _analyze_results(
        self,
        round_number: int,
        topic: str,
        search_results: str,
    ) -> dict[str, Any]:
        """
        调用 LLM 分析搜索结果，提取关键信息和知识缺口

        通过 ExpertEngine 的 chat_sync 方法调用 LLM，
        让 LLM 分析搜索结果并返回 JSON 格式的分析结果。

        Args:
            round_number: 当前搜索轮次
            topic: 搜索主题
            search_results: 该轮搜索的原始结果文本

        Returns:
            dict: 包含 key_findings 和 knowledge_gaps 的字典
        """
        import json
        import re

        from src.engine.expert import get_expert_engine

        # 构造分析请求消息
        user_message = (
            f"搜索主题: {topic}\n\n"
            f"第 {round_number} 轮搜索结果:\n\n"
            f"{search_results}"
        )

        try:
            engine = get_expert_engine()
            response_text = await engine.chat_sync(
                messages=[{"role": "user", "content": user_message}],
                system=ANALYSIS_SYSTEM_PROMPT,
                max_tokens=1024,
            )

            # 尝试从 LLM 响应中提取 JSON
            # LLM 响应可能包含 markdown 代码块标记，需要清理
            json_text = response_text.strip()

            # 移除可能的 ```json ... ``` 包裹
            json_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", json_text)
            if json_match:
                json_text = json_match.group(1).strip()

            analysis = json.loads(json_text)
            logger.info(
                f"任务 {self.task_id}: 第 {round_number} 轮 LLM 分析成功"
            )
            return analysis

        except json.JSONDecodeError as e:
            logger.warning(
                f"任务 {self.task_id}: LLM 分析结果 JSON 解析失败: {e}，"
                f"将使用默认分析结果"
            )
            # 解析失败时返回默认分析结果，不中断流程
            return {
                "key_findings": [f"第 {round_number} 轮搜索已获取 {topic} 的相关信息"],
                "knowledge_gaps": [topic],  # 继续搜索原主题
            }
        except Exception as e:
            logger.error(
                f"任务 {self.task_id}: LLM 分析调用异常: {e}，将使用默认分析结果",
                exc_info=True,
            )
            return {
                "key_findings": [f"已获取 {topic} 的相关搜索结果"],
                "knowledge_gaps": [],
            }

    async def _synthesize_report(self) -> str:
        """
        调用 LLM 综合所有搜索结果，生成 Markdown 研究报告

        将所有轮次的搜索结果合并，通过 ExpertEngine 的 chat_sync 方法
        调用 LLM 生成结构化的综合报告。

        Returns:
            str: Markdown 格式的综合研究报告
        """
        from src.engine.expert import get_expert_engine

        # 合并所有轮次的搜索结果
        combined_results_parts: list[str] = []
        for item in self.all_search_results:
            combined_results_parts.append(
                f"--- 第 {item['round']} 轮搜索 (关键词: {item['query']}) ---\n"
                f"{item['results']}\n"
            )
        combined_results = "\n".join(combined_results_parts)

        # 定制化系统提示词
        system_prompt = SYNTHESIS_SYSTEM_PROMPT.replace("{topic}", self.topic)

        try:
            engine = get_expert_engine()
            report = await engine.chat_sync(
                messages=[{"role": "user", "content": combined_results}],
                system=system_prompt,
                max_tokens=4096,
            )
            logger.info(f"任务 {self.task_id}: 研究报告生成完成，长度: {len(report)} 字符")
            return report

        except Exception as e:
            logger.error(f"任务 {self.task_id}: 报告生成失败: {e}", exc_info=True)
            # 降级处理：生成简化版报告
            fallback_report = self._generate_fallback_report()
            return fallback_report

    def _generate_fallback_report(self) -> str:
        """
        当 LLM 综合失败时，生成降级版简洁报告

        直接将所有搜索结果整理为简化格式，确保用户仍能获得基本信息。

        Returns:
            str: 降级版 Markdown 报告
        """
        parts = [
            f"## 研究报告：{self.topic}\n",
            f"> 注意：由于 LLM 分析服务暂时不可用，以下为搜索结果的直接汇总。\n",
        ]

        for item in self.all_search_results:
            parts.append(f"### 第 {item['round']} 轮搜索\n")
            parts.append(f"**搜索关键词**: {item['query']}\n")
            parts.append(item['results'])
            parts.append("")

        report = "\n".join(parts)
        logger.info(f"任务 {self.task_id}: 生成降级版报告，共 {len(report)} 字符")
        return report
