# Avelo - buka menu CLI sebagai administrator.
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $Root "runtime\python.exe"
$Menu = Join-Path $Root "app\menu.py"

function Test-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not (Test-Admin)) {
    Write-Host "Meminta izin administrator. Klik Yes."
    $args = "-NoProfile -ExecutionPolicy Bypass -File `"$($MyInvocation.MyCommand.Path)`""
    Start-Process powershell.exe -Verb RunAs -ArgumentList $args -WorkingDirectory $Root
    exit 0
}

if (-not (Test-Path $Python)) {
    Write-Host "Runtime tidak ditemukan: $Python"
    Write-Host "Unzip ulang paketnya, jangan pindahkan Start.bat keluar folder."
    Start-Sleep -Seconds 3
    exit 1
}

Set-Location (Join-Path $Root "app")
# Unicode untuk logo dan tabel pairing di CMD Windows.
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
$env:PYTHONIOENCODING = "utf-8"
& $Python $Menu
