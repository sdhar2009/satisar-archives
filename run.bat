@echo off
rem Local development launcher for the Satisar Archives Flask app.
rem Runs the Flask development server with debug OFF unless FLASK_DEBUG=1.
rem For production do NOT use this script — serve the WSGI object instead:
rem   waitress-serve --listen=127.0.0.1:5000 app:app
rem Prefers a regular Python install; falls back to the portable runtime.
setlocal
set SCRIPT_DIR=%~dp0

rem 1) Python on PATH (python.org install, Microsoft Store, etc.)
where python >nul 2>nul
if %errorlevel%==0 (
  set "PYTHONPATH=%SCRIPT_DIR%.deps"
  python "%SCRIPT_DIR%app.py"
  goto :end
)

rem 2) Portable runtime unpacked by Codebuff
set "PYTHON=%TEMP%\portable-python\python.exe"
if not exist "%PYTHON%" set "PYTHON=%LOCALAPPDATA%\Temp\portable-python\python.exe"
if exist "%PYTHON%" (
  "%PYTHON%" "%SCRIPT_DIR%app.py"
  goto :end
)

echo Python not found. Install Python 3 from python.org, then run:
echo   pip install flask
echo   python "%SCRIPT_DIR%app.py"
pause
exit /b 1

:end
