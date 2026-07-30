package com.chatsystem.service;

import com.chatsystem.config.DigitalHumanProperties;
import com.chatsystem.model.DigitalHuman;
import com.chatsystem.model.LiveactGenerationRecord;
import com.chatsystem.repository.DigitalHumanRepository;
import com.chatsystem.service.LiveactGenerationRecordService;
import com.chatsystem.service.MinioStorageService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.regex.Pattern;

@Service
public class DigitalHumanService {

    private static final Logger log = LoggerFactory.getLogger(DigitalHumanService.class);
    private static final Pattern AVATAR_NAME_PATTERN = Pattern.compile("^\\d{8}/[A-Za-z0-9_\\-]+$");

    private final DigitalHumanRepository repository;
    private final DigitalHumanProperties properties;
    private final OpenAvatarChatClient oacClient;
    private final LiveActClient liveActClient;
    private final LiveactGenerationRecordService recordService;
    private final MinioStorageService minioStorage;

    public DigitalHumanService(DigitalHumanRepository repository,
                               DigitalHumanProperties properties,
                               OpenAvatarChatClient oacClient,
                               LiveActClient liveActClient,
                               LiveactGenerationRecordService recordService,
                               MinioStorageService minioStorage) {
        this.repository = repository;
        this.properties = properties;
        this.oacClient = oacClient;
        this.liveActClient = liveActClient;
        this.recordService = recordService;
        this.minioStorage = minioStorage;
    }

    public List<Map<String, Object>> list(String username) {
        Map<String, Object> health = oacClient.getHealthDetail();
        boolean oacUp = Boolean.TRUE.equals(health.get("ok"));
        boolean supportsInstances = supportsInstanceRegistry(health);
        Set<String> onlineInstanceIds = supportsInstances
                ? extractOnlineInstanceIds(health.get("instances"))
                : Set.of();
        Map<String, Map<String, Object>> instanceById = supportsInstances
                ? extractInstancesById(health.get("instances"))
                : Map.of();
        String legacyActiveAvatar = health.get("active_avatar") != null
                ? String.valueOf(health.get("active_avatar")).trim()
                : "";

        return repository.findByUsername(username).stream()
                .map(d -> reconcileAndToMap(
                        d, username, oacUp, supportsInstances,
                        onlineInstanceIds, legacyActiveAvatar, instanceById))
                .toList();
    }

    public Map<String, Object> get(String id, String username) {
        DigitalHuman d = require(id, username);
        Map<String, Object> health = oacClient.getHealthDetail();
        boolean oacUp = Boolean.TRUE.equals(health.get("ok"));
        boolean supportsInstances = supportsInstanceRegistry(health);
        Set<String> onlineInstanceIds = supportsInstances
                ? extractOnlineInstanceIds(health.get("instances"))
                : Set.of();
        Map<String, Map<String, Object>> instanceById = supportsInstances
                ? extractInstancesById(health.get("instances"))
                : Map.of();
        String legacyActiveAvatar = health.get("active_avatar") != null
                ? String.valueOf(health.get("active_avatar")).trim()
                : "";
        return reconcileAndToMap(
                d, username, oacUp, supportsInstances,
                onlineInstanceIds, legacyActiveAvatar, instanceById);
    }

    /** 新版 OAC health 含 instances；旧版只有单一 active_avatar */
    private static boolean supportsInstanceRegistry(Map<String, Object> health) {
        if (health == null) return false;
        return health.containsKey("instances") || health.containsKey("instance_count");
    }

