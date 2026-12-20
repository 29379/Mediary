# Dependency audit (README section 4, ADR-0007): known vulnerabilities in the locked Python packages
# (pip-audit) and in the frontend's shipped npm packages (npm audit --omit=dev).
# Needs the network; not part of check.ps1 (which stays offline). Run it at each testing round.
# Usage (from anywhere): powershell -ExecutionPolicy Bypass -File scripts/audit.ps1
# Exits non-zero when either audit reports something or cannot run.

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$summary = [ordered]@{}

Write-Host '==> backend: pip-audit (locked packages)' -ForegroundColor Cyan
$requirements = Join-Path ([System.IO.Path]::GetTempPath()) "mediary-audit-$PID.txt"
Push-Location $backend
try {
    # The exact locked versions with hashes; the project itself is left out (it is not on PyPI).
    uv export --locked --format requirements-txt --no-emit-project --quiet --output-file $requirements
    if ($LASTEXITCODE -ne 0) { throw 'uv export failed' }
    uvx pip-audit --requirement $requirements --disable-pip --progress-spinner off
    $summary['pip-audit'] = if ($LASTEXITCODE -eq 0) { 'no known vulnerabilities' } else { "findings or error (exit $LASTEXITCODE)" }
}
catch {
    $summary['pip-audit'] = "could not run: $_"
}
finally {
    Pop-Location
    Remove-Item -LiteralPath $requirements -ErrorAction SilentlyContinue
}

Write-Host '==> frontend: npm audit --omit=dev (shipped packages)' -ForegroundColor Cyan
Push-Location $frontend
try {
    npm audit --omit=dev
    $summary['npm audit'] = if ($LASTEXITCODE -eq 0) { 'no known vulnerabilities' } else { "findings or error (exit $LASTEXITCODE)" }
}
catch {
    $summary['npm audit'] = "could not run: $_"
}
finally {
    Pop-Location
}

Write-Host ''
Write-Host 'Audit summary' -ForegroundColor Cyan
$clean = $true
foreach ($name in $summary.Keys) {
    $result = $summary[$name]
    $ok = $result -eq 'no known vulnerabilities'
    if (-not $ok) { $clean = $false }
    Write-Host ("  {0,-10} {1}" -f $name, $result) -ForegroundColor $(if ($ok) { 'Green' } else { 'Yellow' })
}
Write-Host '  (npm audit without --omit=dev also lists build-time packages; README section 13 (K.11) accepts those.)'
if (-not $clean) { exit 1 }
exit 0
