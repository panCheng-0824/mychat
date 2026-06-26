"""
角色加载器模块：管理角色标签索引，支持快速关键词匹配。

提供 RoleLoader 类，通过构建标签倒排索引，根据用户消息中的关键词快速匹配
候选角色。用于 Router 节点的角色标签预过滤，减少 LLM 输入长度。

设计意图：
  - 在调用 LLM 进行角色匹配之前，先用纯规则方式从用户消息中提取关键词，
    与角色的 tags 字段做交集，缩小候选集。
  - 如果候选集为空（无人命中关键词），router_node 直接走主持人兜底，
    无需调用 LLM，节省一次 LLM 调用。
  - 中文关键词提取采用滑动窗口（2-4字）而非分词库，避免额外依赖。
"""

import logging
import re
from typing import Dict, List

logger = logging.getLogger(__name__)


class RoleLoader:
    """
    角色加载器：管理角色标签倒排索引，支持快速关键词匹配。

    工作原理：
      1. build_index() 构建 tag -> [agent_name, ...] 倒排索引
      2. match_by_keywords() 从消息提取中文词组，与 tags 索引做交集
      3. 返回候选角色名列表，供 Router 缩小 LLM 需判断的范围

    使用方式：
        loader = RoleLoader()
        loader.build_index(agents)
        candidates = loader.match_by_keywords("谁懂量子物理")
        # -> ["物理学家"]（如果物理学家有"量子物理"标签）
    """

    def __init__(self):
        """
        初始化角色加载器。

        tags_index 结构：
            {
                "量子物理": ["物理学家"],
                "数学计算": ["数学家", "物理学家"],
                "通俗科普": ["科普作家"],
                ...
            }
        同一标签可映射到多个角色（角色能力可重叠）。
        """
        self.tags_index: Dict[str, List[str]] = {}
        logger.info("RoleLoader 初始化完成，标签索引为空")

    def build_index(self, agents: List[dict]) -> None:
        """
        构建标签倒排索引。

        遍历所有 agent 的 tags 字段，为每个 tag 建立到 agent name 的映射。
        同一 tag 可映射到多个 agent（如"数学"标签同时属于"数学家"和"物理学家"）。

        对 tags 字段做兼容处理：
          - 若为 list 则直接遍历
          - 若为逗号分隔的 str 则先 split 再遍历

        Args:
            agents: 角色定义列表，每项含 name、tags 字段
                    tags 格式：["标签1", "标签2"] 或 "标签1,标签2"
        """
        self.tags_index.clear()

        for agent in agents:
            agent_name = agent.get("name", "")
            tags_raw = agent.get("tags", [])

            if not agent_name:
                logger.warning("RoleLoader.build_index：跳过无 name 字段的角色定义")
                continue

            # ---- 兼容 tags 的两种格式：list 或 逗号分隔字符串 ----
            tags: List[str] = []
            if isinstance(tags_raw, list):
                tags = tags_raw
            elif isinstance(tags_raw, str):
                # 数据库中的 tags 字段可能存储为逗号分隔字符串
                tags = [t.strip() for t in tags_raw.split(",") if t.strip()]
            else:
                logger.debug(
                    "RoleLoader.build_index：角色 %s 的 tags 类型异常（%s），跳过",
                    agent_name,
                    type(tags_raw).__name__,
                )
                continue

            if not tags:
                logger.debug(
                    "RoleLoader.build_index：角色 %s 无标签，跳过标签索引",
                    agent_name,
                )
                continue

            # ---- 为每个 tag 建立到 agent name 的倒排映射 ----
            for tag in tags:
                tag = tag.strip()
                if not tag:
                    continue
                if tag not in self.tags_index:
                    self.tags_index[tag] = []
                if agent_name not in self.tags_index[tag]:
                    self.tags_index[tag].append(agent_name)

        logger.info(
            "RoleLoader.build_index：索引构建完成，%d 个唯一标签 -> %d 个角色",
            len(self.tags_index),
            len(set(
                name for names in self.tags_index.values() for name in names
            )),
        )

    def match_by_keywords(self, message: str) -> List[str]:
        """
        从用户消息中提取中文关键词，匹配标签索引，返回候选角色名列表。

        实现策略（简单轻量，不依赖 jieba 等分词库）：
          1. 提取消息中所有连续中文字符序列
          2. 对每个中文字符序列，用 2/3/4 字滑动窗口生成候选关键词
          3. 将候选关键词与 tags_index 的 key 做匹配（包含关系）
          4. 收集所有命中 tag 对应的 agent name，去重返回

        设计意图：
          中文角色标签通常为 2-4 字词组（如"量子物理""通俗科普""数学计算"），
          使用滑动窗口足以覆盖常见场景且无需额外依赖。
          "包含关系"匹配意味着用户说"量子"也能命中"量子物理"标签。

        Args:
            message: 用户消息文本

        Returns:
            List[str]: 匹配到的候选角色名列表（去重，保持首次命中顺序）
        """
        if not message or not self.tags_index:
            logger.debug(
                "RoleLoader.match_by_keywords：消息为空或标签索引未构建，返回空列表"
            )
            return []

        # ---- 提取所有连续中文字符序列 ----
        # 只关注中文内容，忽略英文/数字/标点
        chinese_sequences: List[str] = re.findall(r"[一-鿿]+", message)

        if not chinese_sequences:
            logger.debug(
                "RoleLoader.match_by_keywords：消息中未检测到中文字符"
            )
            return []

        # ---- 用 2/3/4 字滑动窗口生成候选关键词 ----
        keywords: List[str] = []
        keyword_set: set = set()

        for char_seq in chinese_sequences:
            seq_len = len(char_seq)
            # 滑动窗口大小：2、3、4 字
            for win_size in (2, 3, 4):
                if seq_len >= win_size:
                    for i in range(seq_len - win_size + 1):
                        kw = char_seq[i:i + win_size]
                        if kw not in keyword_set:
                            keywords.append(kw)
                            keyword_set.add(kw)

        if not keywords:
            logger.debug(
                "RoleLoader.match_by_keywords：中文字符序列过短（<2字），无法提取关键词"
            )
            return []

        logger.debug(
            "RoleLoader.match_by_keywords：从消息中提取到 %d 个候选关键词: %s",
            len(keywords),
            keywords[:20],  # 最多展示前20个
        )

        # ---- 用候选关键词匹配标签索引 ----
        # 匹配策略：关键词包含 tag 或 tag 包含关键词（双向包含，覆盖更全）
        matched_agents: List[str] = []
        seen: set = set()

        for kw in keywords:
            for tag, agent_names in self.tags_index.items():
                # 双向包含匹配：用户说"量子"能命中"量子物理"标签，
                # 用户说"量子物理计算"也能命中"量子物理"标签
                if kw in tag or tag in kw:
                    for name in agent_names:
                        if name not in seen:
                            matched_agents.append(name)
                            seen.add(name)

        logger.info(
            "RoleLoader.match_by_keywords：关键词匹配完成 —— "
            "候选角色数=%d，角色列表=%s",
            len(matched_agents),
            matched_agents if matched_agents else "（空）",
        )

        return matched_agents