    /**
     * 对账单个数字人状态：磁盘资源 + OAC 实例表，并回写 DB online 标志。
     * 供列表/详情定时刷新，保证卡片右上角状态准确。
     * <p>★ 直接接收 DigitalHuman 对象，避免重复 DB 查询。
     */
    private Map<String, Object> reconcileAndToMap(
            DigitalHuman d,
            String username,
            boolean oacUp,
            boolean supportsInstances,
            Set<String> onlineInstanceIds,
            String legacyActiveAvatar,
            Map<String, Map<String, Object>> instanceById) {
        // Live2D / LiveAct：纯 DB 状态，跳过 OAC 对账
        if ("live2d".equalsIgnoreCase(d.getEngine()) || "liveact".equalsIgnoreCase(d.getEngine())) {
            boolean isOnline = d.getOnline() != null && d.getOnline() == 1;
            Map<String, Object> m = toMap(d);
            m.put("is_online", isOnline);
            m.put("instance_online", false);
            m.put("oac_up", false);
            m.put("oac_supports_instances", false);
            m.put("resource_exists", true);
            String engineLabel = "liveact".equalsIgnoreCase(d.getEngine()) ? "LiveAct" : "";
            m.put("status_label", isOnline ? ("在线" + engineLabel) : "已下线");
            m.put("verified_at", Instant.now().toString());
            return m;
        }

        refreshDownloadProgress(d);

        boolean resourceExists = resourceExists(d.getAvatarName());
        if (resourceExists && ("missing".equals(d.getResourceStatus()) || "error".equals(d.getResourceStatus()))) {
            d.setResourceStatus("ready");
            d.setLastError("");
            d.setUpdatedAt(Instant.now().toString());
            repository.update(d);
        } else if (!resourceExists
                && !"downloading".equals(d.getResourceStatus())
                && !"pending".equals(d.getResourceStatus())
                && !"error".equals(d.getResourceStatus())) {
            if (!"missing".equals(d.getResourceStatus())) {
                d.setResourceStatus("missing");
                d.setUpdatedAt(Instant.now().toString());
                repository.update(d);
            }
        }

        boolean dbOnline = d.getOnline() != null && d.getOnline() == 1;
        boolean instanceOnline;
        boolean displayOnline;

        if (!oacUp) {
            instanceOnline = false;
            displayOnline = false;
        } else if (supportsInstances) {
            // 新版：以实例表为准，并回写 DB
            instanceOnline = onlineInstanceIds.contains(d.getId());
            int desired = instanceOnline ? 1 : 0;
            Integer current = d.getOnline();
            if (current == null || current != desired) {
                d.setOnline(desired);
                if (desired == 0
                        && d.getCacheInMemory() != null
                        && d.getCacheInMemory() == 1) {
                    d.setCacheStatus("evicted");
                }
                d.setUpdatedAt(Instant.now().toString());
                repository.update(d);
                log.debug("数字人对账同步 online: id={}, online={}", d.getId(), desired);
            }
            displayOnline = instanceOnline;
        } else {
            // 旧版 OAC：没有实例表，不能把「无 instances」当成全员离线去清 DB
            instanceOnline = dbOnline;
            boolean matchesActive = legacyActiveAvatar != null
                    && !legacyActiveAvatar.isBlank()
                    && legacyActiveAvatar.equals(d.getAvatarName());
            // DB 已上线，或当前全局 active_avatar 就是本卡 → 显示在线
            displayOnline = dbOnline || matchesActive;
            if (matchesActive && !dbOnline) {
                d.setOnline(1);
                d.setUpdatedAt(Instant.now().toString());
                repository.update(d);
            }
        }

        d = require(d.getId(), username);
        Map<String, Object> oacInstance = instanceById != null ? instanceById.get(d.getId()) : null;
        if (oacUp && displayOnline && oacInstance != null) {
            mergeMemoryStatusFromOac(d, oacInstance);
            d = require(d.getId(), username);
        }

        Map<String, Object> m = toMap(d);
        m.put("is_online", displayOnline);
        m.put("instance_online", instanceOnline);
        m.put("oac_up", oacUp);
        m.put("oac_supports_instances", supportsInstances);
        m.put("resource_exists", resourceExists);
        if (oacInstance != null) {
            putIfPresent(m, oacInstance, "memory_status");
            putIfPresent(m, oacInstance, "memory_label");
            putIfPresent(m, oacInstance, "loaded_in_memory");
            putIfPresent(m, oacInstance, "warm_worker_index");
            putIfPresent(m, oacInstance, "session_count");
        }
        m.put("status_label", buildStatusLabel(d, displayOnline, oacUp, resourceExists, oacInstance));
        m.put("verified_at", Instant.now().toString());
        return m;
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Map<String, Object>> extractInstancesById(Object instancesObj) {
        Map<String, Map<String, Object>> out = new LinkedHashMap<>();
        if (!(instancesObj instanceof List<?> list)) {
            return out;
        }
        for (Object item : list) {
            if (item instanceof Map<?, ?> map) {
                Object dh = map.get("digital_human_id");
                if (dh != null && !dh.toString().isBlank()) {
                    out.put(dh.toString().trim(), (Map<String, Object>) map);
                }
            }
        }
        return out;
    }

    private static void putIfPresent(Map<String, Object> target, Map<String, Object> source, String key) {
        if (source.containsKey(key) && source.get(key) != null) {
            target.put(key, source.get(key));
        }
    }

    /** 用 OAC 实例的驻内存状态回写 DB cache_status，供列表展示 */
    private void mergeMemoryStatusFromOac(DigitalHuman d, Map<String, Object> oacInstance) {
        Object ms = oacInstance.get("memory_status");
        if (ms == null) {
            return;
        }
        String memoryStatus = String.valueOf(ms).trim();
        String desiredCache;
        if ("loaded".equals(memoryStatus)) {
            desiredCache = "warm";
        } else if ("loading".equals(memoryStatus)) {
            desiredCache = "pending";
        } else {
            desiredCache = "none";
        }
        if (!desiredCache.equals(d.getCacheStatus())) {
            d.setCacheStatus(desiredCache);
            d.setUpdatedAt(Instant.now().toString());
            repository.update(d);
        }
    }

    private static Set<String> extractOnlineInstanceIds(Object instancesObj) {
        Set<String> ids = new java.util.HashSet<>();
        if (!(instancesObj instanceof List<?> list)) {
            return ids;
        }
        for (Object item : list) {
            if (item instanceof Map<?, ?> map) {
                Object dh = map.get("digital_human_id");
                if (dh != null && !dh.toString().isBlank()) {
                    ids.add(dh.toString().trim());
                }
            }
        }
        return ids;
    }

    private static String buildStatusLabel(
            DigitalHuman d,
            boolean displayOnline,
            boolean oacUp,
            boolean resourceExists,
            Map<String, Object> oacInstance) {
        if (d.getEnabled() == null || d.getEnabled() != 1) {
            return "已禁用";
        }
        if (!oacUp) {
            if (d.getOnline() != null && d.getOnline() == 1) {
                return "OAC离线";
            }
            // fall through to resource status
        } else if (displayOnline) {
            if (oacInstance != null && oacInstance.get("memory_label") != null) {
                String memLabel = String.valueOf(oacInstance.get("memory_label")).trim();
                if (!memLabel.isBlank()) {
                    return "在线·" + memLabel;
                }
            }
            return "在线";
        }
        String rs = d.getResourceStatus();
        if ("downloading".equals(rs) || "pending".equals(rs)) {
            return "下载中";
        }
        if ("error".equals(rs)) {
            return "异常";
        }
        if (resourceExists || "ready".equals(rs)) {
            return "资源就绪";
        }
        return "未下载";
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

        Map<String, Object> result = toMap(d);
        // 创建时若缺资源且开启自动下载 → 异步排队
        if (!resourceExists(d.getAvatarName())
                && d.getAutoDownload() != null && d.getAutoDownload() == 1
                && d.getEnabled() != null && d.getEnabled() == 1) {
            try {
                if (oacClient.isHealthy()) {
                    Map<String, Object> dl = submitDownload(d, true);
                    result = toMap(require(d.getId(), username));
                    result.put("auto_download_started", true);
                    result.put("download", dl);
                    result.put("message", "已创建，资源缺失已自动开始下载");
                } else {
                    result.put("auto_download_started", false);
                    result.put("message", "已创建，OAC 未启动，未能自动下载");
                }
            } catch (Exception e) {
                log.warn("创建后自动下载失败: id={}, err={}", d.getId(), e.getMessage());
                result = toMap(require(d.getId(), username));
                result.put("auto_download_started", false);
                result.put("auto_download_error", e.getMessage());
                result.put("message", "已创建，自动下载失败: " + e.getMessage());
            }
        }
        return result;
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

        Map<String, Object> result = toMap(d);
        // 更新后若资源仍缺失且开启自动下载 → 尝试排队
        if (!resourceExists(d.getAvatarName())
                && d.getAutoDownload() != null && d.getAutoDownload() == 1
                && d.getEnabled() != null && d.getEnabled() == 1
                && !"downloading".equals(d.getResourceStatus())
                && !"pending".equals(d.getResourceStatus())) {
            try {
                if (oacClient.isHealthy()) {
                    Map<String, Object> dl = submitDownload(d, true);
                    result = toMap(require(id, username));
                    result.put("auto_download_started", true);
                    result.put("download", dl);
                    result.put("message", "已更新，资源缺失已自动开始下载");
                }
            } catch (Exception e) {
                log.warn("更新后自动下载失败: id={}, err={}", id, e.getMessage());
                result = toMap(require(id, username));
                result.put("auto_download_error", e.getMessage());
            }
        }
        return result;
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
        if ("live2d".equalsIgnoreCase(d.getEngine())) {
            throw new IllegalArgumentException("Live2D 数字人无需验证下载");
        }
        syncResourceStatusFromDisk(d);
        d = require(id, username);
        boolean exists = resourceExists(d.getAvatarName());
        boolean autoDownload = d.getAutoDownload() != null && d.getAutoDownload() == 1;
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
        if (!exists && !autoDownload) {
            checks.add("未开启「资源缺失时自动下载」，需手动点下载");
        } else if (!exists && autoDownload) {
            checks.add("已开启自动下载：上线/创建时若缺资源会自动排队下载");
        }

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("id", d.getId());
        result.put("code", d.getCode());
        result.put("avatar_name", d.getAvatarName());
        result.put("resource_exists", exists);
        result.put("resource_path", resolveResourcePath(d.getAvatarName()).toString());
        result.put("auto_download", autoDownload);
        // 手动下载能力：与 auto_download 开关无关
        result.put("can_download", canDownload);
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
        if ("live2d".equalsIgnoreCase(d.getEngine())) {
            throw new IllegalArgumentException("Live2D 数字人无需下载，模型为本地静态资源");
        }
        if (d.getEnabled() == null || d.getEnabled() != 1) {
            throw new IllegalArgumentException("数字人已禁用，无法下载");
        }
        syncResourceStatusFromDisk(d);
        d = require(id, username);

        if (resourceExists(d.getAvatarName())) {
            d.setResourceStatus("ready");
            d.setLastError("");
            d.setUpdatedAt(Instant.now().toString());
            repository.update(d);
            return buildActionResult(d, "资源已存在", "ready", Map.of("skipped", true, "oac", true));
        }
        if (!oacClient.isHealthy()) {
            throw new IllegalStateException("OpenAvatarChat 未启动，无法下载: " + properties.getOacBaseUrl());
        }
        if (d.getAvatarName() == null || !AVATAR_NAME_PATTERN.matcher(d.getAvatarName()).matches()) {
            throw new IllegalArgumentException("avatar_name 格式无效，示例：20250408/P1Rr_dybRx_5f4FvVWsSG1hQ");
        }

        return submitDownload(d, false);
    }

    /**
     * 上线：LiteAvatar — 资源就绪后在 OAC 注册实例；Live2D — 仅设置 DB 状态。
     * 若资源缺失且开启 auto_download，则自动排队下载并返回「下载中、尚未上线」。
     */
    public Map<String, Object> online(String id, String username) {
        DigitalHuman d = require(id, username);
        if (d.getEnabled() == null || d.getEnabled() != 1) {
            throw new IllegalArgumentException("数字人已禁用，无法上线");
        }

        // Live2D / LiveAct：纯状态位，无需 OAC
        if ("live2d".equalsIgnoreCase(d.getEngine()) || "liveact".equalsIgnoreCase(d.getEngine())) {
            String engineLabel = "liveact".equalsIgnoreCase(d.getEngine()) ? "（LiveAct）" : "（Live2D）";
            d.setOnline(1);
            d.setLastOnlineAt(Instant.now().toString());
            d.setUpdatedAt(Instant.now().toString());
            d.setResourceStatus("ready");
            d.setLastError("");
            repository.update(d);
            log.info("{} 数字人上线: id={}, code={}", 
                    "liveact".equalsIgnoreCase(d.getEngine()) ? "LiveAct" : "Live2D",
                    id, d.getCode());
            Map<String, Object> extra = new LinkedHashMap<>();
            extra.put("online", true);
            return buildActionResult(d, "已上线" + engineLabel, "ready", extra);
        }

        // LiteAvatar 路径：需要 OAC
        oacClient.requireHealthy();
        syncResourceStatusFromDisk(d);
        d = require(id, username);

        if (!resourceExists(d.getAvatarName())) {
            boolean autoDownload = d.getAutoDownload() != null && d.getAutoDownload() == 1;
            if (!autoDownload) {
                throw new IllegalArgumentException(
                        "资源未就绪，请先完成下载（当前状态: " + d.getResourceStatus() + "）");
            }
            // 已在下载中：不重复提交，提示等待
            String rs = d.getResourceStatus();
            if ("downloading".equals(rs) || "pending".equals(rs)) {
                Map<String, Object> extra = new LinkedHashMap<>();
                extra.put("online", false);
                extra.put("auto_download_started", true);
                extra.put("auto_download_in_progress", true);
                return buildActionResult(d,
                        "资源下载中，请稍候再上线",
                        d.getResourceStatus(),
                        extra);
            }
            Map<String, Object> dl = submitDownload(d, true);
            Map<String, Object> extra = new LinkedHashMap<>();
            extra.put("online", false);
            extra.put("auto_download_started", true);
            extra.put("download", dl);
            d = require(id, username);
            return buildActionResult(d,
                    "资源缺失，已自动开始下载，完成后请再次上线",
                    d.getResourceStatus(),
                    extra);
        }

        boolean cacheInMemory = d.getCacheInMemory() != null && d.getCacheInMemory() == 1;
        Map<String, Object> oacResult = oacClient.online(d.getId(), d.getAvatarName(), cacheInMemory);
        boolean oacSupportsWarm = oacResult.containsKey("warmed") || oacResult.containsKey("instance");
        boolean warmed = Boolean.TRUE.equals(oacResult.get("warmed"));
        boolean warmPending = Boolean.TRUE.equals(oacResult.get("warm_pending"));

        d.setOnline(1);
        d.setLastOnlineAt(Instant.now().toString());
        d.setUpdatedAt(Instant.now().toString());
        d.setResourceStatus("ready");
        d.setLastError("");
        if (cacheInMemory) {
            if (!oacSupportsWarm) {
                // 旧版 OAC：无预热能力，不标失败
                d.setCacheStatus("none");
            } else if (warmed) {
                d.setCacheStatus("warm");
            } else if (warmPending) {
                d.setCacheStatus("pending");
            } else {
                d.setCacheStatus("pending");
                if (oacResult.get("warm_error") != null) {
                    d.setLastError("预热失败: " + oacResult.get("warm_error"));
                }
            }
        } else {
            d.setCacheStatus("none");
        }
        repository.update(d);
        log.info("数字人上线: id={}, code={}, avatar={}, cache={}, supportsWarm={}, warmed={}, warmPending={}",
                id, d.getCode(), d.getAvatarName(), cacheInMemory, oacSupportsWarm,
                oacResult.get("warmed"), warmPending);
        Map<String, Object> extra = new LinkedHashMap<>();
        extra.put("online", true);
        extra.put("cache_in_memory", cacheInMemory);
        extra.put("warmed", warmed);
        extra.put("warm_pending", warmPending);
        extra.put("oac_supports_warm", oacSupportsWarm);
        extra.put("oac", oacResult);
        String msg = "已上线";
        if (cacheInMemory) {
            if (!oacSupportsWarm) {
                msg = "已上线（当前 OAC 未升级，常驻预热不可用，请重启 OpenAvatarChat 加载新代码）";
            } else if (warmed) {
                msg = "已上线并预热常驻 worker";
            } else if (warmPending) {
                msg = "已上线，正在后台预热（可先打开展示页）";
            } else {
                String warmErr = oacResult.get("warm_error") != null
                        ? String.valueOf(oacResult.get("warm_error"))
                        : "未知原因";
                msg = "已上线（常驻预热未成功: " + warmErr + "；展示页连接时仍会加载）";
            }
        }
        return buildActionResult(d, msg, d.getResourceStatus(), extra);
    }

    /**
     * 向前端播音对齐：把 PCM 注入 OAC 只驱动口型。
     * 调用方应先 arm 口型侦测，再调本方法，收到 lip-ready 后再播浏览器音频。
     */
    public Map<String, Object> injectAudio(String id, String username, Map<String, Object> body) {
        DigitalHuman d = require(id, username);
        if ("live2d".equalsIgnoreCase(d.getEngine())) {
            throw new IllegalArgumentException("Live2D 数字人暂不支持口型注入");
        }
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
                audioBase64, sampleRate, text, avatarName, agentName, true, id);

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("ok", true);
        result.put("id", d.getId());
        result.put("avatar_name", avatarName);
        result.put("sample_rate", sampleRate);
        result.put("oac", oac);
        return result;
    }

