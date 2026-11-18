# One-click public demo: starts the app on 127.0.0.1:8765 and a Cloudflare quick tunnel, then prints the public URL.
# Usage (PowerShell, from the repo root):   .\scripts\start_public.ps1
# Stop: press Ctrl+C in this window (both processes are stopped).
# Notes:
#   - The URL changes every time the tunnel restarts. Keep this window open while people are visiting.
#   - --protocol http2 is required on machines where a VPN/TUN adapter blocks QUIC (UDP).
#   - cloudflared is looked up in $env:CLOUDFLARED, then PATH, then %USERPROFILE%\tools\cloudflared\cloudflared.exe

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$cf = $env:CLOUDFLARED
if (-not $cf) { $cmd = Get-Command cloudflared -ErrorAction SilentlyContinue; if ($cmd) { $cf = $cmd.Source } }
if (-not $cf) { $cf = Join-Path $env:USERPROFILE "tools\cloudflared\cloudflared.exe" }
if (-not (Test-Path $cf)) { Write-Host "cloudflared not found. Download it from https://github.com/cloudflare/cloudflared/releases and set `$env:CLOUDFLARED." -ForegroundColor Red; exit 1 }

$logDir = Join-Path $root ".run"
New-Item -ItemType Directory -Force $logDir | Out-Null
$appLog = Join-Path $logDir "app.log"
$tunLog = Join-Path $logDir "tunnel.log"
Remove-Item $tunLog -ErrorAction SilentlyContinue

$env:PYTHONIOENCODING = "utf-8"
$env:TRUSTED_IP_HEADER = "cf-connecting-ip"   # per-visitor rate limit behind the tunnel

$app = Start-Process uv -ArgumentList "run", "uvicorn", "receptionist.app:app", "--host", "127.0.0.1", "--port", "8765" `
    -RedirectStandardOutput $appLog -RedirectStandardError (Join-Path $logDir "app.err.log") -PassThru -WindowStyle Hidden
$tun = Start-Process $cf -ArgumentList "tunnel", "--no-autoupdate", "--protocol", "http2", "--url", "http://127.0.0.1:8765" `
    -RedirectStandardOutput (Join-Path $logDir "tunnel.out.log") -RedirectStandardError $tunLog -PassThru -WindowStyle Hidden

try {
    $url = $null
    for ($i = 0; $i -lt 60 -and -not $url; $i++) {
        Start-Sleep -Seconds 2
        if (Test-Path $tunLog) {
            $text = Get-Content $tunLog -Raw -ErrorAction SilentlyContinue
            if ($text -match "Registered tunnel connection" -and $text -match "https://[a-z0-9-]+\.trycloudflare\.com") { $url = $Matches[0] }
        }
    }
    if (-not $url) { Write-Host "Tunnel did not come up. See $tunLog" -ForegroundColor Red; exit 1 }
    Set-Content -Path (Join-Path $logDir "url.txt") -Value $url -Encoding ascii
    Write-Host ""
    Write-Host "  Public URL:  $url" -ForegroundColor Green
    Write-Host "  Local URL:   http://127.0.0.1:8765"
    Write-Host "  Logs:        $logDir"
    Write-Host "  Press Ctrl+C to stop."
    Write-Host ""
    while (-not $app.HasExited -and -not $tun.HasExited) { Start-Sleep -Seconds 3 }
    Write-Host "A process exited (app: $($app.HasExited), tunnel: $($tun.HasExited)). See logs." -ForegroundColor Yellow
}
finally {
    foreach ($p in @($app, $tun)) { if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue } }
    # uv spawns python as a child; make sure nothing is left listening on 8765
    Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
}
