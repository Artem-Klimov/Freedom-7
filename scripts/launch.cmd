@echo off
rem Разрешает полёт через --launch. Отдельная запись полного CSV этой командой не запускается.
call "%~dp0run_python.cmd" "%~dp0..\src\autopilot.py" --launch %*
exit /b %errorlevel%
