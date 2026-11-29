@echo off
setlocal
if "%~1"=="" (
  echo Drag your existing AP Mod Launcher folder onto this file,
  echo or run: "Update existing install.bat" "D:\path\to\old launcher"
  pause
  exit /b 2
)
rem %~dp0 ends in a backslash. Appending a dot keeps the closing quote from being
rem escaped by Windows' command-line parser; %~f1 normalises the dragged target path.
echo AP Mod Launcher updater
echo Existing install: %~f1
echo This can take a few minutes. Your workspace will be preserved.
echo.
"%~dp0python\python.exe" "%~dp0tools\update_install.py" "%~dp0." "%~f1"
if errorlevel 1 pause
