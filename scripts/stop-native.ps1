$ErrorActionPreference = 'Stop'
$projectDirectory = (Split-Path -Parent $PSScriptRoot).Replace('/', '\')
foreach ($port in @(5173,8000)) {
    $listener = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if (!$listener) { continue }
    $server = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
    $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($server.ParentProcessId)"
    $command = $server.CommandLine
    $isBackend = $port -eq 8000 -and ($command -like '*app.main:app*' -or $command -like '*app.admin.application:app*') -and ($server.ExecutablePath -like "$projectDirectory\backend\*" -or $parent.CommandLine -like "*$projectDirectory\backend\*")
    $isFrontend = $port -eq 5173 -and ($command.Replace('/', '\') -like "*$projectDirectory\scripts\serve-frontend.cjs*" -or $command.Replace('/', '\') -like "*$projectDirectory\frontend\node_modules\vite\bin\vite.js*")
    if (!$isBackend -and !$isFrontend) { throw "Port $port belongs to an unrecognized process; it was left running." }
    Stop-Process -Id $server.ProcessId
    if ($isBackend -and $parent.CommandLine -like "*$projectDirectory\backend\*" -and (Get-Process -Id $parent.ProcessId -ErrorAction SilentlyContinue)) { Stop-Process -Id $parent.ProcessId }
    Write-Output "Stopped project listener on $port."
}
Write-Output 'Databases are retained. Use stop-databases.ps1 separately if needed.'
