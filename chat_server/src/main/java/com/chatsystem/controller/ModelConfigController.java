package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.model.ModelConfig;
import com.chatsystem.model.ModelConfigView;
import com.chatsystem.model.ModelTestResult;
import com.chatsystem.service.ModelConfigService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

/**
 * 模型配置 REST API
 *
 * <ul>
 *   <li>POST   /api/model-configs        —— 创建</li>
 *   <li>GET    /api/model-configs        —— 列表</li>
 *   <li>PUT    /api/model-configs/{id}   —— 更新</li>
 *   <li>DELETE /api/model-configs/{id}   —— 删除</li>
 *   <li>POST   /api/model-configs/test   —— 连通性测试</li>
 * </ul>
 */
@RestController
@RequestMapping("/api/model-configs")
public class ModelConfigController {

    private static final Logger log = LoggerFactory.getLogger(ModelConfigController.class);
    private final ModelConfigService modelConfigService;

    public ModelConfigController(ModelConfigService modelConfigService) {
        this.modelConfigService = modelConfigService;
    }

    @PostMapping
    public ApiResponse<ModelConfigView> create(@RequestBody Map<String, Object> body) {
        log.info("POST /api/model-configs - 创建模型配置");
        ModelConfig config = mapToConfig(body);
        return ApiResponse.success("模型配置创建成功", modelConfigService.create(config));
    }

    @GetMapping
    public ApiResponse<List<ModelConfigView>> list(
            @RequestParam(value = "session_id", required = false) String sessionId) {
        log.info("GET /api/model-configs - session_id={}", sessionId);
        return ApiResponse.success(modelConfigService.listAll(sessionId));
    }

    @PutMapping("/{id}")
    public ApiResponse<ModelConfigView> update(@PathVariable Long id, @RequestBody Map<String, Object> body) {
        log.info("PUT /api/model-configs/{} - 更新模型配置", id);
        ModelConfig config = mapToConfig(body);
        return ApiResponse.success("模型配置更新成功", modelConfigService.update(id, config));
    }

    @DeleteMapping("/{id}")
    public ApiResponse<Void> delete(@PathVariable Long id) {
        log.info("DELETE /api/model-configs/{} - 删除模型配置", id);
        modelConfigService.delete(id);
        return ApiResponse.success("模型配置删除成功", null);
    }

    @PutMapping("/{id}/default")
    public ApiResponse<Void> setDefault(@PathVariable Long id) {
        log.info("PUT /api/model-configs/{}/default - 设为默认模型", id);
        modelConfigService.setDefault(id);
        return ApiResponse.success("默认模型设置成功", null);
    }

    /**
     * 连通性测试
     *
     * <p>请求体可传 id（测试已保存配置）或完整参数（保存前测试）：
     * <pre>
     * { "id": 1 }
     * 或
     * { "provider": "openai", "model": "gpt-4o", "base_url": "https://...", "api_key": "sk-..." }
     * </pre>
     */
    @PostMapping("/test")
    public ApiResponse<ModelTestResult> test(@RequestBody Map<String, Object> body) {
        log.info("POST /api/model-configs/test - 连通性测试, id={}", body.get("id"));
        Long id = parseLong(body.get("id"));
        ModelTestResult result = modelConfigService.testConnection(
                id,
                getString(body, "provider"),
                getString(body, "model"),
                getString(body, "base_url"),
                getString(body, "api_key")
        );
        String msg = result.isSuccess() ? "连通性测试通过" : "连通性测试失败";
        return ApiResponse.success(msg, result);
    }

    private ModelConfig mapToConfig(Map<String, Object> body) {
        ModelConfig c = new ModelConfig();
        c.setSessionId(getString(body, "session_id"));
        c.setName(getString(body, "name"));
        c.setProvider(getString(body, "provider"));
        c.setModel(getString(body, "model"));
        c.setBaseUrl(getString(body, "base_url"));
        c.setApiKey(getString(body, "api_key"));
        c.setModelType(getString(body, "model_type") != null ? getString(body, "model_type") : "text");
        return c;
    }

    private String getString(Map<String, Object> map, String key) {
        Object v = map.get(key);
        return v != null ? v.toString() : null;
    }

    private Long parseLong(Object v) {
        if (v == null) return null;
        if (v instanceof Number n) return n.longValue();
        try {
            return Long.parseLong(v.toString());
        } catch (NumberFormatException e) {
            return null;
        }
    }
}
