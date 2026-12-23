<#
NEXUS launcher - called by NEXUS_RUN.bat, NEXUS_REPAIR.bat and NEXUS_DEBUG.bat.

  -Mode run     prepare what is missing, then start the NEXUS window and return
  -Mode repair  check and fix the Python environment and dependencies
  -Mode debug   start NEXUS in this console with full diagnostic output

Paths are taken from where this file lives, so the project can be anywhere,
including folders with spaces. Nothing here needs administrator rights. Your
settings (config\api_keys.json), memory (memory\) and cloud_state\ are never
written by this script.
#>
param(
    [ValidateSet("run", "repair", "debug")]
    [string]$Mode = "run"
)

$ErrorActionPreference = "Stop"
$Root    = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..\..")).Path
$Venv    = Join-Path $Root ".venv-nexus"
$VenvPy  = Join-Path $Venv "Scripts\python.exe"
$VenvPyw = Join-Path $Venv "Scripts\pythonw.exe"
$Req     = Join-Path $Root "requirements.txt"
$Stamp   = Join-Path $Venv "nexus-requirements.sha256"
$Logs    = Join-Path $Root "logs"
$LogFile = Join-Path $Logs "launcher.log"
$PidFile = Join-Path $Logs "nexus.pid"
$MinPy   = [version]"3.11"
$MaxPy   = [version]"3.13"

Set-Location -LiteralPath $Root
if (-not (Test-Path -LiteralPath $Logs)) { New-Item -ItemType Directory -Path $Logs | Out-Null }
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

# The log is only a record. Another program reading it (an antivirus scan, an
# open viewer) must never stop the launch, so the file is shared and a line that
# still cannot be written is dropped.
function Write-LogLine([string]$Line) {
    for ($try = 1; $try -le 5; $try++) {
        try {
            $file = [System.IO.File]::Open($LogFile, [System.IO.FileMode]::Append, [System.IO.FileAccess]::Write, [System.IO.FileShare]::ReadWrite)
            try {
                $bytes = [System.Text.Encoding]::UTF8.GetBytes($Line + "`r`n")
                $file.Write($bytes, 0, $bytes.Length)
            } finally { $file.Dispose() }
            return
        } catch { Start-Sleep -Milliseconds 40 }
    }
}

function Log([string]$Text, [string]$Color = "Gray") {
    $line = "{0:yyyy-MM-dd HH:mm:ss} [{1}] {2}" -f (Get-Date), $Mode, $Text
    Write-LogLine $line
    Write-Host $Text -ForegroundColor $Color
}

function Fail([string]$Text, [string[]]$Help = @()) {
    Log "ERROR: $Text" "Red"
    foreach ($h in $Help) { Log "  $h" "Yellow" }
    Log "Full log: $LogFile" "Yellow"
    exit 1
}

# Run a native program, echo its output to the console and the log, return its exit code.
function Invoke-Logged([string]$Exe, [string[]]$Arguments) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $Exe @Arguments 2>&1 | ForEach-Object {
            $t = "$_"
            Write-LogLine $t
            Write-Host $t
        }
        return $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $old
    }
}

function Test-PyVersion([string]$Exe, [string[]]$Prefix = @()) {
    try {
        $out = & $Exe @Prefix -c "import sys; print('%d.%d' % sys.version_info[:2]); print(sys.executable)" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $out) { return $null }
        $lines = @($out)
        $v = [version]$lines[0]
        if ($v -lt $MinPy -or $v -gt $MaxPy) { return $null }
        return $lines[1]
    } catch { return $null }
}

function Find-BasePython {
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        foreach ($ver in "-3.12", "-3.13", "-3.11") {
            $exe = Test-PyVersion $py.Source @($ver)
            if ($exe) { return $exe }
        }
    }
    foreach ($name in "python", "python3") {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        # The Microsoft Store placeholder in WindowsApps only opens the Store.
        if ($cmd -and $cmd.Source -notlike "*\WindowsApps\*") {
            $exe = Test-PyVersion $cmd.Source
            if ($exe) { return $exe }
        }
    }
    foreach ($dir in @("$env:LOCALAPPDATA\Programs\Python\Python312", "$env:LOCALAPPDATA\Programs\Python\Python313",
                       "$env:LOCALAPPDATA\Programs\Python\Python311", "$env:ProgramFiles\Python312",
                       "$env:ProgramFiles\Python313", "$env:ProgramFiles\Python311")) {
        $cand = Join-Path $dir "python.exe"
        if (Test-Path -LiteralPath $cand) {
            $exe = Test-PyVersion $cand
            if ($exe) { return $exe }
        }
    }
    return $null
}

function Test-VenvHealthy {
    if (-not (Test-Path -LiteralPath $VenvPy)) { return $false }
    return [bool](Test-PyVersion $VenvPy)
}

