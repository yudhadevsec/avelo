# Muse Remote Agent v1.4 - simple CLI menu.
# One window only. No GUI, no new windows, no popups.
# The menu is the main process. The backend runs as its child process.
# Closing the menu (option 8) also stops the backend.
# Run: double-click launcher.bat, or Start Menu > Muse Remote Agent.
# Menu: 1 Start, 2 Stop, 3 Check status, 4 Lihat sesi, 5 Hentikan sesi,
#       6 Lokasi token dan rotate token, 7 Tailscale IP,
#       8 Exit menu (menutup menu juga menghentikan backend)

$AgentDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $AgentDir ".venv\Scripts\python.exe"
$PythonW = Join-Path $AgentDir ".venv\Scripts\pythonw.exe"
$AgentPy = Join-Path $AgentDir "agent.py"
$TokenFile = Join-Path $AgentDir "token.txt"
$PidFile = Join-Path $AgentDir "agent.pid"
$LogFile = Join-Path $AgentDir "agent.log"
$ErrFile = Join-Path $AgentDir "agent-error.log"
$Port = 8765
$script:BackendPid = $null
$script:BackendOwned = $false

function Get-Token {
    if (Test-Path $TokenFile) {
        $t = (Get-Content $TokenFile -Raw).Trim()
        if ($t) { return $t }
    }
    return $null
}

function Test-Agent {
    try {
        $null = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/status" -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
        return $true
    } catch {
        if ($_.Exception.Response -and $_.Exception.Response.StatusCode.value__ -eq 401) { return $true }
        return $false
    }
}

function Get-StatusJson {
    $token = Get-Token
    if (-not $token) { return $null }
    try {
        $h = @{ Authorization = "Bearer $token" }
        return Invoke-RestMethod -Uri "http://127.0.0.1:$Port/status" -Headers $h -TimeoutSec 10 -ErrorAction Stop
    } catch {
        return $null
    }
}

function Get-TailscaleIP {
    try {
        $ip = (tailscale ip -4 2>$null | Select-Object -First 1).Trim()
        if ($ip) { return $ip }
    } catch {}
    return ""
}

function Get-PortPid {
    try {
        $line = netstat -ano | Select-String ":$Port" | Select-Object -First 1
        if ($line) {
            $parts = ($line.ToString() -split "\s+") | Where-Object { $_ -ne "" }
            return $parts[$parts.Count - 1]
        }
    } catch {}
    return $null
}

function Show-Error {
    param([string]$What, [string]$Why, [string]$Next)
    Write-Host ""
    Write-Host "Terjadi masalah: $What"
    Write-Host "Kemungkinan penyebab: $Why"
    Write-Host "Langkah berikutnya: $Next"
}

