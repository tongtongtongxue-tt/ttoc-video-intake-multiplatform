@echo off
setlocal
call "%~dp0run.cmd" batch_intake --date today --commit --summary-only %*
set "TTOC_EXIT=%ERRORLEVEL%"
exit /b %TTOC_EXIT%
