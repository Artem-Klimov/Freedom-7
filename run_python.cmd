@echo off
setlocal
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
if exist "%~dp0.deps" set "PYTHONPATH=%~dp0.deps;%PYTHONPATH%"
if exist "%~dp0.venv\Scripts\python.exe" goto local_venv
if exist "%~dp0venv\Scripts\python.exe" goto old_venv
if exist "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" goto codex_python
where py >nul 2>nul
if not errorlevel 1 goto python_launcher
where python >nul 2>nul
if not errorlevel 1 goto system_python
echo Python not found. Install Python and run: python -m pip install -r requirements.txt
exit /b 1
:local_venv
"%~dp0.venv\Scripts\python.exe" %*
exit /b
:old_venv
"%~dp0venv\Scripts\python.exe" %*
exit /b
:codex_python
"%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" %*
exit /b
:python_launcher
py -3 %*
exit /b
:system_python
python %*
exit /b
