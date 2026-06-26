-- ============================================================
-- chat_server 数据库建表脚本（schema.sql）
-- ============================================================
-- 数据库：SQLite（单文件，Docker 下挂载到 /data/chat_server.db）
-- 执行时机：Spring Boot 启动时由 DataSourceInitializer 自动执行
-- 设计说明：所有建表语句使用 IF NOT EXISTS，重复执行安全
-- 本文件反映数据库完整当前结构，新字段直接加入 CREATE TABLE
-- ============================================================

-- ------------------------------------------------------------
-- 表1: messages · 消息记录表
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT    NOT NULL,
    group_id        TEXT    NOT NULL,
    sender_type     TEXT    NOT NULL,
    sender_name     TEXT    NOT NULL,
    content         TEXT    NOT NULL,
    mention_target  TEXT,
    round           INTEGER NOT NULL,
    chat_message_id TEXT    DEFAULT '',
    created_at      TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_group_time ON messages(group_id, created_at);
CREATE INDEX IF NOT EXISTS idx_messages_group_round ON messages(group_id, round);

-- ------------------------------------------------------------
-- 表2: agents · 角色定义表
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agents (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT    NOT NULL,
    name            TEXT    NOT NULL,
    system_prompt   TEXT    NOT NULL,
    tags            TEXT,
    avatar          TEXT    DEFAULT '',
    nickname        TEXT    DEFAULT '',
    gender          TEXT    DEFAULT '',
    birth_date      TEXT    DEFAULT '',
    hobbies         TEXT    DEFAULT '',
    personality     TEXT    DEFAULT '',
    char_type       TEXT    DEFAULT 'AI',
    model_config_id INTEGER,
    is_default      INTEGER DEFAULT 0,
    silence_phrases TEXT    DEFAULT '',
    created_at      TEXT    NOT NULL
);

-- ------------------------------------------------------------
-- 表3: groups · 群聊定义表
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS groups (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id        TEXT    NOT NULL UNIQUE,
    session_id      TEXT    NOT NULL,
    name            TEXT    NOT NULL,
    topic           TEXT    NOT NULL,
    scenario        TEXT,
    max_parallel_responders INTEGER DEFAULT 3,
    history_message_limit   INTEGER DEFAULT 10,
    created_at      TEXT    NOT NULL
);

-- ------------------------------------------------------------
-- 表4: group_members · 群聊成员关系表
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS group_members (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id        TEXT    NOT NULL,
    agent_id        INTEGER NOT NULL,
    is_host         INTEGER DEFAULT 0
);

-- ------------------------------------------------------------
-- 表5: summaries · 摘要表
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS summaries (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id        TEXT    NOT NULL,
    level           INTEGER NOT NULL,
    topic           TEXT    NOT NULL,
    round_range     TEXT    NOT NULL,
    summary_json    TEXT    NOT NULL,
    agent_name      TEXT    DEFAULT '',
    chat_message_id TEXT    DEFAULT '',
    created_at      TEXT    NOT NULL
);

-- ------------------------------------------------------------
-- 表6: model_configs · 模型配置表
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS model_configs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT    NOT NULL,
    name            TEXT    NOT NULL,
    provider        TEXT    NOT NULL,
    model           TEXT    NOT NULL,
    base_url        TEXT    NOT NULL,
    api_key         TEXT    NOT NULL,
    model_type      TEXT    DEFAULT 'text',
    is_default      INTEGER DEFAULT 0,
    created_at      TEXT    NOT NULL
);

-- ------------------------------------------------------------
-- 表7: user_profiles · 用户默认身份表
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_profiles (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT    NOT NULL UNIQUE,
    display_name    TEXT    NOT NULL DEFAULT '用户',
    created_at      TEXT    NOT NULL
);

-- ------------------------------------------------------------
-- 表8: group_user_profiles · 群内用户身份表
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS group_user_profiles (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id        TEXT    NOT NULL,
    session_id      TEXT    NOT NULL,
    display_name    TEXT    NOT NULL,
    created_at      TEXT    NOT NULL,
    UNIQUE(group_id, session_id)
);

-- ------------------------------------------------------------
-- 表9: group_personas · 群内人设面具表
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS group_personas (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id        TEXT    NOT NULL,
    session_id      TEXT    NOT NULL,
    agent_id        INTEGER,
    avatar          TEXT    DEFAULT '',
    nickname        TEXT    DEFAULT '',
    personality     TEXT    DEFAULT '',
    is_active       INTEGER DEFAULT 0,
    created_at      TEXT    NOT NULL,
    UNIQUE(group_id, session_id, nickname)
);

-- ------------------------------------------------------------
-- 表10: users · 用户账号表
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    username        TEXT    NOT NULL UNIQUE,
    password_hash   TEXT    NOT NULL,
    token           TEXT,
    created_at      TEXT    NOT NULL
);

-- ------------------------------------------------------------
-- 表11: memory_tenant_configs · Memory 租户配置表
-- ------------------------------------------------------------
-- 存储 Memory Agent Platform 的租户级配置，chat_bot_agent 启动时拉取。
-- config_json 列以 TEXT 存储完整 JSON 配置（存储层/LLM Task/Ingest/Search/Rerank/Expiry 等）。
CREATE TABLE IF NOT EXISTS memory_tenant_configs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id       TEXT    NOT NULL UNIQUE,
    tenant_name     TEXT    NOT NULL DEFAULT '',
    config_json     TEXT    NOT NULL DEFAULT '{}',
    status          TEXT    NOT NULL DEFAULT 'active',
    created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_memory_tenant_status ON memory_tenant_configs(status);
