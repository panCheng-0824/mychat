package com.chatsystem.config;

import lombok.Data;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

@Data
@Component
@ConfigurationProperties(prefix = "digital-human")
public class DigitalHumanProperties {

    /**
     * LiteAvatar 资源根目录（相对 chat_server 工作目录或绝对路径）
     */
    private String resourceBasePath = "../virtual_streamer/OpenAvatarChat/resource/avatar/liteavatar";

    /**
     * OpenAvatarChat 控制面地址（下载 / 上线必须可达）
     */
    /** 本地 Mac 常用 HTTP（chat_local_mac.yaml 无证书）；若 OAC 开了 SSL 再改 https */
    private String oacBaseUrl = "http://localhost:8282";

    /** 是否校验证书（本地自签证书建议 false） */
    private boolean oacVerifySsl = false;

    private int oacConnectTimeoutMs = 5000;

    /** 下载触发接口超时（仅提交任务，不必很长） */
    private int oacReadTimeoutMs = 15000;

    /** 上线/健康检查超时 */
    private int oacHealthTimeoutMs = 5000;
}
