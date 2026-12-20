# Runs every backend and frontend check. Exits non-zero if any step fails.
# Usage (from anywhere): powershell -ExecutionPolicy Bypass -File scripts/check.ps1

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$failed = @()

function Invoke-Step {
    param([string]$Name, [string]$Directory, [scriptblock]$Command)
    Write-Host "==> $Name" -ForegroundColor Cyan
    Push-Location $Directory
    try {
        & $Command
        if ($LASTEXITCODE -ne 0) { $script:failed += $Name }
    }
    finally {
        Pop-Location
    }
}

$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'

Invoke-Step 'backend: ruff check' $backend { uv run --locked ruff check . }
Invoke-Step 'backend: ruff format --check' $backend { uv run --locked ruff format --check . }
Invoke-Step 'backend: mypy' $backend { uv run --locked mypy src }
Invoke-Step 'backend: pytest' $backend { uv run --locked pytest }
Invoke-Step 'frontend: lint' $frontend { npm run lint }
Invoke-Step 'frontend: test' $frontend { npm run test }
Invoke-Step 'frontend: build' $frontend { npm run build }

if ($failed.Count -gt 0) {
    Write-Host "FAILED: $($failed -join ', ')" -ForegroundColor Red
    exit 1
}
Write-Host 'All checks passed.' -ForegroundColor Green
exit 0
