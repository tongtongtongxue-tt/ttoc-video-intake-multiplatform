@echo off
setlocal
python -X utf8 "%~dp0install_or_update.py" %*
set "TTOC_EXIT=%ERRORLEVEL%"
echo.
pause
exit /b %TTOC_EXIT%
