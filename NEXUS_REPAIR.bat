@echo off
rem NEXUS - repair. Re-checks Python, reinstalls missing or broken dependencies,
rem compiles the project and runs the turn-based voice self-tests. Settings and
rem memory are not touched.
setlocal
rem Operator is part of the main Qt process. See OPERATOR_GUIDE.md.
set "PYTHONUTF8=1"
cd /d "%~dp0"
title NEXUS Operator repair and self-tests
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\launcher\nexus_launcher.ps1" -Mode repair
set "RC=%errorlevel%"
echo.
if not "%RC%"=="0" (
  echo Repair did not finish. Details are in "%~dp0logs\launcher.log"
) else (
  echo Done. Start NEXUS with NEXUS_RUN.bat
)
pause
endlocal
