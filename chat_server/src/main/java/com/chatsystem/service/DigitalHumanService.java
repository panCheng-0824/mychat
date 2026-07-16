package com.chatsystem.service;

import com.chatsystem.config.DigitalHumanProperties;
import com.chatsystem.model.DigitalHuman;
import com.chatsystem.repository.DigitalHumanRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.regex.Pattern;

@Service
public class DigitalHumanService {

    private static final Logger log = LoggerFactory.getLogger(DigitalHumanService.class);
    private static final Pattern AVATAR_NAME_PATTERN = Pattern.compile("^\\d{8}/[A-Za-z0-9_\\-]+$");

    private final DigitalHumanRepository repository;
    private final DigitalHumanProperties properties;
    private final OpenAvatarChatClient oacClient;

    public DigitalHumanService(DigitalHumanRepository repository,
                               DigitalHumanProperties properties,
                               OpenAvatarChatClient oacClient) {
        this.repository = repository;
        this.properties = properties;
        this.oacClient = oacClient;
    }

    public List<Map<String, Object>> list(String username) {
        return repository.findByUsername(username).stream()
                .map(d -> {
                    refreshDownloadProgress(d);
                    return toMap(require(d.getId(), username));
                })
                .toList();
    }

    public Map<String, Object> get(String id, String username) {
        DigitalHuman d = require(id, username);
        refreshDownloadProgress(d);
        return toMap(require(id, username));
    }

    public Map<String, Object> create(String username, Map<String, Object> body) {
        DigitalHuman d = new DigitalHuman();
        d.setId("dh_" + UUID.randomUUID().toString().replace("-", "").substring(0, 12));
        d.setUsername(username);
        applyBody(d, body, true);
        validateForSave(d, null);

        String now = Instant.now().toString();
        d.setCreatedAt(now);
        d.setUpdatedAt(now);
        d.setOnline(0);
        d.setResourceStatus(resourceExists(d.getAvatarName()) ? "ready" : "missing");
        d.setCacheStatus("none");
        d.setLastError("");

        repository.insert(d);
        log.info("创建数字人: id={}, code={}, user={}", d.getId(), d.getCode(), username);
        return toMap(d);
    }

    public Map<String, Object> update(String id, String username, Map<String, Object> body) {
        DigitalHuman d = require(id, username);
        applyBody(d, body, false);
        validateForSave(d, id);
        d.setUpdatedAt(Instant.now().toString());
        if (resourceExists(d.getAvatarName())) {
            if ("missing".equals(d.getResourceStatus()) || "error".equals(d.getResourceStatus())) {
                d.setResourceStatus("ready");
                d.setLastError("");
            }
        }
        repository.update(d);
        return toMap(d);
    }

    public void delete(String id, String username) {
        DigitalHuman d = require(id, username);
        if (d.getOnline() != null && d.getOnline() == 1) {
            throw new IllegalArgumentException("请先下线数字人再删除");
        }
        repository.delete(id, username);
    }

    /** 验证是否可下载（本地 + OAC 可达性预检） */
    public Map<String, Object> verifyDownload(String id, String username) {
        DigitalHuman d = require(id, username);
        syncResourceStatusFromDisk(d);
        boolean exists = resourceExists(d.getAvatarName());
        List<String> checks = new ArrayList<>();
        boolean canDownload = true;
        boolean oacUp = false;

        try {
            oacUp = oacClient.isHealthy();
        } catch (Exception e) {
            log.warn("验证时 OAC 健康检查异常: {}", e.getMessage());
        }
        if (!oacUp) {
            checks.add("OpenAvatarChat 未启动或不可达: " + properties.getOacBaseUrl());
            canDownload = false;
        }
        if (d.getEnabled() == null || d.getEnabled() != 1) {
            checks.add("数字人已禁用");
            canDownload = false;
        }
        if (d.getAvatarName() == null || !AVATAR_NAME_PATTERN.matcher(d.getAvatarName()).matches()) {
            checks.add("avatar_name 格式无效，应为 20250408/xxx");
            canDownload = false;
        }
        if (exists) {
            checks.add("本地资源已存在，无需重复下载");
            canDownload = false;
        }
        if (d.getAutoDownload() == null || d.getAutoDownload() != 1) {
            checks.add("未开启 auto_download，需手动触发下载");
        }

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("id", d.getId());
        result.put("code", d.getCode());
        result.put("avatar_name", d.getAvatarName());
        result.put("resource_exists", exists);
        result.put("resource_path", resolveResourcePath(d.getAvatarName()).toString());
        result.put("auto_download", d.getAutoDownload() != null && d.getAutoDownload() == 1);
        result.put("can_download", canDownload && !exists && oacUp);
        result.put("oac_up", oacUp);
        result.put("oac_base_url", properties.getOacBaseUrl());
        result.put("checks", checks);
        result.put("resource_status", d.getResourceStatus());
        return result;
    }

