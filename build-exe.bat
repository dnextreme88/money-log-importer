@echo off
setlocal
cd /d "%~dp0"
title Building Money Log Importer.exe

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python was not found. Install it from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" on the first screen, then run this again.
  pause & exit /b 1
)

echo [1/3] Setting up a private build environment...
%PY% -m venv .build-venv || (echo Could not create the build environment. & pause & exit /b 1)
rem Use python -m, not pip/pyinstaller .exe launchers: those hard-code the venv's path and break if the folder is moved.
set "VPY=.build-venv\Scripts\python.exe"
"%VPY%" -m pip install --quiet --upgrade pip pyinstaller || (echo Could not install PyInstaller. & pause & exit /b 1)

echo [2/3] Building the .exe (takes about a minute)...
"%VPY%" -m PyInstaller --noconfirm --clean --noconsole --onefile --name "Money Log Importer" ^
  --icon app.ico --add-data "app.ico;." main.py || (echo Build failed. & pause & exit /b 1)

echo [3/3] Copying it to your Desktop...
for /f "usebackq delims=" %%D in (`powershell -NoProfile -Command "[Environment]::GetFolderPath('Desktop')"`) do set "DESK=%%D"
copy /y "dist\Money Log Importer.exe" "%DESK%\" >nul

echo.
echo Done! "Money Log Importer.exe" is on your Desktop (another copy is in the dist folder).
pause
