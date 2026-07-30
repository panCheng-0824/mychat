-- ============================================================
-- mychat · PostgreSQL 建表脚本（schema.sql）
-- ============================================================
-- 来源：由 chat_server/src/main/resources/schema.sql（SQLite）迁移
-- 目标库：mychat（PostgreSQL 16+）
-- 执行：psql -U root -d mychat -f schema.sql
--       或：docker exec -i postgres psql -U root -d mychat < schema.sql
--
-- 设计约定：
--   1. 本文件只负责 DDL（建表 / 索引 / 注释），不含业务数据
--   2. 业务数据请使用同目录 data_sync.sql 同步
--   3. 类型尽量贴近原 SQLite，降低 Java JdbcTemplate 改造成本：
--        - 原 INTEGER PRIMARY KEY AUTOINCREMENT → BIGSERIAL
--        - 原 TEXT 时间戳 / JSON 字符串 → TEXT（暂不强制 timestamptz / jsonb）
--        - 原 0/1 开关字段 → INTEGER（非 BOOLEAN，兼容现有代码）
--   4. 所有语句可重复执行（IF NOT EXISTS / OR REPLACE 注释）
-- ============================================================

-- ------------------------------------------------------------
-- 表1: users · 用户账号表
-- ------------------------------------------------------------
-- 职责：登录账号、密码哈希、会话 token
-- 归属服务（规划）：auth-service
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    -- 主键，自增；对应 SQLite AUTOINCREMENT
    id              BIGSERIAL       PRIMARY KEY,
    -- 登录用户名，全局唯一
    username        TEXT            NOT NULL,
    -- 密码哈希（当前为应用层哈希字符串，非明文）
    password_hash   TEXT            NOT NULL,
    -- 登录后下发的访问 token；登出或重新登录时可更新 / 置空
    token           TEXT,
    -- 账号创建时间（字符串，格式与原 SQLite 一致，如 2026-07-01T12:00:00）
    created_at      TEXT            NOT NULL,
    CONSTRAINT uk_users_username UNIQUE (username)
);

COMMENT ON TABLE  users IS '用户账号表：登录鉴权与 token 存储';
COMMENT ON COLUMN users.id IS '主键，BIGSERIAL 自增';
COMMENT ON COLUMN users.username IS '登录用户名，全局唯一';
COMMENT ON COLUMN users.password_hash IS '密码哈希，禁止存明文';
COMMENT ON COLUMN users.token IS '当前有效访问 token，可为空';
COMMENT ON COLUMN users.created_at IS '创建时间（TEXT，兼容原 SQLite 字符串时间）';

-- ------------------------------------------------------------
-- 表2: user_profiles · 用户默认身份表
-- ------------------------------------------------------------
-- 职责：用户在全局场景下的默认展示名（非群内身份）
-- 归属服务（规划）：auth-service
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_profiles (
    id              BIGSERIAL       PRIMARY KEY,
    -- 业务会话 / 租户维度标识；当前实现里通常等于登录用户名
    session_id      TEXT            NOT NULL,
    -- 默认展示名（群外或未设置群内身份时使用）
    display_name    TEXT            NOT NULL DEFAULT '用户',
    created_at      TEXT            NOT NULL,
    CONSTRAINT uk_user_profiles_session UNIQUE (session_id)
);

COMMENT ON TABLE  user_profiles IS '用户默认身份：全局 display_name';
COMMENT ON COLUMN user_profiles.session_id IS '会话/用户维度 ID，通常为 username';
COMMENT ON COLUMN user_profiles.display_name IS '默认展示名，缺省为「用户」';
COMMENT ON COLUMN user_profiles.created_at IS '创建时间（TEXT）';

