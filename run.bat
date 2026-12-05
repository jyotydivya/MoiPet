@echo off
REM Starts MoiPet with no console window. Safe to double-click repeatedly: a second launch exits immediately (single-instance lock).
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Virtual environment not found. See docs\DEVELOPMENT.md
  pause & exit /b 1
)
if not exist "frontend\dist\index.html" (
  where npm >nul 2>nul
  if errorlevel 1 ( echo Frontend not built and npm not found. See docs\DEVELOPMENT.md & pause & exit /b 1 )
  echo Building the frontend once...
  pushd frontend & call npm install & call npm run build & popd
)
start "" ".venv\Scripts\pythonw.exe" -m desktop.app
