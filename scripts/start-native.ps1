param([switch]$Build,[switch]$Migrate,[switch]$StartDatabases)
$ErrorActionPreference = 'Stop'
$projectDirectory = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectDirectory 'backend/.venv/Scripts/python.exe'
if (!(Test-Path -LiteralPath (Join-Path $projectDirectory '.env'))) { throw 'Create .env from .env.example and configure local secrets first.' }
if ($StartDatabases) { & (Join-Path $PSScriptRoot 'start-databases.ps1'); if ($LASTEXITCODE -ne 0) { throw 'Database startup failed.' } }
if ($Migrate) {
    Push-Location (Join-Path $projectDirectory 'backend')
    try { & $python -m alembic upgrade head; if ($LASTEXITCODE -ne 0) { throw 'Migration failed.' } } finally { Pop-Location }
}
if ($Build) {
    Push-Location (Join-Path $projectDirectory 'frontend')
    try { & npm.cmd run build; if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' } } finally { Pop-Location }
}
if (!(Test-Path -LiteralPath (Join-Path $projectDirectory 'frontend/dist/index.html'))) { throw 'Run with -Build first.' }
# Refuse to replace an unknown listener. Run stop-native.ps1 to switch from project Vite.
if (Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue) { throw 'Port 5173 is occupied. Stop the existing frontend explicitly first.' }
& (Join-Path $PSScriptRoot 'restart-backend.ps1')
$runDirectory = Join-Path $projectDirectory '.run'
$node = (Get-Command node.exe).Source
Start-Process -FilePath $node -ArgumentList @('"' + (Join-Path $projectDirectory 'scripts/serve-frontend.cjs') + '"') -WorkingDirectory $projectDirectory -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runDirectory 'native-frontend.stdout.log') -RedirectStandardError (Join-Path $runDirectory 'native-frontend.stderr.log')
Write-Output 'Native frontend and backend started separately. Run scripts/check_deployment.py to verify readiness.'
