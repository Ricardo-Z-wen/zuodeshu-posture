@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" study.py --validation
if errorlevel 1 pause
