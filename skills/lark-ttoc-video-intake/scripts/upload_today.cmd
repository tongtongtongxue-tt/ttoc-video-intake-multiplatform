@echo off
setlocal
python "%~dp0batch_intake.py" --date today --commit %*
