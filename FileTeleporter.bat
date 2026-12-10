@echo off
rem File Teleporter - one-click launcher for Windows.
rem
rem   Run:               double-click this file
rem   Desktop shortcut:  FileTeleporter.bat --create-shortcut
rem
rem Start order, so the app runs with no internet access where possible:
rem   1. FileTeleporter\ next to this file (standalone bundle, no Python needed)
rem   2. .venv from an earlier run
rem   3. wheels\ next to this file (offline install of PySide6, no internet)
rem   4. Online install of PySide6 (first run only, needs internet)
rem Settings, history, backups and logs are kept in data\ next to this file,
rem so the whole folder can be moved or copied.

setlocal EnableExtensions
cd /d "%~dp0"
set "VENV=%~dp0.venv"
set "PY=%VENV%\Scripts\python.exe"
set "PYW=%VENV%\Scripts\pythonw.exe"
set "FILE_TELEPORTER_HOME=%~dp0data"

if /i "%~1"=="--create-shortcut" goto shortcut

if exist "%~dp0FileTeleporter\FileTeleporter.exe" (
    start "" "%~dp0FileTeleporter\FileTeleporter.exe" %*
    exit /b 0
)

if exist "%PY%" (
    "%PY%" -c "import PySide6.QtWidgets" >nul 2>&1
    if not errorlevel 1 goto launch
    echo The environment is incomplete or was moved. Rebuilding...
    rmdir /s /q "%VENV%"
)

call :find_python
if errorlevel 1 goto no_python

%BASE_PY% -m venv "%VENV%"
if errorlevel 1 goto venv_failed
if exist "%~dp0wheels" goto offline_install
echo Setting up File Teleporter (first run, needs internet)...
"%PY%" -m pip install --quiet --upgrade pip >nul 2>&1
"%PY%" -m pip install --quiet -r "%~dp0requirements.txt"
if errorlevel 1 goto pip_failed
goto launch

:offline_install
echo Setting up File Teleporter from the bundled wheels (no internet needed)...
"%PY%" -m pip install --quiet --no-index --find-links "%~dp0wheels" -r "%~dp0requirements.txt"
if errorlevel 1 goto offline_failed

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

:offline_failed
echo.
echo Installing from the bundled wheels failed. Re-run packaging\vendor_wheels.py on this computer, or use the standalone bundle.
pause
exit /b 1
