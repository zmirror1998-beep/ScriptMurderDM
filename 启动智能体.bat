@echo off
chcp 65001 >nul
title 剧本杀智能体

echo.
echo ╔════════════════════════════════════════════╗
echo ║       剧本杀智能体 - Web服务                ║
echo ╚════════════════════════════════════════════╝
echo.

cd /d "%~dp0"

echo 正在启动服务...
echo.
echo 浏览器访问: http://127.0.0.1:5000
echo 手机访问: 请确保在同一局域网，使用电脑IP地址:5000
echo.
echo 按 Ctrl+C 停止服务
echo.

"C:\Users\86188\AppData\Local\Programs\Python\Python311\python.exe" app.py

pause
