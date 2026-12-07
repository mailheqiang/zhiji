@echo off
rem Windows: double-click to open the workbench window. Close this window to stop.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
if not exist config.toml echo Demo mode: no config yet, using the bundled demo data. Run "uv run zhiji setup" to use your own notes.
uv run zhiji workbench
pause
