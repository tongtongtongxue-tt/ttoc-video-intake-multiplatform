@echo off
setlocal
python -X utf8 "%~dp0self_check.py" %*
set "TTOC_EXIT=%ERRORLEVEL%"
echo.
pause
exit /b %TTOC_EXIT%