-- ------------------------------------------------------------
-- 表3: model_configs · 模型配置表
-- ------------------------------------------------------------
-- 职责：LLM / ASR / TTS 等模型连接信息（OpenAI 兼容协议）
-- 归属服务（规划）：config-service
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS model_configs (
    id                  BIGSERIAL   PRIMARY KEY,
    -- 所属用户/会话维度
    session_id          TEXT        NOT NULL,
    -- 配置显示名称
    name                TEXT        NOT NULL,
    -- 提供商标识，如 openai / dashscope / anthropic 等
    provider            TEXT        NOT NULL,
    -- 模型名，如 gpt-4o-mini、qwen-plus
    model               TEXT        NOT NULL,
    -- API Base URL（OpenAI 兼容）
    base_url            TEXT        NOT NULL,
    -- API Key（敏感字段，生产环境建议加密或托管到密钥服务）
    api_key             TEXT        NOT NULL,
    -- 模型类型：text | asr | tts 等
    model_type          TEXT        DEFAULT 'text',
    -- TTS 可选音色列表（JSON 或逗号分隔字符串，由业务解析）
    tts_speaker_options TEXT        DEFAULT '',
    -- 默认 TTS 音色
    tts_speaker         TEXT        DEFAULT '',
    -- TTS 工作模式：clone=语音克隆（Base），preset=预设音色（CustomVoice），默认 clone
    tts_mode            TEXT        DEFAULT 'clone',
    -- TTS 风格指令（preset 模式下传给 CustomVoice 的 instruct 参数）
    tts_instruct        TEXT        DEFAULT '',
    -- TTS 语言（preset 模式下传给 CustomVoice 的 language 参数；Auto=自动检测）
    tts_language        TEXT        DEFAULT 'Auto',
    -- 是否为该 session + model_type 下的默认配置：1=是，0=否
    is_default          INTEGER     DEFAULT 0,
    created_at          TEXT        NOT NULL
);

COMMENT ON TABLE  model_configs IS '模型配置：LLM/ASR/TTS 连接参数';
COMMENT ON COLUMN model_configs.session_id IS '所属用户/会话';
COMMENT ON COLUMN model_configs.provider IS '模型提供商标识';
COMMENT ON COLUMN model_configs.model IS '具体模型名';
COMMENT ON COLUMN model_configs.base_url IS 'OpenAI 兼容 Base URL';
COMMENT ON COLUMN model_configs.api_key IS 'API Key（敏感）';
COMMENT ON COLUMN model_configs.model_type IS '模型类型：text/asr/tts 等，默认 text';
COMMENT ON COLUMN model_configs.tts_speaker_options IS 'TTS 可选音色列表（业务侧解析）';
COMMENT ON COLUMN model_configs.tts_speaker IS '默认 TTS 音色';
COMMENT ON COLUMN model_configs.tts_mode IS 'TTS 工作模式：clone 语言克隆 / preset 预设音色，默认 clone';
COMMENT ON COLUMN model_configs.tts_instruct IS 'TTS 风格指令（preset 模式下的 instruct 参数）';
COMMENT ON COLUMN model_configs.tts_language IS 'TTS 语言（preset 模式下的 language 参数），默认 Auto';
COMMENT ON COLUMN model_configs.is_default IS '是否默认配置：1=是，0=否';

CREATE INDEX IF NOT EXISTS idx_model_configs_session
    ON model_configs (session_id);

-- ------------------------------------------------------------
-- 表3b: tts_voices · TTS 克隆音色（绑定到 model_configs）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS tts_voices (
    id                  BIGSERIAL   PRIMARY KEY,
    model_config_id     BIGINT      NOT NULL REFERENCES model_configs(id) ON DELETE CASCADE,
    -- 音色显示名（同模型下唯一，用作 Speaker 绑定值）
    name                TEXT        NOT NULL,
    -- MinIO 公开 URL
    ref_audio_url       TEXT        NOT NULL,
    -- 参考音频逐字稿（Base 克隆必填）
    ref_text            TEXT        NOT NULL DEFAULT '',
    created_at          TEXT        NOT NULL,
    UNIQUE (model_config_id, name)
);

COMMENT ON TABLE  tts_voices IS 'TTS 克隆音色：参考音频 + 文稿，绑定到 TTS 模型配置';
COMMENT ON COLUMN tts_voices.model_config_id IS '所属 TTS 模型配置 ID';
COMMENT ON COLUMN tts_voices.name IS '音色名称（Speaker 绑定值）';
COMMENT ON COLUMN tts_voices.ref_audio_url IS '参考音频 MinIO URL';
COMMENT ON COLUMN tts_voices.ref_text IS '参考音频逐字稿';

