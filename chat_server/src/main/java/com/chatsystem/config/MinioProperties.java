package com.chatsystem.config;

import lombok.Data;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

/**
 * MinIO 对象存储配置（角色头像等业务文件）
 */
@Data
@Component
@ConfigurationProperties(prefix = "minio")
public class MinioProperties {

    /** 是否启用 MinIO 上传 */
    private boolean enabled = true;

    /** 服务端连接地址（Docker 内网如 http://minio:9000） */
    private String endpoint = "http://localhost:9000";

    /** 浏览器可访问的公开地址（如 http://localhost:9000） */
    private String publicUrl = "http://localhost:9000";

    private String accessKey = "minioadmin";
    private String secretKey = "minioadmin";
    private String bucket = "mychat-files";

    /** 头像对象前缀 */
    private String avatarPrefix = "avatars/";
}