function Ensure-Venv([bool]$Rebuild = $false) {
    if (-not $Rebuild -and (Test-VenvHealthy)) { return }
    if (Test-Path -LiteralPath $Venv) {
        $aside = "$Venv.broken-{0:yyyyMMdd-HHmmss}" -f (Get-Date)
        Log "The Python environment in .venv-nexus does not work. Moving it to $(Split-Path $aside -Leaf)." "Yellow"
        Rename-Item -LiteralPath $Venv -NewName (Split-Path $aside -Leaf)
    }
    $base = Find-BasePython
    if (-not $base) {
        Fail "No compatible Python (3.11 to 3.13) was found." @(
            "Install Python 3.12 (64-bit) from https://www.python.org/downloads/windows/",
            "  - tick 'Add python.exe to PATH' in the installer, then run NEXUS_RUN.bat again.",
            "  Or, in a terminal: winget install --id Python.Python.3.12 -e")
    }
    Log "Creating the Python environment with $base (first launch only)..." "Cyan"
    $code = Invoke-Logged $base @("-m", "venv", $Venv)
    if ($code -ne 0 -or -not (Test-Path -LiteralPath $VenvPy)) { Fail "Could not create .venv-nexus (exit $code)." }
    Remove-Item -LiteralPath $Stamp -ErrorAction SilentlyContinue
}

$CoreImports = "import PyQt6.QtWidgets, sounddevice, numpy, google.genai, httpx, requests, psutil, PIL, cv2, fastapi, uvicorn, cryptography, onnxruntime"

function Test-CoreImports {
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $VenvPy -c $CoreImports 2>$null | Out-Null
    $ok = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $old
    return $ok
}

function Get-NexusRequirementsHash([string]$Path) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [System.IO.File]::ReadAllBytes($Path)
        return [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace("-", "")
    } finally {
        $sha.Dispose()
    }
}

function Ensure-Dependencies([bool]$Force = $false) {
    $hash = Get-NexusRequirementsHash $Req
    $have = if (Test-Path -LiteralPath $Stamp) { (Get-Content -LiteralPath $Stamp -Raw).Trim() } else { "" }
    if (-not $Force -and $have -eq $hash -and (Test-CoreImports)) { return }
    Log "Installing or updating dependencies from requirements.txt. The first time this downloads several hundred MB and can take 5 to 15 minutes..." "Cyan"
    $code = Invoke-Logged $VenvPy @("-m", "pip", "install", "--disable-pip-version-check", "-r", $Req)
    if ($code -ne 0) {
        Fail "Dependency installation failed (pip exit $code)." @(
            "Check your internet connection, then run NEXUS_REPAIR.bat.",
            "The pip output above and in the log names the package that failed.")
    }
    if (-not (Test-CoreImports)) { Fail "Dependencies installed but the core modules still do not import. Run NEXUS_DEBUG.bat for details." }
    Set-Content -LiteralPath $Stamp -Value $hash -Encoding ASCII
    Log "Dependencies are ready." "Green"
}

function Ensure-VoiceLockModel {
    # NEXUS Voice Lock: the speaker-verification model ships in
    # models\voicelock. If it is missing or damaged it is downloaded once
    # (about 27 MB) and its SHA-256 is checked. Not fatal: without it an
    # enrolled Voice Lock keeps voice commands disabled (fail closed) and
    # typed commands still work.
    $code = Invoke-Logged $VenvPy @("-X", "utf8", "-m", "core.voicelock.models", "--verify")
    if ($code -ne 0) {
        Log "Voice Lock speaker model is not available yet. NEXUS will retry; voice commands stay disabled for an enrolled voice until it loads." "Yellow"
    } else {
        Log "Voice Lock speaker model is ready." "Green"
    }
}

function Test-Assets {
    $need = @("core\saving.py", "core\save_dialog.py", "core\command_scope.py", "actions\notepad_document.py", "core\operator_missions.py", "core\operator_plan.py", "core\operator_recorder.py",
              "gui\operator_page.py", "actions\operator_control.py", "actions\operator_output.py",
              "core\arithmetic.py", "core\calculator.py", "core\omnivision.py", "core\omni_ocr.ps1", "core\omni_pixels.py", "core\omni_tools.py", "gui\omnivision_page.py",
              "actions\operator_probe.py", "actions\operator_download.py", "main.py", "ui.py", "requirements.txt", "core\prompt.txt", "core\face_model.obj",
              "core\voice\__init__.py", "core\voicelock\__init__.py", "core\research\__init__.py", "core\execution.py", "remote\server.py", "remote\static\index.html", "config\nexus.ico", "locales\en.json", "gui\window.py",
              "providers\__init__.py", "memory\config_manager.py",
              "models\face\face_detection_yunet_2023mar.onnx", "models\face\face_recognition_sface_2021dec_int8.onnx")
    $missing = @($need | Where-Object { -not (Test-Path -LiteralPath (Join-Path $Root $_)) })
    if ($missing.Count) {
        Fail "These project files are missing: $($missing -join ', ')" @(
            "Extract the complete NEXUS_FINAL.zip again into this folder.")
    }
    # Folders the app writes to. Existing contents are never touched.
    foreach ($d in "config", "memory", "logs") {
        $p = Join-Path $Root $d
        if (-not (Test-Path -LiteralPath $p)) { New-Item -ItemType Directory -Path $p | Out-Null }
    }
    if (Test-Path -LiteralPath (Join-Path $Root "config\api_keys.json")) {
        Log "Using your existing settings (config\api_keys.json)."
    } else {
        Log "No settings yet: NEXUS will open its setup screen so you can add a provider." "Yellow"
    }
}

