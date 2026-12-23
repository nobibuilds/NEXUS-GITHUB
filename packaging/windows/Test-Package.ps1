param([string]$Exe = "$PSScriptRoot\..\..\dist\NEXUS\NEXUS.exe")
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
$app = (Resolve-Path -LiteralPath $Exe).Path
$old = @{}
try {
    foreach ($name in 'PATH','PYTHONPATH','PYTHONHOME','VIRTUAL_ENV','QT_PLUGIN_PATH','QT_QPA_PLATFORM') {
        $old[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        [Environment]::SetEnvironmentVariable($name, $null, 'Process')
    }
    $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot;$env:SystemRoot\System32\WindowsPowerShell\v1.0"
    $process = Start-Process -FilePath $app -ArgumentList '--self-test' -WorkingDirectory $env:TEMP -WindowStyle Hidden -PassThru
    if (-not $process.WaitForExit(90000)) {
        $process.Kill()
        throw 'Packaged self-test exceeded 90 seconds.'
    }
    $report = Join-Path $env:TEMP "NEXUS-check-$($process.Id).json"
    if (-not (Test-Path -LiteralPath $report)) { throw "No report, process exited $($process.ExitCode)" }
    $result = Get-Content -LiteralPath $report -Raw | ConvertFrom-Json
    New-Item -ItemType Directory -Force "$root\build" | Out-Null
    Copy-Item -LiteralPath $report -Destination "$root\build\packaged-test.json"
    if ($process.ExitCode -ne 0 -or $result.passed -ne $true) { throw "Self-test failed. $($result.error)" }
    Write-Output "Packaged smoke passed. $($result.actions.Count) actions, $($result.agents.Count) agents, $($result.pages.Count) pages."
    Write-Output $result.devices
} finally {
    foreach ($name in $old.Keys) { [Environment]::SetEnvironmentVariable($name, $old[$name], 'Process') }
}
