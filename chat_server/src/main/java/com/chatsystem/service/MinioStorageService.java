package com.chatsystem.service;

import com.chatsystem.config.MinioProperties;
import io.minio.BucketExistsArgs;
import io.minio.MakeBucketArgs;
import io.minio.MinioClient;
import io.minio.PutObjectArgs;
import io.minio.SetBucketPolicyArgs;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Service;

import jakarta.annotation.PostConstruct;
import java.io.InputStream;
import java.util.Set;
import java.util.UUID;

@Service
@ConditionalOnProperty(prefix = "minio", name = "enabled", havingValue = "true", matchIfMissing = true)
public class MinioStorageService {

    private static final Logger log = LoggerFactory.getLogger(MinioStorageService.class);
    private static final Set<String> ALLOWED_TYPES = Set.of(
            "image/jpeg", "image/png", "image/webp", "image/gif"
    );

    private final MinioClient minioClient;
    private final MinioProperties props;

    public MinioStorageService(MinioClient minioClient, MinioProperties props) {
        this.minioClient = minioClient;
        this.props = props;
    }

    @PostConstruct
    public void initBucket() {
        try {
            String bucket = props.getBucket();
            boolean exists = minioClient.bucketExists(BucketExistsArgs.builder().bucket(bucket).build());
            if (!exists) {
                minioClient.makeBucket(MakeBucketArgs.builder().bucket(bucket).build());
                log.info("MinIO bucket 已创建: {}", bucket);
            }
            applyAvatarReadPolicy(bucket);
        } catch (Exception e) {
            log.warn("MinIO 初始化失败（上传功能暂不可用）: {}", e.getMessage());
        }
    }

    /** 允许匿名读取 avatars/ 前缀，供前端 img 直接加载 */
    private void applyAvatarReadPolicy(String bucket) {
        try {
            String prefix = props.getAvatarPrefix();
            String policy = """
                    {
                      "Version": "2012-10-17",
                      "Statement": [{
                        "Effect": "Allow",
                        "Principal": {"AWS": ["*"]},
                        "Action": ["s3:GetObject"],
                        "Resource": ["arn:aws:s3:::%s/%s*"]
                      }]
                    }
                    """.formatted(bucket, prefix);
            minioClient.setBucketPolicy(SetBucketPolicyArgs.builder()
                    .bucket(bucket)
                    .config(policy)
                    .build());
        } catch (Exception e) {
            log.debug("MinIO 读策略设置跳过: {}", e.getMessage());
        }
    }

    public String uploadAvatar(InputStream inputStream, long size, String contentType, String originalFilename)
            throws Exception {
        if (!ALLOWED_TYPES.contains(contentType)) {
            throw new IllegalArgumentException("仅支持 JPG、PNG、WebP、GIF 图片");
        }
        if (size <= 0 || size > 2 * 1024 * 1024) {
            throw new IllegalArgumentException("头像大小不能超过 2MB");
        }

        String ext = extensionFrom(contentType, originalFilename);
        String objectKey = props.getAvatarPrefix() + UUID.randomUUID() + ext;

        minioClient.putObject(PutObjectArgs.builder()
                .bucket(props.getBucket())
                .object(objectKey)
                .stream(inputStream, size, -1)
                .contentType(contentType)
                .build());

        return buildPublicUrl(objectKey);
    }

    public boolean isEnabled() {
        return props.isEnabled();
    }

    private String buildPublicUrl(String objectKey) {
        String base = props.getPublicUrl();
        if (base.endsWith("/")) {
            base = base.substring(0, base.length() - 1);
        }
        return base + "/" + props.getBucket() + "/" + objectKey;
    }

    private static String extensionFrom(String contentType, String filename) {
        return switch (contentType) {
            case "image/jpeg" -> ".jpg";
            case "image/png" -> ".png";
            case "image/webp" -> ".webp";
            case "image/gif" -> ".gif";
            default -> {
                if (filename != null && filename.contains(".")) {
                    yield filename.substring(filename.lastIndexOf('.')).toLowerCase();
                }
                yield ".jpg";
            }
        };
    }
}