function Show-RemoteStatus {
    # NEXUS Remote runs inside the NEXUS process; there is no separate command.
    # This only reports whether the owner has switched it on.
    $cfg = Join-Path $Root "config\api_keys.json"
    $on = $false
    $port = 8765
    try {
        if (Test-Path -LiteralPath $cfg) {
            $j = Get-Content -LiteralPath $cfg -Raw -Encoding UTF8 | ConvertFrom-Json
            $r = $j.plugin_config.nexus_remote
            if ($r) {
                $on = [bool]$r.enabled
                if ($r.port) { $port = [int]$r.port }
            }
        }
    } catch { }
    if ($on) {
        Log "NEXUS Remote (phone control) is enabled: it starts with NEXUS on https port $port." "Cyan"
    } else {
        Log "NEXUS Remote (phone control) is off. Turn it on in NEXUS: Setup drawer > NEXUS REMOTE."
    }
}

function Get-RunningNexus {
    # A manually started copy may have no PID stamp. A recycled PID may
    # also belong to a test using this same environment.
    $stamp = ''
    if (Test-Path -LiteralPath $PidFile) {
        $stamp = [string](Get-Content -LiteralPath $PidFile -Raw -ErrorAction SilentlyContinue)
        $stamp = $stamp.Trim()
    }
    try {
        $rows = Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" -OperationTimeoutSec 3 -ErrorAction Stop
        $entry = '(?i)(?:^|\s)"?(?:' + [regex]::Escape($Root) + '\\|\.\\)?main\.py"?\s*$'
        foreach ($row in $rows) {
            if (($row.ExecutablePath -in @($VenvPyw, $VenvPy)) -and $row.CommandLine -match $entry) {
                $proc = Get-Process -Id $row.ProcessId -ErrorAction SilentlyContinue
                if ($proc) { return $proc }
            }
        }
    } catch {
        if ($stamp -match '^\d{1,9}$') {
            $proc = Get-Process -Id ([int]$stamp) -ErrorAction SilentlyContinue
            if ($proc -and $proc.Path -in @($VenvPyw, $VenvPy)) { return $proc }
        }
    }
    return $null
}

function Show-Popup([string]$Text, [int]$Icon = 64) {
    try { (New-Object -ComObject WScript.Shell).Popup($Text, 6, "NEXUS", $Icon) | Out-Null } catch { Write-Host $Text }
}

function Show-Diagnostics {
    Log "Project folder: $Root"
    Log "Windows: $([Environment]::OSVersion.VersionString)"
    $code = Invoke-Logged $VenvPy @("-X", "utf8", (Join-Path $PSScriptRoot "diagnostics.py"))
}