CREATE INDEX IF NOT EXISTS idx_tts_voices_model
    ON tts_voices (model_config_id);

-- ------------------------------------------------------------
-- 表4: agents · 角色定义表
-- ------------------------------------------------------------
-- 职责：AI/用户角色卡（人设、模型绑定、数字人绑定、语音配置）
-- 归属服务（规划）：chat-service（核心域，不建议拆出独立微服务）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agents (
    id                      BIGSERIAL   PRIMARY KEY,
    -- 所属用户/会话
    session_id              TEXT        NOT NULL,
    -- 角色名（群内 @ 与展示）
    name                    TEXT        NOT NULL,
    -- 系统提示词 / 人设指令
    system_prompt           TEXT        NOT NULL,
    -- 能力标签（逗号分隔或 JSON 字符串）
    tags                    TEXT,
    -- 头像 URL（常为 MinIO 公共地址）
    avatar                  TEXT        DEFAULT '',
    -- 昵称（展示用，可与 name 不同）
    nickname                TEXT        DEFAULT '',
    gender                  TEXT        DEFAULT '',
    birth_date              TEXT        DEFAULT '',
    hobbies                 TEXT        DEFAULT '',
    personality             TEXT        DEFAULT '',
    -- 角色类型：AI | USER 等
    char_type               TEXT        DEFAULT 'AI',
    -- 绑定的文本模型配置 ID → model_configs.id
    model_config_id         BIGINT,
    -- 绑定的 ASR 模型配置 ID → model_configs.id
    asr_model_config_id     BIGINT,
    -- 绑定的 TTS 模型配置 ID → model_configs.id
    tts_model_config_id     BIGINT,
    -- TTS 发音人（可覆盖 model_configs.tts_speaker）
    tts_speaker             TEXT        DEFAULT '',
    -- Live2D 模型资源名/路径（avatar_engine=live2d 时使用）
    live2d_model            TEXT        DEFAULT '',
    -- 形象引擎：live2d | liteavatar 等
    avatar_engine           TEXT        DEFAULT 'live2d',
    -- 绑定的数字人角色卡 ID → digital_humans.id（逻辑外键）
    digital_human_id        TEXT        DEFAULT '',
    -- 是否默认角色：1=是，0=否
    is_default              INTEGER     DEFAULT 0,
    -- 静默话术（角色选择不发言时可用，字符串/JSON）
    silence_phrases         TEXT        DEFAULT '',
    created_at              TEXT        NOT NULL
);

COMMENT ON TABLE  agents IS '角色定义：人设、模型与数字人绑定';
COMMENT ON COLUMN agents.session_id IS '所属用户/会话';
COMMENT ON COLUMN agents.name IS '角色名，用于展示与 @mention';
COMMENT ON COLUMN agents.system_prompt IS '系统提示词 / 人设';
COMMENT ON COLUMN agents.char_type IS '角色类型，默认 AI';
COMMENT ON COLUMN agents.model_config_id IS '文本模型配置 ID（逻辑关联 model_configs）';
COMMENT ON COLUMN agents.asr_model_config_id IS 'ASR 模型配置 ID';
COMMENT ON COLUMN agents.tts_model_config_id IS 'TTS 模型配置 ID';
COMMENT ON COLUMN agents.avatar_engine IS '形象引擎：live2d/liteavatar，默认 live2d';
COMMENT ON COLUMN agents.digital_human_id IS '数字人角色卡 ID（逻辑关联 digital_humans）';
COMMENT ON COLUMN agents.is_default IS '是否默认角色：1/0';

CREATE INDEX IF NOT EXISTS idx_agents_session
    ON agents (session_id);

