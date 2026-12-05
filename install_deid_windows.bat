@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "PYTHONUTF8=1"
rem METIS De-ID + Graphs: one dedicated environment for install, run and build.
rem Options: --check = validate only; --no-pause = return to a calling script.
set "METIS_NO_PAUSE=0"
set "METIS_CHECK=0"
set "METIS_EXIT=1"
set "METIS_BOOT_CMD="
:parse_args
if "%~1"=="" goto :args_ready
if /i "%~1"=="--no-pause" goto :arg_no_pause
if /i "%~1"=="--check" goto :arg_check
echo [ERROR] Unknown option: "%~1"
echo Usage: install_deid_windows.bat [--check] [--no-pause]
exit /b 2
:arg_no_pause
set "METIS_NO_PAUSE=1"
shift
goto :parse_args
:arg_check
set "METIS_CHECK=1"
shift
goto :parse_args
:args_ready
pushd "%~dp0" >nul 2>&1
if errorlevel 1 goto :folder_error
if not exist "logs\" mkdir "logs" >nul 2>&1
if not exist "logs\" goto :log_error
>"logs\metis_install.log" echo METIS environment and source validation
if "%METIS_CHECK%"=="1" goto :check_files
if /i "%~nx0"=="install_deid_windows.bat" goto :check_files
copy /b /y "%~f0" "install_deid_windows.bat" >nul
if errorlevel 1 goto :failed
:check_files
call :canonical "metis_csv_explorer_deid.py" "metis_csv_explorer_deid(*).py"
if errorlevel 1 goto :source_error
call :canonical "metis_graphs.py" "metis_graphs(*).py"
if errorlevel 1 goto :source_error
call :canonical "metis_analytics.py" "metis_analytics(*).py"
if errorlevel 1 goto :source_error
call :canonical "requirements_deid.txt" "requirements_deid(*).txt"
if errorlevel 1 goto :source_error
if "%METIS_CHECK%"=="1" goto :environment
call :canonical "run_deid_windows.bat" "run_deid_windows(*).bat" optional
if errorlevel 1 goto :source_error
call :canonical "build_windows_deid.bat" "build_windows_deid(*).bat" optional
if errorlevel 1 goto :source_error
:environment
if exist ".venv_metis\Scripts\python.exe" goto :validate_python
if "%METIS_CHECK%"=="1" goto :environment_missing
if exist ".venv_metis" goto :environment_broken
echo [1/4] Finding 64-bit CPython 3.10 or later...
set "METIS_PROBE=import sys,struct; sys.exit(0 if sys.implementation.name=='cpython' and sys.version_info[:2]>=(3,10) and struct.calcsize('P')==8 else 1)"
for %%V in (3.12 3.13 3.11 3.10) do (
    if not defined METIS_BOOT_CMD (
        py -%%V -c "%METIS_PROBE%" >nul 2>&1
        if not errorlevel 1 set "METIS_BOOT_CMD=py -%%V"
    )
)
if defined METIS_BOOT_CMD goto :create_environment
py -3 -c "%METIS_PROBE%" >nul 2>&1
if not errorlevel 1 set "METIS_BOOT_CMD=py -3"
if defined METIS_BOOT_CMD goto :create_environment
python -c "%METIS_PROBE%" >nul 2>&1
if not errorlevel 1 set "METIS_BOOT_CMD=python"
if not defined METIS_BOOT_CMD goto :python_missing
:create_environment
echo [2/4] Creating the local .venv_metis environment...
%METIS_BOOT_CMD% -m venv ".venv_metis" >>"logs\metis_install.log" 2>&1
if errorlevel 1 goto :environment_broken
:validate_python
".venv_metis\Scripts\python.exe" -c "import sys,struct,pathlib; expected=pathlib.Path('.venv_metis').resolve(); ok=sys.implementation.name=='cpython' and sys.version_info[:2]>=(3,10) and struct.calcsize('P')==8 and pathlib.Path(sys.prefix).resolve()==expected and sys.prefix!=sys.base_prefix; print('Python:',sys.version); print('Interpreter:',sys.executable); sys.exit(0 if ok else 1)" >>"logs\metis_install.log" 2>&1
if errorlevel 1 goto :environment_broken
".venv_metis\Scripts\python.exe" -c "import ast,pathlib,tkinter; names=('metis_csv_explorer_deid.py','metis_graphs.py','metis_analytics.py'); [ast.parse(pathlib.Path(n).read_text(encoding='utf-8-sig'),filename=n) for n in names]; print('Tcl:',tkinter.Tcl().eval('info patchlevel')); print('Source syntax: OK')" >>"logs\metis_install.log" 2>&1
if errorlevel 1 goto :source_error
if "%METIS_CHECK%"=="1" goto :preflight
echo [3/4] Installing NumPy and Matplotlib into .venv_metis...
".venv_metis\Scripts\python.exe" -m pip --version >>"logs\metis_install.log" 2>&1
if not errorlevel 1 goto :install_requirements
".venv_metis\Scripts\python.exe" -m ensurepip --upgrade >>"logs\metis_install.log" 2>&1
if errorlevel 1 goto :pip_error
:install_requirements
".venv_metis\Scripts\python.exe" -m pip install --disable-pip-version-check --only-binary=:all: -r "requirements_deid.txt" >>"logs\metis_install.log" 2>&1
if errorlevel 1 goto :pip_error
:preflight
echo [4/4] Checking graph imports, X-Y support and rendering...
".venv_metis\Scripts\python.exe" -c "import sys,runpy,tkinter,numpy,matplotlib; import metis_graphs as g,metis_analytics as a; from matplotlib.figure import Figure; from matplotlib.backends.backend_agg import FigureCanvasAgg; runpy.run_path('metis_csv_explorer_deid.py',run_name='metis_install_check'); checks={'X-Y styles':hasattr(a,'XY_STYLES'),'X-Y layouts':hasattr(a,'XY_LAYOUTS'),'X-Y builder':hasattr(a.ChartBuilder,'build_xy'),'Graph category':hasattr(g.GraphPanel,'is_xy'),'Multi-Y selection':hasattr(g.GraphPanel,'selected_y_fields'),'Quality filters':hasattr(a.AnalyticsData,'quality_filtered'),'Toolbar cleanup':hasattr(g.GraphPanel,'_dispose_plot')}; missing=[n for n,ok in checks.items() if not ok]; fig=Figure(figsize=(2,2)); fig.subplots().plot([0,1],[0,1]); FigureCanvasAgg(fig).draw(); fig.clear(); print('NumPy:',numpy.__version__); print('Matplotlib:',matplotlib.__version__); print('Analytics:',getattr(a,'VERSION','unknown')); print('Source compatibility:',missing or 'OK'); sys.exit('Mismatched METIS source files: '+', '.join(missing) if missing else 0)" >>"logs\metis_install.log" 2>&1
if errorlevel 1 goto :compatibility_error
set "METIS_EXIT=0"
echo.
echo [OK] METIS is ready. Run run_deid_windows.bat to open the app.
echo Log: "%CD%\logs\metis_install.log"
goto :finish
:canonical
if exist "%~1" exit /b 0
set "METIS_MATCH="
set "METIS_MATCH_COUNT=0"
for %%F in ("%~2") do (
    if exist "%%~fF" (
        set /a METIS_MATCH_COUNT+=1 >nul
        set "METIS_MATCH=%%~fF"
    )
)
if "%METIS_MATCH_COUNT%"=="0" if /i "%~3"=="optional" exit /b 0
if not "%METIS_MATCH_COUNT%"=="1" goto :canonical_error
if "%METIS_CHECK%"=="1" goto :canonical_needs_copy
copy /b /y "%METIS_MATCH%" "%~1" >nul
if errorlevel 1 exit /b 2
echo [INFO] Copied "%METIS_MATCH%" to "%~1". The downloaded copy is kept.
exit /b 0
:canonical_needs_copy
echo [INFO] A downloaded variant needs its canonical filename: "%~1"
echo Run the installer without --check to create the canonical copy.
exit /b 2
:canonical_error
echo [ERROR] Required canonical filename not found: "%~1"
echo Keep the newest matching file under that exact name in this folder.
echo Automatic copying needs exactly one downloaded variant; none or several were found.
exit /b 2
:python_missing
echo [ERROR] No working 64-bit CPython 3.10 or later was found.
echo Install 64-bit Python with Tcl/Tk, pip and the Python launcher, then retry.
echo Python 3.12 is the preferred interpreter for this package.
goto :failed
:environment_missing
echo [ERROR] Local environment missing. Run install_deid_windows.bat first.
goto :failed
:environment_broken
echo [ERROR] The local Python environment is incomplete, incompatible or cannot start.
echo Close METIS, rename only .venv_metis to .venv_metis_old, then rerun the installer.
echo Keep the source files and CSV data in place.
goto :failed
:source_error
echo [ERROR] Source files are missing, ambiguous, invalid, or Tcl/Tk is unavailable.
echo Use matching metis_graphs.py and metis_analytics.py files next to the main script.
goto :failed
:pip_error
echo [ERROR] Dependency installation failed. Check the log for network, proxy or wheel errors.
echo This installer uses binary wheels and does not require a C compiler.
goto :failed
:compatibility_error
echo [ERROR] Package imports or X-Y compatibility checks failed.
echo Graphs 2.2 needs Analytics 2.2. An older analytics module cannot supply XY_STYLES.
echo Replace mismatched canonical source files; reinstalling packages alone will not fix this.
goto :failed
:failed
set "METIS_EXIT=1"
echo.
echo Installation or validation failed. Full details follow:
type "logs\metis_install.log"
echo.
echo Log: "%CD%\logs\metis_install.log"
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
