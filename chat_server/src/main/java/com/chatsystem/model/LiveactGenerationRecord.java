package com.chatsystem.model;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * LiveAct 生成记录：每次 GPU 生成完成后上传 MinIO 并保存此记录。
 * 前端可选择历史记录播放或下载。
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class LiveactGenerationRecord {

    private Long id;
    private String username;
    /** 数字人卡片 ID */
    private String dhId;
    /** GPU 任务 ID */
    private String taskId;
    /** 用户自定义名称（下载时提示） */
    private String recordName;
    /** 使用的音频 URL（MinIO） */
    private String audioUrl;
    /** 使用的图片 URL（预览图） */
    private String imageUrl;
    /** HLS m3u8 文件 MinIO URL */
    private String m3u8Url;
    /** JSON 数组：所有 .ts 文件 MinIO URL */
    private String tsUrls;
    /** 完整 mp4 文件 MinIO URL */
    private String mp4Url;
    /** 总时长（秒） */
    private Double durationSec;
    /** .ts 分片数量 */
    private Integer chunkCount;
    /** 帧率 */
    private Integer fps;
    private String createdAt;
    private String updatedAt;
}
