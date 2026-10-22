param(
    [Parameter(Mandatory=$true, Position=0)]
    [ValidateSet('batch_intake','setup_colleague','self_check','auth_minimal','usage_report','customer_alias','install_or_update')]
    [string]$Task,
    [Parameter(ValueFromRemainingArguments=$true)] [string[]]$TaskArgs
)
$ErrorActionPreference = 'Stop'
$portable = Join-Path $env:LOCALAPPDATA 'Codex\lark-ttoc-video-intake\tools\python\python.exe'
$pythonCommand = Get-Command python -ErrorAction SilentlyContinue
$engine = if (Test-Path -LiteralPath $portable -PathType Leaf) { $portable } elseif ($pythonCommand) { $pythonCommand.Source } else { throw 'Run the release setup.ps1 first; Python runtime is missing.' }
$entry = Join-Path $PSScriptRoot ($Task + '.py')
& $engine -X utf8 $entry @TaskArgs
exit $LASTEXITCODE
