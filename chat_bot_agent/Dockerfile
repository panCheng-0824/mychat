# ============================================================
# chat_bot_agent · Dockerfile
# Python 3.11 + FastAPI 外挂 Agent 服务
# 职责：MCP 工具集合 + A2A 任务执行 + 独立 LLM 推理
# ============================================================

# ---------- 构建与运行阶段 ----------
FROM python:3.11-slim

# 设置工作目录
WORKDIR /app

# 设置环境变量：Python 不生成 .pyc 文件，日志直接输出到 stdout
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# 配置 pip 国内镜像源（阿里云镜像），加速依赖安装
RUN pip config set global.index-url https://mirrors.aliyun.com/pypi/simple/ \
    && pip config set global.trusted-host mirrors.aliyun.com

# 复制依赖文件（利用 Docker 缓存层）
COPY requirements.txt .

# 安装 Python 依赖
RUN pip install --no-cache-dir -r requirements.txt

# Playwright/Chromium 运行依赖（dynamic / stealthy 模式需要）
RUN apt-get update && apt-get install -y --no-install-recommends \
    libnss3 libnspr4 libdbus-1-3 libatk1.0-0 libatk-bridge2.0-0 \
    libcups2 libdrm2 libxkbcommon0 libxcomposite1 libxdamage1 \
    libxfixes3 libxrandr2 libgbm1 libpango-1.0-0 libcairo2 libasound2 \
    libx11-6 libxext6 libxcb1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# 安装 Scrapling 浏览器（Playwright Chromium）
RUN scrapling install

# 复制全部源码
COPY src/ ./src/

# 创建非 root 用户运行服务（安全最佳实践）
RUN useradd --create-home --shell /bin/bash appuser \
    && chown -R appuser:appuser /app
USER appuser

# 暴露端口 5002
EXPOSE 5002

# 健康检查：定期检查 /health 端点
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:5002/health')" || exit 1

# 启动 FastAPI 服务（uvicorn）
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "5002"]
