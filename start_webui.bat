@echo off
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"

echo ========================================================
echo   Town Story Engine CN - 中文短视频创作台启动中...
echo ========================================================

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未检测到 Python，请先安装 Python 3.10+ 并勾选 Add to PATH。
    pause
    exit /b 1
)

python webui.py
if errorlevel 1 (
    echo.
    echo [提示] WebUI 退出异常。可先运行：python check_env.py --fix --mirror
    pause
)
