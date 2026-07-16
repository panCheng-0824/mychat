#!/bin/bash
# OpenAvatarChat Launch Script（mychat · macOS）
# Usage: ./launch.sh

set -e

cd "$(dirname "$0")"

if [ ! -d "venv" ] && [ ! -d ".venv" ]; then
  echo "未找到 venv/.venv，请先按 OpenAvatarChat README 安装依赖（建议 python -m venv venv && pip install -r requirements.txt）"
  exit 1
fi

# Activate venv
if [ -f "venv/bin/activate" ]; then
  # shellcheck disable=SC1091
  source venv/bin/activate
else
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

FRONTEND_DIST="src/service/frontend_service/frontend/dist/index.html"
if [ ! -f "$FRONTEND_DIST" ]; then
  echo "警告: 未找到前端构建产物 $FRONTEND_DIST"
  echo "若前端 submodule 未就绪，请在仓库根目录按 README「OpenAvatarChat」一节初始化并构建 WebUI。"
fi

# mychat 外置 TTS 注入依赖 ExternalInjector，必须用 streamer_only 配置
# （chat_local_mac 自带 ASR/LLM/TTS，没有 inject 注册，会导致 active_sessions=[]）
echo "Starting OpenAvatarChat with chat_streamer_only.yaml (macOS)..."
python src/demo.py --config config/chat_streamer_only.yaml

echo "Service stopped."
