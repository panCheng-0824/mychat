package com.chatsystem.repository;

import com.chatsystem.model.UserMusic;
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
 * 用户音乐数据访问
 */
@Repository
public class UserMusicRepository {

    private static final Logger log = LoggerFactory.getLogger(UserMusicRepository.class);
    private final JdbcTemplate jdbcTemplate;

    public UserMusicRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    private static final RowMapper<UserMusic> ROW_MAPPER = (rs, rowNum) -> {
        UserMusic m = new UserMusic();
        m.setId(rs.getLong("id"));
        m.setUsername(rs.getString("username"));
        m.setMusicName(rs.getString("music_name"));
        m.setArtist(rs.getString("artist"));
        m.setMusicUrl(rs.getString("music_url"));
        m.setCoverUrl(rs.getString("cover_url"));
        m.setSourceUid(rs.getString("source_uid"));
        m.setLyrics(rs.getString("lyrics"));
        m.setBackground(rs.getBoolean("is_background"));
        m.setSortOrder(rs.getInt("sort_order"));
        m.setPlayMode(rs.getString("play_mode"));
        m.setCreatedAt(rs.getString("created_at"));
        m.setUpdatedAt(rs.getString("updated_at"));
        return m;
    };

    /** 列出用户所有音乐，按排序字段排列 */
    public List<UserMusic> findByUsername(String username) {
        return jdbcTemplate.query(
                "SELECT * FROM user_musics WHERE username = ? ORDER BY is_background DESC, sort_order, id",
                ROW_MAPPER, username);
    }

    /** 按 ID 查找 */
    public Optional<UserMusic> findById(Long id) {
        List<UserMusic> list = jdbcTemplate.query(
                "SELECT * FROM user_musics WHERE id = ?",
                ROW_MAPPER, id);
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    /** 按用户 + ID 查找（安全校验） */
    public Optional<UserMusic> findByUsernameAndId(String username, Long id) {
        List<UserMusic> list = jdbcTemplate.query(
                "SELECT * FROM user_musics WHERE username = ? AND id = ?",
                ROW_MAPPER, username, id);
        return list.isEmpty() ? Optional.empty() : Optional.of(list.get(0));
    }

    /** 创建音乐记录 */
    public UserMusic insert(UserMusic music) {
        String now = java.time.LocalDateTime.now().toString();
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(conn -> {
            PreparedStatement ps = conn.prepareStatement(
                    "INSERT INTO user_musics (username, music_name, artist, music_url, lyrics, cover_url, source_uid, is_background, sort_order, play_mode, created_at, updated_at) "
                            + "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    new String[] { "id" });
            ps.setString(1, music.getUsername());
            ps.setString(2, music.getMusicName());
            ps.setString(3, music.getArtist());
            ps.setString(4, music.getMusicUrl());
            ps.setString(5, music.getLyrics());
            ps.setString(6, music.getCoverUrl() != null ? music.getCoverUrl() : "");
            ps.setString(7, music.getSourceUid() != null ? music.getSourceUid() : "");
            ps.setBoolean(8, music.isBackground());
            ps.setInt(9, music.getSortOrder());
            ps.setString(10, music.getPlayMode());
            ps.setString(11, now);
            ps.setString(12, now);
            return ps;
        }, keyHolder);

        Number key = keyHolder.getKey();
        if (key != null) {
            music.setId(key.longValue());
        }
        music.setCreatedAt(now);
        music.setUpdatedAt(now);
        log.debug("用户音乐插入: user={}, name={}, id={}", music.getUsername(), music.getMusicName(), music.getId());
        return music;
    }

    /** 更新音乐（名称、艺人、歌词、URL） */
    public int update(UserMusic music) {
        String now = java.time.LocalDateTime.now().toString();
        int rows = jdbcTemplate.update(
                "UPDATE user_musics SET music_name = ?, artist = ?, music_url = ?, lyrics = ?, cover_url = ?, is_background = ?, updated_at = ? WHERE id = ?",
                music.getMusicName(), music.getArtist(), music.getMusicUrl(), music.getLyrics(), music.getCoverUrl() != null ? music.getCoverUrl() : "", music.isBackground(), now, music.getId());
        log.debug("用户音乐更新: id={}, name={}, rows={}", music.getId(), music.getMusicName(), rows);
        return rows;
    }

    /** 更新播放模式 */
    public int updatePlayMode(String username, String playMode) {
        String now = java.time.LocalDateTime.now().toString();
        int rows = jdbcTemplate.update(
                "UPDATE user_musics SET play_mode = ?, updated_at = ? WHERE username = ?",
                playMode, now, username);
        log.debug("播放模式更新: user={}, mode={}, rows={}", username, playMode, rows);
        return rows;
    }

    /** 批量更新排序 */
    public void updateSortOrder(Long id, int sortOrder) {
        jdbcTemplate.update(
                "UPDATE user_musics SET sort_order = ? WHERE id = ?",
                sortOrder, id);
    }

    /** 删除音乐 */
    public int delete(String username, Long id) {
        int rows = jdbcTemplate.update(
                "DELETE FROM user_musics WHERE username = ? AND id = ?",
                username, id);
        log.debug("用户音乐删除: user={}, id={}, rows={}", username, id, rows);
        return rows;
    }

    /** 获取最大排序值 */
    public int getMaxSortOrder(String username) {
        Integer max = jdbcTemplate.queryForObject(
                "SELECT COALESCE(MAX(sort_order), 0) FROM user_musics WHERE username = ?",
                Integer.class, username);
        return max != null ? max : 0;
    }

    /** 更新背景音乐标记 */
    public int updateBackground(String username, Long id, boolean isBackground) {
        String now = java.time.LocalDateTime.now().toString();
        return jdbcTemplate.update(
                "UPDATE user_musics SET is_background = ?, updated_at = ? WHERE username = ? AND id = ?",
                isBackground, now, username, id);
    }
}
