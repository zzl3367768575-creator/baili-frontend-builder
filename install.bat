@echo off
chcp 65001 >nul
title 安装 frontend-builder 技能
echo.
echo   正在安装 frontend-builder 到豆包技能目录...
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
echo.
echo   按任意键关闭窗口。
pause >nul
