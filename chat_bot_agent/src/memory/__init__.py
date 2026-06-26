"""
Memory Agent Platform 记忆模块

提供长期记忆的存储、检索与管理能力，连接四种后端存储：
  - Neo4j：图数据库，存储记忆间的关系图谱
  - Milvus：向量数据库，语义相似度检索
  - Redis：键值缓存，热数据快速访问
  - SQLite FTS5：全文倒排索引，关键词检索（GrepRAG）
"""