-- ------------------------------------------------------------
-- 表5: groups · 群聊 / 私聊定义表
-- ------------------------------------------------------------
-- 职责：会话容器（群聊或多角色私聊）
-- 注意：表名 groups 在 SQL 中可用；业务业务键为 group_id（UUID/字符串）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS groups (
    id                      BIGSERIAL   PRIMARY KEY,
    -- 业务群 ID（对外 API 使用），全局唯一
    group_id                TEXT        NOT NULL,
    -- 创建者/所属用户会话
    session_id              TEXT        NOT NULL,
    -- 群名称
    name                    TEXT        NOT NULL,
    -- 话题 / 主题
    topic                   TEXT        NOT NULL,
    -- 场景描述（可选）
    scenario                TEXT,
    -- 会话类型：group=多角色群聊，private=一对一私聊
    -- （不再仅靠 topic='自由对话' 判断）
    chat_type               TEXT        NOT NULL DEFAULT 'group',
    -- 同轮最大并行回复角色数
    max_parallel_responders INTEGER     DEFAULT 3,
    -- 组装上下文时拉取的历史消息条数上限
    history_message_limit   INTEGER     DEFAULT 10,
    created_at              TEXT        NOT NULL,
    CONSTRAINT uk_groups_group_id UNIQUE (group_id)
);

COMMENT ON TABLE  groups IS '群聊/私聊定义：会话容器与调度参数';
COMMENT ON COLUMN groups.group_id IS '业务群 ID，API 路径使用，全局唯一';
COMMENT ON COLUMN groups.session_id IS '所属用户/创建者会话';
COMMENT ON COLUMN groups.chat_type IS 'group=群聊，private=私聊，默认 group';
COMMENT ON COLUMN groups.max_parallel_responders IS '同轮最大并行回复数，默认 3';
COMMENT ON COLUMN groups.history_message_limit IS '上下文历史消息条数上限，默认 10';

CREATE INDEX IF NOT EXISTS idx_groups_session
    ON groups (session_id);

-- ------------------------------------------------------------
-- 表6: group_members · 群成员关系表
-- ------------------------------------------------------------
-- 职责：群 ↔ 角色 多对多；is_host 标记主持人
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS group_members (
    id          BIGSERIAL   PRIMARY KEY,
    -- 业务群 ID → groups.group_id
    group_id    TEXT        NOT NULL,
    -- 角色 ID → agents.id
    agent_id    BIGINT      NOT NULL,
    -- 是否主持人：1=是，0=否
    is_host     INTEGER     DEFAULT 0
);

COMMENT ON TABLE  group_members IS '群成员：group_id ↔ agent_id';
COMMENT ON COLUMN group_members.group_id IS '业务群 ID（逻辑关联 groups.group_id）';
COMMENT ON COLUMN group_members.agent_id IS '角色 ID（逻辑关联 agents.id）';
COMMENT ON COLUMN group_members.is_host IS '是否主持人：1/0';

CREATE INDEX IF NOT EXISTS idx_group_members_group
    ON group_members (group_id);
CREATE INDEX IF NOT EXISTS idx_group_members_agent
    ON group_members (agent_id);

-- ------------------------------------------------------------
-- 表7: group_user_profiles · 群内用户身份表
-- ------------------------------------------------------------
-- 职责：同一用户在不同群可使用不同展示名
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS group_user_profiles (
    id              BIGSERIAL   PRIMARY KEY,
    group_id        TEXT        NOT NULL,
    session_id      TEXT        NOT NULL,
    display_name    TEXT        NOT NULL,
    created_at      TEXT        NOT NULL,
    CONSTRAINT uk_group_user_profiles UNIQUE (group_id, session_id)
);

COMMENT ON TABLE  group_user_profiles IS '群内用户身份：按群隔离的 display_name';
COMMENT ON COLUMN group_user_profiles.group_id IS '业务群 ID';
COMMENT ON COLUMN group_user_profiles.session_id IS '用户会话 ID';
COMMENT ON COLUMN group_user_profiles.display_name IS '该群内展示名';

