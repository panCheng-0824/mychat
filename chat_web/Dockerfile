# ============================================================
# chat_web · Dockerfile
# Vue 3 + TypeScript 前端，多阶段构建：node 编译 → nginx 提供静态文件
# ============================================================

# ---------- 阶段一：构建 ----------
FROM node:20-alpine AS builder

# 设置工作目录
WORKDIR /app

# 复制依赖描述文件
COPY package.json package-lock.json ./

# 安装所有依赖（含 vue-router、pinia、axios）
RUN npm install --registry=https://registry.npmmirror.com

# 复制全部源码
COPY . .

# 编译 Vue 项目，输出到 dist/
RUN npm run build

# ---------- 阶段二：运行时 ----------
FROM nginx:stable-alpine

# 将构建产物复制到 nginx 默认静态目录
COPY --from=builder /app/dist /usr/share/nginx/html

# 暴露 nginx 默认端口 80（docker-compose 映射到 3000）
EXPOSE 80

# nginx 自带健康检查，无需额外 CMD
