package com.chatsystem.controller;

import com.chatsystem.model.ApiResponse;
import com.chatsystem.model.UserMusic;
import com.chatsystem.service.AuthSupport;
import com.chatsystem.service.UserMusicService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;
import java.util.Optional;

/**
 * 用户音乐 REST API
 */
@RestController
@RequestMapping("/api/user-musics")
public class UserMusicController {

    private static final Logger log = LoggerFactory.getLogger(UserMusicController.class);

    private final UserMusicService userMusicService;
    private final AuthSupport authSupport;

    public UserMusicController(UserMusicService userMusicService, AuthSupport authSupport) {
        this.userMusicService = userMusicService;
        this.authSupport = authSupport;
    }

    /** 列出当前用户所有音乐 */
    @GetMapping
    public ApiResponse<List<UserMusic>> list(
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        List<UserMusic> list = userMusicService.listByUser(username);
        return ApiResponse.success(list);
    }

    /** 获取单首音乐 */
    @GetMapping("/{id}")
    public ApiResponse<UserMusic> get(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @PathVariable("id") Long id) {
        String username = authSupport.requireUsername(authorization);
        Optional<UserMusic> opt = userMusicService.getById(username, id);
        return opt.map(ApiResponse::success)
                .orElse(ApiResponse.error(404, "音乐不存在"));
    }

    /** 新增音乐 */
    @PostMapping
    public ApiResponse<UserMusic> create(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        String musicName = getString(body, "musicName");
        String artist = getString(body, "artist");
        String musicUrl = getString(body, "musicUrl");
        String lyrics = getString(body, "lyrics");
        String coverUrl = getString(body, "coverUrl");
        boolean isBackground = getBoolean(body, "isBackground");
        String sourceUid = getString(body, "sourceUid");

        if (musicName == null || musicName.isBlank()) {
            return ApiResponse.error(400, "音乐名称不能为空");
        }
        if (musicUrl == null || musicUrl.isBlank()) {
            return ApiResponse.error(400, "音乐地址不能为空");
        }

        UserMusic music = new UserMusic();
        music.setUsername(username);
        music.setMusicName(musicName);
        music.setArtist(artist != null ? artist : "");
        music.setMusicUrl(musicUrl);
        music.setLyrics(lyrics != null ? lyrics : "");
        music.setCoverUrl(coverUrl != null ? coverUrl : "");
        music.setSourceUid(sourceUid != null ? sourceUid : "");
        music.setBackground(isBackground);
        music.setPlayMode("list");

        UserMusic result = userMusicService.create(music);
        log.info("用户音乐新增: user={}, name={}, id={}", username, musicName, result.getId());
        return ApiResponse.success("音乐已添加", result);
    }

    /** 更新音乐信息 */
    @PutMapping("/{id}")
    public ApiResponse<UserMusic> update(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @PathVariable("id") Long id,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);

        UserMusic updated = new UserMusic();
        updated.setMusicName(getString(body, "musicName"));
        updated.setArtist(getString(body, "artist"));
        updated.setMusicUrl(getString(body, "musicUrl"));
        updated.setLyrics(getString(body, "lyrics"));
        updated.setCoverUrl(getString(body, "coverUrl"));
        if (body.containsKey("isBackground")) {
            updated.setBackground(getBoolean(body, "isBackground"));
        }

        Optional<UserMusic> result = userMusicService.update(id, updated);
        return result.map(ApiResponse::success)
                .orElse(ApiResponse.error(404, "音乐不存在"));
    }

    /** 删除音乐 */
    @DeleteMapping("/{id}")
    public ApiResponse<Void> delete(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @PathVariable("id") Long id) {
        String username = authSupport.requireUsername(authorization);
        int rows = userMusicService.delete(username, id);
        if (rows > 0) {
            log.info("用户音乐删除: user={}, id={}", username, id);
            return ApiResponse.successMessage("音乐已删除");
        }
        return ApiResponse.error(404, "音乐不存在");
    }

    /** 拖拽排序 */
    @PutMapping("/reorder")
    public ApiResponse<Void> reorder(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        @SuppressWarnings("unchecked")
        List<Integer> rawIds = (List<Integer>) body.get("ids");
        if (rawIds == null || rawIds.isEmpty()) {
            return ApiResponse.error(400, "排序列表不能为空");
        }
        List<Long> ids = rawIds.stream().map(Integer::longValue).toList();
        userMusicService.reorder(ids);
        log.info("音乐排序: user={}, count={}", username, ids.size());
        return ApiResponse.successMessage("排序已更新");
    }

    /** 设置播放模式 */
    @PutMapping("/play-mode")
    public ApiResponse<Void> setPlayMode(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestBody Map<String, String> body) {
        String username = authSupport.requireUsername(authorization);
        String mode = body.get("playMode");
        if (mode == null || !List.of("list", "single", "random").contains(mode)) {
            return ApiResponse.error(400, "播放模式只能为 list / single / random");
        }
        userMusicService.setPlayMode(username, mode);
        log.info("播放模式设置: user={}, mode={}", username, mode);
        return ApiResponse.successMessage("播放模式已设置");
    }

    /** 获取播放模式 */
    @GetMapping("/play-mode")
    public ApiResponse<Map<String, String>> getPlayMode(
            @RequestHeader(value = "Authorization", required = false) String authorization) {
        String username = authSupport.requireUsername(authorization);
        String mode = userMusicService.getPlayMode(username);
        return ApiResponse.success(Map.of("playMode", mode));
    }

    /** 切换背景音乐标记 */
    @PutMapping("/{id}/background")
    public ApiResponse<Void> setBackground(
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @PathVariable("id") Long id,
            @RequestBody Map<String, Object> body) {
        String username = authSupport.requireUsername(authorization);
        boolean isBackground = getBoolean(body, "isBackground");
        int rows = userMusicService.toggleBackground(username, id, isBackground);
        if (rows > 0) {
            log.info("背景音乐标记: user={}, id={}, background={}", username, id, isBackground);
            return ApiResponse.successMessage(isBackground ? "已设为背景音乐" : "已取消背景音乐");
        }
        return ApiResponse.error(404, "音乐不存在");
    }

    private static String getString(Map<String, Object> map, String key) {
        Object v = map.get(key);
        return v != null ? v.toString().trim() : null;
    }

    private static boolean getBoolean(Map<String, Object> map, String key) {
        Object v = map.get(key);
        if (v instanceof Boolean b) return b;
        if (v instanceof String s) return "true".equalsIgnoreCase(s) || "1".equals(s);
        return false;
    }
}
