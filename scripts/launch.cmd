@echo off
call "%~dp0run_python.cmd" "%~dp0..\src\autopilot.py" --launch %*
exit /b %errorlevel%
