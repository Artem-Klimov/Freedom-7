@echo off
setlocal
cd /d "%~dp0.."
set "FREEDOM_ROOT=%CD%"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
set "PYTHONPATH=%FREEDOM_ROOT%\src;%FREEDOM_ROOT%\model"
if exist "%FREEDOM_ROOT%\.venv\Scripts\python.exe" goto local_venv
if exist "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" goto codex_python
if exist "%FREEDOM_ROOT%\venv\Scripts\python.exe" goto old_venv
where py >nul 2>nul
if not errorlevel 1 goto python_launcher
where python >nul 2>nul
if not errorlevel 1 goto system_python
echo Python not found. Install Python and run: python -m pip install -r requirements.txt
exit /b 1
:local_venv
"%FREEDOM_ROOT%\.venv\Scripts\python.exe" %*
exit /b %errorlevel%
:old_venv
"%FREEDOM_ROOT%\venv\Scripts\python.exe" %*
exit /b %errorlevel%
:codex_python
if exist "%FREEDOM_ROOT%\.deps" set "PYTHONPATH=%FREEDOM_ROOT%\.deps;%PYTHONPATH%"
"%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" %*
exit /b %errorlevel%
:python_launcher
py -3 %*
exit /b %errorlevel%
:system_python
python %*
exit /b %errorlevel%
