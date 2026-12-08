@echo off
net session >nul 2>&1
if %errorLevel% neq 0 (
    powershell -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0fix_defender.ps1"

net stop TaskBot
timeout /t 3 /nobreak >nul
net start TaskBot
timeout /t 2 /nobreak >nul
sc query TaskBot | findstr "RUNNING" >nul
if %errorlevel% equ 0 (
    echo OK: TaskBot restarted successfully
) else (
    echo FAIL: TaskBot restart failed
)