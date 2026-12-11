@echo off
setlocal
set "PROJECT_DIR=%~dp0"
set "PROJECT_PYTHON=%PROJECT_DIR%.venv\Scripts\python.exe"
set "CONFIG_FILE=%PROJECT_DIR%image_merge_targets.json"

if not exist "%PROJECT_PYTHON%" (
    echo Run setup_python.bat first.
    pause
    exit /b 1
)

if not exist "%CONFIG_FILE%" (
    echo Copy image_merge_targets.example.json to image_merge_targets.json.
    echo Edit root_folder, suppliers and product_codes before running.
    pause
    exit /b 1
)

"%PROJECT_PYTHON%" "%PROJECT_DIR%merge_vendor_images.py" --config "%CONFIG_FILE%"
set "RUN_RESULT=%ERRORLEVEL%"
echo.
pause
exit /b %RUN_RESULT%
