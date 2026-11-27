@echo off
rem AP Mod Launcher: the window (AP Mod Launcher.exe). It is (re)built first when its code
rem in launcher\ is newer; without it the simple Tk launcher opens instead.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$exe = 'AP Mod Launcher.exe'; $code = Get-ChildItem 'launcher\*.cs', 'launcher\build.ps1', 'launcher\app.manifest'; if (-not (Test-Path $exe) -or ($code | Where-Object { $_.LastWriteTime -gt (Get-Item $exe).LastWriteTime })) { & '.\launcher\build.ps1' | Out-Null }"
if exist "AP Mod Launcher.exe" (
    start "" "AP Mod Launcher.exe"
) else (
    start "" ".venv\Scripts\pythonw.exe" -m ap_modding.launcher
)
