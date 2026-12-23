@echo off
rem NEXUS - save a website sign-in (for example your university portal).
rem The password is typed here without being shown and stored encrypted for
rem this Windows account. It is never sent to the AI or written to logs.
rem Then say: "open my university portal and log in".
setlocal
cd /d "%~dp0"
title NEXUS - save a sign-in
if not exist "%~dp0.venv-nexus\Scripts\python.exe" (
  echo NEXUS is not installed yet. Run NEXUS_RUN.bat once first.
  pause
  exit /b 1
)
"%~dp0.venv-nexus\Scripts\python.exe" -X utf8 "%~dp0tools\save_login.py" %*
echo.
pause
endlocal
