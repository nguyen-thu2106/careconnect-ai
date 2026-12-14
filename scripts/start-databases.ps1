$ErrorActionPreference = 'Stop'
$projectDirectory = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectDirectory 'backend/.venv/Scripts/python.exe'
& $python (Join-Path $PSScriptRoot 'setup_databases.py')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Push-Location (Join-Path $projectDirectory 'backend')
try {
    & $python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python -m app.check_databases
    $databaseExit = $LASTEXITCODE
} finally { Pop-Location }
exit $databaseExit
