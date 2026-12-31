@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo 请先按 README.md 创建虚拟环境并安装依赖。
  pause
  exit /b 1
)
.venv\Scripts\python.exe app.py
if errorlevel 1 pause
