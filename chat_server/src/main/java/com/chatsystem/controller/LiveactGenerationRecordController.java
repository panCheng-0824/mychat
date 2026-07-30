package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.model.LiveactGenerationRecord;
import com.chatsystem.service.AuthSupport;
import com.chatsystem.service.LiveactGenerationRecordService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.util.*;

/**
 * LiveAct 生成记录控制器
 * 路由前缀 /api/liveact-records
 */
@RestController
@RequestMapping("/api/liveact-records")
public class LiveactGenerationRecordController {

    private static final Logger log = LoggerFactory.getLogger(LiveactGenerationRecordController.class);
    private final LiveactGenerationRecordService service;
    private final AuthSupport authSupport;

    public LiveactGenerationRecordController(LiveactGenerationRecordService service, AuthSupport authSupport) {
        this.service = service;
        this.authSupport = authSupport;
    }

    /** 获取某数字人的所有生成记录 */
    @GetMapping
    public ApiResponse<List<Map<String, Object>>> list(
            @RequestParam("dh_id") String dhId,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        List<LiveactGenerationRecord> records = service.listByDhId(dhId, username);
        return ApiResponse.success(records.stream().map(this::toMap).toList());
    }

    /** 获取当前用户的所有生成记录 */
    @GetMapping("/all")
    public ApiResponse<List<Map<String, Object>>> listAll(
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        List<LiveactGenerationRecord> records = service.listByUser(username);
        return ApiResponse.success(records.stream().map(this::toMap).toList());
    }

    /** 更新记录名称 */
    @PutMapping("/{id}/name")
    public ApiResponse<Void> updateName(
            @PathVariable Long id,
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        String name = getString(body, "name");
        if (name == null || name.isBlank()) {
            return ApiResponse.error("名称不能为空");
        }
        service.updateName(id, username, name.trim());
        return ApiResponse.success("名称已更新", null);
    }

    /** 删除记录 */
    @DeleteMapping("/{id}")
    public ApiResponse<Void> delete(
            @PathVariable Long id,
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        int rows = service.delete(id, username);
        if (rows == 0) {
            return ApiResponse.error("记录不存在或无权删除");
        }
        return ApiResponse.success("已删除", null);
    }

    private Map<String, Object> toMap(LiveactGenerationRecord r) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", r.getId());
        m.put("dh_id", r.getDhId());
        m.put("task_id", r.getTaskId());
        m.put("record_name", r.getRecordName());
        m.put("audio_url", r.getAudioUrl());
        m.put("image_url", r.getImageUrl());
        m.put("m3u8_url", r.getM3u8Url());
        m.put("mp4_url", r.getMp4Url());
        m.put("duration_sec", r.getDurationSec());
        m.put("chunk_count", r.getChunkCount());
        m.put("fps", r.getFps());
        m.put("created_at", r.getCreatedAt());
        return m;
    }

    private String getString(Map<String, Object> map, String key) {
        Object value = map.get(key);
        return value != null ? value.toString() : null;
    }
}
