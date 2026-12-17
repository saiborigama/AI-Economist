@echo off
cd /d "%~dp0"
if not exist "USFS_V39\.venv\Scripts\python.exe" (
 echo Run USFS_V39\setup_windows.ps1 first.
 exit /b 1
)
"USFS_V39\.venv\Scripts\python.exe" -u server.py
