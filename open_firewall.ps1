# 以管理员权限运行此脚本，开放 8002 端口
$ruleName = "TaskBot Web UI (Port 8002)"

# 检查规则是否已存在
$existingRule = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue

if ($existingRule) {
    Write-Host "防火墙规则已存在，正在更新..." -ForegroundColor Yellow
    Remove-NetFirewallRule -DisplayName $ruleName
}

# 添加入站规则
New-NetFirewallRule -DisplayName $ruleName `
    -Direction Inbound `
    -Protocol TCP `
    -LocalPort 8002 `
    -Action Allow `
    -Profile Any `
    -Description "允许外部访问任务机器人 Web 管理界面"

Write-Host "✓ 防火墙规则已添加：允许 TCP 8002 端口入站连接" -ForegroundColor Green

# 验证规则
Get-NetFirewallRule -DisplayName $ruleName | Select-Object DisplayName, Direction, Action, Enabled
