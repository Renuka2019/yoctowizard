@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%~dp0;%PYTHONPATH%"

if exist "%~dp0.venv\Scripts\pythonw.exe" (
  start "Rocket Linux Studio" "%~dp0.venv\Scripts\pythonw.exe" -m yoctowizard studio
  exit /b 0
)
if exist "%~dp0.venv\Scripts\python.exe" (
  start "Rocket Linux Studio" "%~dp0.venv\Scripts\python.exe" -m yoctowizard studio
  exit /b 0
)

where pythonw >nul 2>&1
if %ERRORLEVEL%==0 (
  start "Rocket Linux Studio" pythonw -m yoctowizard studio
  exit /b 0
)

python -m yoctowizard studio
if errorlevel 1 pause
