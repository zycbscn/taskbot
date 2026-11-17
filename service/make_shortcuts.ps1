param(
    [string]$RestartName,
    [string]$AdminName
)

$desktop = [Environment]::GetFolderPath('Desktop')
$base = "C:\Users\zycbs\Documents\Zhanlu\2026-08-28\a6ply4jdaf"

$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut("$desktop\$RestartName.lnk")
$lnk.TargetPath = "wscript.exe"
$lnk.Arguments = "//B ""$base\service\restart_elevated.vbs"""
$lnk.IconLocation = "$base\service\icon.ico"
$lnk.WorkingDirectory = $base
$lnk.Save()

$urlContent = "[InternetShortcut]`r`nURL=http://127.0.0.1:8000`r`nIconFile=$base\service\icon.ico`r`nIconIndex=0"
Set-Content -Path "$desktop\$AdminName.url" -Value $urlContent

Write-Output "shortcuts created"
