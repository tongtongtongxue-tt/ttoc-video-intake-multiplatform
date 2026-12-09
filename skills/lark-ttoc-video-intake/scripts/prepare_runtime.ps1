param(
    [switch]$DryRun,
    [switch]$UpgradeCli
)
$ErrorActionPreference = 'Stop'
# Environment only: never install skills, authorize, scan videos, or alter personal config.
$toolsDir = Join-Path $env:LOCALAPPDATA 'Codex\lark-ttoc-video-intake\tools'
$pythonDir = Join-Path $toolsDir 'python'
$pythonExe = Join-Path $pythonDir 'python.exe'
$larkExe = Join-Path $toolsDir 'lark-cli.exe'
$pythonUrl = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip'
$pythonHash = '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3'
$larkUrl = 'https://github.com/larksuite/cli/releases/download/v1.0.100/lark-cli-1.0.100-windows-amd64.zip'
$larkHash = '93118ca1992b4e5f1a40c14301f6fbde703d5e9160a9113099e409b4bd1c1d8d'
if (-not $env:LOCALAPPDATA) { throw 'LOCALAPPDATA missing; cannot select a private runtime directory.' }
if ($DryRun) {
    [pscustomobject]@{Runtime=$toolsDir; Python=$pythonUrl; CLI=$larkUrl; Changes='none'; Authorization='not_started'} | ConvertTo-Json
    exit 0
}
if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw 'Automatic runtime preparation supports Windows x64 only.' }
$cursor = [IO.Path]::GetFullPath($toolsDir)
while ($cursor) {
    if (Test-Path -LiteralPath $cursor) {
        if ((Get-Item -LiteralPath $cursor -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Reparse point rejected: $cursor" }
    }
    $parent = Split-Path -Parent $cursor
    if ($parent -eq $cursor) { break }
    $cursor = $parent
}
foreach ($existing in @($pythonExe, $larkExe)) {
    if ((Test-Path -LiteralPath $existing) -and ((Get-Item -LiteralPath $existing -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Linked executable rejected.' }
}
New-Item -ItemType Directory -Path $toolsDir -Force | Out-Null
function Get-VerifiedArchive([string]$Url, [string]$Expected) {
    $work = Join-Path $toolsDir ('download-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $work | Out-Null
    $archive = Join-Path $work 'package.zip'
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $Url -OutFile $archive -UseBasicParsing -TimeoutSec 180
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Expected) { throw 'Download checksum mismatch. Archive was not executed.' }
    $unpacked = Join-Path $work 'unpacked'
    Expand-Archive -LiteralPath $archive -DestinationPath $unpacked
    return $unpacked
}
Write-Host 'Stage 1/2: preparing private Python runtime (no global installation).'
if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
    if (Test-Path -LiteralPath $pythonDir) { throw "Incomplete Python runtime: $pythonDir. Preserved for diagnosis; no overwrite performed." }
    $unpacked = Get-VerifiedArchive $pythonUrl $pythonHash
    Copy-Item -LiteralPath $unpacked -Destination $pythonDir -Recurse
}
& $pythonExe -c 'import sqlite3,ssl,sys; assert sys.version_info >= (3,10); print(sys.version)'
if ($LASTEXITCODE -ne 0) { throw 'Python validation failed.' }
Write-Host 'Stage 2/2: preparing official Feishu CLI (no Node.js installation).'
if ($UpgradeCli -or -not (Test-Path -LiteralPath $larkExe -PathType Leaf)) {
    $unpacked = Get-VerifiedArchive $larkUrl $larkHash
    $bins = @(Get-ChildItem -LiteralPath $unpacked -Filter lark-cli.exe -File -Recurse)
    if ($bins.Count -ne 1) { throw 'Expected exactly one official CLI executable.' }
    if (Test-Path -LiteralPath $larkExe -PathType Leaf) {
        Copy-Item -LiteralPath $larkExe -Destination ($larkExe + '.bak') -Force
    }
    Copy-Item -LiteralPath $bins[0].FullName -Destination $larkExe -Force
    Get-ChildItem -LiteralPath $unpacked -Filter LICENSE -File -Recurse | ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $toolsDir 'LARK-CLI-LICENSE') -Force }
}
& $larkExe --version
if ($LASTEXITCODE -ne 0) { throw 'CLI validation failed.' }
Write-Host 'Runtime ready. No authorization, personal path changes, or uploads performed. Continue configuration in your agent.'
