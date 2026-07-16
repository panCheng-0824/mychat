#!/usr/bin/env bash
# 通过代理加速安装 Scrapling 所需浏览器（stealthy 用 patchright，dynamic 用 playwright）
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [[ -f .venv/bin/activate ]]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

PROXY="${HTTPS_PROXY:-http://127.0.0.1:7897}"
export HTTPS_PROXY="$PROXY"
export HTTP_PROXY="$PROXY"
export ALL_PROXY="$PROXY"

echo "使用代理: $PROXY"
echo "安装 patchright chromium（stealthy 模式）..."
patchright install chromium

echo "安装 playwright chromium（dynamic 模式）..."
playwright install chromium

echo "完成。若仍失败，可在抓取页勾选「使用本机 Chrome」跳过下载。"
