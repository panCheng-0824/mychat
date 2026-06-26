"""
Memory Agent Platform —— Pipeline 模块

包含两大流水线：

  Ingest Pipeline (I07)：
    对话 → 摘要提取 → 合并判断 → 双写 → 结构化长期记忆
    - Extractor       : 摘要 + 锚点 + 资产提取
    - MergeJudge      : 合并判断器
    - Writer          : 双写执行器
    - IngestPipeline  : 摄入流程编排 + 幂等去重

  Search Pipeline (I08)：预留
    - SearchPipeline  : 搜索主流程编排（待实现）
"""

from src.memory.pipeline.extractor import Extractor
from src.memory.pipeline.merge_judge import MergeJudge
from src.memory.pipeline.writer import Writer
from src.memory.pipeline.ingest import IngestPipeline

__all__ = [
    # Ingest Pipeline (I07)
    "Extractor",
    "MergeJudge",
    "Writer",
    "IngestPipeline",
]
