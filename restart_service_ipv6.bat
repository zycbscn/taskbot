@echo off
echo 正在重启 TaskBot 服务...
echo.

echo 1. 停止现有服务...
net stop TaskBot
if errorlevel 1 (
    echo 服务未运行或停止失败，尝试强制终止进程...
    taskkill /F /IM python.exe /FI "WINDOWTITLE eq TaskBot*" 2>nul
)

echo.
echo 2. 等待 2 秒...
timeout /t 2 /nobreak >nul

echo.
echo 3. 启动新服务...
cd /d "C:\Users\zycbs\Documents\Zhanlu\2026-08-28\a6ply4jdaf"
start "TaskBot" /B .venv\Scripts\python.exe main.py

echo.
echo 4. 等待服务启动...
timeout /t 3 /nobreak >nul

echo.
echo 5. 验证服务状态...
netstat -ano | findstr :8002 | findstr LISTENING

echo.
echo 完成！服务已重启。
echo 现在服务应该同时监听 IPv4 和 IPv6。
pause
