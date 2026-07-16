package com.chatsystem.model;

/**
 * 站点登录配置（按 username 隔离，供抓取任务引用）
 */
public class ScrapeLoginProfileRecord {

    private String id;
    private String username;
    private String siteName;
    private String loginUrl;
    private String configJson;
    private long authUpdatedAt;
    private int refreshIntervalHours;
    private String createdAt;
    private String updatedAt;

    public String getId() { return id; }
    public void setId(String id) { this.id = id; }

    public String getUsername() { return username; }
    public void setUsername(String username) { this.username = username; }

    public String getSiteName() { return siteName; }
    public void setSiteName(String siteName) { this.siteName = siteName; }

    public String getLoginUrl() { return loginUrl; }
    public void setLoginUrl(String loginUrl) { this.loginUrl = loginUrl; }

    public String getConfigJson() { return configJson; }
    public void setConfigJson(String configJson) { this.configJson = configJson; }

    public long getAuthUpdatedAt() { return authUpdatedAt; }
    public void setAuthUpdatedAt(long authUpdatedAt) { this.authUpdatedAt = authUpdatedAt; }

    public int getRefreshIntervalHours() { return refreshIntervalHours; }
    public void setRefreshIntervalHours(int refreshIntervalHours) { this.refreshIntervalHours = refreshIntervalHours; }

    public String getCreatedAt() { return createdAt; }
    public void setCreatedAt(String createdAt) { this.createdAt = createdAt; }

    public String getUpdatedAt() { return updatedAt; }
    public void setUpdatedAt(String updatedAt) { this.updatedAt = updatedAt; }
}
