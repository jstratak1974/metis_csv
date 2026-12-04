@echo off
setlocal
cd /d "%~dp0"
py metis_csv_explorer_deid.py
if errorlevel 1 pause
