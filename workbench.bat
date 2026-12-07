@echo off
rem Windows: double-click to open the workbench window. Close this window to stop.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
if not exist config.toml (
  echo Not configured yet. Please run install.bat first.
  pause
  exit /b 1
)
uv run zhiji workbench
pause
