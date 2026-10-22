@echo off
setlocal
set "TTOC_SETUP_ROOT=%~dp0"
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; try { $env:PSModulePath=$PSHOME+'/Modules;'+$env:PSModulePath; Import-Module ($PSHOME + '/Modules/Microsoft.PowerShell.Security/Microsoft.PowerShell.Security.psd1') -ErrorAction Stop; if ((Get-ExecutionPolicy -Scope MachinePolicy) -ne 'Undefined' -or (Get-ExecutionPolicy -Scope UserPolicy) -ne 'Undefined') { Write-Host 'Organization policy detected. Ask IT to review this package. Nothing changed.'; exit 2 }; Write-Host 'This package is unsigned. Continue only if you trust it and your organization permits installation.'; Write-Host 'Y allows PowerShell scripts for THIS INSTALL SESSION ONLY. No permanent policy changes.'; Write-Host 'Continue? Type Y and press Enter to install; anything else cancels.'; $answer=[Console]::ReadLine(); if ($answer -ne 'Y') { Write-Host 'Cancelled. Nothing installed.'; exit 3 }; $entry=Join-Path $env:TTOC_SETUP_ROOT 'setup.ps1'; if (-not (Test-Path -LiteralPath $entry -PathType Leaf)) { throw 'Extract the whole package first.' }; & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $entry; exit $LASTEXITCODE } catch { Write-Host 'Setup incomplete.'; Write-Host $_.Exception.Message; exit 2 }"
set "TTOC_EXIT=%ERRORLEVEL%"
if not "%TTOC_EXIT%"=="0" echo Setup incomplete or cancelled. Do not reset Feishu Secret.
pause
exit /b %TTOC_EXIT%
