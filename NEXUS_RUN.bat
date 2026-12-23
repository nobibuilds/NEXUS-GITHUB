@echo off
rem NEXUS - one-click launcher. Double-click to start NEXUS.
rem First launch: creates .venv-nexus and installs dependencies (needs internet).
rem Later launches: checks quickly, then opens NEXUS and closes this window.
rem NEXUS Remote (phone control) starts inside NEXUS when you have enabled it;
rem no separate command or window is needed.
rem NEXUS Voice Lock: the launcher installs onnxruntime and checks (or
rem downloads once) the speaker-verification model; on the first start NEXUS
rem offers to enroll your voice.
setlocal
rem Operator is part of the main Qt process. See OPERATOR_GUIDE.md.
set "PYTHONUTF8=1"
cd /d "%~dp0"
title NEXUS Operator
where powershell >nul 2>&1
if errorlevel 1 (
  echo Windows PowerShell was not found. It is part of Windows 10 and 11;
  echo re-enable it under "Turn Windows features on or off".
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\launcher\nexus_launcher.ps1" -Mode run
if errorlevel 1 (
  echo.
  echo NEXUS did not start. The reason is shown above and saved in:
  echo   "%~dp0logs\launcher.log"
  echo Try NEXUS_REPAIR.bat, or NEXUS_DEBUG.bat for full details.
  echo.
  pause
  exit /b 1
)
endlocal
exit /b 0
