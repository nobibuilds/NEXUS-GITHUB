param([string]$Python, [switch]$Browsers)
$ErrorActionPreference = "Stop"
$venv = Join-Path $PSScriptRoot ".venv-nexus"
$runtime = Join-Path $venv "Scripts/python.exe"

if (!(Test-Path -LiteralPath $runtime)) {
    if (!$Python) {
        $launcher = Get-Command py -ErrorAction SilentlyContinue
        if ($launcher) {
            try { $Python = & $launcher.Source -3.12 -c "import sys; print(sys.executable)" 2>$null } catch { $Python = $null }
        }
        if (!$Python) {
            $old = Join-Path $PSScriptRoot ".venv/Scripts/python.exe"
            if (Test-Path -LiteralPath $old) {
                $Python = & $old -c "import sys; print(sys._base_executable)"
            }
        }
        if (!$Python) { $Python = "python" }
    }
    & $Python -c "import sys; sys.exit(0 if (3, 11) <= sys.version_info[:2] <= (3, 13) else 1)"
    if ($LASTEXITCODE) { throw "Supply a Python 3.11-3.13 executable using -Python. Tested with Python 3.12." }
    & $Python -m venv $venv
    if ($LASTEXITCODE) { throw "Virtual environment creation failed." }
}

& $runtime -m pip install --disable-pip-version-check -r (Join-Path $PSScriptRoot "requirements.txt")
if ($LASTEXITCODE) { throw "Dependency installation failed." }
& $runtime -m pip check
if ($LASTEXITCODE) { throw "Dependency verification failed." }
if ($Browsers) {
    & $runtime -m playwright install chromium firefox
    if ($LASTEXITCODE) { throw "Playwright browser installation failed." }
}
Write-Output "Ready. Open NEXUS.cmd."