    /**
     * 触发下载：经 OAC HTTP 异步调用 download_avatar_model.py。
     * 立即返回 downloading，前端刷新/轮询 status 直至 ready。
     */
    public Map<String, Object> download(String id, String username) {
        DigitalHuman d = require(id, username);
        Map<String, Object> verify = verifyDownload(id, username);

        if (Boolean.TRUE.equals(verify.get("resource_exists"))) {
            d.setResourceStatus("ready");
            d.setLastError("");
            d.setUpdatedAt(Instant.now().toString());
            repository.update(d);
            return buildActionResult(d, "资源已存在", "ready", Map.of("skipped", true, "oac", true));
        }
        if (!Boolean.TRUE.equals(verify.get("oac_up"))) {
            throw new IllegalStateException("OpenAvatarChat 未启动，无法下载: " + properties.getOacBaseUrl());
        }
        if (!Boolean.TRUE.equals(verify.get("can_download"))
                && (d.getAutoDownload() == null || d.getAutoDownload() != 1)) {
            throw new IllegalArgumentException("无法下载：" + verify.get("checks"));
        }

        d.setResourceStatus("downloading");
        d.setLastError("");
        d.setUpdatedAt(Instant.now().toString());
        repository.update(d);

        try {
            Map<String, Object> oacResult = oacClient.startDownload(d.getAvatarName());
            String oacStatus = String.valueOf(oacResult.getOrDefault("status", "downloading"));
            if ("ready".equals(oacStatus)) {
                d.setResourceStatus("ready");
                d.setLastError("");
            } else if ("error".equals(oacStatus)) {
                d.setResourceStatus("error");
                d.setLastError(String.valueOf(oacResult.getOrDefault("error", "OAC 下载失败")));
            } else {
                d.setResourceStatus("downloading");
            }
            d.setUpdatedAt(Instant.now().toString());
            repository.update(d);

            log.info("数字人下载已提交 OAC: id={}, avatar={}, oac_status={}",
                    id, d.getAvatarName(), oacStatus);
            Map<String, Object> extra = new LinkedHashMap<>();
            extra.put("delegated", true);
            extra.put("oac", oacResult);
            return buildActionResult(d, "下载任务已提交到 OpenAvatarChat（异步）",
                    d.getResourceStatus(), extra);
        } catch (RuntimeException e) {
            d.setResourceStatus("error");
            d.setLastError(e.getMessage());
            d.setUpdatedAt(Instant.now().toString());
            repository.update(d);
            throw e;
        }
    }

    /** 上线：必须 OAC 已启动，且本地资源 ready */
    public Map<String, Object> online(String id, String username) {
        DigitalHuman d = require(id, username);
        if (d.getEnabled() == null || d.getEnabled() != 1) {
            throw new IllegalArgumentException("数字人已禁用，无法上线");
        }
        oacClient.requireHealthy();
        syncResourceStatusFromDisk(d);
        d = require(id, username);

        if (!resourceExists(d.getAvatarName())) {
            throw new IllegalArgumentException("资源未就绪，请先完成下载（当前状态: " + d.getResourceStatus() + "）");
        }

        Map<String, Object> oacResult = oacClient.online(d.getAvatarName());

        d.setOnline(1);
        d.setLastOnlineAt(Instant.now().toString());
        d.setUpdatedAt(Instant.now().toString());
        d.setResourceStatus("ready");
        d.setLastError("");
        if (d.getCacheInMemory() != null && d.getCacheInMemory() == 1) {
            d.setCacheStatus("warm");
        } else {
            d.setCacheStatus("none");
        }
        repository.update(d);
        log.info("数字人上线: id={}, code={}, avatar={}", id, d.getCode(), d.getAvatarName());
        Map<String, Object> extra = new LinkedHashMap<>();
        extra.put("online", true);
        extra.put("oac", oacResult);
        return buildActionResult(d, "已上线", d.getResourceStatus(), extra);
    }

