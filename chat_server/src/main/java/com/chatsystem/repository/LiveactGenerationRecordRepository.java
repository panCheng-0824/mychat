package com.chatsystem.repository;

import com.chatsystem.model.LiveactGenerationRecord;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Repository;

import java.sql.PreparedStatement;
import java.sql.Timestamp;
import java.util.List;
import java.util.Optional;

/**
 * LiveAct 生成记录持久层
 */
@Repository
public class LiveactGenerationRecordRepository {

    private static final Logger log = LoggerFactory.getLogger(LiveactGenerationRecordRepository.class);
    private final JdbcTemplate jdbc;

    public LiveactGenerationRecordRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    private static final RowMapper<LiveactGenerationRecord> ROW_MAPPER = (rs, _rowNum) -> {
        LiveactGenerationRecord r = new LiveactGenerationRecord();
        r.setId(rs.getLong("id"));
        r.setUsername(rs.getString("username"));
        r.setDhId(rs.getString("dh_id"));
        r.setTaskId(rs.getString("task_id"));
        r.setRecordName(rs.getString("record_name"));
        r.setAudioUrl(rs.getString("audio_url"));
        r.setImageUrl(rs.getString("image_url"));
        r.setM3u8Url(rs.getString("m3u8_url"));
        r.setTsUrls(rs.getString("ts_urls"));
        r.setMp4Url(rs.getString("mp4_url"));
        r.setDurationSec(rs.getDouble("duration_sec"));
        r.setChunkCount(rs.getInt("chunk_count"));
        r.setFps(rs.getInt("fps"));
        r.setCreatedAt(rs.getString("created_at"));
        r.setUpdatedAt(rs.getString("updated_at"));
        return r;
    };

    /** 插入记录，返回自增 ID */
    public LiveactGenerationRecord insert(LiveactGenerationRecord rec) {
        String now = java.time.LocalDateTime.now().toString();
        rec.setCreatedAt(now);
        rec.setUpdatedAt(now);

        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbc.update(conn -> {
            PreparedStatement ps = conn.prepareStatement(
                "INSERT INTO liveact_generation_records (username, dh_id, task_id, record_name, audio_url, image_url, m3u8_url, ts_urls, mp4_url, duration_sec, chunk_count, fps, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                new String[]{"id"}
            );
            ps.setString(1, rec.getUsername());
            ps.setString(2, rec.getDhId());
            ps.setString(3, rec.getTaskId());
            ps.setString(4, rec.getRecordName() != null ? rec.getRecordName() : "");
            ps.setString(5, rec.getAudioUrl());
            ps.setString(6, rec.getImageUrl());
            ps.setString(7, rec.getM3u8Url());
            ps.setString(8, rec.getTsUrls() != null ? rec.getTsUrls() : "[]");
            ps.setString(9, rec.getMp4Url());
            ps.setDouble(10, rec.getDurationSec() != null ? rec.getDurationSec() : 0);
            ps.setInt(11, rec.getChunkCount() != null ? rec.getChunkCount() : 0);
            ps.setInt(12, rec.getFps() != null ? rec.getFps() : 25);
            ps.setString(13, now);
            ps.setString(14, now);
            return ps;
        }, keyHolder);

        Number key = keyHolder.getKey();
        if (key != null) rec.setId(key.longValue());
        log.info("LiveAct 生成记录插入: id={}, dh_id={}, task_id={}", rec.getId(), rec.getDhId(), rec.getTaskId());
        return rec;
    }

    /** 某数字人的所有生成记录（按创建时间倒序） */
    public List<LiveactGenerationRecord> findByDhId(String dhId, String username) {
        return jdbc.query(
            "SELECT * FROM liveact_generation_records WHERE dh_id = ? AND username = ? ORDER BY created_at DESC",
            ROW_MAPPER, dhId, username
        );
    }

    /** 当前用户的所有生成记录 */
    public List<LiveactGenerationRecord> findByUsername(String username) {
        return jdbc.query(
            "SELECT * FROM liveact_generation_records WHERE username = ? ORDER BY created_at DESC",
            ROW_MAPPER, username
        );
    }

    /** 按 ID 查找 */
    public Optional<LiveactGenerationRecord> findById(Long id, String username) {
        List<LiveactGenerationRecord> list = jdbc.query(
            "SELECT * FROM liveact_generation_records WHERE id = ? AND username = ?",
            ROW_MAPPER, id, username
        );
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    /** 更新名称 */
    public void updateName(Long id, String recordName) {
        String now = java.time.LocalDateTime.now().toString();
        jdbc.update(
            "UPDATE liveact_generation_records SET record_name = ?, updated_at = ? WHERE id = ?",
            recordName, now, id
        );
    }

    /** 删除记录 */
    public int delete(Long id, String username) {
        int rows = jdbc.update(
            "DELETE FROM liveact_generation_records WHERE id = ? AND username = ?",
            id, username
        );
        log.info("LiveAct 生成记录删除: id={}, rows={}", id, rows);
        return rows;
    }
}
