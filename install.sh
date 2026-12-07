#!/usr/bin/env bash
# 知己 Zhiji installer (macOS / Linux)
# 1) Python environment via uv  2) config wizard  3) local models  4) index  5) self-check
set -euo pipefail
cd "$(dirname "$0")"

step() { printf "\n\033[1;36m==> %s\033[0m\n" "$*"; }
yes()  { read -r -p "$1 [Y/n] " a; [[ -z "$a" || "$a" =~ ^[Yy] ]]; }

step "1/5 准备 Python 环境"
for d in "$HOME/.local/bin" "$HOME/.cargo/bin" "/opt/homebrew/bin" "/usr/local/bin"; do
  [[ -x "$d/uv" ]] && export PATH="$d:$PATH"
done
if ! command -v uv >/dev/null 2>&1; then
  echo "需要 uv（Python 环境管理工具，约 30MB，官网 https://docs.astral.sh/uv/）。"
  if yes "现在安装 uv？"; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
  else
    echo "请先安装 uv 后重新运行。"; exit 1
  fi
fi
uv sync --all-extras --quiet
echo "Python 环境就绪。"

step "2/5 配置（大模型 + key + 笔记文件夹）"
if [[ -f config.toml ]]; then
  echo "已存在 config.toml。"
  if yes "要重新配置吗？"; then uv run zhiji setup; fi
else
  echo "可以先用自带的演示数据「模拟人生」体验（不需要任何 key，全部在本地运行），以后随时运行 uv run zhiji setup 换成自己的。"
  if yes "先用演示数据体验？（选 n 现在就配置自己的模型和笔记）"; then
    echo "好的，使用演示模式。"
  else
    uv run zhiji setup
  fi
fi

step "3/5 本地模型"
uv run zhiji install-models

step "4/5 建立笔记索引"
uv run zhiji index || echo "索引失败，可以稍后运行：uv run zhiji index"

step "5/5 自检"
uv run zhiji doctor || true

printf "\n\033[1;32m安装完成。\033[0m以后双击 chat.command 打开聊天页面，或双击 workbench.command 打开工作台。\n"
