@echo off
:: 请求管理员权限
net session >nul 2>&1
if %errorLevel% neq 0 (
    powershell -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b
)

chcp 65001 >nul 2>&1
title 重启任务机器人
color 0A

echo ============================================
echo   任务机器人服务重启工具
echo ============================================
echo.

echo [1/4] 正在停止 TaskBot 服务...
net stop TaskBot
if %errorlevel% neq 0 (
    echo [!] 停止服务失败或服务未运行，继续...
)
echo.

echo [2/4] 等待服务完全停止...
timeout /t 3 /nobreak >nul
echo.

echo [3/4] 正在启动 TaskBot 服务...
net start TaskBot
if %errorlevel% neq 0 (
    echo [X] 启动服务失败！
    color 0C
    echo.
    pause
    exit /b 1
)
echo.

echo [4/4] 验证服务状态...
timeout /t 2 /nobreak >nul
sc query TaskBot | findstr "RUNNING" >nul
if %errorlevel% equ 0 (
    echo.
    echo ============================================
    echo   [OK] TaskBot 服务已成功重启！
    echo   后台地址: http://localhost:8002
    echo ============================================
) else (
    echo.
    echo [X] 服务状态异常，请检查日志
    color 0C
)
echo.
pause
