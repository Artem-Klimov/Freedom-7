@echo off
if "%~1"=="" (
  call "%~dp0run_python.cmd" "%~dp0compare_flight.py" --latest
) else (
  call "%~dp0run_python.cmd" "%~dp0compare_flight.py" %*
)
