package com.chatsystem.service;

import com.chatsystem.config.MinioProperties;
import io.minio.BucketExistsArgs;
import io.minio.GetObjectArgs;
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
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.Base64;
import java.util.Set;
import java.util.UUID;

@Service
@ConditionalOnProperty(prefix = "minio", name = "enabled", havingValue = "true", matchIfMissing = true)
public class MinioStorageService {

    private static final Logger log = LoggerFactory.getLogger(MinioStorageService.class);
    private static final Set<String> ALLOWED_IMAGE_TYPES = Set.of(
            "image/jpeg", "image/png", "image/webp", "image/gif"
    );
    private static final Set<String> ALLOWED_AUDIO_TYPES = Set.of(
            "audio/wav", "audio/x-wav", "audio/wave",
            "audio/mpeg", "audio/mp3", "audio/webm", "audio/ogg", "audio/flac"
    );
    private static final long MAX_TTS_VOICE_BYTES = 100L * 1024 * 1024;
    private static final long MAX_THEME_MUSIC_BYTES = 100L * 1024 * 1024;

    private final MinioClient minioClient;
    private final MinioProperties props;
    private final HttpClient httpClient = HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(10))
            .build();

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
            applyPublicReadPolicy(bucket);
        } catch (Exception e) {
            log.warn("MinIO 初始化失败（上传功能暂不可用）: {}", e.getMessage());
        }
    }

    /** 允许匿名读取 avatars/ 与 tts-voices/ 等前缀 */
    private void applyPublicReadPolicy(String bucket) {
        try {
            String avatar = props.getAvatarPrefix();
            String tts = props.getTtsVoicePrefix();
            String themeMusic = props.getThemeMusicPrefix();
            String musicCover = props.getMusicCoverPrefix();
            String liveact = props.getLiveactPrefix();
            String policy = """
                    {
                      "Version": "2012-10-17",
                      "Statement": [{
                        "Effect": "Allow",
                        "Principal": {"AWS": ["*"]},
                        "Action": ["s3:GetObject"],
                        "Resource": [
                          "arn:aws:s3:::%s/%s*",
                          "arn:aws:s3:::%s/%s*",
                          "arn:aws:s3:::%s/%s*",
                          "arn:aws:s3:::%s/%s*",
                          "arn:aws:s3:::%s/%s*"
                        ]
                      }]
                    }
                    """.formatted(bucket, avatar, bucket, tts, bucket, themeMusic, bucket, musicCover, bucket, liveact);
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
        if (!ALLOWED_IMAGE_TYPES.contains(contentType)) {
            throw new IllegalArgumentException("仅支持 JPG、PNG、WebP、GIF 图片");
        }
        if (size <= 0 || size > 10 * 1024 * 1024) {
            throw new IllegalArgumentException("头像大小不能超过 10MB");
        }

        String ext = imageExtensionFrom(contentType, originalFilename);
        String objectKey = props.getAvatarPrefix() + UUID.randomUUID() + ext;

        minioClient.putObject(PutObjectArgs.builder()
                .bucket(props.getBucket())
                .object(objectKey)
                .stream(inputStream, size, -1)
                .contentType(contentType)
                .build());

        return buildPublicUrl(objectKey);
    }

    public String uploadThemeMusic(InputStream inputStream, long size, String contentType, String originalFilename)
            throws Exception {
        String normalizedType = normalizeAudioContentType(contentType, originalFilename);
        if (!ALLOWED_AUDIO_TYPES.contains(normalizedType)) {
            throw new IllegalArgumentException("仅支持 WAV / MP3 / WebM / OGG / FLAC 音频");
        }
        if (size <= 0 || size > MAX_THEME_MUSIC_BYTES) {
            throw new IllegalArgumentException("音乐文件不能超过 100MB");
        }

        String ext = audioExtensionFrom(normalizedType, originalFilename);
        String objectKey = props.getThemeMusicPrefix() + UUID.randomUUID() + ext;

        minioClient.putObject(PutObjectArgs.builder()
                .bucket(props.getBucket())
                .object(objectKey)
                .stream(inputStream, size, -1)
                .contentType(normalizedType)
                .build());

        return buildPublicUrl(objectKey);
    }

    public String uploadTtsVoice(InputStream inputStream, long size, String contentType, String originalFilename)
            throws Exception {
        String normalizedType = normalizeAudioContentType(contentType, originalFilename);
        if (!ALLOWED_AUDIO_TYPES.contains(normalizedType)) {
            throw new IllegalArgumentException("仅支持 WAV / MP3 / WebM / OGG / FLAC 音频");
        }
        if (size <= 0 || size > MAX_TTS_VOICE_BYTES) {
            throw new IllegalArgumentException("参考音频不能超过 100MB（建议 3~10 秒清晰人声）");
        }

        String ext = audioExtensionFrom(normalizedType, originalFilename);
        String objectKey = props.getTtsVoicePrefix() + UUID.randomUUID() + ext;

        minioClient.putObject(PutObjectArgs.builder()
                .bucket(props.getBucket())
                .object(objectKey)
                .stream(inputStream, size, -1)
                .contentType(normalizedType)
                .build());

        return buildPublicUrl(objectKey);
    }

    /** 上传音乐封面（图片） */
    public String uploadMusicCover(InputStream inputStream, long size, String contentType, String originalFilename)
            throws Exception {
        if (!ALLOWED_IMAGE_TYPES.contains(contentType)) {
            throw new IllegalArgumentException("仅支持 JPG、PNG、WebP、GIF 图片");
        }
        if (size <= 0 || size > 10 * 1024 * 1024) {
            throw new IllegalArgumentException("封面大小不能超过 10MB");
        }
        String ext = imageExtensionFrom(contentType, originalFilename);
        String objectKey = props.getMusicCoverPrefix() + UUID.randomUUID() + ext;
        minioClient.putObject(PutObjectArgs.builder()
                .bucket(props.getBucket())
                .object(objectKey)
                .stream(inputStream, size, -1)
                .contentType(contentType)
                .build());
        return buildPublicUrl(objectKey);
    }

    /** 按公开 URL 拉取对象字节（优先 HTTP；失败则尝试 MinIO GetObject） */
    public byte[] fetchBytesByUrl(String publicUrl) throws Exception {
        if (publicUrl == null || publicUrl.isBlank()) {
            throw new IllegalArgumentException("音频 URL 为空");
        }
        try {
            HttpRequest request = HttpRequest.newBuilder()
                    .uri(URI.create(publicUrl.trim()))
                    .timeout(Duration.ofSeconds(60))
                    .GET()
                    .build();
            HttpResponse<byte[]> response = httpClient.send(request, HttpResponse.BodyHandlers.ofByteArray());
            if (response.statusCode() >= 200 && response.statusCode() < 300
                    && response.body() != null && response.body().length > 0) {
                return response.body();
            }
            log.warn("HTTP 拉取参考音频失败 status={}，尝试 MinIO GetObject", response.statusCode());
        } catch (Exception e) {
            log.warn("HTTP 拉取参考音频异常: {}，尝试 MinIO GetObject", e.getMessage());
        }

        String objectKey = extractObjectKey(publicUrl.trim());
        try (InputStream in = minioClient.getObject(GetObjectArgs.builder()
                .bucket(props.getBucket())
                .object(objectKey)
                .build())) {
            return in.readAllBytes();
        }
    }

    public String fetchBase64ByUrl(String publicUrl) throws Exception {
        return Base64.getEncoder().encodeToString(fetchBytesByUrl(publicUrl));
    }

    /** 上传 LiveAct 生成文件（ts / m3u8 / mp4） */
    public String uploadLiveactFile(InputStream inputStream, long size, String contentType, String objectName)
            throws Exception {
        String normalizedType = contentType != null ? contentType.trim().toLowerCase() : "application/octet-stream";
        String ext = "";
        if (objectName.endsWith(".ts")) { normalizedType = "video/mp2t"; ext = ".ts"; }
        else if (objectName.endsWith(".m3u8")) { normalizedType = "application/vnd.apple.mpegurl"; ext = ".m3u8"; }
        else if (objectName.endsWith(".mp4")) { normalizedType = "video/mp4"; ext = ".mp4"; }
        else { ext = objectName.contains(".") ? objectName.substring(objectName.lastIndexOf('.')) : ".bin"; }

        if (size > 200L * 1024 * 1024) {
            throw new IllegalArgumentException("LiveAct 文件不能超过 200MB");
        }

        String objectKey = props.getLiveactPrefix() + UUID.randomUUID() + ext;

        minioClient.putObject(PutObjectArgs.builder()
                .bucket(props.getBucket())
                .object(objectKey)
                .stream(inputStream, size, -1)
                .contentType(normalizedType)
                .build());

        return buildPublicUrl(objectKey);
    }

    /**
     * 上传 LiveAct 文件到指定前缀目录（保持原始文件名，使 m3u8 内相对路径正确解析）。
     */
    public String uploadLiveactFileToPrefix(InputStream inputStream, long size, String contentType,
                                             String prefix, String fileName) throws Exception {
        String normalizedType = contentType != null ? contentType.trim().toLowerCase() : "application/octet-stream";
        if (fileName.endsWith(".ts")) { normalizedType = "video/mp2t"; }
        else if (fileName.endsWith(".m3u8")) { normalizedType = "application/vnd.apple.mpegurl"; }
        else if (fileName.endsWith(".mp4")) { normalizedType = "video/mp4"; }

        if (size > 200L * 1024 * 1024) {
            throw new IllegalArgumentException("LiveAct 文件不能超过 200MB");
        }

        String prefix2 = prefix.endsWith("/") ? prefix : prefix + "/";
        String objectKey = props.getLiveactPrefix() + prefix2 + fileName;

        minioClient.putObject(PutObjectArgs.builder()
                .bucket(props.getBucket())
                .object(objectKey)
                .stream(inputStream, size, -1)
                .contentType(normalizedType)
                .build());

        return buildPublicUrl(objectKey);
    }

    public boolean isEnabled() {
        return props.isEnabled();
    }

    /**
     * 根据 MinIO 公开 URL 下载文件（用于 HLS 代理，解决 CORS 问题）。
     * @return 文件字节数组，若无找到则抛出异常
     */
    public byte[] downloadByUrl(String publicUrl) throws Exception {
        String objectKey = extractObjectKey(publicUrl);
        try (var stream = minioClient.getObject(GetObjectArgs.builder()
                .bucket(props.getBucket())
                .object(objectKey)
                .build())) {
            return stream.readAllBytes();
        }
    }

    private String extractObjectKey(String publicUrl) {
        String marker = "/" + props.getBucket() + "/";
        int idx = publicUrl.indexOf(marker);
        if (idx >= 0) {
            return publicUrl.substring(idx + marker.length());
        }
        // 兼容仅路径
        if (publicUrl.startsWith(props.getTtsVoicePrefix()) || publicUrl.startsWith(props.getAvatarPrefix()) || publicUrl.startsWith(props.getThemeMusicPrefix()) || publicUrl.startsWith(props.getMusicCoverPrefix()) || publicUrl.startsWith(props.getLiveactPrefix())) {
            return publicUrl;
        }
        throw new IllegalArgumentException("无法从 URL 解析 MinIO object key: " + publicUrl);
    }

    private String buildPublicUrl(String objectKey) {
        String base = props.getPublicUrl();
        if (base.endsWith("/")) {
            base = base.substring(0, base.length() - 1);
        }
        return base + "/" + props.getBucket() + "/" + objectKey;
    }

    private static String normalizeAudioContentType(String contentType, String filename) {
        String type = contentType != null ? contentType.trim().toLowerCase() : "";
        if (type.contains(";")) {
            type = type.substring(0, type.indexOf(';')).trim();
        }
        if (ALLOWED_AUDIO_TYPES.contains(type)) {
            return type.equals("audio/mp3") ? "audio/mpeg" : type;
        }
        String name = filename != null ? filename.toLowerCase() : "";
        if (name.endsWith(".wav")) return "audio/wav";
        if (name.endsWith(".mp3")) return "audio/mpeg";
        if (name.endsWith(".webm")) return "audio/webm";
        if (name.endsWith(".ogg")) return "audio/ogg";
        if (name.endsWith(".flac")) return "audio/flac";
        return type;
    }

    private static String imageExtensionFrom(String contentType, String filename) {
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

    private static String audioExtensionFrom(String contentType, String filename) {
        return switch (contentType) {
            case "audio/wav", "audio/x-wav", "audio/wave" -> ".wav";
            case "audio/mpeg", "audio/mp3" -> ".mp3";
            case "audio/webm" -> ".webm";
            case "audio/ogg" -> ".ogg";
            case "audio/flac" -> ".flac";
            default -> {
                if (filename != null && filename.contains(".")) {
                    yield filename.substring(filename.lastIndexOf('.')).toLowerCase();
                }
                yield ".wav";
            }
        };
    }
}
