@echo off
setlocal
cd /d "%~dp0"
set "VPY=.venv\Scripts\python.exe"
if not exist "%VPY%" (
    where py >nul 2>&1
    if errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3 -m venv .venv
    )
    if errorlevel 1 goto :failed
)
"%VPY%" -c "import PyQt6.QtWidgets, PIL, cv2" >nul 2>&1
if errorlevel 1 (
    "%VPY%" -m pip install -r requirements.txt
    if errorlevel 1 goto :failed
)
"%VPY%" main.py %*
if errorlevel 1 goto :failed
exit /b 0

:failed
echo.
echo Photo Jerny could not start. Check that Python 3.11 or newer is installed.
echo The first launch needs internet access to install requirements.
pause
exit /b 1
