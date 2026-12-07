#!/usr/bin/env bash
# 知己 Zhiji: open the chat page in your browser (macOS / Linux)
cd "$(dirname "$0")"
for d in "$HOME/.local/bin" "$HOME/.cargo/bin" "/opt/homebrew/bin" "/usr/local/bin"; do
  [[ -x "$d/uv" ]] && export PATH="$d:$PATH"
done
if [[ ! -f config.toml ]]; then
  echo "还没有安装/配置，请先运行 install.sh（macOS 可双击 install.command）。"; exit 1
fi
# macOS: keep the computer awake while the chat server is running.
if command -v caffeinate >/dev/null 2>&1; then
  exec caffeinate -i uv run zhiji web
fi
exec uv run zhiji web
