# Starts Mediary: rebuilds the frontend when its sources are newer than the build, then
# runs the server (which backs up the database first). Stop it with Ctrl+C.
# Opens Mediary in the default browser once it answers (-NoBrowser skips that), or with
# -OpenWith <file> opens that file instead, e.g. the installed app's shortcut (README §4).
# Usage: powershell -ExecutionPolicy Bypass -File scripts/start-mediary.ps1 [-ForceBuild] [-NoBrowser] [-OpenWith <file>]
# Desktop shortcut target (see README §4):
#   powershell.exe -NoExit -ExecutionPolicy Bypass -File "<repo>\scripts\start-mediary.ps1"

param([switch]$ForceBuild, [switch]$NoBrowser, [string]$OpenWith)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$frontend = Join-Path $root 'frontend'
$backend = Join-Path $root 'backend'
$builtIndex = Join-Path $frontend 'dist\index.html'
# The PICK PARTY guest page's own build (stage 44), served by the guest listener.
$builtGuest = Join-Path $frontend 'dist\guest\guest.html'

function Get-NewestSourceTime {
    $inputs = @('src', 'public', 'index.html', 'guest.html', 'package.json', 'package-lock.json', 'vite.config.ts', 'vite.guest.config.ts', 'tsconfig.json', 'tsconfig.app.json', 'tsconfig.node.json') |
        ForEach-Object { Join-Path $frontend $_ } |
        Where-Object { Test-Path $_ }
    $newest = Get-ChildItem -Path $inputs -Recurse -File |
        Sort-Object LastWriteTimeUtc -Descending |
        Select-Object -First 1
    return $newest.LastWriteTimeUtc
}

function Test-BuildStale {
    if (-not (Test-Path $builtIndex) -or -not (Test-Path $builtGuest)) { return $true }
    return (Get-NewestSourceTime) -gt (Get-Item $builtIndex).LastWriteTimeUtc
}

if ($ForceBuild -or (Test-BuildStale)) {
    Write-Host '==> The frontend changed since the last build; building it' -ForegroundColor Cyan
    Push-Location $frontend
    try {
        if (-not (Test-Path (Join-Path $frontend 'node_modules'))) {
            npm ci
            if ($LASTEXITCODE -ne 0) { throw 'npm ci failed' }
        }
        npm run build
        if ($LASTEXITCODE -ne 0) { throw 'the frontend build failed' }
    }
    finally {
        Pop-Location
    }
}
else {
    Write-Host '==> The frontend build is up to date' -ForegroundColor Cyan
}

function Get-TailscaleExe {
    $command = Get-Command tailscale -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    $installed = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
    if (Test-Path $installed) { return $installed }
    return $null
}

# The phone route (README §4 "Phone setup with Tailscale"): `tailscale serve` on :443 is on
# only while this script runs. The PICK PARTY Funnel on :8443 is left as it is.
function Set-TailscaleServe([string]$exe, [string]$port) {
    if (-not $exe) { return }
    if ($port) {
        & $exe serve --bg --https=443 "http://127.0.0.1:$port" | Out-Null
        $action = "on (https://<pc>.<tailnet>.ts.net -> port $port)"
    }
    else {
        & $exe serve --https=443 off | Out-Null
        $action = 'off'
    }
    if ($LASTEXITCODE -eq 0) { Write-Host "==> Tailscale serve $action" -ForegroundColor Cyan }
    else { Write-Warning "tailscale serve could not be turned $(if ($port) { 'on' } else { 'off' }) (exit code $LASTEXITCODE); Mediary still runs on this PC" }
}

$tailscale = Get-TailscaleExe
if (-not $tailscale) { Write-Warning 'Tailscale is not installed; the phone route stays off' }
if ($OpenWith -and -not (Test-Path -LiteralPath $OpenWith)) {
    Write-Warning "-OpenWith: '$OpenWith' does not exist; opening the default browser instead"
    $OpenWith = ''
}

$opener = $null
Push-Location $backend
try {
    # The port from the config (data/config.local.toml over the defaults).
    $port = uv run --locked python -c 'from mediary.config.settings import load_settings; print(load_settings().server.port)'
    if ($LASTEXITCODE -ne 0 -or -not $port) { throw 'could not read the server port from the config' }
    $port = "$port".Trim()
    Set-TailscaleServe $tailscale $port
    if (-not $NoBrowser) {
        # Waits in the background (up to 2 minutes) until the port accepts connections.
        $opener = Start-Job -ArgumentList $port, $OpenWith -ScriptBlock {
            param($port, $openWith)
            $target = if ($openWith) { $openWith } else { "http://127.0.0.1:$port/" }
            for ($i = 0; $i -lt 240; $i++) {
                $client = New-Object System.Net.Sockets.TcpClient
                try { $client.Connect('127.0.0.1', [int]$port); Start-Process $target; return }
                catch { Start-Sleep -Milliseconds 500 }
                finally { $client.Dispose() }
            }
        }
    }
    Write-Host "==> Starting Mediary on http://127.0.0.1:$port (stop it with Ctrl+C)" -ForegroundColor Cyan
    uv run --locked mediary serve
    if ($LASTEXITCODE -ne 0) { throw "the server stopped with exit code $LASTEXITCODE" }
}
finally {
    # Runs on Ctrl+C and when the server stops or fails, not when the window is closed with X.
    Set-TailscaleServe $tailscale ''
    if ($opener) { Remove-Job $opener -Force }
    Pop-Location
}
