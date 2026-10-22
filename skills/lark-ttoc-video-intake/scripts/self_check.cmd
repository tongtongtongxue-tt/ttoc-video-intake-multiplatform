@echo off
setlocal
call "%~dp0run.cmd" self_check  %*
set "TTOC_EXIT=%ERRORLEVEL%"
exit /b %TTOC_EXIT%
