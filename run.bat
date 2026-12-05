@echo off
REM Launches MoiPet (Python + PySide6). Run setup first: see docs\DEVELOPMENT.md
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Virtual environment not found. See docs\DEVELOPMENT.md
  pause & exit /b 1
)
if not exist "frontend\dist\index.html" (
  echo Frontend not built. Run: cd frontend ^&^& npm install ^&^& npm run build
  pause & exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m desktop.app
