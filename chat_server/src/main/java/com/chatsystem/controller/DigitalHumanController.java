package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.service.AuthSupport;
import com.chatsystem.service.DigitalHumanService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

/**
 * 数字人角色卡 API —— CRUD + 生命周期（验证下载/下载/上线/下线/状态）
 */
@RestController
@RequestMapping("/api/digital-humans")
public class DigitalHumanController {

    private static final Logger log = LoggerFactory.getLogger(DigitalHumanController.class);

    private final DigitalHumanService service;
    private final AuthSupport authSupport;

    public DigitalHumanController(DigitalHumanService service, AuthSupport authSupport) {
        this.service = service;
        this.authSupport = authSupport;
    }

    @GetMapping
    public ApiResponse<List<Map<String, Object>>> list(
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        log.info("GET /api/digital-humans user={}", username);
        return ApiResponse.success(service.list(username));
    }

    @GetMapping("/{id}")
    public ApiResponse<Map<String, Object>> get(
            @PathVariable String id,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        return ApiResponse.success(service.get(id, username));
    }

    @GetMapping("/{id}/status")
    public ApiResponse<Map<String, Object>> status(
            @PathVariable String id,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        log.info("GET /api/digital-humans/{}/status user={}", id, username);
        return ApiResponse.success(service.status(id, username));
    }

    @PostMapping("/{id}/verify-download")
    public ApiResponse<Map<String, Object>> verifyDownload(
            @PathVariable String id,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        log.info("POST /api/digital-humans/{}/verify-download user={}", id, username);
        return ApiResponse.success("验证完成", service.verifyDownload(id, username));
    }

    @PostMapping("/{id}/download")
    public ApiResponse<Map<String, Object>> download(
            @PathVariable String id,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        log.info("POST /api/digital-humans/{}/download user={}", id, username);
        try {
            return ApiResponse.success("下载任务已提交", service.download(id, username));
        } catch (IllegalArgumentException | IllegalStateException e) {
            return ApiResponse.error(400, e.getMessage());
        }
    }

    @PostMapping("/{id}/online")
    public ApiResponse<Map<String, Object>> online(
            @PathVariable String id,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        log.info("POST /api/digital-humans/{}/online user={}", id, username);
        try {
            return ApiResponse.success("上线成功", service.online(id, username));
        } catch (IllegalArgumentException | IllegalStateException e) {
            return ApiResponse.error(400, e.getMessage());
        }
    }

    @PostMapping("/{id}/offline")
    public ApiResponse<Map<String, Object>> offline(
            @PathVariable String id,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        log.info("POST /api/digital-humans/{}/offline user={}", id, username);
        return ApiResponse.success("下线成功", service.offline(id, username));
    }

    /**
     * 播音前注入口型 PCM（音画对齐）。
     * 前端应：arm 侦测 → 本接口注入 → lip-ready → 浏览器播音。
     */
    @PostMapping("/{id}/inject-audio")
    public ApiResponse<Map<String, Object>> injectAudio(
            @PathVariable String id,
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        log.info("POST /api/digital-humans/{}/inject-audio user={}", id, username);
        try {
            return ApiResponse.success("口型已注入", service.injectAudio(id, username, body));
        } catch (IllegalArgumentException | IllegalStateException e) {
            return ApiResponse.error(400, e.getMessage());
        }
    }

    @PostMapping
    public ApiResponse<Map<String, Object>> create(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        log.info("POST /api/digital-humans user={}", username);
        try {
            return ApiResponse.success("创建成功", service.create(username, body));
        } catch (IllegalArgumentException e) {
            return ApiResponse.error(400, e.getMessage());
        }
    }

    @PutMapping("/{id}")
    public ApiResponse<Map<String, Object>> update(
            @PathVariable String id,
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        log.info("PUT /api/digital-humans/{} user={}", id, username);
        try {
            return ApiResponse.success("更新成功", service.update(id, username, body));
        } catch (IllegalArgumentException e) {
            return ApiResponse.error(400, e.getMessage());
        }
    }

    @DeleteMapping("/{id}")
    public ApiResponse<Void> delete(
            @PathVariable String id,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        log.info("DELETE /api/digital-humans/{} user={}", id, username);
        try {
            service.delete(id, username);
            return ApiResponse.success("删除成功", null);
        } catch (IllegalArgumentException e) {
            return ApiResponse.error(400, e.getMessage());
        }
    }
}