-- ------------------------------------------------------------
-- 表8: group_personas · 群内人设面具表
-- ------------------------------------------------------------
-- 职责：用户在群内可切换的「扮演身份」；is_active=1 表示当前启用
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS group_personas (
    id              BIGSERIAL   PRIMARY KEY,
    group_id        TEXT        NOT NULL,
    session_id      TEXT        NOT NULL,
    -- 可选：关联到某个 agent 作为面具模板
    agent_id        BIGINT,
    avatar          TEXT        DEFAULT '',
    nickname        TEXT        DEFAULT '',
    personality     TEXT        DEFAULT '',
    -- 是否当前激活面具：1=激活，0=未激活（同群同用户通常仅一个为 1）
    is_active       INTEGER     DEFAULT 0,
    created_at      TEXT        NOT NULL,
    CONSTRAINT uk_group_personas UNIQUE (group_id, session_id, nickname)
);

COMMENT ON TABLE  group_personas IS '群内人设面具：可切换的扮演身份';
COMMENT ON COLUMN group_personas.agent_id IS '可选关联的角色模板 ID';
COMMENT ON COLUMN group_personas.is_active IS '是否当前激活面具：1/0';
COMMENT ON COLUMN group_personas.nickname IS '面具昵称；与 group_id+session_id 组合唯一';

CREATE INDEX IF NOT EXISTS idx_group_personas_group_session
    ON group_personas (group_id, session_id);

-- ------------------------------------------------------------
-- 表9: messages · 消息记录表
-- ------------------------------------------------------------
-- 职责：群聊/私聊持久化消息（用户消息 + AI 消息）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS messages (
    id                  BIGSERIAL   PRIMARY KEY,
    -- 所属用户/会话（多租户隔离）
    session_id          TEXT        NOT NULL,
    -- 业务群 ID
    group_id            TEXT        NOT NULL,
    -- 发送方类型：user | agent | system 等
    sender_type         TEXT        NOT NULL,
    -- 发送方显示名（用户名或角色名）
    sender_name         TEXT        NOT NULL,
    -- 消息正文
    content             TEXT        NOT NULL,
    -- @ 目标角色名（可空）
    mention_target      TEXT,
    -- 对话轮次序号
    round               INTEGER     NOT NULL,
    -- chat_agent 侧消息 ID，贯穿回答→总结→SSE（可空字符串）
    chat_message_id     TEXT        DEFAULT '',
    created_at          TEXT        NOT NULL
);

COMMENT ON TABLE  messages IS '消息记录：群聊/私聊持久化';
COMMENT ON COLUMN messages.session_id IS '所属用户/会话';
COMMENT ON COLUMN messages.group_id IS '业务群 ID';
COMMENT ON COLUMN messages.sender_type IS '发送方类型：user/agent/system 等';
COMMENT ON COLUMN messages.sender_name IS '发送方显示名';
COMMENT ON COLUMN messages.mention_target IS '@ 提及目标，可空';
COMMENT ON COLUMN messages.round IS '对话轮次';
COMMENT ON COLUMN messages.chat_message_id IS 'Agent 侧消息 ID，用于 L1 总结关联与续流';

CREATE INDEX IF NOT EXISTS idx_messages_group_time
    ON messages (group_id, created_at);
CREATE INDEX IF NOT EXISTS idx_messages_group_round
    ON messages (group_id, round);

-- ------------------------------------------------------------
-- 表10: summaries · 摘要表
-- ------------------------------------------------------------
-- 职责：Topic Guard / Reflect 产生的 L1/L2 等层级摘要
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS summaries (
    id                  BIGSERIAL   PRIMARY KEY,
    group_id            TEXT        NOT NULL,
    -- 摘要层级：1=L1 轮次笔记，2=L2 等（业务约定）
    level               INTEGER     NOT NULL,
    -- 摘要话题
    topic               TEXT        NOT NULL,
    -- 覆盖的轮次范围描述，如 "3-5"
    round_range         TEXT        NOT NULL,
    -- 摘要内容 JSON 字符串（结构由 SummaryService 约定）
    summary_json        TEXT        NOT NULL,
    -- 产生该摘要的角色名（可空）
    agent_name          TEXT        DEFAULT '',
    -- 关联的 chat_agent 消息 ID
    chat_message_id     TEXT        DEFAULT '',
    created_at          TEXT        NOT NULL
);

