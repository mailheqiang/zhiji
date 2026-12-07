#!/usr/bin/env bash
# macOS: double-click to open the workbench window. Close this terminal window to stop.
cd "$(dirname "$0")"
./workbench.sh
echo
read -r -p "按回车关闭窗口……"
