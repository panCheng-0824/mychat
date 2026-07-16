-- ============================================================
-- migration.sql · 增量数据库迁移脚本
-- ============================================================
-- 仅追加「新表」或「旧库确实缺少的列」。
-- 已并入 schema.sql 的历史 ALTER 勿重复写，否则会 duplicate column（虽可忽略但日志嘈杂）。
-- ============================================================

-- 抓取任务表（按登录用户隔离）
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

-- 站点登录配置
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

-- 数字人角色卡（按用户隔离）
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

    UNIQUE(username, code),
    UNIQUE(username, avatar_name)
);
CREATE INDEX IF NOT EXISTS idx_digital_humans_user ON digital_humans(username, enabled, online);

-- avatar_engine / digital_human_id / chat_type 已并入 schema.sql
-- 旧库缺列 / 自由对话→private：由 SqliteColumnMigrationRunner 幂等处理，勿在此 ALTER/UPDATE

SELECT 1;
