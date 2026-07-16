package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.service.AuthSupport;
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
    private final AuthSupport authSupport;

    public BootstrapController(DemoSeedService demoSeedService, AuthSupport authSupport) {
        this.demoSeedService = demoSeedService;
        this.authSupport = authSupport;
    }

    @PostMapping
    public ApiResponse<Map<String, Object>> bootstrap(
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        log.info("POST /api/bootstrap - user={}", username);
        boolean seeded = demoSeedService.seedIfEmpty(username);
        return ApiResponse.success(seeded ? "演示数据已初始化" : "已有数据，跳过初始化",
                Map.of("seeded", seeded));
    }
}
