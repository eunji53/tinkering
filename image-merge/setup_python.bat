@echo off
setlocal
set "PROJECT_DIR=%~dp0"
set "PROJECT_PYTHON=%PROJECT_DIR%.venv\Scripts\python.exe"

if exist "%PROJECT_PYTHON%" goto install

where py >nul 2>&1
if not errorlevel 1 (
    py -3 -m venv "%PROJECT_DIR%.venv"
    if errorlevel 1 goto failed
    goto install
)

where python >nul 2>&1
if not errorlevel 1 (
    python -m venv "%PROJECT_DIR%.venv"
    if errorlevel 1 goto failed
    goto install
)

echo Install Python 3.10 or newer and enable Add Python to PATH.
goto failed

:install
"%PROJECT_PYTHON%" -c "import sys; assert sys.version_info >= (3, 10), 'Python 3.10 or newer is required'"
if errorlevel 1 goto failed
"%PROJECT_PYTHON%" -m pip install -r "%PROJECT_DIR%requirements.txt"
if errorlevel 1 goto failed
echo Setup completed. Next, prepare image_merge_targets.json as described in README.md.
pause
exit /b 0

:failed
echo Setup failed. Check the message above.
pause
exit /b 1
