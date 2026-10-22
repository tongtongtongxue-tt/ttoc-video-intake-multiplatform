@echo off
setlocal
set "TTOC_PYTHON=%LOCALAPPDATA%\Codex\lark-ttoc-video-intake\tools\python\python.exe"
if exist "%TTOC_PYTHON%" goto run
where python >nul 2>nul
if errorlevel 1 goto missing
set "TTOC_PYTHON=python"
:run
"%TTOC_PYTHON%" -X utf8 "%~dp0run_task.py" %*
exit /b %ERRORLEVEL%
:missing
echo Python runtime is missing. Ask your agent to read references/installation-and-auth.md and prepare scripts/prepare_runtime.ps1.
exit /b 2
