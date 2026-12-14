@echo off
call "%~dp0run_python.cmd" "%~dp0autopilot.py" --launch %*
exit /b
