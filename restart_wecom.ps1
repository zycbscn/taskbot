# Restart TaskBot service with admin privileges
$scriptPath = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonPath = Join-Path $scriptPath ".venv\Scripts\python.exe"
$mainPath = Join-Path $scriptPath "main.py"

# Stop existing processes
Get-Process python -ErrorAction SilentlyContinue | Where-Object {
    $_.Path -like "*a6ply4jdaf*"
} | Stop-Process -Force -ErrorAction SilentlyContinue

Start-Sleep -Seconds 2

# Start new process
Start-Process -FilePath $pythonPath -ArgumentList $mainPath -WorkingDirectory $scriptPath -WindowStyle Hidden

Write-Host "TaskBot service restarted"
Write-Host "Current public IP: " -NoNewline

# Get public IP
try {
    $ip = (Invoke-WebRequest -Uri "https://api.ipify.org" -UseBasicParsing -TimeoutSec 5).Content
    Write-Host $ip -ForegroundColor Green
    Write-Host ""
    Write-Host "Please add this IP to WeCom admin console:" -ForegroundColor Yellow
    Write-Host "App Management -> Custom App -> Trusted IP -> Add $ip" -ForegroundColor Cyan
} catch {
    Write-Host "Failed to get IP" -ForegroundColor Red
}
