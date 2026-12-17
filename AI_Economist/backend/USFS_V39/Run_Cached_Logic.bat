@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
 echo Run setup_windows.ps1 first.
 exit /b 1
)
".venv\Scripts\python.exe" V38_Forecast.py --cached-logic-only --require-logic %*
