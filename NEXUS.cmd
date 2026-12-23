@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv-nexus\Scripts\python.exe" (
  echo Run Install-NEXUS.ps1 first. See ROADMAP.md.
  pause
  exit /b 1
)
".venv-nexus\Scripts\python.exe" main.py
if errorlevel 1 (
  echo NEXUS exited with an error. See the diagnostic above. For missing packages run Install-NEXUS.ps1.
  pause
  exit /b 1
)
