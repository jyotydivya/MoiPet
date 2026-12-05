@echo off
REM MoiPet toggle: starts MoiPet if it is not running, closes it if it is. One shortcut for both.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p = Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' OR Name='python.exe' OR Name='MoiPet.exe'\" | Where-Object { $_.CommandLine -match 'desktop\.app' -or $_.Name -eq 'MoiPet.exe' }; if ($p) { $p | ForEach-Object { taskkill /PID $_.ProcessId /T /F | Out-Null }; exit 10 } else { exit 0 }"
if %errorlevel%==10 exit /b 0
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
