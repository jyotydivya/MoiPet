@echo off
REM Closes MoiPet (same as tray icon -> Quit MoiPet, but works even if the tray icon is hidden or the pet is off-screen).
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p = Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' OR Name='python.exe' OR Name='MoiPet.exe'\" | Where-Object { $_.CommandLine -match 'desktop\.app' -or $_.Name -eq 'MoiPet.exe' }; if (-not $p) { Write-Host 'MoiPet is not running.' } else { $p | ForEach-Object { taskkill /PID $_.ProcessId /T /F | Out-Null }; Write-Host 'MoiPet closed.' }"
timeout /t 2 >nul
