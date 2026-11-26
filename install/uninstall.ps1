# Muse Remote Agent v1 - uninstaller (kill-switch + full removal)
# Run in PowerShell. It:
#   1. Stops any running agent (python agent.py) process
#   2. Removes the "ConnorRemoteAgent" scheduled task, if any
#   3. Removes the Start Menu shortcut
#   4. Deletes the token file (old token can never be reused)
#   5. Optionally deletes the whole project folder (you confirm)
# After this, Connor / any agent can NO LONGER reach this PC.

$ErrorActionPreference = "Continue"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$AgentDir = Join-Path $ProjectRoot "windows_agent"

Write-Host "Stopping Muse Remote Agent..." -ForegroundColor Cyan
Get-Process python -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -like "*connor-remote-agent*" -or $_.CommandLine -like "*agent.py*" } |
    Stop-Process -Force -ErrorAction SilentlyContinue
# Fallback: stop any python process whose command line mentions agent.py
Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*agent.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

Unregister-ScheduledTask -TaskName "ConnorRemoteAgent" -Confirm:$false -ErrorAction SilentlyContinue
Write-Host "Startup task removed (if it existed)." -ForegroundColor Green

$ShortcutPath = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Muse Remote Agent.lnk"
if (Test-Path $ShortcutPath) { Remove-Item $ShortcutPath -Force; Write-Host "Shortcut removed." -ForegroundColor Green }

$TokenFile = Join-Path $AgentDir "token.txt"
if (Test-Path $TokenFile) { Remove-Item $TokenFile -Force; Write-Host "Token deleted - old token is now useless." -ForegroundColor Green }

$Answer = Read-Host "Delete the whole project folder $ProjectRoot ? (Y/N, default N)"
if ($Answer -eq "Y" -or $Answer -eq "y") {
    Remove-Item -Recurse -Force $ProjectRoot
    Write-Host "Project folder deleted." -ForegroundColor Green
} else {
    Write-Host "Project folder kept at $ProjectRoot. Delete it manually any time." -ForegroundColor Cyan
}
Write-Host "Muse Remote Agent is uninstalled. No remote access remains." -ForegroundColor Green
