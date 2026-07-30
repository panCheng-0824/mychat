package com.chatsystem.service;

import com.chatsystem.model.UserMusic;
import com.chatsystem.repository.UserMusicRepository;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;
import java.util.Optional;

/**
 * 用户音乐业务逻辑
 */
@Service
public class UserMusicService {

    private final UserMusicRepository userMusicRepository;

    public UserMusicService(UserMusicRepository userMusicRepository) {
        this.userMusicRepository = userMusicRepository;
    }

    public List<UserMusic> listByUser(String username) {
        return userMusicRepository.findByUsername(username);
    }

    public Optional<UserMusic> getById(String username, Long id) {
        return userMusicRepository.findByUsernameAndId(username, id);
    }

    public UserMusic create(UserMusic music) {
        // 自动分配排序号
        int maxOrder = userMusicRepository.getMaxSortOrder(music.getUsername());
        music.setSortOrder(maxOrder + 1);
        return userMusicRepository.insert(music);
    }

    public Optional<UserMusic> update(Long id, UserMusic updated) {
        Optional<UserMusic> existing = userMusicRepository.findById(id);
        if (existing.isEmpty()) return Optional.empty();

        UserMusic m = existing.get();
        m.setMusicName(updated.getMusicName() != null ? updated.getMusicName() : m.getMusicName());
        m.setArtist(updated.getArtist() != null ? updated.getArtist() : m.getArtist());
        m.setLyrics(updated.getLyrics() != null ? updated.getLyrics() : m.getLyrics());
        if (updated.getCoverUrl() != null) {
            m.setCoverUrl(updated.getCoverUrl());
        }
        // 背景音乐标记：默认为现有值，除非显式传入
        m.setBackground(updated.isBackground());
        if (updated.getMusicUrl() != null && !updated.getMusicUrl().isBlank()) {
            m.setMusicUrl(updated.getMusicUrl());
        }
        userMusicRepository.update(m);
        return Optional.of(m);
    }

    public int delete(String username, Long id) {
        return userMusicRepository.delete(username, id);
    }

    /** 拖拽排序：传入 id 列表，按顺序更新 sort_order */
    @Transactional
    public void reorder(List<Long> ids) {
        for (int i = 0; i < ids.size(); i++) {
            userMusicRepository.updateSortOrder(ids.get(i), i + 1);
        }
    }

    /** 设置播放模式（应用到用户所有歌曲） */
    public void setPlayMode(String username, String playMode) {
        userMusicRepository.updatePlayMode(username, playMode);
    }

    /** 获取播放模式 */
    public String getPlayMode(String username) {
        List<UserMusic> list = userMusicRepository.findByUsername(username);
        if (list.isEmpty()) return "list";
        return list.get(0).getPlayMode();
    }

    /** 切换背景音乐标记 */
    public int toggleBackground(String username, Long id, boolean isBackground) {
        return userMusicRepository.updateBackground(username, id, isBackground);
    }
}
