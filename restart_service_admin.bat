@echo off
echo Stopping TaskBot service...
net stop TaskBot
timeout /t 2 /nobreak >nul

echo Starting TaskBot service...
net start TaskBot

echo.
echo TaskBot service restarted successfully!
echo.
echo Testing WeCom API...
curl -s http://localhost:8002/api/wecom-app/public-ip
echo.
echo.
pause