    /**
     * 向前端播音对齐：把 PCM 注入 OAC 只驱动口型。
     * 调用方应先 arm 口型侦测，再调本方法，收到 lip-ready 后再播浏览器音频。
     */
    public Map<String, Object> injectAudio(String id, String username, Map<String, Object> body) {
        DigitalHuman d = require(id, username);
        Object audioObj = body != null ? body.get("audio_base64") : null;
        if (audioObj == null) {
            audioObj = body != null ? body.get("audioBase64") : null;
        }
        String audioBase64 = audioObj != null ? audioObj.toString().trim() : "";
        if (audioBase64.isEmpty()) {
            throw new IllegalArgumentException("audio_base64 不能为空");
        }

        int sampleRate = 24000;
        Object sr = body.get("sample_rate");
        if (sr == null) sr = body.get("sampleRate");
        if (sr instanceof Number n) {
            sampleRate = n.intValue();
        } else if (sr != null) {
            try {
                sampleRate = Integer.parseInt(sr.toString().trim());
            } catch (NumberFormatException ignored) {
                sampleRate = 24000;
            }
        }

        String text = "";
        Object textObj = body.get("text");
        if (textObj != null) text = textObj.toString();

        String agentName = "";
        Object agentObj = body.get("agent_name");
        if (agentObj == null) agentObj = body.get("agentName");
        if (agentObj != null) agentName = agentObj.toString();

        // 优先 body 指定，否则用数字人绑定的 avatar
        String avatarName = d.getAvatarName();
        Object av = body.get("avatar_name");
        if (av == null) av = body.get("avatarName");
        if (av != null && !av.toString().isBlank()) {
            avatarName = av.toString().trim();
        }

        log.info("数字人口型注入: id={}, avatar={}, agent={}, sampleRate={}, b64Len={}",
                id, avatarName, agentName, sampleRate, audioBase64.length());
        Map<String, Object> oac = oacClient.injectAudio(
                audioBase64, sampleRate, text, avatarName, agentName, true);

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("ok", true);
        result.put("id", d.getId());
        result.put("avatar_name", avatarName);
        result.put("sample_rate", sampleRate);
        result.put("oac", oac);
        return result;
    }

    /** 下线：通知 OAC 并更新本地状态；OAC 不可达时仍允许本地下线 */
    public Map<String, Object> offline(String id, String username) {
        DigitalHuman d = require(id, username);
        Map<String, Object> oacResult = Map.of();
        try {
            if (oacClient.isHealthy()) {
                oacResult = oacClient.offline(d.getAvatarName());
            } else {
                log.warn("OAC 不可达，仅本地下线: id={}", id);
            }
        } catch (Exception e) {
            log.warn("通知 OAC 下线失败，继续本地下线: id={}, err={}", id, e.getMessage());
        }

        d.setOnline(0);
        if (d.getCacheInMemory() != null && d.getCacheInMemory() == 1) {
            d.setCacheStatus("evicted");
        }
        d.setUpdatedAt(Instant.now().toString());
        repository.update(d);
        log.info("数字人下线: id={}, code={}", id, d.getCode());
        Map<String, Object> extra = new LinkedHashMap<>();
        extra.put("online", false);
        extra.put("oac", oacResult);
        return buildActionResult(d, "已下线", d.getResourceStatus(), extra);
    }

