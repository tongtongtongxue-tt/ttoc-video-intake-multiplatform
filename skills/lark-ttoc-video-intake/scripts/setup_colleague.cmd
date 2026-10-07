@echo off
setlocal
chcp 65001 >nul
python -X utf8 "%~dp0setup_colleague.py"
set "setup_exit=%errorlevel%"
echo.
if not "%setup_exit%"=="0" echo 首次配置未完成，请根据上方提示修正后重试。
pause
exit /b %setup_exit%
