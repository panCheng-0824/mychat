package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.service.MinioStorageService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import java.util.Map;

/**
 * 业务文件上传 API（头像等）
 */
@RestController
@RequestMapping("/api/upload")
public class FileUploadController {

    private static final Logger log = LoggerFactory.getLogger(FileUploadController.class);
    private final ObjectProvider<MinioStorageService> minioStorageService;

    public FileUploadController(ObjectProvider<MinioStorageService> minioStorageService) {
        this.minioStorageService = minioStorageService;
    }

    @PostMapping("/avatar")
    public ApiResponse<Map<String, String>> uploadAvatar(@RequestParam("file") MultipartFile file) {
        MinioStorageService storage = minioStorageService.getIfAvailable();
        if (storage == null) {
            return ApiResponse.error(503, "文件存储未启用，请检查 MinIO 配置");
        }
        if (file == null || file.isEmpty()) {
            return ApiResponse.error(400, "请选择图片文件");
        }

        try {
            String url = storage.uploadAvatar(
                    file.getInputStream(),
                    file.getSize(),
                    file.getContentType() != null ? file.getContentType() : "application/octet-stream",
                    file.getOriginalFilename()
            );
            log.info("头像上传成功: {}", url);
            return ApiResponse.success("上传成功", Map.of("url", url));
        } catch (IllegalArgumentException e) {
            return ApiResponse.error(400, e.getMessage());
        } catch (Exception e) {
            log.error("头像上传失败", e);
            return ApiResponse.error(500, "上传失败，请确认 MinIO 已启动");
        }
    }

    @PostMapping("/tts-voice")
    public ApiResponse<Map<String, String>> uploadTtsVoice(@RequestParam("file") MultipartFile file) {
        MinioStorageService storage = minioStorageService.getIfAvailable();
        if (storage == null) {
            return ApiResponse.error(503, "文件存储未启用，请检查 MinIO 配置");
        }
        if (file == null || file.isEmpty()) {
            return ApiResponse.error(400, "请选择参考音频文件");
        }

        try {
            String url = storage.uploadTtsVoice(
                    file.getInputStream(),
                    file.getSize(),
                    file.getContentType() != null ? file.getContentType() : "application/octet-stream",
                    file.getOriginalFilename()
            );
            log.info("TTS 参考音频上传成功: {}", url);
            return ApiResponse.success("上传成功", Map.of("url", url));
        } catch (IllegalArgumentException e) {
            return ApiResponse.error(400, e.getMessage());
        } catch (Exception e) {
            log.error("TTS 参考音频上传失败", e);
            return ApiResponse.error(500, "上传失败，请确认 MinIO 已启动");
        }
    }

    @PostMapping("/theme-music")
    public ApiResponse<Map<String, String>> uploadThemeMusic(@RequestParam("file") MultipartFile file) {
        return doUploadMusic(file, "主题音乐");
    }

    @PostMapping("/user-music")
    public ApiResponse<Map<String, String>> uploadUserMusic(@RequestParam("file") MultipartFile file) {
        return doUploadMusic(file, "用户音乐");
    }

    @PostMapping("/music-cover")
    public ApiResponse<Map<String, String>> uploadMusicCover(@RequestParam("file") MultipartFile file) {
        MinioStorageService storage = minioStorageService.getIfAvailable();
        if (storage == null) {
            return ApiResponse.error(503, "文件存储未启用，请检查 MinIO 配置");
        }
        if (file == null || file.isEmpty()) {
            return ApiResponse.error(400, "请选择封面图片");
        }
        try {
            String url = storage.uploadMusicCover(
                    file.getInputStream(),
                    file.getSize(),
                    file.getContentType() != null ? file.getContentType() : "application/octet-stream",
                    file.getOriginalFilename()
            );
            log.info("音乐封面上传成功: {}", url);
            return ApiResponse.success("上传成功", Map.of("url", url));
        } catch (IllegalArgumentException e) {
            return ApiResponse.error(400, e.getMessage());
        } catch (Exception e) {
            log.error("音乐封面上传失败", e);
            return ApiResponse.error(500, "上传失败，请确认 MinIO 已启动");
        }
    }

    private ApiResponse<Map<String, String>> doUploadMusic(MultipartFile file, String label) {
        MinioStorageService storage = minioStorageService.getIfAvailable();
        if (storage == null) {
            return ApiResponse.error(503, "文件存储未启用，请检查 MinIO 配置");
        }
        if (file == null || file.isEmpty()) {
            return ApiResponse.error(400, "请选择音乐文件");
        }

        try {
            String url = storage.uploadThemeMusic(
                    file.getInputStream(),
                    file.getSize(),
                    file.getContentType() != null ? file.getContentType() : "application/octet-stream",
                    file.getOriginalFilename()
            );
            log.info("{}上传成功: {}", label, url);
            return ApiResponse.success("上传成功", Map.of("url", url));
        } catch (IllegalArgumentException e) {
            return ApiResponse.error(400, e.getMessage());
        } catch (Exception e) {
            log.error("{}上传失败", label, e);
            return ApiResponse.error(500, "上传失败，请确认 MinIO 已启动");
        }
    }

}
