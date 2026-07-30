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
    asr_model_config_id INTEGER,
    tts_model_config_id INTEGER,
    tts_speaker         TEXT    DEFAULT '',
    live2d_model      TEXT    DEFAULT '',
    avatar_engine     TEXT    DEFAULT 'live2d',
    digital_human_id  TEXT    DEFAULT '',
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
    -- chat_type: group=多角色群聊, private=一对一私聊（不再仅靠 topic=自由对话 判断）
    chat_type       TEXT    NOT NULL DEFAULT 'group',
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
    tts_speaker_options TEXT DEFAULT '',
    tts_speaker         TEXT DEFAULT '',
    tts_mode            TEXT DEFAULT 'clone',
    tts_instruct        TEXT DEFAULT '',
    tts_language        TEXT DEFAULT 'Auto',
    is_default      INTEGER DEFAULT 0,
    created_at      TEXT    NOT NULL
);

-- ------------------------------------------------------------
-- 表6b: tts_voices · TTS 克隆音色
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS tts_voices (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    model_config_id     INTEGER NOT NULL,
    name                TEXT    NOT NULL,
    ref_audio_url       TEXT    NOT NULL,
    ref_text            TEXT    NOT NULL DEFAULT '',
    created_at          TEXT    NOT NULL,
    UNIQUE (model_config_id, name)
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

-- ------------------------------------------------------------
-- 表12: scrape_tasks · 网页抓取任务（按用户隔离）
-- ------------------------------------------------------------
-- config_json 存储完整任务配置（含 URL、模式、选择器、storage_state 等）
CREATE TABLE IF NOT EXISTS scrape_tasks (
    id              TEXT    NOT NULL PRIMARY KEY,
    username        TEXT    NOT NULL,
    name            TEXT    NOT NULL,
    tab             TEXT    NOT NULL,
    config_json     TEXT    NOT NULL,
    created_at      TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_scrape_tasks_user ON scrape_tasks(username, updated_at DESC);

-- ------------------------------------------------------------
-- 表13: scrape_login_profiles · 站点登录配置（按用户隔离）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS scrape_login_profiles (
    id                      TEXT    NOT NULL PRIMARY KEY,
    username                TEXT    NOT NULL,
    site_name               TEXT    NOT NULL,
    login_url               TEXT    NOT NULL,
    config_json             TEXT    NOT NULL,
    auth_updated_at         INTEGER NOT NULL DEFAULT 0,
    refresh_interval_hours  INTEGER NOT NULL DEFAULT 168,
    created_at              TEXT    NOT NULL,
    updated_at              TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_scrape_login_profiles_user ON scrape_login_profiles(username, updated_at DESC);

-- ------------------------------------------------------------
-- 表14: digital_humans · 数字人角色卡（按用户隔离）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS digital_humans (
    id                  TEXT    NOT NULL PRIMARY KEY,
    username            TEXT    NOT NULL,
    code                TEXT    NOT NULL,
    name                TEXT    NOT NULL,
    description         TEXT    DEFAULT '',
    preview_url         TEXT    DEFAULT '',
    tags                TEXT    DEFAULT '',

    engine              TEXT    NOT NULL DEFAULT 'liteavatar',
    avatar_name         TEXT    NOT NULL,
    provider            TEXT    NOT NULL DEFAULT 'modelscope',
    provider_repo       TEXT    DEFAULT 'HumanAIGC-Engineering/LiteAvatarGallery',

    fps                 INTEGER NOT NULL DEFAULT 25,
    use_gpu             INTEGER NOT NULL DEFAULT 0,
    enable_fast_mode    INTEGER NOT NULL DEFAULT 0,
    debug               INTEGER NOT NULL DEFAULT 0,
    sample_rate         INTEGER NOT NULL DEFAULT 24000,

    auto_download       INTEGER NOT NULL DEFAULT 1,
    cache_in_memory     INTEGER NOT NULL DEFAULT 0,
    online              INTEGER NOT NULL DEFAULT 0,
    enabled             INTEGER NOT NULL DEFAULT 1,

    agent_id            INTEGER,
    is_default          INTEGER NOT NULL DEFAULT 0,
    sort_order          INTEGER NOT NULL DEFAULT 0,

    resource_status     TEXT    NOT NULL DEFAULT 'missing',
    cache_status        TEXT    NOT NULL DEFAULT 'none',
    last_error          TEXT    DEFAULT '',

    created_at          TEXT    NOT NULL,
    updated_at          TEXT    NOT NULL,
    last_online_at      TEXT    DEFAULT '',
    last_used_at        TEXT    DEFAULT '',

    UNIQUE(username, code)
);

CREATE INDEX IF NOT EXISTS idx_digital_humans_user ON digital_humans(username, enabled, online);

-- ------------------------------------------------------------
-- 表15: liveact_generation_records · LiveAct 生成记录（存 MinIO）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS liveact_generation_records (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    username        TEXT    NOT NULL,
    dh_id           TEXT    NOT NULL,
    task_id         TEXT    NOT NULL,
    record_name     TEXT    NOT NULL DEFAULT '',
    audio_url       TEXT    DEFAULT '',
    image_url       TEXT    DEFAULT '',
    m3u8_url        TEXT    NOT NULL,
    ts_urls         TEXT    NOT NULL DEFAULT '[]',
    mp4_url         TEXT    DEFAULT '',
    duration_sec    REAL    DEFAULT 0,
    chunk_count     INTEGER DEFAULT 0,
    fps             INTEGER DEFAULT 25,
    created_at      TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lagr_dh ON liveact_generation_records(dh_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_lagr_user ON liveact_generation_records(username);

-- ------------------------------------------------------------
-- 表16: theme_musics · 主题背景音乐（已废弃，由 user_musics 替代）
-- ------------------------------------------------------------
-- CREATE TABLE IF NOT EXISTS theme_musics (
--     username        TEXT    NOT NULL,
--     theme_name      TEXT    NOT NULL,
--     music_name      TEXT    NOT NULL,
--     music_url       TEXT    NOT NULL,
--     created_at      TEXT    NOT NULL,
--     updated_at      TEXT    NOT NULL,
--     PRIMARY KEY (username, theme_name)
-- );

-- ------------------------------------------------------------
-- 表16: user_musics · 用户音乐库（独立于主题）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_musics (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    username        TEXT    NOT NULL,
    music_name      TEXT    NOT NULL,
    artist          TEXT    NOT NULL DEFAULT '',
    music_url       TEXT    NOT NULL,
    lyrics          TEXT    NOT NULL DEFAULT '',
    cover_url       TEXT    NOT NULL DEFAULT '',
    source_uid      TEXT    NOT NULL DEFAULT '',
    is_background   INTEGER NOT NULL DEFAULT 0,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    play_mode       TEXT    NOT NULL DEFAULT 'list',
    created_at      TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_user_musics_user ON user_musics(username, sort_order);
