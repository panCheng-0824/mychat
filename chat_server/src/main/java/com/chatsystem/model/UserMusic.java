package com.chatsystem.model;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 用户音乐 —— 对应 user_musics 表
 * 每首歌可携带歌词信息，支持排序和播放模式
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class UserMusic {

    private Long id;
    private String username;
    private String musicName;
    private String artist;
    private String musicUrl;
    private String lyrics;
    private String coverUrl;
    private String sourceUid;
    private boolean isBackground;
    private int sortOrder;
    private String playMode;
    private String createdAt;
    private String updatedAt;
}
