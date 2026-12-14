$ComposeArguments = $args
$ErrorActionPreference = 'Stop'
$projectDirectory = Split-Path -Parent $PSScriptRoot
if (Get-Command docker -ErrorAction SilentlyContinue) {
    Push-Location $projectDirectory
    try { & docker compose @ComposeArguments; $composeExitCode = $LASTEXITCODE }
    finally { Pop-Location }
} else {
    if ($projectDirectory -notmatch '^([A-Za-z]):\\') { throw 'Project must be on a Windows drive for the WSL fallback.' }
    $wslDirectory = '/mnt/' + $Matches[1].ToLower() + '/' + $projectDirectory.Substring(3).Replace('\', '/')
    $runtimeDirectory = Join-Path $projectDirectory '.run'
    $keeperFile = Join-Path $runtimeDirectory 'wsl-keepalive.json'
    $keeper = $null
    if (Test-Path -LiteralPath $keeperFile) {
        $savedKeeper = Get-Content -LiteralPath $keeperFile -Raw | ConvertFrom-Json
        $candidate = Get-CimInstance Win32_Process -Filter "ProcessId = $([int]$savedKeeper.pid)" -ErrorAction SilentlyContinue
        if ($candidate -and $candidate.CommandLine -match '-d Ubuntu -u root -- sleep infinity' -and $candidate.CreationDate.ToUniversalTime().Ticks -eq ([datetime]$savedKeeper.created).ToUniversalTime().Ticks) {
            $keeper = $candidate
        }
    }
    if ($ComposeArguments[0] -in @('up', 'start', 'restart') -and -not $keeper) {
        New-Item -ItemType Directory -Path $runtimeDirectory -Force | Out-Null
        $startedKeeper = Start-Process -FilePath 'wsl.exe' -ArgumentList '-d Ubuntu -u root -- sleep infinity' -WindowStyle Hidden -PassThru
        $keeper = Get-CimInstance Win32_Process -Filter "ProcessId = $($startedKeeper.Id)"
        @{ pid = $keeper.ProcessId; created = $keeper.CreationDate.ToUniversalTime().ToString('o') } | ConvertTo-Json | Set-Content -LiteralPath $keeperFile
    }
    & wsl.exe -d Ubuntu -u root --cd $wslDirectory docker compose @ComposeArguments
    $composeExitCode = $LASTEXITCODE
    if ($ComposeArguments[0] -eq 'down' -and $composeExitCode -eq 0 -and $keeper) {
        Stop-Process -Id $keeper.ProcessId -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $keeperFile -ErrorAction SilentlyContinue
    }
}
exit $composeExitCode