    /** 查询运行状态；若正在下载则向 OAC 同步进度；附带 inject 会话信息供舞台展示 */
    public Map<String, Object> status(String id, String username) {
        DigitalHuman d = require(id, username);
        refreshDownloadProgress(d);
        d = require(id, username);
        boolean exists = resourceExists(d.getAvatarName());
        Map<String, Object> result = toMap(d);
        result.put("resource_exists", exists);
        result.put("resource_path", resolveResourcePath(d.getAvatarName()).toString());
        result.put("is_online", d.getOnline() != null && d.getOnline() == 1);

        Map<String, Object> health = oacClient.getHealthDetail();
        boolean oacUp = Boolean.TRUE.equals(health.get("ok"));
        result.put("oac_up", oacUp);
        result.put("oac_base_url", oacClient.getBaseUrl());
        result.put("oac_active_avatar", health.get("active_avatar"));
        Object sessions = health.get("sessions");
        if (!(sessions instanceof List<?>)) {
            Map<String, Object> sess = oacClient.getSessions();
            sessions = sess.get("sessions");
            if (health.get("injector_loaded") == null) {
                health.put("injector_loaded", sess.get("injector_loaded"));
            }
            if (health.get("inject_state") == null) {
                health.put("inject_state", sess.get("inject_state"));
            }
            if (health.get("inject_hint") == null) {
                health.put("inject_hint", sess.get("inject_hint"));
            }
        }
        List<?> sessionList = sessions instanceof List<?> list ? list : List.of();
        result.put("oac_sessions", sessionList);
        boolean injectorLoaded = Boolean.TRUE.equals(health.get("injector_loaded"));
        // 旧版 OAC 无 injector_loaded：无法区分「未加载」与「已加载但未连」，只能按会话推断
        if (health.get("injector_loaded") == null) {
            injectorLoaded = !sessionList.isEmpty();
        }
        String injectState = health.get("inject_state") != null
                ? health.get("inject_state").toString()
                : null;
        if (injectState == null || injectState.isBlank()) {
            if (!oacUp) {
                injectState = "oac_down";
            } else if (!injectorLoaded) {
                injectState = "injector_missing";
            } else if (sessionList.isEmpty()) {
                injectState = "waiting_webrtc";
            } else {
                injectState = "ready";
            }
        }
        result.put("injector_loaded", injectorLoaded);
        result.put("inject_state", injectState);
        result.put("inject_hint", health.getOrDefault("inject_hint", defaultInjectHint(injectState, sessionList.size())));
        result.put("inject_ready", "ready".equals(injectState));
        result.put("display_url", trimSlash(oacClient.getBaseUrl()) + "/display");
        result.put("health_url", trimSlash(oacClient.getBaseUrl()) + "/control/health");
        result.put("sessions_url", trimSlash(oacClient.getBaseUrl()) + "/control/sessions");
        return result;
    }

    private static String defaultInjectHint(String injectState, int sessionCount) {
        return switch (injectState) {
            case "ready" -> "可注入 · " + sessionCount + " 个会话";
            case "waiting_webrtc" -> "Injector 已加载，等待展示页 WebRTC 连接";
            case "injector_missing" -> "未加载 ExternalInjector，请用含该 Handler 的配置重启 OAC";
            case "oac_down" -> "OAC 离线";
            default -> "状态未知";
        };
    }

    private static String trimSlash(String url) {
        if (url == null) return "";
        return url.endsWith("/") ? url.substring(0, url.length() - 1) : url;
    }

    /** 下载中时向 OAC 拉取状态并回写 DB */
    private void refreshDownloadProgress(DigitalHuman d) {
        String rs = d.getResourceStatus();
        if (!"downloading".equals(rs) && !"pending".equals(rs)) {
            syncResourceStatusFromDisk(d);
            return;
        }
        try {
            if (!oacClient.isHealthy()) {
                return;
            }
            Map<String, Object> st = oacClient.getDownloadStatus(d.getAvatarName());
            String status = String.valueOf(st.getOrDefault("status", ""));
            if ("ready".equals(status) || Boolean.TRUE.equals(st.get("resource_exists"))) {
                d.setResourceStatus("ready");
                d.setLastError("");
                d.setUpdatedAt(Instant.now().toString());
                repository.update(d);
            } else if ("error".equals(status)) {
                d.setResourceStatus("error");
                d.setLastError(String.valueOf(st.getOrDefault("error", "下载失败")));
                d.setUpdatedAt(Instant.now().toString());
                repository.update(d);
            } else if ("downloading".equals(status) || "queued".equals(status)) {
                d.setResourceStatus("downloading");
                d.setUpdatedAt(Instant.now().toString());
                repository.update(d);
            }
        } catch (Exception e) {
            log.warn("同步 OAC 下载进度失败: avatar={}, err={}", d.getAvatarName(), e.getMessage());
        }
        syncResourceStatusFromDisk(d);
    }

