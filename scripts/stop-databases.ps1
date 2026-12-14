$ErrorActionPreference = 'Stop'
$projectDirectory = Split-Path -Parent $PSScriptRoot
$cluster = Join-Path $projectDirectory '.local/postgres'
$python = Join-Path $projectDirectory 'backend/.venv/Scripts/python.exe'
# Read only the binary path; do not print connection URLs/passwords.
$binaryDirectory = & $python -c "import sys; from dotenv import dotenv_values; print(dotenv_values(sys.argv[1]).get('POSTGRES_BIN_DIR', ''))" (Join-Path $projectDirectory '.env')
if (-not $binaryDirectory) { throw 'POSTGRES_BIN_DIR is missing in .env.' }
& (Join-Path $binaryDirectory 'pg_ctl.exe') -D $cluster -m fast -w stop
if ($LASTEXITCODE -ne 0) { throw 'Could not stop the project PostgreSQL instance.' }
$qdrantExecutable = [IO.Path]::GetFullPath((Join-Path $projectDirectory '.local/qdrant/qdrant.exe'))
Get-CimInstance Win32_Process -Filter "Name = 'qdrant.exe'" | Where-Object {
    $_.ExecutablePath -eq $qdrantExecutable
} | ForEach-Object { Stop-Process -Id $_.ProcessId -ErrorAction Stop }
Write-Output 'Project PostgreSQL and Qdrant stopped. Other database instances were not modified.'
