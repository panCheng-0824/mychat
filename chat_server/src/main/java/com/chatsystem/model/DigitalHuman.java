package com.chatsystem.model;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 数字人角色卡 —— 对应 digital_humans 表
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class DigitalHuman {

    private String id;
    private String username;
    private String code;
    private String name;
    private String description;
    private String previewUrl;
    private String tags;

    private String engine;
    private String avatarName;
    private String provider;
    private String providerRepo;

    private Integer fps;
    private Integer useGpu;
    private Integer enableFastMode;
    private Integer debug;
    private Integer sampleRate;
    /** LiveAct 播放阈值：0=全部生成后播放；>0=生成该百分比时开始播放 */
    private Integer liveactPlayThreshold;

    private Integer autoDownload;
    private Integer cacheInMemory;
    private Integer online;
    private Integer enabled;

    private Long agentId;
    private Integer isDefault;
    private Integer sortOrder;

    private String resourceStatus;
    private String cacheStatus;
    private String lastError;

    private String createdAt;
    private String updatedAt;
    private String lastOnlineAt;
    private String lastUsedAt;
}
