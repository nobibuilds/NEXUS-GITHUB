param([string]$Python = '', [switch]$ReuseEnvironment)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if ($env:OS -ne 'Windows_NT') { throw 'Build on Windows x64 with CPython 3.12.' }
    $tools = Join-Path $PSScriptRoot 'packaging\windows'
    if (!$Python) {
        $Python = Join-Path $PSScriptRoot 'build\win-env\Scripts\python.exe'
        if (!(Test-Path -LiteralPath $Python)) {
            py -3.12 -m venv build\win-env
            if ($LASTEXITCODE) { throw 'Install x64 Python 3.12 with the Python launcher first.' }
        }
    }
    function Invoke-BuildPython {
        & $Python -X utf8 @args
        if ($LASTEXITCODE) { throw "Build stage failed with exit code $LASTEXITCODE" }
    }
    Invoke-BuildPython -c "import sys, struct, msilib; assert sys.version_info[:2] == (3,12) and struct.calcsize('P') == 8"
    if (!$ReuseEnvironment) {
        Invoke-BuildPython -m pip install --disable-pip-version-check -r "$tools\build-lock.txt"
    }
    Invoke-BuildPython -m pip check
    # Only the generated NEXUS folder inside dist is replaced by COLLECT.
    Invoke-BuildPython -m PyInstaller --noconfirm "$tools\NEXUS.spec"
    & "$tools\Test-Package.ps1"
    Invoke-BuildPython "$tools\make_msi.py"
    $installer = Get-Item 'dist\NEXUS-1.0.2-x64.msi'
    $digest = (Get-FileHash $installer.FullName -Algorithm SHA256).Hash
    "$digest  $($installer.Name)" | Set-Content -Encoding ascii "dist\$($installer.Name).sha256"
    Write-Output "Installer ready at $($installer.FullName)"
} finally {
    Pop-Location
}