COMMENT ON TABLE  summaries IS '对话摘要：L1/L2 等层级笔记';
COMMENT ON COLUMN summaries.level IS '摘要层级，如 1=L1，2=L2';
COMMENT ON COLUMN summaries.round_range IS '覆盖轮次范围描述';
COMMENT ON COLUMN summaries.summary_json IS '摘要 JSON 字符串';
COMMENT ON COLUMN summaries.chat_message_id IS '关联 Agent 消息 ID';

CREATE INDEX IF NOT EXISTS idx_summaries_group_level
    ON summaries (group_id, level);
CREATE INDEX IF NOT EXISTS idx_summaries_chat_message
    ON summaries (group_id, chat_message_id);

-- ------------------------------------------------------------
-- 表11: memory_tenant_configs · Memory 租户配置表
-- ------------------------------------------------------------
-- 职责：Memory Agent Platform 租户级配置；chat_bot_agent 启动时拉取
-- 归属服务（规划）：config-service
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS memory_tenant_configs (
    id              BIGSERIAL   PRIMARY KEY,
    -- 租户 ID，全局唯一
    tenant_id       TEXT        NOT NULL,
    -- 租户显示名
    tenant_name     TEXT        NOT NULL DEFAULT '',
    -- 完整 JSON 配置：存储层 / LLM Task / Ingest / Search / Rerank / Expiry 等
    config_json     TEXT        NOT NULL DEFAULT '{}',
    -- 状态：active | disabled 等
    status          TEXT        NOT NULL DEFAULT 'active',
    created_at      TEXT        NOT NULL DEFAULT to_char(NOW(), 'YYYY-MM-DD HH24:MI:SS'),
    updated_at      TEXT        NOT NULL DEFAULT to_char(NOW(), 'YYYY-MM-DD HH24:MI:SS'),
    CONSTRAINT uk_memory_tenant_id UNIQUE (tenant_id)
);

COMMENT ON TABLE  memory_tenant_configs IS 'Memory 租户配置，供 chat_bot_agent 拉取';
COMMENT ON COLUMN memory_tenant_configs.tenant_id IS '租户 ID，唯一';
COMMENT ON COLUMN memory_tenant_configs.config_json IS '完整租户 JSON 配置（TEXT 存储）';
COMMENT ON COLUMN memory_tenant_configs.status IS '租户状态，默认 active';

CREATE INDEX IF NOT EXISTS idx_memory_tenant_status
    ON memory_tenant_configs (status);

-- ------------------------------------------------------------
-- 表12: scrape_tasks · 网页抓取任务表
-- ------------------------------------------------------------
-- 职责：Scrapling 任务配置，按登录用户隔离
-- 归属服务（规划）：scrape-service
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS scrape_tasks (
    -- 业务主键（应用生成的 UUID/字符串，非自增）
    id              TEXT        PRIMARY KEY,
    -- 所属登录用户名
    username        TEXT        NOT NULL,
    -- 任务显示名
    name            TEXT        NOT NULL,
    -- 前端 Tab / 任务分类标识
    tab             TEXT        NOT NULL,
    -- 完整任务配置 JSON：URL、模式、选择器、storage_state 等
    config_json     TEXT        NOT NULL,
    created_at      TEXT        NOT NULL,
    updated_at      TEXT        NOT NULL
);

COMMENT ON TABLE  scrape_tasks IS '网页抓取任务，按 username 隔离';
COMMENT ON COLUMN scrape_tasks.id IS '任务业务主键（TEXT）';
COMMENT ON COLUMN scrape_tasks.username IS '所属用户';
COMMENT ON COLUMN scrape_tasks.tab IS '前端分类 Tab';
COMMENT ON COLUMN scrape_tasks.config_json IS '任务完整 JSON 配置';

CREATE INDEX IF NOT EXISTS idx_scrape_tasks_user
    ON scrape_tasks (username, updated_at DESC);

