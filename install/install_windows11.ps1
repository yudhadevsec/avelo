# Muse Remote Agent v1.4 - CLI - Windows 11 installer
# Run in PowerShell as your normal user (NOT as Administrator unless you need it).
# What it does:
#   1. Checks Python 3.11+
#   2. Creates a venv in the project folder, installs requirements
#   3. Generates a Bearer token (token.txt) if none exists - SAVE IT
#   4. Creates a Start Menu shortcut "Muse Remote Agent" (CLI menu)
#   5. Optionally (only if you answer Y) creates a startup task
#   6. Prints the connection URL and next steps (Tailscale, etc.)
# It does NOT open any firewall port and does NOT expose the agent to the
# public internet. Bind is 127.0.0.1 by default.

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$AgentDir = Join-Path $ProjectRoot "windows_agent"
# Backup the existing agent folder before overwriting (in-place migration, e.g. v1.3).
$BackupDir = Join-Path $ProjectRoot "windows_agent-backup-v1.3"
if ((Test-Path (Join-Path $AgentDir "agent.py")) -and -not (Test-Path $BackupDir)) {
    Copy-Item -Path $AgentDir -Destination $BackupDir -Recurse
    Write-Host "Backup of the old agent folder created at $BackupDir" -ForegroundColor Green
}
$VenvDir = Join-Path $AgentDir ".venv"
$Python = Get-Command python -ErrorAction SilentlyContinue
if (-not $Python) {
    Write-Host "ERROR: Python not found. Install Python 3.11+ from https://www.python.org/downloads/ and tick 'Add python.exe to PATH', then re-run this script." -ForegroundColor Red
    exit 1
}
$Version = (& python --version) -replace "Python ",""
Write-Host "Python $Version found at $($Python.Source)" -ForegroundColor Green
if ([version]$Version -lt [version]"3.11") {
    Write-Host "ERROR: Python 3.11+ required, found $Version." -ForegroundColor Red
    exit 1
}

Write-Host "Creating virtual environment..." -ForegroundColor Cyan
if (-not (Test-Path $VenvDir)) { python -m venv $VenvDir }
& "$VenvDir\Scripts\python.exe" -m pip install --upgrade pip
& "$VenvDir\Scripts\pip.exe" install -r (Join-Path $AgentDir "requirements.txt")
Write-Host "Dependencies installed." -ForegroundColor Green

# Token: generate only if missing (agent.py also generates on first run).
$TokenFile = Join-Path $AgentDir "token.txt"
if (-not (Test-Path $TokenFile)) {
    $Bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($Bytes)
    $Token = [Convert]::ToBase64String($Bytes)
    Set-Content -Path $TokenFile -Value $Token -NoNewline
    Write-Host "Token generated and saved to $TokenFile" -ForegroundColor Yellow
} else {
    Write-Host "Existing token found in $TokenFile (not overwritten)." -ForegroundColor Yellow
}
$Token = Get-Content $TokenFile -Raw

# Start Menu shortcut
$Shell = New-Object -ComObject WScript.Shell
$ShortcutPath = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Muse Remote Agent.lnk"
$Shortcut = $Shell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = Join-Path $AgentDir "launcher.bat"
$Shortcut.Arguments = ""
$Shortcut.WorkingDirectory = $AgentDir
$Shortcut.Description = "Muse Remote Agent v1.4 - CLI menu, one window"
$Shortcut.Save()
Write-Host "Start Menu shortcut created: $ShortcutPath" -ForegroundColor Green

# Optional startup task - user must explicitly confirm.
$Answer = Read-Host "Start the agent automatically when you sign in? (Y/N, default N)"
if ($Answer -eq "Y" -or $Answer -eq "y") {
    $Action = New-ScheduledTaskAction -Execute "$VenvDir\Scripts\pythonw.exe" -Argument "`"$AgentDir\agent.py`"" -WorkingDirectory $AgentDir
    $Trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName "ConnorRemoteAgent" -Action $Action -Trigger $Trigger -Settings $Settings -Description "Muse Remote Agent v1.4 (owner-installed)" -Force | Out-Null
    Write-Host "Startup task 'ConnorRemoteAgent' created. Remove it any time with uninstall.ps1." -ForegroundColor Green
} else {
    Write-Host "No startup task created. Start it manually from the Start Menu when you want Connor to connect." -ForegroundColor Cyan
}

Write-Host ""
Write-Host "==============================================" -ForegroundColor Cyan
Write-Host "Muse Remote Agent v1.4 CLI installed." -ForegroundColor Green
Write-Host "Agent folder: $AgentDir"
Write-Host "Local URL:    http://127.0.0.1:8765/status"
Write-Host "Your token is in: $TokenFile (the value is never printed here)"
Write-Host "SAVE THIS TOKEN FILE. Share the token ONLY with Connor, over a private channel, never in a group chat."
Write-Host ""
Write-Host "Next steps (see README.md):"
Write-Host " 1. Install Tailscale on this PC and sign in (preferred tunnel)."
Write-Host " 2. Start Menu > Muse Remote Agent, then press 1 in the menu."
Write-Host " 3. Give Connor your Tailscale IP (e.g. 100.x.x.x) + this token."
Write-Host " 4. To STOP access instantly: open the menu, press 2, or close the menu (option 8)."
Write-Host "==============================================" -ForegroundColor Cyan
