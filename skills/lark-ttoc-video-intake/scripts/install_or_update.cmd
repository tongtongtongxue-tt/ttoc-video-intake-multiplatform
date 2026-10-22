@echo off
setlocal
call "%~dp0run.cmd" install_or_update  %*
set "TTOC_EXIT=%ERRORLEVEL%"
exit /b %TTOC_EXIT%
