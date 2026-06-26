-- ============================================================
-- migration.sql · 增量数据库迁移脚本
-- ============================================================
-- 未来新增字段时在此追加 ALTER TABLE 语句。
-- ============================================================

-- FP11：messages 表加 chat_message_id（chat_agent 生成的消息唯一 ID）
ALTER TABLE messages ADD COLUMN chat_message_id TEXT DEFAULT '';

-- FP11：summaries 表加 chat_message_id（总结绑定到 chat_agent 消息 ID）
ALTER TABLE summaries ADD COLUMN chat_message_id TEXT DEFAULT '';

SELECT 1;