Log "---- NEXUS launcher ($Mode) ----"
try {
    switch ($Mode) {
        "run" {
            $running = Get-RunningNexus
            if ($running) {
                Log "NEXUS is already running (process $($running.Id))." "Yellow"
                Show-Popup "NEXUS is already running. Look for its window or its tray icon."
                exit 0
            }
            Test-Assets
            Ensure-Venv
            Ensure-Dependencies
            Ensure-VoiceLockModel
            foreach ($f in "nexus-stdout.log", "nexus-stderr.log") {
                $p = Join-Path $Logs $f
                if (Test-Path -LiteralPath $p) { Move-Item -LiteralPath $p -Destination "$p.previous" -Force }
            }
            $exe = if (Test-Path -LiteralPath $VenvPyw) { $VenvPyw } else { $VenvPy }
            Log "Starting NEXUS..." "Cyan"
            $proc = Start-Process -FilePath $exe -ArgumentList @("-X", "utf8", "main.py") -WorkingDirectory $Root `
                -RedirectStandardOutput (Join-Path $Logs "nexus-stdout.log") `
                -RedirectStandardError (Join-Path $Logs "nexus-stderr.log") -PassThru
            Set-Content -LiteralPath $PidFile -Value $proc.Id -Encoding ASCII
            if ($proc.WaitForExit(10000)) {
                $tail = @()
                $err = Join-Path $Logs "nexus-stderr.log"
                if (Test-Path -LiteralPath $err) { $tail = @(Get-Content -LiteralPath $err -Tail 25) }
                foreach ($t in $tail) { Log $t "DarkGray" }
                Remove-Item -LiteralPath $PidFile -ErrorAction SilentlyContinue
                Fail "NEXUS closed during startup (exit code $($proc.ExitCode))." @(
                    "The lines above are the end of logs\nexus-stderr.log.",
                    "Run NEXUS_DEBUG.bat to see full output, or NEXUS_REPAIR.bat to fix the environment.")
            }
            Show-RemoteStatus
            Log "NEXUS is running (process $($proc.Id)). This window will close." "Green"
            exit 0
        }
        "repair" {
            Test-Assets
            Ensure-Venv
            Ensure-Dependencies $true
            Ensure-VoiceLockModel
            Log "Checking installed packages for conflicts (pip check)..." "Cyan"
            $code = Invoke-Logged $VenvPy @("-m", "pip", "check")
            if ($code -ne 0) { Log "pip check reported the problems above. NEXUS may still run." "Yellow" }
            Log "Compiling the project to find broken files..." "Cyan"
            $code = Invoke-Logged $VenvPy @("-m", "compileall", "-q", "main.py", "ui.py", "core", "gui", "providers", "memory", "actions", "agents")
            if ($code -ne 0) { Log "Some files did not compile (see above)." "Yellow" }
            Log "Running the turn-based voice self-tests..." "Cyan"
            $env:QT_QPA_PLATFORM = "offscreen"
            $code = Invoke-Logged $VenvPy @("-X", "utf8", "-m", "unittest", "tools.test_voice_turns", "tools.test_voice_playback", "tools.test_operator", "tools.test_command_scope", "tools.test_saving")
            Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
            if ($code -ne 0) { Log "Self-tests failed (see above)." "Yellow" } else { Log "Self-tests passed." "Green" }
            Log "Running the NEXUS Remote self-tests (temporary files only)..." "Cyan"
            $env:QT_QPA_PLATFORM = "offscreen"
            $code = Invoke-Logged $VenvPy @("-X", "utf8", "-m", "unittest", "tools.test_remote")
            Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
            if ($code -ne 0) { Log "NEXUS Remote self-tests failed (see above)." "Yellow" } else { Log "NEXUS Remote self-tests passed." "Green" }
            Log "Running the NEXUS Voice Lock self-tests (simulated voices, temporary files only)..." "Cyan"
            $env:QT_QPA_PLATFORM = "offscreen"
            $code = Invoke-Logged $VenvPy @("-X", "utf8", "-m", "unittest", "tools.test_voicelock")
            Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
            if ($code -ne 0) { Log "Voice Lock self-tests failed (see above)." "Yellow" } else { Log "Voice Lock self-tests passed." "Green" }
            Log "Running the research and desktop-automation self-tests (offline fakes, temporary files only)..." "Cyan"
            $env:QT_QPA_PLATFORM = "offscreen"
            $code = Invoke-Logged $VenvPy @("-X", "utf8", "-m", "unittest", "tools.test_research", "tools.test_automation")
            Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
            if ($code -ne 0) { Log "Research/automation self-tests failed (see above)." "Yellow" } else { Log "Research/automation self-tests passed." "Green" }
            $ans = Read-Host "Install the browsers used for web automation (about 300 MB)? [y/N]"
            if ($ans -match '^[yY]') {
                $code = Invoke-Logged $VenvPy @("-m", "playwright", "install", "chromium", "firefox")
                if ($code -ne 0) { Log "Browser installation failed (exit $code)." "Yellow" }
            }
            Show-Diagnostics
            Log "Repair finished. Start NEXUS with NEXUS_RUN.bat." "Green"
            exit 0
        }
        "debug" {
            Test-Assets
            Ensure-Venv
            Ensure-Dependencies
            Ensure-VoiceLockModel
            Show-Diagnostics
            Show-RemoteStatus
            $debugLog = Join-Path $Logs ("debug-{0:yyyyMMdd-HHmmss}.log" -f (Get-Date))
            Log "Starting NEXUS with full output. It is also saved to $debugLog" "Cyan"
            $env:PYTHONFAULTHANDLER = "1"
            $old = $ErrorActionPreference
            $ErrorActionPreference = "Continue"
            & $VenvPy -X utf8 -X faulthandler main.py 2>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath $debugLog
            $code = $LASTEXITCODE
            $ErrorActionPreference = $old
            Log "NEXUS exited with code $code. Output saved to $debugLog"
            exit $code
        }
    }
} catch {
    Fail "Unexpected launcher error: $($_.Exception.Message)" @("Line $($_.InvocationInfo.ScriptLineNumber) of tools\launcher\nexus_launcher.ps1")
}
