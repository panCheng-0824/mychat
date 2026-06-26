package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.service.DemoSeedService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.util.Map;

/**
 * 演示数据初始化 —— 首次使用时写入示例角色和群聊
 */
@RestController
@RequestMapping("/api/bootstrap")
public class BootstrapController {

    private static final Logger log = LoggerFactory.getLogger(BootstrapController.class);
    private final DemoSeedService demoSeedService;

    public BootstrapController(DemoSeedService demoSeedService) {
        this.demoSeedService = demoSeedService;
    }

    @PostMapping
    public ApiResponse<Map<String, Object>> bootstrap(@RequestBody Map<String, Object> body) {
        String sessionId = body.get("session_id") != null ? body.get("session_id").toString() : null;
        if (sessionId == null || sessionId.isBlank()) {
            throw new IllegalArgumentException("session_id 不能为空");
        }
        log.info("POST /api/bootstrap - session_id={}", sessionId);
        boolean seeded = demoSeedService.seedIfEmpty(sessionId);
        return ApiResponse.success(seeded ? "演示数据已初始化" : "已有数据，跳过初始化",
                Map.of("seeded", seeded));
    }
}
