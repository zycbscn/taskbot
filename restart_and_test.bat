@echo off
echo 正在重启 TaskBot 服务...
net stop TaskBot
timeout /t 2 /nobreak >nul
net start TaskBot
echo.
echo 服务重启完成！
echo.
echo 正在测试企业微信配置...
timeout /t 3 /nobreak >nul
curl -X POST http://localhost:8002/api/wecom-app/test
echo.
pause
