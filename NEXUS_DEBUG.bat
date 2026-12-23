@echo off
rem NEXUS - debug launch. Runs NEXUS in this window with full diagnostic
rem output (Python, packages, audio devices) and saves it
rem to logs\debug-<date>.log. Close NEXUS to return here.
setlocal
rem Operator is part of the main Qt process. See OPERATOR_GUIDE.md.
set "PYTHONUTF8=1"
cd /d "%~dp0"
title NEXUS Operator diagnostics
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\launcher\nexus_launcher.ps1" -Mode debug
echo.
echo NEXUS has exited. The full output is in the newest logs\debug-*.log file.
pause
endlocal
