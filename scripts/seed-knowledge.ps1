param([Parameter(Mandatory=$true)][string]$ArtifactDirectory,[switch]$Apply)
$ErrorActionPreference = 'Stop'
$projectDirectory = Split-Path -Parent $PSScriptRoot
$artifact = (Resolve-Path -LiteralPath $ArtifactDirectory).Path
$python = Join-Path $projectDirectory 'backend/.venv/Scripts/python.exe'
$reportDirectory = Join-Path $projectDirectory '.run/deployment'
New-Item -ItemType Directory -Force -Path $reportDirectory | Out-Null
$arguments = @('-m','app.update_knowledge','--artifact-dir',$artifact,'--report',(Join-Path $reportDirectory 'seed-report.json'),'--checkpoint',(Join-Path $reportDirectory 'seed-checkpoint.json'))
if ($Apply) { $arguments += '--apply' }
Push-Location (Join-Path $projectDirectory 'backend')
try { & $python @arguments; if ($LASTEXITCODE -ne 0) { throw 'Knowledge seed verification failed; inspect .run/deployment/seed-report.json.' } } finally { Pop-Location }
Write-Output 'Verified seed workflow finished. Without -Apply, corpus data is unchanged.'
