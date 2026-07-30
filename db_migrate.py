#!/usr/bin/env python3
"""LiveAct 生成记录表迁移 —— 可重复执行（IF NOT EXISTS）"""

import os
import psycopg2

HOST = os.getenv("POSTGRES_HOST", "localhost")
PORT = os.getenv("POSTGRES_PORT", "5432")
DB   = os.getenv("POSTGRES_DB",   "mychat")
USER = os.getenv("POSTGRES_USER", "root")
PASS = os.getenv("POSTGRES_PASSWORD", "pc0824tq")

SQL = """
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

CREATE INDEX IF NOT EXISTS idx_lagr_dh
    ON liveact_generation_records (dh_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_lagr_user
    ON liveact_generation_records (username);
"""

if __name__ == "__main__":
    try:
        conn = psycopg2.connect(host=HOST, port=PORT, dbname=DB, user=USER, password=PASS)
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute(SQL)
        cur.close()
        conn.close()
        print(f"✅ 数据库迁移完成: {HOST}:{PORT}/{DB} -> liveact_generation_records")
    except Exception as e:
        print(f"❌ 迁移失败: {e}")
        print(f"   连接信息: host={HOST}, port={PORT}, db={DB}, user={USER}")
        exit(1)
