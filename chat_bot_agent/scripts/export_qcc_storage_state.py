#!/usr/bin/env python3
"""
导出企查查 Playwright storage_state（含 Cookie + localStorage）

用法：
  cd chat_bot_agent
  source .venv/bin/activate
  python scripts/export_qcc_storage_state.py

流程：
  1. 打开非 headless 浏览器并访问企查查
  2. 在浏览器中手动登录（含验证码）
  3. 回到终端按 Enter
  4. 将 storage_state 保存为 JSON，可复制到抓取页「高级选项」

默认输出：chat_bot_agent/.secrets/qcc-storage-state.json（已加入 .gitignore）
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DEFAULT_URL = "https://www.qcc.com/"
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / ".secrets" / "qcc-storage-state.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="导出企查查 Playwright storage_state")
    parser.add_argument(
        "--url",
        default=DEFAULT_URL,
        help=f"打开的起始 URL（默认 {DEFAULT_URL}）",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"输出 JSON 路径（默认 {DEFAULT_OUTPUT}）",
    )
    parser.add_argument(
        "--verify-url",
        default="",
        help="登录后额外访问的验证 URL，例如公司详情页；留空则只保存当前页状态",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("未安装 Playwright。请先执行：", file=sys.stderr)
        print('  pip install "scrapling[fetchers]" && scrapling install', file=sys.stderr)
        return 1

    output_path: Path = args.output
    output_path.parent.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("企查查 storage_state 导出工具")
    print("=" * 60)
    print(f"目标 URL : {args.url}")
    print(f"输出文件 : {output_path}")
    print()
    print("步骤：")
    print("  1. 即将打开浏览器，请在页面中完成登录")
    print("  2. 登录成功后，可随便打开一条公司详情页确认已登录")
    print("  3. 回到此终端，按 Enter 保存登录态")
    print("=" * 60)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False, channel="chrome")
        context = browser.new_context(
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            viewport={"width": 1440, "height": 900},
        )
        page = context.new_page()
        page.goto(args.url, wait_until="domcontentloaded", timeout=120_000)

        input("\n>>> 登录完成后按 Enter 继续...\n")

        if args.verify_url.strip():
            print(f"正在访问验证页: {args.verify_url.strip()}")
            page.goto(args.verify_url.strip(), wait_until="networkidle", timeout=120_000)
            input(">>> 确认页面正常后，再按 Enter 保存...\n")

        state = context.storage_state()
        browser.close()

    output_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    cookie_names = [c.get("name", "?") for c in state.get("cookies", [])]
    origin_count = len(state.get("origins", []))

    print()
    print("保存成功。")
    print(f"  Cookies 数量 : {len(cookie_names)}")
    if cookie_names:
        preview = ", ".join(cookie_names[:8])
        suffix = " ..." if len(cookie_names) > 8 else ""
        print(f"  Cookie 名称    : {preview}{suffix}")
    print(f"  Origins 数量   : {origin_count}")
    print()
    print("下一步（抓取页）：")
    print("  1. 打开 chat_web → 抓取")
    print("  2. 展开「高级选项」")
    print("  3. 将下面文件的全部内容粘贴到「Playwright storage_state JSON」")
    print(f"     {output_path}")
    print("  4. 模式选 stealthy，超时 90s，填入公司页 URL 后抓取")
    print()
    print("或只复制关键 Cookie（若页面只需 Cookie）：")
    qcc_cookies = [
        c for c in state.get("cookies", [])
        if "qcc" in (c.get("domain") or "").lower()
    ]
    if qcc_cookies:
        simple = {c["name"]: c["value"] for c in qcc_cookies if c.get("name")}
        print(json.dumps(simple, ensure_ascii=False, indent=2))
    print()
    print("注意：该文件含登录凭证，请勿提交 git 或分享给他人。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
