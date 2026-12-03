@echo off
chcp 65001 >nul
title AutoCourse
echo ===================================================================
echo  正在启动 AutoCourse
echo  本地服务地址: http://127.0.0.1:8000
echo ===================================================================
cd /d "%~dp0"
python main.py
if errorlevel 1 (
    echo.
    echo 程序异常退出，请检查上方报错信息。
    pause
)
