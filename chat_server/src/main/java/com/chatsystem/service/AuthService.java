package com.chatsystem.service;

import com.chatsystem.model.User;
import com.chatsystem.repository.UserRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.ZonedDateTime;
import java.util.HexFormat;
import java.util.Optional;
import java.util.UUID;

/** 用户认证服务 */
@Service
public class AuthService {
    private static final Logger log = LoggerFactory.getLogger(AuthService.class);
    private final UserRepository userRepo;

    public AuthService(UserRepository userRepo) { this.userRepo = userRepo; }

    /** 注册 */
    public User register(String username, String password) {
        if (username == null || username.trim().isEmpty()) throw new IllegalArgumentException("用户名不能为空");
        if (password == null || password.length() < 3) throw new IllegalArgumentException("密码至少3位");
        if (userRepo.findByUsername(username.trim()).isPresent()) throw new IllegalArgumentException("用户名已存在");

        User user = new User();
        user.setUsername(username.trim());
        user.setPasswordHash(hash(password));
        user.setToken(UUID.randomUUID().toString());
        user.setCreatedAt(ZonedDateTime.now().toString());
        userRepo.insert(user);
        log.info("注册成功: {}", username);
        return user;
    }

    /** 登录 */
    public User login(String username, String password) {
        User user = userRepo.findByUsername(username)
                .orElseThrow(() -> new IllegalArgumentException("用户名或密码错误"));
        if (!user.getPasswordHash().equals(hash(password)))
            throw new IllegalArgumentException("用户名或密码错误");
        String token = UUID.randomUUID().toString();
        userRepo.updateToken(user.getId(), token);
        user.setToken(token);
        log.info("登录成功: {}", username);
        return user;
    }

    /** 验证 token */
    public Optional<User> validateToken(String token) {
        return userRepo.findByToken(token);
    }

    /** 简单 SHA-256 哈希，避免引入 Spring Security 依赖 */
    private String hash(String input) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] digest = md.digest(input.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(digest);
        } catch (Exception e) { throw new RuntimeException(e); }
    }
}
