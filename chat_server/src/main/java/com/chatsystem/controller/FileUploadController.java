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
}
