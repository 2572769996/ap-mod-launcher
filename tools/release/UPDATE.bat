@echo off
setlocal
if "%~1"=="" (
  echo Drag your existing AP Mod Launcher folder onto this file,
  echo or run: "Update existing install.bat" "D:\path\to\old launcher"
  pause
  exit /b 2
)
"%~dp0python\python.exe" "%~dp0tools\update_install.py" "%~dp0" "%~1"
if errorlevel 1 pause
