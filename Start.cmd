@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 goto :failed
if not exist ".venv\Scripts\python.exe" (
  call :create_venv
  if errorlevel 1 goto :python_error
)
".venv\Scripts\python.exe" -c "import sys, tkinter; assert sys.version_info >= (3,10)"
if errorlevel 1 goto :python_error
".venv\Scripts\python.exe" -c "from importlib.metadata import version; from pathlib import Path; assert all(version(n)==v for n,v in (s.split('==') for s in Path('requirements.txt').read_text().splitlines() if s.strip()))" >nul 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
  if errorlevel 1 goto :failed
)
".venv\Scripts\python.exe" -c "from adapters import browser_channel; from playwright.sync_api import sync_playwright; from pathlib import Path; p=sync_playwright().start(); ok=browser_channel() or Path(p.chromium.executable_path).is_file(); p.stop(); raise SystemExit(0 if ok else 1)"
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m playwright install chromium
  if errorlevel 1 goto :failed
)
if /i "%~1"=="--test" goto :test
".venv\Scripts\python.exe" app.py
if errorlevel 1 goto :failed
exit /b 0
:test
".venv\Scripts\python.exe" -m unittest discover -s tests -v
exit /b %errorlevel%
:python_error
echo Install 64-bit Python 3.12 with Tcl/Tk and the Python launcher, then run Start.cmd.
echo If the .venv uses an older Python, rename .venv before starting again.
:failed
echo Startup failed. Check the message above and the README.
if /i not "%~1"=="--test" pause
exit /b 1

:create_venv
py -3.12 -c "import tkinter" >nul 2>nul
if not errorlevel 1 (
  py -3.12 -m venv .venv
  exit /b
)
python -c "import sys, tkinter; assert sys.version_info >= (3,10)" >nul 2>nul
if not errorlevel 1 (
  python -m venv .venv
  exit /b
)
py -3 -m venv .venv
exit /b
