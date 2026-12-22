@echo off
rem Запускает только регистратор телеметрии. Не включает двигатель и не запускает автопилот.
call "%~dp0run_python.cmd" "%~dp0..\src\telemetry.py" %*
exit /b %errorlevel%
