# ============================================================
# chat_server · Dockerfile（多阶段构建）
# 使用阿里云 Maven 镜像加速依赖下载
# ============================================================

# ---------- 阶段一：Maven 编译 ----------
FROM maven:3.9-eclipse-temurin-17 AS builder

WORKDIR /build

# 清除宿主机代理环境变量，避免 SOCKS 代理干扰
ENV http_proxy= \
    https_proxy= \
    HTTP_PROXY= \
    HTTPS_PROXY= \
    MAVEN_OPTS="-DproxySet=false"

# 配置阿里云 Maven 镜像（国内网络加速）
COPY pom.xml .
COPY settings.xml .

# 下载依赖并编译打包
COPY src/ ./src/
RUN mvn package -DskipTests -B -q --settings settings.xml -DproxySet=false

# ---------- 阶段二：运行时 ----------
FROM eclipse-temurin:17-jre

WORKDIR /app

COPY --from=builder /build/target/chat-server-*.jar app.jar

RUN mkdir -p /data

VOLUME ["/data"]

EXPOSE 8080

ENTRYPOINT ["java", "-jar", "/app/app.jar"]