-- ------------------------------------------------------------
-- 表13: scrape_login_profiles · 站点登录配置表
-- ------------------------------------------------------------
-- 职责：站点登录态 / storage_state 等，按用户隔离
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS scrape_login_profiles (
    id                      TEXT        PRIMARY KEY,
    username                TEXT        NOT NULL,
    -- 站点名称，如 xhs / 自定义站
    site_name               TEXT        NOT NULL,
    -- 登录页 URL
    login_url               TEXT        NOT NULL,
    -- 登录配置 JSON（含 storage_state、保活参数等）
    config_json             TEXT        NOT NULL,
    -- 登录态最近更新时间（epoch 毫秒或业务约定整数）
    auth_updated_at         BIGINT      NOT NULL DEFAULT 0,
    -- 建议刷新间隔（小时），默认 168=7 天
    refresh_interval_hours  INTEGER     NOT NULL DEFAULT 168,
    created_at              TEXT        NOT NULL,
    updated_at              TEXT        NOT NULL
);

COMMENT ON TABLE  scrape_login_profiles IS '站点登录配置 / 登录态，按用户隔离';
COMMENT ON COLUMN scrape_login_profiles.site_name IS '站点名称';
COMMENT ON COLUMN scrape_login_profiles.login_url IS '登录页 URL';
COMMENT ON COLUMN scrape_login_profiles.config_json IS '登录配置 JSON（含 storage_state）';
COMMENT ON COLUMN scrape_login_profiles.auth_updated_at IS '登录态更新时间戳（整数，默认 0）';
COMMENT ON COLUMN scrape_login_profiles.refresh_interval_hours IS '刷新间隔小时，默认 168';

CREATE INDEX IF NOT EXISTS idx_scrape_login_profiles_user
    ON scrape_login_profiles (username, updated_at DESC);

-- ------------------------------------------------------------
-- 表14: digital_humans · 数字人角色卡表
-- ------------------------------------------------------------
-- 职责：LiteAvatar 等数字人元数据、上下线状态、资源下载状态
-- 归属服务（规划）：digital-human-service
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS digital_humans (
    -- 业务主键（应用生成）
    id                  TEXT        PRIMARY KEY,
    -- 所属用户
    username            TEXT        NOT NULL,
    -- 用户内唯一编码（短码）
    code                TEXT        NOT NULL,
    -- 显示名
    name                TEXT        NOT NULL,
    description         TEXT        DEFAULT '',
    -- 预览图 URL
    preview_url         TEXT        DEFAULT '',
    -- 标签字符串
    tags                TEXT        DEFAULT '',

    -- 渲染引擎，默认 liteavatar
    engine              TEXT        NOT NULL DEFAULT 'liteavatar',
    -- 形象资源名（与 OpenAvatarChat / ModelScope 仓库对应）
    avatar_name         TEXT        NOT NULL,
    -- 资源提供方，默认 modelscope
    provider            TEXT        NOT NULL DEFAULT 'modelscope',
    -- 提供方仓库路径
    provider_repo       TEXT        DEFAULT 'HumanAIGC-Engineering/LiteAvatarGallery',

    -- 渲染参数
    fps                 INTEGER     NOT NULL DEFAULT 25,
    -- 是否使用 GPU：1/0
    use_gpu             INTEGER     NOT NULL DEFAULT 0,
    enable_fast_mode    INTEGER     NOT NULL DEFAULT 0,
    debug               INTEGER     NOT NULL DEFAULT 0,
    -- 音频采样率（Hz），默认 24000
    sample_rate         INTEGER     NOT NULL DEFAULT 24000,

    -- 是否自动下载资源：1/0
    auto_download       INTEGER     NOT NULL DEFAULT 1,
    -- 是否内存缓存：1/0
    cache_in_memory     INTEGER     NOT NULL DEFAULT 0,
    -- 是否已上线到 OAC：1/0
    online              INTEGER     NOT NULL DEFAULT 0,
    -- 是否启用：1/0
    enabled             INTEGER     NOT NULL DEFAULT 1,

    -- 可选绑定的角色 ID → agents.id
    agent_id            BIGINT,
    is_default          INTEGER     NOT NULL DEFAULT 0,
    sort_order          INTEGER     NOT NULL DEFAULT 0,

    -- 本地资源状态：missing | ready | downloading | error 等
    resource_status     TEXT        NOT NULL DEFAULT 'missing',
    -- 缓存状态：none | cached 等
    cache_status        TEXT        NOT NULL DEFAULT 'none',
    last_error          TEXT        DEFAULT '',

    created_at          TEXT        NOT NULL,
    updated_at          TEXT        NOT NULL,
    last_online_at      TEXT        DEFAULT '',
    last_used_at        TEXT        DEFAULT '',

    CONSTRAINT uk_digital_humans_user_code UNIQUE (username, code)
);

