@echo off
cd %~dp0
echo Resetting pet positions...
if exist settings.json (
    del settings.json
)
echo Settings cleared. Launching pet...
start "" node_modules\.bin\electron .
