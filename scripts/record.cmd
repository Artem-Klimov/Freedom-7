@echo off
call "%~dp0run_python.cmd" "%~dp0..\src\telemetry.py" %*
exit /b %errorlevel%
