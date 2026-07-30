package com.chatsystem.repository;

import com.chatsystem.model.TtsVoice;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Repository;

import java.sql.PreparedStatement;
import java.util.List;
import java.util.Optional;

/**
 * TTS 克隆音色数据访问
 */
@Repository
public class TtsVoiceRepository {

    private static final Logger log = LoggerFactory.getLogger(TtsVoiceRepository.class);
    private final JdbcTemplate jdbcTemplate;

    public TtsVoiceRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    private static final RowMapper<TtsVoice> ROW_MAPPER = (rs, rowNum) -> {
        TtsVoice v = new TtsVoice();
        v.setId(rs.getLong("id"));
        v.setModelConfigId(rs.getLong("model_config_id"));
        v.setName(rs.getString("name"));
        v.setRefAudioUrl(rs.getString("ref_audio_url"));
        v.setRefText(rs.getString("ref_text"));
        v.setCreatedAt(rs.getString("created_at"));
        return v;
    };

    public List<TtsVoice> findByModelConfigId(Long modelConfigId) {
        return jdbcTemplate.query(
                "SELECT * FROM tts_voices WHERE model_config_id = ? ORDER BY id ASC",
                ROW_MAPPER, modelConfigId);
    }

    public Optional<TtsVoice> findById(Long id) {
        List<TtsVoice> list = jdbcTemplate.query(
                "SELECT * FROM tts_voices WHERE id = ?", ROW_MAPPER, id);
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    public Optional<TtsVoice> findByModelConfigIdAndName(Long modelConfigId, String name) {
        List<TtsVoice> list = jdbcTemplate.query(
                "SELECT * FROM tts_voices WHERE model_config_id = ? AND name = ?",
                ROW_MAPPER, modelConfigId, name);
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    public int insert(TtsVoice voice) {
        String sql = "INSERT INTO tts_voices (model_config_id, name, ref_audio_url, ref_text, created_at) "
                + "VALUES (?, ?, ?, ?, ?)";
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(connection -> {
            PreparedStatement ps = connection.prepareStatement(sql, new String[]{"id"});
            ps.setLong(1, voice.getModelConfigId());
            ps.setString(2, voice.getName());
            ps.setString(3, voice.getRefAudioUrl());
            ps.setString(4, voice.getRefText() != null ? voice.getRefText() : "");
            ps.setString(5, voice.getCreatedAt());
            return ps;
        }, keyHolder);
        if (keyHolder.getKey() != null) {
            voice.setId(keyHolder.getKey().longValue());
        }
        log.debug("TTS 音色插入: id={}, name={}", voice.getId(), voice.getName());
        return 1;
    }

    public int update(TtsVoice voice) {
        return jdbcTemplate.update(
                "UPDATE tts_voices SET name=?, ref_audio_url=?, ref_text=? WHERE id=? AND model_config_id=?",
                voice.getName(),
                voice.getRefAudioUrl(),
                voice.getRefText() != null ? voice.getRefText() : "",
                voice.getId(),
                voice.getModelConfigId());
    }

    public int delete(Long id, Long modelConfigId) {
        return jdbcTemplate.update(
                "DELETE FROM tts_voices WHERE id=? AND model_config_id=?", id, modelConfigId);
    }
}
