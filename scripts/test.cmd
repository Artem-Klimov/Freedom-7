@echo off
rem Запускает автоматические тесты программы, не запускает настоящий полёт в KSP.
call "%~dp0run_python.cmd" -m unittest discover -s tests -v
exit /b %errorlevel%
