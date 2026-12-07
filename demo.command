#!/usr/bin/env bash
# macOS: double-click to open the chat page on the bundled demo data only (for showing Zhiji to others).
# Your config.toml and your own notes are not read. Close this window to stop.
cd "$(dirname "$0")"
for d in "$HOME/.local/bin" "$HOME/.cargo/bin" "/opt/homebrew/bin" "/usr/local/bin"; do
  [[ -x "$d/uv" ]] && export PATH="$d:$PATH"
done
echo "演示模式：只使用自带的演示数据「模拟人生」，不读取你的配置和笔记。"
export ZHIJI_DEMO=1
if command -v caffeinate >/dev/null 2>&1; then caffeinate -i uv run zhiji web --port 8775; else uv run zhiji web --port 8775; fi
echo
read -r -p "按回车关闭窗口……"
