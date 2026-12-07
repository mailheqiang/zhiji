#!/usr/bin/env bash
# 知己 Zhiji: open the workbench in its own window (macOS / Linux).
# Uses Chrome / Edge "app window" mode when available, otherwise your default browser.
cd "$(dirname "$0")"
for d in "$HOME/.local/bin" "$HOME/.cargo/bin" "/opt/homebrew/bin" "/usr/local/bin"; do
  [[ -x "$d/uv" ]] && export PATH="$d:$PATH"
done
if [[ ! -f config.toml ]]; then
  echo "还没有安装/配置，请先运行 install.sh（macOS 可双击 install.command）。"; exit 1
fi
if command -v caffeinate >/dev/null 2>&1; then
  exec caffeinate -i uv run zhiji workbench
fi
exec uv run zhiji workbench
