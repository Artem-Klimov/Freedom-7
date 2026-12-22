@echo off
rem Без аргументов выбирает последний завершённый опыт. Иначе передаёт аргументы в compare_flight.py.
if "%~1"=="" (
  call "%~dp0run_python.cmd" "%~dp0..\src\compare_flight.py" --latest
) else (
  call "%~dp0run_python.cmd" "%~dp0..\src\compare_flight.py" %*
)
exit /b %errorlevel%
