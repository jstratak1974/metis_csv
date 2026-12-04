@echo off
setlocal
cd /d "%~dp0"
py -m pip install -r requirements_deid.txt
if errorlevel 1 goto :failure
echo Ready. Double-click run_deid_windows.bat to start.
pause
exit /b 0
:failure
echo Install failed. Check Python, pip and the error message above.
pause
exit /b 1