    /** 下线：LiteAvatar — 通知 OAC 并更新本地状态；Live2D — 仅更新 DB */
    public Map<String, Object> offline(String id, String username) {
        DigitalHuman d = require(id, username);

        // Live2D / LiveAct：纯状态位，无需 OAC
        if ("live2d".equalsIgnoreCase(d.getEngine()) || "liveact".equalsIgnoreCase(d.getEngine())) {
            String engineLabel = "liveact".equalsIgnoreCase(d.getEngine()) ? "（LiveAct）" : "（Live2D）";
            d.setOnline(0);
            d.setUpdatedAt(Instant.now().toString());
            repository.update(d);
            log.info("{} 数字人下线: id={}, code={}", 
                    "liveact".equalsIgnoreCase(d.getEngine()) ? "LiveAct" : "Live2D",
                    id, d.getCode());
            Map<String, Object> extra = new LinkedHashMap<>();
            extra.put("online", false);
            return buildActionResult(d, "已下线" + engineLabel, d.getResourceStatus(), extra);
        }

        // LiteAvatar 路径
        Map<String, Object> oacResult = Map.of();
        try {
            if (oacClient.isHealthy()) {
                oacResult = oacClient.offline(d.getId(), d.getAvatarName());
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

    /** 查询运行状态；Live2D 只返回 DB 状态，LiteAvatar 含 OAC 详情 */
    public Map<String, Object> status(String id, String username) {
        DigitalHuman d = require(id, username);

        // Live2D / LiveAct：纯 DB 状态，无需 OAC
        if ("live2d".equalsIgnoreCase(d.getEngine()) || "liveact".equalsIgnoreCase(d.getEngine())) {
            boolean isOnline = d.getOnline() != null && d.getOnline() == 1;
            Map<String, Object> result = toMap(d);
            result.put("is_online", isOnline);
            result.put("oac_up", false);
            result.put("inject_state", "n/a");
            result.put("inject_hint", "Live2D 无需 OAC");
            result.put("inject_ready", false);
            result.put("display_url", "");
            result.put("status_label", isOnline ? "在线" : "已下线");
            result.put("verified_at", Instant.now().toString());
            return result;
        }

        // LiteAvatar 路径
        refreshDownloadProgress(d);

        boolean exists = resourceExists(d.getAvatarName());
        Map<String, Object> result = toMap(d);
        result.put("resource_exists", exists);
        result.put("resource_path", resolveResourcePath(d.getAvatarName()).toString());

        Map<String, Object> health = oacClient.getHealthDetail();
        boolean oacUp = Boolean.TRUE.equals(health.get("ok"));
        result.put("oac_up", oacUp);
        result.put("oac_base_url", oacClient.getBaseUrl());

        // 按数字人编号查实例状态（上线 = 实例表已注册）
        Map<String, Object> instance = oacUp
                ? oacClient.getInstanceStatus(d.getId())
                : Map.of("ok", false, "online", false);
        boolean instanceOnline;
        if (!oacUp) {
            instanceOnline = false;
        } else if (Boolean.TRUE.equals(instance.get("ok"))) {
            instanceOnline = Boolean.TRUE.equals(instance.get("online"));
        } else {
            // 旧版 OAC 无 instance API 时回退 DB
            instanceOnline = d.getOnline() != null && d.getOnline() == 1;
        }

        Object activeAvatars = health.get("active_avatars");
        result.put("oac_active_avatars", activeAvatars != null ? activeAvatars : List.of());
        result.put("oac_active_avatar", health.get("active_avatar"));
        result.put("oac_instances", health.get("instances"));
        result.put("oac_instance", instance);
        result.put("instance_online", instanceOnline);
        result.put("is_online", instanceOnline);

        // OAC 实例驻内存状态回写 DB，并透出给前端
        if (instanceOnline && instance.get("memory_status") != null) {
            mergeMemoryStatusFromOac(d, instance);
            d = require(id, username);
            putIfPresent(result, instance, "memory_status");
            putIfPresent(result, instance, "memory_label");
            putIfPresent(result, instance, "loaded_in_memory");
            putIfPresent(result, instance, "warm_worker_index");
            result.put("cache_status", d.getCacheStatus());
            result.put(
                    "status_label",
                    buildStatusLabel(d, instanceOnline, oacUp, exists, instance));
        } else {
            Object oacCacheStatus = instance.get("cache_status");
            if (oacCacheStatus != null) {
                String cs = String.valueOf(oacCacheStatus);
                if (!cs.isBlank() && !cs.equals(d.getCacheStatus())) {
                    d.setCacheStatus(cs);
                    d.setUpdatedAt(Instant.now().toString());
                    repository.update(d);
                    result.put("cache_status", cs);
                }
            }
        }

        Object sessions = instance.get("session_ids");
        if (!(sessions instanceof List<?>)) {
            sessions = health.get("sessions");
        }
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

        String injectState;
        if (!oacUp) {
            injectState = "oac_down";
        } else if (!instanceOnline) {
            injectState = "offline";
        } else if (instance.get("inject_state") != null
                && !String.valueOf(instance.get("inject_state")).isBlank()) {
            injectState = String.valueOf(instance.get("inject_state"));
        } else if (!injectorLoaded) {
            injectState = "injector_missing";
        } else if (sessionList.isEmpty()) {
            injectState = "waiting_webrtc";
        } else {
            injectState = "ready";
        }

        String injectHint = instance.get("inject_hint") != null
                ? String.valueOf(instance.get("inject_hint"))
                : String.valueOf(health.getOrDefault("inject_hint", defaultInjectHint(injectState, sessionList.size())));
        if ("offline".equals(injectState)) {
            injectHint = "数字人未上线，请先在数字人模块上线";
        }

        result.put("injector_loaded", injectorLoaded);
        result.put("inject_state", injectState);
        result.put("inject_hint", injectHint);
        result.put("inject_ready", "ready".equals(injectState));
        result.put("display_url", trimSlash(oacClient.getBaseUrl()) + "/display?dh=" + d.getId());
        result.put("health_url", trimSlash(oacClient.getBaseUrl()) + "/control/health");
        result.put("sessions_url", trimSlash(oacClient.getBaseUrl()) + "/control/sessions");
        return result;
    }

    private static String defaultInjectHint(String injectState, int sessionCount) {
        return switch (injectState) {
            case "ready" -> "可注入 · " + sessionCount + " 个会话";
            case "waiting_webrtc" -> "实例已注册，等待展示页 WebRTC 连接";
            case "offline" -> "数字人未上线，请先在数字人模块上线";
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

    /**
     * 提交 OAC 异步下载并回写 DB。
     * @param autoTriggered true 表示由 auto_download 触发（日志区分）
     */
    private Map<String, Object> submitDownload(DigitalHuman d, boolean autoTriggered) {
        d.setResourceStatus("downloading");
        d.setLastError("");
        d.setUpdatedAt(Instant.now().toString());
        repository.update(d);

        try {
            Map<String, Object> oacResult = oacClient.startDownload(d.getAvatarName());
            String oacStatus = String.valueOf(oacResult.getOrDefault("status", "downloading"));
            if ("ready".equals(oacStatus) || Boolean.TRUE.equals(oacResult.get("resource_exists"))) {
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

            log.info("数字人下载已提交 OAC: id={}, avatar={}, auto={}, oac_status={}",
                    d.getId(), d.getAvatarName(), autoTriggered, oacStatus);
            Map<String, Object> extra = new LinkedHashMap<>();
            extra.put("delegated", true);
            extra.put("auto_triggered", autoTriggered);
            extra.put("oac", oacResult);
            String msg = autoTriggered
                    ? "资源缺失，已自动提交下载到 OpenAvatarChat"
                    : "下载任务已提交到 OpenAvatarChat（异步）";
            return buildActionResult(d, msg, d.getResourceStatus(), extra);
        } catch (RuntimeException e) {
            d.setResourceStatus("error");
            d.setLastError(e.getMessage());
            d.setUpdatedAt(Instant.now().toString());
            repository.update(d);
            throw e;
        }
    }

    private DigitalHuman require(String id, String username) {
        // 内部服务调用（Token 白名单）→ 按 id 查询，不限制用户名
        if ("_internal_".equals(username)) {
            return repository.findById(id)
                    .orElseThrow(() -> new IllegalArgumentException("数字人不存在"));
        }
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
        if (body.containsKey("liveact_play_threshold")) d.setLiveactPlayThreshold(parseInt(body.get("liveact_play_threshold"), 75));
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
        boolean isLive2D = "live2d".equalsIgnoreCase(d.getEngine());
        boolean isLiveAct = "liveact".equalsIgnoreCase(d.getEngine());
        if (!isLive2D && !isLiveAct && (d.getAvatarName() == null || !AVATAR_NAME_PATTERN.matcher(d.getAvatarName()).matches())) {
            throw new IllegalArgumentException("avatar_name 格式无效，示例：20250408/P1Rr_dybRx_5f4FvVWsSG1hQ");
        }
        if (isLive2D && (d.getAvatarName() == null || d.getAvatarName().isBlank())) {
            throw new IllegalArgumentException("Live2D 模型名不能为空");
        }
        // LiveAct：avatar_name 可选（存参考图别名或留空）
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
        m.put("liveact_play_threshold", d.getLiveactPlayThreshold());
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

    /**
     * 判断来自 JSON 的 flag 值是否为 truthy。
     * 兼容：Boolean true、字符串 "true"/"1"、数字 1/非零。
     */
    private static boolean isTruthyFlag(Object v) {
        if (v == null) return false;
        if (v instanceof Boolean b) return b;
        if (v instanceof Number n) return n.intValue() != 0;
        String s = v.toString().trim();
        return "true".equalsIgnoreCase(s) || "1".equals(s);
    }

    /** total_chunks > 0 且 generated_chunks >= total_chunks 说明全部帧已生成 */
    private static boolean allChunksGenerated(Map<String, Object> status) {
        Object totalObj = status.get("total_chunks");
        if (totalObj == null) totalObj = status.get("totalChunks");
        Object genObj = status.get("generated_chunks");
        if (genObj == null) genObj = status.get("generatedChunks");
        try {
            long total = toLong(totalObj);
            long gen = toLong(genObj);
            return total > 0 && gen >= total;
        } catch (Exception e) {
            return false;
        }
    }

    private static long toLong(Object v) {
        if (v == null) return 0;
        if (v instanceof Number n) return n.longValue();
        return Long.parseLong(v.toString().trim());
    }

    // ======== LiveAct ========

    /**
     * 提交 LiveAct 生成任务：将图片 + 音频发给 LiveAct GPU 服务。
     *
     * @param id       数字人 ID
     * @param username 用户名
     * @param body     请求参数：image_base64, audio_base64, task_id(可选), fps, main_prompt
     */
    public Map<String, Object> liveactStartStream(String id, String username, Map<String, Object> body) {
        DigitalHuman d = require(id, username);
        if (!"liveact".equalsIgnoreCase(d.getEngine())) {
            throw new IllegalArgumentException("非 LiveAct 数字人");
        }
        if (d.getEnabled() == null || d.getEnabled() != 1) {
            throw new IllegalArgumentException("数字人已禁用");
        }
        if (d.getOnline() == null || d.getOnline() != 1) {
            throw new IllegalArgumentException("LiveAct 数字人未上线，请先在数字人模块上线");
        }
        String baseUrl = d.getAvatarName();
        if (baseUrl == null || baseUrl.isBlank()) {
            throw new IllegalArgumentException("LiveAct 数字人未配置 API 地址（avatar_name）");
        }

        // 支持 image_base64（优先）或 image_url（后端代理下载）
        byte[] imageBytes = readBase64Bytes(body, "image_base64");
        if (imageBytes == null || imageBytes.length == 0) {
            String imageUrl = getString(body, "image_url");
            if (!imageUrl.isBlank()) {
                imageBytes = downloadImageBytes(imageUrl);
            }
        }
        if (imageBytes == null || imageBytes.length == 0) {
            throw new IllegalArgumentException("image_base64 或 image_url 不能为空");
        }

        byte[] audioBytes = readBase64Bytes(body, "audio_base64");
        if (audioBytes == null || audioBytes.length == 0) {
            throw new IllegalArgumentException("audio_base64 不能为空");
        }

        String taskId = body != null ? getString(body, "task_id") : "";
        int fps = parseInt(body != null ? body.get("fps") : null, properties.getLiveactDefaultFps());
        String mainPrompt = body != null ? getString(body, "main_prompt") : "";
        String promptJson = body != null ? getString(body, "prompt_json") : "";
        boolean streamWithAudio = Boolean.parseBoolean(
                body != null ? String.valueOf(body.getOrDefault("stream_with_audio", "false")) : "false");

        // 每次新生成前清空该数字人的本地缓存，避免混入旧分片
        String code = d.getCode();
        if (code != null && !code.isBlank()) {
            liveActClient.clearCache(code);
        }

        Map<String, Object> result = liveActClient.startStream(
                baseUrl, imageBytes, audioBytes, taskId,
                fps, mainPrompt, promptJson, streamWithAudio);

        // 回写最后使用时间
        d.setLastUsedAt(Instant.now().toString());
        d.setUpdatedAt(Instant.now().toString());
        repository.update(d);

        result.put("dh_id", d.getId());
        result.put("dh_name", d.getName());
        result.put("stream_url", liveActClient.getStreamUrl(baseUrl,
                String.valueOf(result.getOrDefault("task_id", ""))));
        return result;
    }

    /** 查询 LiveAct 任务状态 */
    public Map<String, Object> liveactTaskStatus(String id, String username, String taskId) {
        DigitalHuman d = require(id, username);
        if (!"liveact".equalsIgnoreCase(d.getEngine())) {
            throw new IllegalArgumentException("非 LiveAct 数字人");
        }
        if (taskId == null || taskId.isBlank()) {
            throw new IllegalArgumentException("task_id 不能为空");
        }
        String baseUrl = d.getAvatarName();
        if (baseUrl == null || baseUrl.isBlank()) {
            throw new IllegalArgumentException("LiveAct 数字人未配置 API 地址（avatar_name）");
        }
        Map<String, Object> result = liveActClient.taskStatus(baseUrl, taskId);
        result.put("dh_id", d.getId());
        result.put("dh_name", d.getName());
        result.put("stream_url", liveActClient.getStreamUrl(baseUrl, taskId));
        return result;
    }

    /** 代理 LiveAct HLS 流文件（解决 CORS 问题） */
    public byte[] liveactStreamProxy(String id, String username, String taskId, String filename) {
        DigitalHuman d = require(id, username);
        if (!"liveact".equalsIgnoreCase(d.getEngine())) {
            throw new IllegalArgumentException("非 LiveAct 数字人");
        }
        String baseUrl = d.getAvatarName();
        if (baseUrl == null || baseUrl.isBlank()) {
            throw new IllegalArgumentException("LiveAct 数字人未配置 API 地址");
        }
        return liveActClient.proxyStreamFile(baseUrl, taskId, d.getCode(), filename);
    }

    /**
     * 下载 LiveAct 生成完成的视频文件（mp4）。
     * 先检查任务状态确保已完成，再代理下载。
     *
     * @param id       数字人 ID
     * @param username 用户名
     * @param taskId   LiveAct 任务 ID
     * @return 视频字节数组
     */
    public byte[] liveactDownload(String id, String username, String taskId) {
        DigitalHuman d = require(id, username);
        if (!"liveact".equalsIgnoreCase(d.getEngine())) {
            throw new IllegalArgumentException("非 LiveAct 数字人");
        }
        if (taskId == null || taskId.isBlank()) {
            throw new IllegalArgumentException("task_id 不能为空");
        }
        String baseUrl = d.getAvatarName();
        if (baseUrl == null || baseUrl.isBlank()) {
            throw new IllegalArgumentException("LiveAct 数字人未配置 API 地址");
        }

        // 先检查任务是否完成——兼容多种 LiveAct 返回值类型及字段名
        Map<String, Object> status = liveActClient.taskStatus(baseUrl, taskId);
        log.info("LiveAct taskStatus 返回全量: {}", status);

        boolean isDone = isTruthyFlag(status.get("is_done"))
                || isTruthyFlag(status.get("isDone"))
                || "done".equalsIgnoreCase(String.valueOf(status.get("status")))
                || "completed".equalsIgnoreCase(String.valueOf(status.get("status")))
                || "success".equalsIgnoreCase(String.valueOf(status.get("status")))
                || "done".equalsIgnoreCase(String.valueOf(status.get("stage")))
                || isTruthyFlag(status.get("stream_ready"))
                || isTruthyFlag(status.get("streamReady"))
                // 所有帧已生成完毕也说明完成了
                || allChunksGenerated(status);
        if (!isDone) {
            String currentStage = String.valueOf(status.getOrDefault("stage",
                    status.getOrDefault("status", "处理中")));
            log.warn("LiveAct 任务未完成: isDone=false, 全量返回={}", status);
            throw new IllegalStateException(
                    "视频尚未生成完成，当前阶段: " + currentStage + "，请等待生成完成后再下载");
        }

        log.info("LiveAct 下载视频: id={}, taskId={}, code={}, baseUrl={}", id, taskId, d.getCode(), baseUrl);
        return liveActClient.downloadResult(baseUrl, taskId, d.getCode());
    }

    /**
     * 将已完成生成的 LiveAct 任务的所有文件（ts、m3u8、mp4）上传到 MinIO 并创建生成记录。
     * 前端生成完成后调用此接口，传入自定义记录名称。
     */
    public Map<String, Object> liveactSaveGeneration(
            String id, String username, String taskId, String recordName,
            String audioUrl, String imageUrl) {

        DigitalHuman d = require(id, username);
        if (!"liveact".equalsIgnoreCase(d.getEngine())) {
            throw new IllegalArgumentException("非 LiveAct 数字人");
        }
        String code = d.getCode();
        String baseUrl = d.getAvatarName();

        // 1. 确保生成完成
        Map<String, Object> status = liveActClient.taskStatus(baseUrl, taskId);
        boolean isDone = isTruthyFlag(status.get("is_done"))
                || isTruthyFlag(status.get("isDone"))
                || "done".equalsIgnoreCase(String.valueOf(status.get("status")))
                || allChunksGenerated(status);
        if (!isDone) {
            throw new IllegalStateException("视频尚未生成完成，无法保存");
        }

        // 2. 获取本地缓存目录下的文件列表
        Path cacheDir = Path.of(properties.getLiveactCacheDir()).resolve("liveact-" + code).normalize();
        if (!Files.isDirectory(cacheDir)) {
            throw new IllegalStateException("本地缓存目录不存在: " + cacheDir);
        }

        // ★ 所有文件放在同一目录前缀下，使 m3u8 内相对 TS 引用能正确解析
        String prefix = code + "/" + taskId;

        // 3. 上传 live.m3u8
        Path m3u8File = cacheDir.resolve("live.m3u8");
        String m3u8Url = "";
        if (Files.exists(m3u8File)) {
            try {
                m3u8Url = minioStorage.uploadLiveactFileToPrefix(
                    Files.newInputStream(m3u8File), Files.size(m3u8File),
                    "application/vnd.apple.mpegurl", prefix, "live.m3u8");
                log.info("LiveAct m3u8 已上传 MinIO: {}", m3u8Url);
            } catch (Exception e) {
                log.error("LiveAct m3u8 上传 MinIO 失败", e);
                throw new RuntimeException("上传 m3u8 失败: " + e.getMessage());
            }
        }

        // 4. 上传所有 .ts 分片（与 m3u8 同目录，保持原始文件名）
        List<String> tsUrlList = new ArrayList<>();
        List<String> failedTs = new ArrayList<>();
        try (var stream = Files.newDirectoryStream(cacheDir, "*.ts")) {
            for (Path tsFile : stream) {
                if (!tsFile.getParent().equals(cacheDir)) continue; // 排除 segments/ 子目录
                try {
                    String tsUrl = minioStorage.uploadLiveactFileToPrefix(
                        Files.newInputStream(tsFile), Files.size(tsFile),
                        "video/mp2t", prefix, tsFile.getFileName().toString());
                    tsUrlList.add(tsUrl);
                } catch (Exception e) {
                    log.error("LiveAct ts 上传 MinIO 失败: {}", tsFile, e);
                    failedTs.add(tsFile.getFileName().toString());
                }
            }
        } catch (IOException e) {
            log.error("扫描 ts 文件失败: {}", cacheDir, e);
            throw new RuntimeException("扫描 TS 文件失败: " + e.getMessage());
        }
        if (!failedTs.isEmpty()) {
            throw new RuntimeException(
                "以下 TS 分片上传 MinIO 失败: " + failedTs
                + "，共 " + failedTs.size() + "/" + (tsUrlList.size() + failedTs.size()) + " 个文件失败");
        }

        // 5. 上传 mp4（合并后）
        String mp4Url = "";
        try {
            byte[] mp4Bytes = liveActClient.buildFromLocal(code);
            Path tmpMp4 = cacheDir.resolve("_tmp_upload.mp4");
            Files.write(tmpMp4, mp4Bytes);
            mp4Url = minioStorage.uploadLiveactFileToPrefix(
                Files.newInputStream(tmpMp4), tmpMp4.toFile().length(),
                "video/mp4", prefix, "output.mp4");
            Files.deleteIfExists(tmpMp4);
            log.info("LiveAct mp4 已上传 MinIO: {}", mp4Url);
        } catch (Exception e) {
            log.warn("LiveAct mp4 上传 MinIO 失败（可稍后重试）: {}", e.getMessage());
        }

        // 6. 从实际 m3u8 解析真实总时长（精确到毫秒）
        int chunkCount = tsUrlList.size();
        double durationSec = 0;
        if (Files.exists(m3u8File)) {
            try {
                String m3u8Text = Files.readString(m3u8File);
                durationSec = liveActClient.parseTotalDuration(m3u8Text);
            } catch (Exception e) {
                log.warn("解析 m3u8 时长失败，回退到估算: {}", e.getMessage());
                durationSec = chunkCount * LiveActClient.DEFAULT_TS_DURATION_SEC;
            }
        } else {
            durationSec = chunkCount * LiveActClient.DEFAULT_TS_DURATION_SEC;
        }
        Integer fps = d.getFps() != null ? d.getFps().intValue() : 25;

        // 7. 写入生成记录
        LiveactGenerationRecord rec = new LiveactGenerationRecord();
        rec.setUsername(username);
        rec.setDhId(id);
        rec.setTaskId(taskId);
        rec.setRecordName(recordName != null ? recordName : "");
        rec.setAudioUrl(audioUrl != null ? audioUrl : "");
        rec.setImageUrl(imageUrl != null ? imageUrl : "");
        rec.setM3u8Url(m3u8Url);
        try {
            rec.setTsUrls(new com.fasterxml.jackson.databind.ObjectMapper().writeValueAsString(tsUrlList));
        } catch (com.fasterxml.jackson.core.JsonProcessingException e) {
            log.error("序列化 tsUrls 失败", e);
            rec.setTsUrls("[]");
        }
        rec.setMp4Url(mp4Url);
        rec.setDurationSec(durationSec);
        rec.setChunkCount(chunkCount);
        rec.setFps(fps);
        recordService.create(rec);
        log.info("LiveAct 生成记录已保存: id={}, dhId={}, taskId={}, tsCount={}", rec.getId(), id, taskId, chunkCount);

        // 8. 返回记录信息
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("record_id", rec.getId());
        result.put("m3u8_url", m3u8Url);
        result.put("mp4_url", mp4Url);
        result.put("chunk_count", chunkCount);
        result.put("duration_sec", durationSec);
        result.put("message", "生成记录已保存到 MinIO");
        return result;
    }

    /**
     * 获取指定数字人的所有生成记录（供前端展示/选择）
     */
    public List<Map<String, Object>> liveactRecords(String id, String username) {
        DigitalHuman d = require(id, username);
        List<LiveactGenerationRecord> records = recordService.listByDhId(id, username);
        List<Map<String, Object>> result = new ArrayList<>();
        for (LiveactGenerationRecord r : records) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", r.getId());
            m.put("task_id", r.getTaskId());
            m.put("record_name", r.getRecordName());
            m.put("m3u8_url", r.getM3u8Url());
            m.put("mp4_url", r.getMp4Url());
            m.put("duration_sec", r.getDurationSec());
            m.put("chunk_count", r.getChunkCount());
            m.put("created_at", r.getCreatedAt());
            result.add(m);
        }
        return result;
    }

    /**
     * 多选记录合并 M3U8 生成。
     * TS 引用使用相对路径: {filename}?rec={recordId}&f={filename}
     * HLS.js 会自动基于当前 URL 拼接，命中 merged-stream 端点。
     */
    public byte[] liveactMergedM3u8(String id, String username, List<Long> recordIds) {
        require(id, username);
        List<LiveactGenerationRecord> records = recordIds.stream()
            .distinct()
            .map(rid -> {
                LiveactGenerationRecord r = recordService.getById(rid, username);
                if (r == null) throw new IllegalArgumentException("记录不存在: " + rid);
                if (!id.equals(r.getDhId())) throw new IllegalArgumentException("记录不属于当前数字人: " + rid);
                return r;
            }).toList();

        StringBuilder body = new StringBuilder();
        double maxDur = 1.0;
        boolean hasSegment = false;

        for (LiveactGenerationRecord rec : records) {
            String m3u8Url = rec.getM3u8Url();
            if (m3u8Url == null || m3u8Url.isBlank()) continue;
            try {
                byte[] raw = minioStorage.downloadByUrl(m3u8Url);
                String text = new String(raw, java.nio.charset.StandardCharsets.UTF_8);
                for (String line : text.split("\n")) {
                    line = line.trim();
                    if (line.isEmpty()) continue;
                    if (line.startsWith("#EXTM3U") || line.startsWith("#EXT-X-VERSION")
                        || line.startsWith("#EXT-X-TARGETDURATION") || line.startsWith("#EXT-X-MEDIA-SEQUENCE")
                        || line.startsWith("#EXT-X-ENDLIST")) {
                        continue;
                    }
                    if (line.startsWith("#EXTINF:")) {
                        body.append(line).append("\n");
                        try {
                            int comma = line.indexOf(',');
                            double d = Double.parseDouble(line.substring(8, comma > 0 ? comma : line.length()));
                            if (d > maxDur) maxDur = d;
                        } catch (Exception ignored) {}
                    } else if (!line.startsWith("#")) {
                        body.append(line).append("?rec=").append(rec.getId()).append("&f=")
                            .append(java.net.URLEncoder.encode(line, java.nio.charset.StandardCharsets.UTF_8)).append("\n");
                        hasSegment = true;
                    } else {
                        body.append(line).append("\n");
                    }
                }
            } catch (Exception e) {
                log.warn("liveactMergedM3u8 跳过失败记录: id={}", rec.getId(), e);
            }
        }
        StringBuilder sb = new StringBuilder("#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-ALLOW-CACHE:YES\n#EXT-X-MEDIA-SEQUENCE:0\n");
        sb.append("#EXT-X-TARGETDURATION:").append(Math.max(1, (int) Math.ceil(maxDur))).append("\n");
        sb.append(body);
        if (hasSegment) sb.append("#EXT-X-ENDLIST\n");
        return sb.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);
    }

    /**
     * 代理读取 MinIO 中的生成记录文件（m3u8 / ts），解决 CORS + 相对路径问题。
     */
    public byte[] liveactRecordStreamProxy(String id, String username, long recordId, String filename) {
        require(id, username); // 权限校验
        LiveactGenerationRecord rec = recordService.getById(recordId, username);
        if (rec == null) throw new IllegalArgumentException("生成记录不存在");

        // 从 m3u8_url 提取 MinIO 路径前缀，替换文件名为请求的 filename
        String m3u8Url = rec.getM3u8Url();
        if (m3u8Url == null || m3u8Url.isBlank()) {
            throw new IllegalStateException("该记录没有 HLS 视频");
        }
        int lastSlash = m3u8Url.lastIndexOf('/');
        String targetUrl = m3u8Url.substring(0, lastSlash + 1) + filename;

        try {
            return minioStorage.downloadByUrl(targetUrl);
        } catch (Exception e) {
            log.error("LiveAct 代理读取 MinIO 失败: url={}", targetUrl, e);
            throw new RuntimeException("读取录制文件失败: " + e.getMessage());
        }
    }

    /**
     * 本地缓存流代理：从磁盘缓存目录读取 .m3u8 / .ts 文件。
     * 不依赖网络，不依赖 WaaS，适用于已播放过、分片已缓存的场景。
     */
    public byte[] liveactLocalStream(String id, String username, String filename) {
        DigitalHuman d = require(id, username);
        if (!"liveact".equalsIgnoreCase(d.getEngine())) {
            throw new IllegalArgumentException("非 LiveAct 数字人");
        }
        String code = d.getCode();
        if (code == null || code.isBlank()) {
            throw new IllegalArgumentException("数字人编码（code）不能为空");
        }
        log.debug("LiveAct 本地流: id={}, code={}, file={}", id, code, filename);
        return liveActClient.readLocalFile(code, filename);
    }

    /**
     * LiveAct 本地模式：根据音频时长，用本地 TS 缓存拼合一段视频。
     */
    public Map<String, Object> liveactBuildLocalSegment(String id, String username, Map<String, Object> body) {
        DigitalHuman d = require(id, username);
        if (!"liveact".equalsIgnoreCase(d.getEngine())) {
            throw new IllegalArgumentException("非 LiveAct 数字人");
        }
        String code = d.getCode();
        if (code == null || code.isBlank()) {
            throw new IllegalArgumentException("数字人编码（code）不能为空");
        }

        double durationSec = parseDouble(body != null ? body.get("duration_sec") : null, 3.0);
        int fps = parseInt(body != null ? body.get("fps") : null, 20);
        String segmentId = body != null ? String.valueOf(body.getOrDefault("segment_id", "seg_1")) : "seg_1";
        double tsDuration = parseDouble(body != null ? body.get("ts_duration_sec") : null,
                LiveActClient.DEFAULT_TS_DURATION_SEC);

        // 内部服务 token 鉴权
        Map<String, Object> result = liveActClient.buildLocalSegment(code, durationSec, fps, segmentId, tsDuration);
        result.put("stream_url", String.format("/api/digital-humans/%s/liveact/local-segment/%s/live.m3u8",
                id, segmentId));
        return result;
    }

    /**
     * 读取本地段视频文件。
     */
    public byte[] liveactLocalSegmentFile(String id, String username, String segmentId, String filename) {
        DigitalHuman d = require(id, username);
        if (!"liveact".equalsIgnoreCase(d.getEngine())) {
            throw new IllegalArgumentException("非 LiveAct 数字人");
        }
        String code = d.getCode();
        if (code == null || code.isBlank()) {
            throw new IllegalArgumentException("数字人编码（code）不能为空");
        }
        return liveActClient.readLocalSegmentFile(code, segmentId, filename);
    }

    private static double parseDouble(Object v, double defaultVal) {
        if (v == null) return defaultVal;
        try { return Double.parseDouble(v.toString()); }
        catch (NumberFormatException e) { return defaultVal; }
    }

    private static byte[] readBase64Bytes(Map<String, Object> body, String key) {
        if (body == null) return null;
        Object obj = body.get(key);
        if (obj == null) return null;
        String b64 = obj.toString().trim();
        if (b64.isEmpty()) return null;
        try {
            return java.util.Base64.getDecoder().decode(b64);
        } catch (IllegalArgumentException e) {
            return null; // 不是合法 base64，可能是 URL
        }
    }

    private static byte[] downloadImageBytes(String url) {
        try {
            return java.net.URI.create(url).toURL().openStream().readAllBytes();
        } catch (Exception e) {
            throw new IllegalArgumentException("下载参考图失败: " + url + " — " + e.getMessage(), e);
        }
    }
}
