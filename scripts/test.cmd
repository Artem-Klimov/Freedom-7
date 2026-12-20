@echo off
call "%~dp0run_python.cmd" -m unittest discover -s tests -v
exit /b %errorlevel%
