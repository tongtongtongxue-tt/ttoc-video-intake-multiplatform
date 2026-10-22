@echo off
setlocal
call "%~dp0run.cmd" setup_colleague  %*
set "TTOC_EXIT=%ERRORLEVEL%"
exit /b %TTOC_EXIT%