function Start-Agent {
    if (Test-Agent) {
        Write-Host "Agent sudah jalan. Tidak meluncurkan yang kedua."
        if (Test-Path $PidFile) { $script:BackendPid = (Get-Content $PidFile -Raw).Trim() }
        else { $script:BackendPid = Get-PortPid }
        $script:BackendOwned = $true
        return
    }
    $portPid = Get-PortPid
    if ($portPid) {
        Write-Host "Port $Port sudah dipakai oleh proses PID $portPid. Agent mungkin sudah jalan."
        $ans = Read-Host "Hentikan proses lama itu dulu? (ya/tidak)"
        if ($ans -eq "ya") {
            Stop-Process -Id $portPid -Force -ErrorAction SilentlyContinue
            Start-Sleep -Seconds 1
        } else {
            Write-Host "Batal. Pakai Check status dulu untuk memastikan."
            return
        }
    }
    if (Test-Path $PidFile) {
        $oldPid = (Get-Content $PidFile -Raw).Trim()
        $p = Get-Process -Id $oldPid -ErrorAction SilentlyContinue
        if ($p) { Write-Host "Agent sudah jalan (PID $oldPid)."; return }
        Remove-Item $PidFile -ErrorAction SilentlyContinue
    }
    $exe = $Python
    if (-not (Test-Path $exe)) {
        if (Test-Path $PythonW) { $exe = $PythonW }
        else {
            Show-Error "Python tidak ditemukan." "Folder .venv belum ada atau rusak." "Jalankan installer lagi untuk membuat ulang .venv."
            return
        }
    }
    Write-Host "Starting agent..."
    $env:CONNOR_AGENT_HOST = "0.0.0.0"
    try {
        $proc = Start-Process -FilePath $exe -ArgumentList "`"$AgentPy`"" -WorkingDirectory $AgentDir -WindowStyle Hidden -PassThru -RedirectStandardOutput $LogFile -RedirectStandardError $ErrFile
    } catch {
        Show-Error "Agent gagal diluncurkan." "Python gagal jalan atau agent.py tidak ditemukan." "Periksa folder instalasi, lalu jalankan installer lagi."
        return
    }
    $script:BackendPid = $proc.Id
    $script:BackendOwned = $true
    Set-Content -Path $PidFile -Value $proc.Id -NoNewline
    $ok = $false
    for ($i = 0; $i -lt 10; $i++) {
        Start-Sleep -Seconds 1
        if (Test-Agent) { $ok = $true; break }
        $alive = Get-Process -Id $proc.Id -ErrorAction SilentlyContinue
        if (-not $alive) { break }
    }
    if ($ok) { Write-Host "Agent started. Status: http://127.0.0.1:$Port/status" }
    else {
        Show-Error "Agent tidak jalan setelah 10 detik." "Backend mati saat start, atau port $Port dipakai proses lain." "Lihat 10 baris terakhir agent.log di bawah, lalu coba Start lagi."
        if (Test-Path $ErrFile) { Get-Content $ErrFile -Tail 10 }
        if (Test-Path $LogFile) { Get-Content $LogFile -Tail 10 }
        Write-Host "Port $Port mungkin dipakai agent lama. Cek dengan: netstat -ano | findstr $Port"
    }
}

function Stop-Agent {
    $stopped = $false
    if ($script:BackendPid) {
        Stop-Process -Id $script:BackendPid -Force -ErrorAction SilentlyContinue
        Write-Host "Agent stopped (PID $($script:BackendPid))."
        $script:BackendPid = $null
        $script:BackendOwned = $false
        $stopped = $true
    } elseif (Test-Path $PidFile) {
        $oldPid = (Get-Content $PidFile -Raw).Trim()
        Stop-Process -Id $oldPid -Force -ErrorAction SilentlyContinue
        Write-Host "Agent stopped (PID $oldPid)."
        $stopped = $true
    } else {
        $portPid = Get-PortPid
        if ($portPid) {
            Stop-Process -Id $portPid -Force -ErrorAction SilentlyContinue
            Write-Host "Agent stopped (PID $portPid, dari port $Port)."
            $stopped = $true
        } else {
            Write-Host "Agent tidak jalan. Tidak ada yang dihentikan."
        }
    }
    Remove-Item $PidFile -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 1
    if (Test-Agent) {
        Show-Error "Agent masih menjawab di port $Port setelah Stop." "Proses lama masih hidup, atau ada backend lain." "Tutup jendela ini, atau jalankan uninstall.ps1."
    } elseif ($stopped) {
        Write-Host "Agent sudah berhenti dan port $Port sudah bebas."
    }
}

function Show-Sessions {
    $token = Get-Token
    if (-not $token) {
        Show-Error "File token.txt tidak ditemukan." "Agent belum pernah jalan, atau token terhapus." "Jalankan Start lagi supaya token baru dibuat."
        return
    }
    try {
        $h = @{ Authorization = "Bearer $token" }
        $s = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/sessions" -Headers $h -TimeoutSec 10 -ErrorAction Stop
    } catch {
        Show-Error "Agent tidak menjawab dalam 10 detik." "Agent belum jalan, atau Tailscale tidak jalan." "Periksa apakah agent jalan, periksa Tailscale, lalu coba Start lagi."
        return
    }
    if ($s.active -and $s.active.active) {
        Write-Host "Sesi aktif: $($s.active.agent) - tugas $($s.active.task), sejak $($s.active.started_at), idle $($s.active.idle_seconds) detik."
    } else {
        Write-Host "Tidak ada sesi."
    }
    if ($s.history -and $s.history.Count -gt 0) {
        Write-Host "Riwayat sesi:"
        foreach ($item in $s.history) {
            Write-Host "  $($item.agent) - $($item.task), mulai $($item.started_at), selesai $($item.ended_at), cara: $($item.how)"
        }
    }
}

function Stop-Session {
    $token = Get-Token
    if (-not $token) {
        Show-Error "File token.txt tidak ditemukan." "Agent belum pernah jalan, atau token terhapus." "Jalankan Start lagi supaya token baru dibuat."
        return
    }
    $ans = Read-Host "Hentikan sesi yang sedang berjalan? Ketik ya untuk lanjut"
    if ($ans -ne "ya") { Write-Host "Batal. Sesi tetap jalan."; return }
    try {
        $h = @{ Authorization = "Bearer $token"; "X-Agent-Name" = "Owner" }
        $body = @{ agent = "Owner"; reason = "owner stop" } | ConvertTo-Json
        $r = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/session/release" -Method Post -Headers $h -Body $body -ContentType "application/json" -TimeoutSec 10 -ErrorAction Stop
        Write-Host "Sesi dihentikan. Agent berikutnya baru boleh klaim setelah ini."
    } catch {
        Show-Error "Gagal menghentikan sesi." "Agent tidak menjawab, atau tidak ada sesi aktif." "Pakai Check status dulu, lalu coba lagi."
    }
}

function Rotate-Token {
    Write-Host "Token file: $TokenFile"
    Write-Host "Isi token tidak ditampilkan di layar."
    $ans = Read-Host "Rotate token? Agent akan di-stop, token.txt dihapus, lalu agent di-start lagi. Ketik ya untuk lanjut"
    if ($ans -ne "ya") { Write-Host "Batal. Token lama tetap dipakai."; return }
    Stop-Agent
    Remove-Item $TokenFile -ErrorAction SilentlyContinue
    Write-Host "Token lama dihapus. Membuat token baru..."
    Start-Agent
    Write-Host "Token baru sudah dibuat dan disimpan di token.txt."
    Write-Host "Jangan kirim token baru lewat chat. Beri token baru ke agent lewat saluran pribadi."
}

try {
    while ($true) {
        Clear-Host
        $running = Test-Agent
        $statusJson = $null
        if ($running) { $statusJson = Get-StatusJson }
        $tsIp = Get-TailscaleIP
        Write-Host "=============================="
        Write-Host "Muse Remote Agent - CLI menu"
        Write-Host "=============================="
        if ($running) { Write-Host "Status: RUNNING - http://127.0.0.1:$Port/status" }
        else { Write-Host "Status: STOPPED" }
        if ($statusJson -and $statusJson.session -and $statusJson.session.active) {
            Write-Host "Sesi aktif: $($statusJson.session.agent) - tugas $($statusJson.session.task), sejak $($statusJson.session.started_at)"
        } else {
            Write-Host "Sesi aktif: tidak ada sesi"
        }
        if ($tsIp) { Write-Host "Tailscale IP: $tsIp" }
        else { Write-Host "Tailscale IP: tidak jalan atau belum login" }
        Write-Host "Port: $Port"
        Write-Host ""
        Write-Host "1. Start agent"
        Write-Host "2. Stop agent"
        Write-Host "3. Check status"
        Write-Host "4. Lihat sesi yang sedang berjalan"
        Write-Host "5. Hentikan sesi yang sedang berjalan"
        Write-Host "6. Lokasi file token dan rotate token"
        Write-Host "7. Show Tailscale IP"
        Write-Host "8. Exit menu (menutup menu juga menghentikan backend)"
        Write-Host ""
        $choice = Read-Host "Choose 1-8"
        try {
            if ($choice -eq "1") { Start-Agent }
            elseif ($choice -eq "2") { Stop-Agent }
            elseif ($choice -eq "3") {
                if (Test-Agent) {
                    Write-Host "Agent is RUNNING."
                    if ($statusJson -and $statusJson.session -and $statusJson.session.active) {
                        Write-Host "Sesi aktif: $($statusJson.session.agent) - $($statusJson.session.task)"
                    } else { Write-Host "Sesi aktif: tidak ada sesi" }
                } else { Write-Host "Agent is STOPPED." }
            }
            elseif ($choice -eq "4") { Show-Sessions }
            elseif ($choice -eq "5") { Stop-Session }
            elseif ($choice -eq "6") { Rotate-Token }
            elseif ($choice -eq "7") {
                if ($tsIp) { Write-Host "Tailscale IP: $tsIp" }
                else { Show-Error "Tailscale tidak jalan." "Tailscale belum dijalankan atau belum login." "Jalankan Tailscale dan login ke tailnet yang sama, lalu cek IP lagi." }
            }
            elseif ($choice -eq "8") {
                Write-Host "Menutup menu juga menghentikan backend."
                Stop-Agent
                break
            }
            else { Write-Host "Invalid choice. Use 1-8." }
        } catch {
            Show-Error "Menu gagal menjalankan pilihan itu." "Terjadi error yang tidak terduga." "Coba lagi, atau lihat agent.log untuk detail."
        }
        if ($choice -ne "8") {
            Write-Host ""
            Read-Host "Press Enter to continue"
        }
    }
} finally {
    if ($script:BackendOwned -and $script:BackendPid) {
        Stop-Process -Id $script:BackendPid -Force -ErrorAction SilentlyContinue
    }
}
