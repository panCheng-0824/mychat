# ============================================================
# chat_agent · Dockerfile
# Python 3.11 + FastAPI + LangGraph 主 Agent 引擎
# 职责：Router 分发、角色回复、话题守卫、摘要生成、Redis Checkpoint
# ============================================================

# ---------- 构建与运行阶段 ----------
FROM python:3.11-slim

# 设置工作目录
WORKDIR /app

# 设置环境变量：Python 不生成 .pyc 文件，日志直接输出到 stdout
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# 复制依赖文件（利用 Docker 缓存层）
COPY requirements.txt .

# 安装 Python 依赖（使用国内镜像加速）
RUN pip install --no-cache-dir -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 复制全部源码
COPY src/ ./src/

# 暴露端口 5001
EXPOSE 5001

# 启动 FastAPI 服务（uvicorn 模块方式启动，支持热重载调试时改用 --reload）
CMD ["python", "-m", "uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "5001"]
