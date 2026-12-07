#!/usr/bin/env bash
# 知己 Zhiji: interactive mode (macOS / Linux)
cd "$(dirname "$0")"
for d in "$HOME/.local/bin" "$HOME/.cargo/bin" "/opt/homebrew/bin" "/usr/local/bin"; do
  [[ -x "$d/uv" ]] && export PATH="$d:$PATH"
done
if [[ ! -f config.toml ]]; then
  echo "演示模式：还没有配置，使用自带的演示数据「模拟人生」。想换成自己的笔记：uv run zhiji setup"
fi
# macOS: keep the computer awake while a (multi-minute) answer is being generated.
if command -v caffeinate >/dev/null 2>&1; then
  exec caffeinate -i uv run zhiji chat
fi
exec uv run zhiji chat
