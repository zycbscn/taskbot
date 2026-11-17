@echo off
echo 正在重启 TaskBot 服务...
net stop TaskBot
timeout /t 3 /nobreak >nul
net start TaskBot
echo 服务重启完成
pause
