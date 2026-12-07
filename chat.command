#!/usr/bin/env bash
# macOS: double-click to open the chat page. Close this window to stop.
cd "$(dirname "$0")"
./chat.sh
echo
read -r -p "按回车关闭窗口……"