COMMENT ON TABLE  digital_humans IS '数字人角色卡：LiteAvatar 元数据与上下线状态';
COMMENT ON COLUMN digital_humans.code IS '用户内唯一短码';
COMMENT ON COLUMN digital_humans.engine IS '渲染引擎，默认 liteavatar';
COMMENT ON COLUMN digital_humans.avatar_name IS '形象资源名';
COMMENT ON COLUMN digital_humans.provider IS '资源提供方，默认 modelscope';
COMMENT ON COLUMN digital_humans.online IS '是否已在 OpenAvatarChat 上线：1/0';
COMMENT ON COLUMN digital_humans.resource_status IS '资源状态：missing/ready/downloading/error 等';
COMMENT ON COLUMN digital_humans.agent_id IS '可选绑定角色 ID（逻辑关联 agents）';

CREATE INDEX IF NOT EXISTS idx_digital_humans_user
    ON digital_humans (username, enabled, online);

-- ------------------------------------------------------------
-- 表15: liveact_generation_records · LiveAct 生成记录（存 MinIO）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS liveact_generation_records (
    id              BIGSERIAL PRIMARY KEY,
    username        TEXT        NOT NULL,
    dh_id           TEXT        NOT NULL,
    task_id         TEXT        NOT NULL,
    record_name     TEXT        NOT NULL DEFAULT '',
    audio_url       TEXT        DEFAULT '',
    image_url       TEXT        DEFAULT '',
    m3u8_url        TEXT        NOT NULL,
    ts_urls         TEXT        NOT NULL DEFAULT '[]',
    mp4_url         TEXT        DEFAULT '',
    duration_sec    REAL        DEFAULT 0,
    chunk_count     INTEGER     DEFAULT 0,
    fps             INTEGER     DEFAULT 25,
    created_at      TEXT        NOT NULL,
    updated_at      TEXT        NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lagr_dh ON liveact_generation_records (dh_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_lagr_user ON liveact_generation_records (username);

COMMENT ON TABLE liveact_generation_records IS 'LiveAct 生成记录：每次 GPU 生成完成后上传 MinIO 并保存记录';
COMMENT ON COLUMN liveact_generation_records.dh_id IS '关联的数字人 ID';
COMMENT ON COLUMN liveact_generation_records.ts_urls IS 'JSON 数组：所有 .ts 分片文件在 MinIO 上的地址';
COMMENT ON COLUMN liveact_generation_records.m3u8_url IS 'HLS m3u8 播放列表在 MinIO 上的地址';
COMMENT ON COLUMN liveact_generation_records.mp4_url IS '合并后的完整 mp4 地址（磁盘生成后上传 MinIO）';

-- ============================================================
-- 完成
-- ============================================================
-- 下一步：执行 data_sync.sql 导入从 SQLite 导出的业务数据
-- ============================================================

-- ------------------------------------------------------------
-- 表15: theme_musics · 主题背景音乐（已废弃，由 user_musics 替代）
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
    id              SERIAL  PRIMARY KEY,
    username        TEXT    NOT NULL,
    music_name      TEXT    NOT NULL,
    artist          TEXT    NOT NULL DEFAULT '',
    music_url       TEXT    NOT NULL,
    lyrics          TEXT    NOT NULL DEFAULT '',
    cover_url       TEXT    NOT NULL DEFAULT '',
    source_uid      TEXT    NOT NULL DEFAULT '',
    is_background   BOOLEAN NOT NULL DEFAULT false,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    play_mode       TEXT    NOT NULL DEFAULT 'list',
    created_at      TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_user_musics_user ON user_musics(username, sort_order);
