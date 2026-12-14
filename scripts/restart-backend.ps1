$ErrorActionPreference = 'Stop'
$projectDirectory = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectDirectory 'backend/.venv/Scripts/python.exe'
$listener = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($listener) {
    $server = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
    $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($server.ParentProcessId)"
    $expected = $python.Replace('/', '\')
    if (($server.CommandLine -notlike '*app.main:app*' -and $server.CommandLine -notlike '*app.admin.application:app*') -or ($server.ExecutablePath -ne $expected -and $parent.CommandLine -notlike "*$expected*")) {
        throw 'Port 8000 does not belong to the expected project backend; it was left running.'
    }
    Stop-Process -Id $server.ProcessId
    if ($parent.CommandLine -like "*$expected*" -and (Get-Process -Id $parent.ProcessId -ErrorAction SilentlyContinue)) {
        Stop-Process -Id $parent.ProcessId
    }
}
$runDirectory = Join-Path $projectDirectory '.run'
New-Item -ItemType Directory -Force -Path $runDirectory | Out-Null
Start-Process -FilePath $python -ArgumentList @('-m','uvicorn','app.admin.application:app','--host','127.0.0.1','--port','8000') -WorkingDirectory (Join-Path $projectDirectory 'backend') -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runDirectory 'rag-backend.stdout.log') -RedirectStandardError (Join-Path $runDirectory 'rag-backend.stderr.log')
Write-Output 'Started CareConnect backend at http://127.0.0.1:8000.'