    private void syncResourceStatusFromDisk(DigitalHuman d) {
        if (resourceExists(d.getAvatarName())) {
            if (!"ready".equals(d.getResourceStatus())) {
                d.setResourceStatus("ready");
                d.setLastError("");
                d.setUpdatedAt(Instant.now().toString());
                repository.update(d);
            }
        }
    }

    private DigitalHuman require(String id, String username) {
        return repository.findByIdAndUsername(id, username)
                .orElseThrow(() -> new IllegalArgumentException("数字人不存在"));
    }

    private void applyBody(DigitalHuman d, Map<String, Object> body, boolean isCreate) {
        if (isCreate || body.containsKey("code")) {
            d.setCode(getString(body, "code"));
        }
        if (isCreate || body.containsKey("name")) {
            d.setName(getString(body, "name"));
        }
        if (body.containsKey("description")) d.setDescription(getString(body, "description"));
        if (body.containsKey("preview_url")) d.setPreviewUrl(getString(body, "preview_url"));
        if (body.containsKey("tags")) d.setTags(getString(body, "tags"));
        if (body.containsKey("engine")) d.setEngine(getString(body, "engine"));
        if (body.containsKey("avatar_name")) d.setAvatarName(getString(body, "avatar_name"));
        if (body.containsKey("provider")) d.setProvider(getString(body, "provider"));
        if (body.containsKey("provider_repo")) d.setProviderRepo(getString(body, "provider_repo"));
        if (body.containsKey("fps")) d.setFps(parseInt(body.get("fps"), 25));
        if (body.containsKey("use_gpu")) d.setUseGpu(parseBoolInt(body.get("use_gpu")));
        if (body.containsKey("enable_fast_mode")) d.setEnableFastMode(parseBoolInt(body.get("enable_fast_mode")));
        if (body.containsKey("debug")) d.setDebug(parseBoolInt(body.get("debug")));
        if (body.containsKey("sample_rate")) d.setSampleRate(parseInt(body.get("sample_rate"), 24000));
        if (body.containsKey("auto_download")) d.setAutoDownload(parseBoolInt(body.get("auto_download"), 1));
        if (body.containsKey("cache_in_memory")) d.setCacheInMemory(parseBoolInt(body.get("cache_in_memory")));
        if (body.containsKey("enabled")) d.setEnabled(parseBoolInt(body.get("enabled"), 1));
        if (body.containsKey("agent_id")) d.setAgentId(parseLong(body.get("agent_id")));
        if (body.containsKey("is_default")) d.setIsDefault(parseBoolInt(body.get("is_default")));
        if (body.containsKey("sort_order")) d.setSortOrder(parseInt(body.get("sort_order"), 0));

        if (d.getEngine() == null || d.getEngine().isBlank()) d.setEngine("liteavatar");
        if (d.getProvider() == null || d.getProvider().isBlank()) d.setProvider("modelscope");
        if (d.getProviderRepo() == null || d.getProviderRepo().isBlank()) {
            d.setProviderRepo("HumanAIGC-Engineering/LiteAvatarGallery");
        }
        if (d.getFps() == null) d.setFps(25);
        if (d.getUseGpu() == null) d.setUseGpu(0);
        if (d.getEnableFastMode() == null) d.setEnableFastMode(0);
        if (d.getDebug() == null) d.setDebug(0);
        if (d.getSampleRate() == null) d.setSampleRate(24000);
        if (d.getAutoDownload() == null) d.setAutoDownload(1);
        if (d.getCacheInMemory() == null) d.setCacheInMemory(0);
        if (d.getEnabled() == null) d.setEnabled(1);
        if (d.getIsDefault() == null) d.setIsDefault(0);
        if (d.getSortOrder() == null) d.setSortOrder(0);
    }

