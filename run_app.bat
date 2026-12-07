@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Tawleed Web

set "PYTHON_CMD="
set "PYTHON_EXE="

rem 1) Reuse the project's local environment when the Web/API dependencies are available.
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys, fastapi, uvicorn, sqlglot, networkx, faker, numpy, pandas, pydantic; raise SystemExit(0 if sys.version_info >= (3,11) else 1)" >nul 2>&1
    if not errorlevel 1 set "PYTHON_EXE=%CD%\.venv\Scripts\python.exe"
)

rem 2) Prefer the currently active interpreter (for example, an activated Conda environment).
if not defined PYTHON_EXE (
    where python >nul 2>&1
    if not errorlevel 1 (
        python -c "import sys, fastapi, uvicorn, sqlglot, networkx, faker, numpy, pandas, pydantic; raise SystemExit(0 if sys.version_info >= (3,11) else 1)" >nul 2>&1
        if not errorlevel 1 set "PYTHON_CMD=python"
    )
)

rem 3) Fall back to Python Launcher when no active interpreter is usable.
if not defined PYTHON_EXE if not defined PYTHON_CMD (
    where py >nul 2>&1
    if not errorlevel 1 (
        py -3.11 -c "import sys, fastapi, uvicorn, sqlglot, networkx, faker, numpy, pandas, pydantic; raise SystemExit(0 if sys.version_info >= (3,11) else 1)" >nul 2>&1
        if not errorlevel 1 set "PYTHON_CMD=py -3.11"
    )
)

if defined PYTHON_EXE (
    start "Tawleed Web" cmd /c "timeout /t 3 /nobreak ^>nul ^& start http://127.0.0.1:8765"
    "%PYTHON_EXE%" run_api.py
) else if defined PYTHON_CMD (
    start "Tawleed Web" cmd /c "timeout /t 3 /nobreak ^>nul ^& start http://127.0.0.1:8765"
    %PYTHON_CMD% run_api.py
) else (
    goto :missing
)

set "APP_EXIT=%ERRORLEVEL%"
if not "%APP_EXIT%"=="0" (
    echo.
    echo The application stopped or returned an error.
    pause
)
exit /b %APP_EXIT%

:missing
echo.
echo Python 3.11+ with the Web/API project dependencies was not found.
echo This launcher does NOT install packages.
echo Install the requirements once with: python -m pip install -r requirements.txt
echo Then activate that environment and run this file again.
echo Manual launch: python run_api.py
echo.
pause
exit /b 1
