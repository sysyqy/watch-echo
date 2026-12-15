@echo off
chcp 65001 >nul
setlocal

cd /d "%~dp0\.."

echo [watch-echo] 零二进制源码直启模式（适用于不想运行打包 exe 的环境）
where uv >nul 2>&1
if %errorlevel%==0 (
    uv sync --extra desktop
    uv run watch-echo --open-browser --tray
    goto :eof
)

echo 未检测到 uv，尝试使用系统 python 启动...
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    .venv\Scripts\pip.exe install -e ".[desktop]"
)
.venv\Scripts\python.exe -m bili_echo --open-browser --tray
