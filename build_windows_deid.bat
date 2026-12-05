@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "PYTHONUTF8=1"
rem Run on Windows. The executable architecture follows this environment's Python.
rem --debug creates a console build; --no-pause is useful from a terminal or CI.
set "METIS_NO_PAUSE=0"
set "METIS_EXIT=1"
set "METIS_EXE_NAME=METIS_CT_Explorer_DeID"
set "METIS_WINDOW_MODE=--windowed"
:parse_args
if "%~1"=="" goto :args_ready
if /i "%~1"=="--no-pause" goto :arg_no_pause
if /i "%~1"=="--debug" goto :arg_debug
echo [ERROR] Unknown option: "%~1"
echo Usage: build_windows_deid.bat [--debug] [--no-pause]
exit /b 2
:arg_no_pause
set "METIS_NO_PAUSE=1"
shift
goto :parse_args
:arg_debug
set "METIS_EXE_NAME=METIS_CT_Explorer_DeID_Debug"
set "METIS_WINDOW_MODE=--console"
shift
goto :parse_args
:args_ready
pushd "%~dp0" >nul 2>&1
if errorlevel 1 goto :folder_error
if not exist "install_deid_windows.bat" goto :installer_missing
if not exist "logs\" mkdir "logs" >nul 2>&1
if not exist "logs\" goto :log_error
>"logs\metis_build.log" echo METIS executable build log
echo [1/3] Checking source files and the local environment...
call install_deid_windows.bat --check --no-pause >>"logs\metis_build.log" 2>&1
if not errorlevel 1 goto :build_tools
call install_deid_windows.bat --no-pause >>"logs\metis_build.log" 2>&1
if errorlevel 1 goto :failed
:build_tools
echo [2/3] Checking PyInstaller in the same environment...
".venv_metis\Scripts\python.exe" -m pip install --disable-pip-version-check --only-binary=:all: "pyinstaller>=6,<7" >>"logs\metis_build.log" 2>&1
if errorlevel 1 goto :failed
".venv_metis\Scripts\python.exe" -m PyInstaller --version >>"logs\metis_build.log" 2>&1
if errorlevel 1 goto :failed
if not exist "build\spec" mkdir "build\spec" >nul 2>&1
if not exist "build\spec" goto :failed
echo [3/3] Building %METIS_EXE_NAME%.exe...
echo A fresh build specification is generated under build\spec.
".venv_metis\Scripts\python.exe" -m PyInstaller ^
    --noconfirm --clean --onefile %METIS_WINDOW_MODE% --noupx ^
    --name "%METIS_EXE_NAME%" ^
    --paths "." ^
    --hidden-import metis_graphs ^
    --hidden-import metis_analytics ^
    --hidden-import matplotlib.backends.backend_tkagg ^
    --hidden-import matplotlib.backends.backend_agg ^
    --hidden-import matplotlib.backends.backend_pdf ^
    --hidden-import matplotlib.backends.backend_svg ^
    --collect-all matplotlib ^
    --distpath "dist" ^
    --workpath "build\work" ^
    --specpath "build\spec" ^
    "metis_csv_explorer_deid.py" >>"logs\metis_build.log" 2>&1
if errorlevel 1 goto :failed
if not exist "dist\%METIS_EXE_NAME%.exe" goto :failed
for %%F in ("dist\%METIS_EXE_NAME%.exe") do if %%~zF LEQ 0 goto :failed
set "METIS_EXIT=0"
echo.
echo [OK] Executable created: "%CD%\dist\%METIS_EXE_NAME%.exe"
echo Build log: "%CD%\logs\metis_build.log"
echo Test the executable on Windows with a small local CSV before distributing it.
goto :finish
:failed
echo.
echo [ERROR] Build failed. The complete log follows:
type "logs\metis_build.log"
echo.
echo Close any running copy of the output executable before rebuilding.
echo Log: "%CD%\logs\metis_build.log"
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
if "%METIS_NO_PAUSE%"=="0" pause
popd
endlocal & exit /b %METIS_EXIT%
