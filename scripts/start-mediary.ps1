# Starts Mediary: rebuilds the frontend when its sources are newer than the build, then
# runs the server (which backs up the database first). Stop it with Ctrl+C.
# Usage: powershell -ExecutionPolicy Bypass -File scripts/start-mediary.ps1 [-ForceBuild]
# Desktop shortcut target (see README §4):
#   powershell.exe -NoExit -ExecutionPolicy Bypass -File "<repo>\scripts\start-mediary.ps1"

param([switch]$ForceBuild)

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

Write-Host '==> Starting Mediary on http://127.0.0.1:8765 (or the port in data/config.local.toml)' -ForegroundColor Cyan
Push-Location $backend
try {
    uv run --locked mediary serve
    if ($LASTEXITCODE -ne 0) { throw "the server stopped with exit code $LASTEXITCODE" }
}
finally {
    Pop-Location
}
