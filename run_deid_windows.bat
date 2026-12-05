@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "PYTHONUTF8=1"
set "METIS_NO_PAUSE=0"
set "METIS_EXIT=1"
if /i "%~1"=="--no-pause" set "METIS_NO_PAUSE=1"
pushd "%~dp0" >nul 2>&1
if errorlevel 1 goto :folder_error
if not exist "install_deid_windows.bat" goto :installer_missing
if not exist "logs\" mkdir "logs" >nul 2>&1
if not exist "logs\" goto :log_error
call install_deid_windows.bat --check --no-pause >"logs\metis_run.log" 2>&1
if not errorlevel 1 goto :launch
echo [INFO] Preparing the local METIS environment...
call install_deid_windows.bat --no-pause >>"logs\metis_run.log" 2>&1
if errorlevel 1 goto :install_failed
:launch
>"logs\metis_run.log" echo METIS runtime log
".venv_metis\Scripts\python.exe" -c "import sys; print('Interpreter:',sys.executable); print('Python:',sys.version)" >>"logs\metis_run.log" 2>&1
echo Opening METIS. Keep this window open while using the app.
echo Runtime log: "%CD%\logs\metis_run.log"
".venv_metis\Scripts\python.exe" -u "metis_csv_explorer_deid.py" >>"logs\metis_run.log" 2>&1
set "METIS_EXIT=%ERRORLEVEL%"
if not "%METIS_EXIT%"=="0" goto :run_failed
goto :finish
:run_failed
echo.
echo [ERROR] METIS stopped with exit code %METIS_EXIT%.
type "logs\metis_run.log"
echo Log: "%CD%\logs\metis_run.log"
goto :finish
:install_failed
echo [ERROR] Environment preparation failed. METIS was not started.
echo Check "%CD%\logs\metis_install.log" and the preparation output below.
type "logs\metis_run.log"
goto :finish
:installer_missing
echo [ERROR] Put the rewritten install_deid_windows.bat beside this script.
echo If the download added a number to its name, rename it to install_deid_windows.bat.
goto :finish
:log_error
echo [ERROR] Cannot create the logs folder. Move the package to a writable folder.
goto :finish
:folder_error
echo [ERROR] Cannot open the script folder.
if "%METIS_NO_PAUSE%"=="0" pause
exit /b 1
:finish
if not "%METIS_EXIT%"=="0" if "%METIS_NO_PAUSE%"=="0" pause
popd
endlocal & exit /b %METIS_EXIT%