    private void validateForSave(DigitalHuman d, String excludeId) {
        if (d.getCode() == null || d.getCode().isBlank()) {
            throw new IllegalArgumentException("code 不能为空");
        }
        if (!d.getCode().matches("^[a-zA-Z0-9_\\-]{2,32}$")) {
            throw new IllegalArgumentException("code 仅允许字母、数字、下划线、连字符，2-32 位");
        }
        if (d.getName() == null || d.getName().isBlank()) {
            throw new IllegalArgumentException("名称不能为空");
        }
        if (d.getAvatarName() == null || !AVATAR_NAME_PATTERN.matcher(d.getAvatarName()).matches()) {
            throw new IllegalArgumentException("avatar_name 格式无效，示例：20250408/P1Rr_dybRx_5f4FvVWsSG1hQ");
        }
        if (repository.existsByCode(d.getUsername(), d.getCode(), excludeId)) {
            throw new IllegalArgumentException("code 已存在: " + d.getCode());
        }
    }

    private boolean resourceExists(String avatarName) {
        if (avatarName == null || avatarName.isBlank()) return false;
        return Files.isDirectory(resolveResourcePath(avatarName));
    }

    private Path resolveResourcePath(String avatarName) {
        return Path.of(properties.getResourceBasePath()).resolve(avatarName).normalize();
    }

    private Map<String, Object> buildActionResult(DigitalHuman d, String message, String resourceStatus,
                                                   Map<String, Object> extra) {
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("id", d.getId());
        result.put("code", d.getCode());
        result.put("message", message);
        result.put("online", d.getOnline() != null && d.getOnline() == 1);
        result.put("resource_status", resourceStatus);
        result.put("cache_status", d.getCacheStatus());
        result.put("last_error", d.getLastError());
        result.putAll(extra);
        return result;
    }

    private Map<String, Object> toMap(DigitalHuman d) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", d.getId());
        m.put("username", d.getUsername());
        m.put("code", d.getCode());
        m.put("name", d.getName());
        m.put("description", d.getDescription());
        m.put("preview_url", d.getPreviewUrl());
        m.put("tags", d.getTags());
        m.put("engine", d.getEngine());
        m.put("avatar_name", d.getAvatarName());
        m.put("provider", d.getProvider());
        m.put("provider_repo", d.getProviderRepo());
        m.put("fps", d.getFps());
        m.put("use_gpu", d.getUseGpu());
        m.put("enable_fast_mode", d.getEnableFastMode());
        m.put("debug", d.getDebug());
        m.put("sample_rate", d.getSampleRate());
        m.put("auto_download", d.getAutoDownload());
        m.put("cache_in_memory", d.getCacheInMemory());
        m.put("online", d.getOnline());
        m.put("enabled", d.getEnabled());
        m.put("agent_id", d.getAgentId());
        m.put("is_default", d.getIsDefault());
        m.put("sort_order", d.getSortOrder());
        m.put("resource_status", d.getResourceStatus());
        m.put("cache_status", d.getCacheStatus());
        m.put("last_error", d.getLastError());
        m.put("created_at", d.getCreatedAt());
        m.put("updated_at", d.getUpdatedAt());
        m.put("last_online_at", d.getLastOnlineAt());
        m.put("last_used_at", d.getLastUsedAt());
        m.put("is_online", d.getOnline() != null && d.getOnline() == 1);
        return m;
    }

    private static String getString(Map<String, Object> body, String key) {
        Object v = body.get(key);
        return v == null ? "" : v.toString().trim();
    }

    private static Integer parseInt(Object v, int defaultVal) {
        if (v == null || v.toString().isBlank()) return defaultVal;
        if (v instanceof Number n) return n.intValue();
        return Integer.parseInt(v.toString());
    }

    private static Long parseLong(Object v) {
        if (v == null || v.toString().isBlank()) return null;
        if (v instanceof Number n) return n.longValue();
        return Long.parseLong(v.toString());
    }

    private static int parseBoolInt(Object v) {
        return parseBoolInt(v, 0);
    }

    private static int parseBoolInt(Object v, int defaultVal) {
        if (v == null) return defaultVal;
        if (v instanceof Boolean b) return b ? 1 : 0;
        if (v instanceof Number n) return n.intValue() != 0 ? 1 : 0;
        String s = v.toString().trim();
        if ("true".equalsIgnoreCase(s) || "1".equals(s)) return 1;
        if ("false".equalsIgnoreCase(s) || "0".equals(s)) return 0;
        return defaultVal;
    }
}
