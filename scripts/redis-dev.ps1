# Dev Redis in WSL2 Ubuntu. WSL stops the distro when no process is attached,
# which silently kills Redis - so we keep one hidden wsl process alive.
# Usage (PowerShell, project root):
#   .\scripts\redis-dev.ps1          start (or confirm running)
#   .\scripts\redis-dev.ps1 -Stop    stop the keep-alive (Redis stops with the distro)
# Keep this file ASCII-only (Windows PowerShell 5.1 reads BOM-less UTF-8 as ANSI).
param([switch]$Stop)

$marker = 'secret-perfume-redis-keepalive'

function Get-KeepAlive {
    Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" |
        Where-Object { $_.CommandLine -like "*$marker*" }
}

if ($Stop) {
    # Start-Process spawns a parent and a child wsl.exe; killing one usually ends both.
    Get-KeepAlive | ForEach-Object {
        try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop; "stopped keep-alive pid $($_.ProcessId)" } catch {}
    }
    if (Get-KeepAlive) { throw 'keep-alive still running' } else { 'redis keep-alive stopped' }
    return
}

if (-not (Get-KeepAlive)) {
    $cmd = "systemctl start redis-server; exec -a $marker sleep infinity"
    Start-Process -FilePath 'wsl.exe' -ArgumentList @('-d', 'Ubuntu', '-u', 'root', '--', 'bash', '-c', "`"$cmd`" # $marker") -WindowStyle Hidden | Out-Null
}

for ($i = 0; $i -lt 20; $i++) {
    $pong = (wsl.exe -d Ubuntu -u root -- redis-cli ping 2>$null) -join ''
    if ($pong -match 'PONG') { "redis ready at redis://localhost:6379"; return }
    Start-Sleep -Seconds 1
}
throw 'redis did not answer PING within 20s'
