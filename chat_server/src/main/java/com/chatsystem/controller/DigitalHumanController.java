package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.service.AuthSupport;
import com.chatsystem.service.DigitalHumanService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;
import java.util.ArrayList;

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
            Map<String, Object> result = service.online(id, username);
            String message = result.get("message") != null
                    ? String.valueOf(result.get("message"))
                    : "上线成功";
            // 自动下载触发时尚未真正上线，仍返回业务成功，由前端轮询
            return ApiResponse.success(message, result);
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

    // ======== LiveAct ========

    /**
     * 提交 LiveAct 生成任务：提交参考图 + 音频到 GPU 服务器生成视频流。
     * 请求体：image_base64（PNG）、audio_base64（WAV）、task_id(可选)、fps、main_prompt
     */
    @PostMapping("/{id}/liveact/start-stream")
    public ApiResponse<Map<String, Object>> liveactStartStream(
            @PathVariable String id,
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsernameOrInternal(authorization);
        log.info("POST /api/digital-humans/{}/liveact/start-stream user={}", id, username);
        try {
            Map<String, Object> result = service.liveactStartStream(id, username, body);
            return ApiResponse.success("LiveAct 任务已提交", result);
        } catch (IllegalArgumentException | IllegalStateException e) {
            return ApiResponse.error(400, e.getMessage());
        }
    }

    /**
     * 查询 LiveAct 任务状态和进度。
     */
    @GetMapping("/{id}/liveact/task-status/{taskId}")
    public ApiResponse<Map<String, Object>> liveactTaskStatus(
            @PathVariable String id,
            @PathVariable String taskId,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsernameOrInternal(authorization);
        log.info("GET /api/digital-humans/{}/liveact/task-status/{} user={}", id, taskId, username);
        try {
            return ApiResponse.success(service.liveactTaskStatus(id, username, taskId));
        } catch (IllegalArgumentException e) {
            return ApiResponse.error(400, e.getMessage());
        }
    }

    /** HLS 流代理：解决 LiveAct WaaS 服务器 CORS 限制 */
    @GetMapping("/{id}/liveact/stream/{taskId}/{filename}")
    public ResponseEntity<byte[]> liveactStreamProxy(
            @PathVariable String id,
            @PathVariable String taskId,
            @PathVariable String filename,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        log.info("GET /api/digital-humans/{}/liveact/stream/{}/{} user={}", id, taskId, filename, username);
        try {
            byte[] data = service.liveactStreamProxy(id, username, taskId, filename);
            MediaType contentType = filename.endsWith(".m3u8")
                    ? MediaType.valueOf("application/vnd.apple.mpegurl")
                    : filename.endsWith(".ts")
                    ? MediaType.valueOf("video/mp2t")
                    : MediaType.APPLICATION_OCTET_STREAM;
            return ResponseEntity.ok()
                    .header(HttpHeaders.CONTENT_TYPE, contentType.toString())
                    .header(HttpHeaders.ACCESS_CONTROL_ALLOW_ORIGIN, "*")
                    .body(data);
        } catch (Exception e) {
            log.error("LiveAct stream proxy error: {}", e.getMessage());
            return ResponseEntity.status(502).build();
        }
    }

    /**
     * 下载 LiveAct 生成完成的视频文件（mp4）。
     * 返回文件下载响应，强制浏览器触发下载行为。
     */
    @GetMapping("/{id}/liveact/download/{taskId}")
    public ResponseEntity<byte[]> liveactDownload(
            @PathVariable String id,
            @PathVariable String taskId,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        log.info("GET /api/digital-humans/{}/liveact/download/{} user={}", id, taskId, username);
        try {
            byte[] data = service.liveactDownload(id, username, taskId);
            String filename = "liveact_" + taskId + ".mp4";
            return ResponseEntity.ok()
                    .header(HttpHeaders.CONTENT_TYPE, "video/mp4")
                    .header(HttpHeaders.CONTENT_DISPOSITION,
                            "attachment; filename=\"" + filename + "\"")
                    .header(HttpHeaders.CONTENT_LENGTH, String.valueOf(data.length))
                    .header(HttpHeaders.ACCESS_CONTROL_ALLOW_ORIGIN, "*")
                    .body(data);
        } catch (IllegalStateException e) {
            log.warn("LiveAct download not ready: {}", e.getMessage());
            return ResponseEntity.status(409) // Conflict — 任务未完成
                    .header(HttpHeaders.CONTENT_TYPE, MediaType.APPLICATION_JSON_VALUE)
                    .body(("{\"code\":409,\"message\":\"" + e.getMessage() + "\"}").getBytes());
        } catch (Exception e) {
            log.error("LiveAct download error: {}", e.getMessage());
            return ResponseEntity.status(502).build();
        }
    }

    /**
     * 保存生成记录：将完成后的生成文件上传 MinIO 并写入数据库。
     */
    @PostMapping("/{id}/liveact/save-generation")
    public ApiResponse<Map<String, Object>> liveactSaveGeneration(
            @PathVariable String id,
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        String taskId = (String) body.getOrDefault("task_id", body.get("taskId"));
        if (taskId == null || taskId.toString().isBlank()) {
            return ApiResponse.error("task_id 不能为空");
        }
        String recordName = (String) body.getOrDefault("record_name",
                body.getOrDefault("recordName", ""));
        String audioUrl = (String) body.getOrDefault("audio_url", "");
        String imageUrl = (String) body.getOrDefault("image_url", "");
        try {
            Map<String, Object> result = service.liveactSaveGeneration(
                    id, username, taskId.toString(), recordName, audioUrl, imageUrl);
            return ApiResponse.success("生成记录已保存", result);
        } catch (IllegalStateException e) {
            return ApiResponse.error(e.getMessage());
        } catch (Exception e) {
            log.error("LiveAct save-generation 错误: {}", e.getMessage());
            return ApiResponse.error("保存失败: " + e.getMessage());
        }
    }

    /**
     * 获取某数字人的所有生成记录。
     */
    @GetMapping("/{id}/liveact/records")
    public ApiResponse<List<Map<String, Object>>> liveactRecords(
            @PathVariable String id,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        List<Map<String, Object>> records = service.liveactRecords(id, username);
        return ApiResponse.success(records);
    }

    /**
     * 代理 MinIO 中的生成记录 HLS 文件（m3u8 / ts），解决 CORS 和路径问题。
     */
    @GetMapping("/{id}/liveact/record-stream/{recordId}/{filename}")
    public ResponseEntity<byte[]> liveactRecordStreamProxy(
            @PathVariable String id,
            @PathVariable long recordId,
            @PathVariable String filename,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        log.info("GET /api/digital-humans/{}/liveact/record-stream/{}/{} user={}", id, recordId, filename, username);
        try {
            byte[] data = service.liveactRecordStreamProxy(id, username, recordId, filename);
            String contentType = filename.endsWith(".m3u8")
                    ? "application/vnd.apple.mpegurl"
                    : filename.endsWith(".ts")
                    ? "video/mp2t"
                    : "application/octet-stream";
            return ResponseEntity.ok()
                    .header(HttpHeaders.CONTENT_TYPE, contentType)
                    .header(HttpHeaders.ACCESS_CONTROL_ALLOW_ORIGIN, "*")
                    .body(data);
        } catch (Exception e) {
            log.error("LiveAct record-stream proxy error: {}", e.getMessage());
            return ResponseEntity.status(502).build();
        }
    }

    /**
     * 本地缓存流代理：从磁盘缓存目录提供 .ts 分片文件和 M3U8 播放列表。
     * 调用 /liveact/local-stream/live.m3u8 时自动生成播放列表。
     * 无需网络，不依赖 WaaS。
     */
    @GetMapping("/{id}/liveact/local-stream/{filename}")
    public ResponseEntity<byte[]> liveactLocalStream(
            @PathVariable String id,
            @PathVariable String filename,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        log.info("GET /api/digital-humans/{}/liveact/local-stream/{} user={}", id, filename, username);
        try {
            byte[] data = service.liveactLocalStream(id, username, filename);
            String contentType = filename.endsWith(".m3u8")
                    ? "application/vnd.apple.mpegurl"
                    : filename.endsWith(".ts")
                    ? "video/mp2t"
                    : "application/octet-stream";
            return ResponseEntity.ok()
                    .header(HttpHeaders.CONTENT_TYPE, contentType)
                    .header(HttpHeaders.ACCESS_CONTROL_ALLOW_ORIGIN, "*")
                    .body(data);
        } catch (Exception e) {
            log.error("LiveAct local-stream error: {}", e.getMessage());
            return ResponseEntity.status(502).build();
        }
    }

    /**
     * 本地模式：根据音频时长用缓存 TS 拼合视频段。
     * 由 chat_agent 内部调用。
     */
    @PostMapping("/{id}/liveact/build-local-segment")
    public ApiResponse<Map<String, Object>> liveactBuildLocalSegment(
            @PathVariable String id,
            @RequestBody Map<String, Object> body,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsernameOrInternal(authorization);
        log.info("POST /api/digital-humans/{}/liveact/build-local-segment user={}", id, username);
        try {
            return ApiResponse.success(service.liveactBuildLocalSegment(id, username, body));
        } catch (Exception e) {
            log.error("LiveAct build-local-segment error: {}", e.getMessage());
            return ApiResponse.error(500, e.getMessage());
        }
    }

    /**
     * 本地段视频文件代理（M3U8 / TS）。
     */
    @GetMapping("/{id}/liveact/local-segment/{segmentId}/{filename}")
    public ResponseEntity<byte[]> liveactLocalSegmentFile(
            @PathVariable String id,
            @PathVariable String segmentId,
            @PathVariable String filename,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsernameOrInternal(authorization);
        log.info("GET /api/digital-humans/{}/liveact/local-segment/{}/{} user={}", id, segmentId, filename, username);
        try {
            byte[] data = service.liveactLocalSegmentFile(id, username, segmentId, filename);
            String contentType = filename.endsWith(".m3u8")
                    ? "application/vnd.apple.mpegurl"
                    : filename.endsWith(".ts")
                    ? "video/mp2t"
                    : "application/octet-stream";
            return ResponseEntity.ok()
                    .header(HttpHeaders.CONTENT_TYPE, contentType)
                    .header(HttpHeaders.ACCESS_CONTROL_ALLOW_ORIGIN, "*")
                    .body(data);
        } catch (Exception e) {
            log.error("LiveAct local-segment error: {}", e.getMessage());
            return ResponseEntity.status(502).build();
        }
    }

    /**
     * 多选素材合并流代理。
     * m3u8: /{id}/liveact/merged-stream/1,2,3/live.m3u8
     * ts:   /{id}/liveact/merged-stream/1,2,3/live_0001.ts?rec=1&f=live_0001.ts
     */
    @GetMapping("/{id}/liveact/merged-stream/{recordIdsStr}/{filename}")
    public ResponseEntity<byte[]> liveactMergedStream(
            @PathVariable String id,
            @PathVariable String recordIdsStr,
            @PathVariable String filename,
            @RequestParam(defaultValue = "0") long rec,
            @RequestParam(defaultValue = "") String f,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        try {
            List<Long> recordIds = java.util.Arrays.stream(recordIdsStr.split(","))
                .map(Long::parseLong).toList();
            byte[] data;
            if (filename.endsWith(".m3u8")) {
                data = service.liveactMergedM3u8(id, username, recordIds);
            } else if (rec > 0 && !f.isEmpty()) {
                data = service.liveactRecordStreamProxy(id, username, rec, f);
            } else {
                return ResponseEntity.badRequest().build();
            }
            String ctype = (filename.endsWith(".m3u8") || f.endsWith(".m3u8"))
                ? "application/vnd.apple.mpegurl" : "video/mp2t";
            return ResponseEntity.ok()
                .header(HttpHeaders.CONTENT_TYPE, ctype)
                .header(HttpHeaders.ACCESS_CONTROL_ALLOW_ORIGIN, "*")
                .body(data);
        } catch (Exception e) {
            log.error("merged-stream error: {}", e.getMessage());
            return ResponseEntity.status(502).build();
        }
    }
}
