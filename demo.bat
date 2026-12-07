@echo off
rem Windows: double-click to open the chat page on the bundled demo data only (for showing Zhiji to others).
rem Your config.toml and your own notes are not read. Close this window to stop.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
echo Demo mode: only the bundled demo data is used; your config and notes are not read.
set ZHIJI_DEMO=1
uv run zhiji web --port 8775
pause
