@echo off
rem File Teleporter - one-click launcher for Windows.
rem
rem   Run:               double-click this file
rem   Desktop shortcut:  FileTeleporter.bat --create-shortcut
rem
rem First run creates a private virtual environment in .venv and installs PySide6
rem (needs internet once). Settings, history, backups and logs are kept in data\
rem next to this file, so the whole folder can be moved or copied.

setlocal EnableExtensions
cd /d "%~dp0"
set "VENV=%~dp0.venv"
set "PY=%VENV%\Scripts\python.exe"
set "PYW=%VENV%\Scripts\pythonw.exe"
set "FILE_TELEPORTER_HOME=%~dp0data"

if /i "%~1"=="--create-shortcut" goto shortcut

if exist "%PY%" (
    "%PY%" -c "import PySide6.QtWidgets" >nul 2>&1
    if not errorlevel 1 goto launch
    echo The environment is incomplete or was moved. Rebuilding...
    rmdir /s /q "%VENV%"
)

call :find_python
if errorlevel 1 goto no_python

echo Setting up File Teleporter (first run, needs internet)...
%BASE_PY% -m venv "%VENV%"
if errorlevel 1 goto venv_failed
"%PY%" -m pip install --quiet --upgrade pip >nul 2>&1
"%PY%" -m pip install --quiet -r "%~dp0requirements.txt"
if errorlevel 1 goto pip_failed

:launch
start "" "%PYW%" -m file_teleporter %*
exit /b 0

:find_python
set "BASE_PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>&1
if not errorlevel 1 set "BASE_PY=py -3"
if defined BASE_PY exit /b 0
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>&1
if not errorlevel 1 set "BASE_PY=python"
if defined BASE_PY exit /b 0
exit /b 1

:shortcut
set "SC_TARGET=%~dp0FileTeleporter.bat"
set "SC_DIR=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'File Teleporter.lnk')); $s.TargetPath=$env:SC_TARGET; $s.WorkingDirectory=$env:SC_DIR; $s.Description='File Teleporter'; $s.Save()"
if errorlevel 1 (
    echo Could not create the shortcut.
) else (
    echo Shortcut created on your Desktop.
)
pause
exit /b 0

:no_python
echo.
echo Python 3.9 or newer was not found.
echo Install it from https://www.python.org/downloads/ and tick
echo "Add python.exe to PATH" during setup, then run this file again.
pause
exit /b 1

:venv_failed
echo.
echo Could not create the virtual environment in "%VENV%".
pause
exit /b 1

:pip_failed
echo.
echo Installing PySide6 failed. Check your internet connection and run this file again.
pause
exit /b 1
