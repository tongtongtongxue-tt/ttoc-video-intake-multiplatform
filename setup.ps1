param(
    [ValidateSet('codex','antigravity','claude-code','all')] [string]$Platform,
    [string]$Root,
    [string]$Layout,
    [switch]$Authorize,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$repo = $PSScriptRoot
$skill = Join-Path $repo 'skills\lark-ttoc-video-intake'
$privateDir = Join-Path $env:LOCALAPPDATA 'Codex\lark-ttoc-video-intake'
$toolsDir = Join-Path $privateDir 'tools'
$pythonDir = Join-Path $toolsDir 'python'
$pythonExe = Join-Path $pythonDir 'python.exe'
$larkExe = Join-Path $toolsDir 'lark-cli.exe'
$pythonUrl = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip'
$pythonHash = '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3'
$larkUrl = 'https://github.com/larksuite/cli/releases/download/v1.0.100/lark-cli-1.0.100-windows-amd64.zip'
$larkHash = '93118ca1992b4e5f1a40c14301f6fbde703d5e9160a9113099e409b4bd1c1d8d'

if (-not (Test-Path -LiteralPath (Join-Path $skill 'SKILL.md') -PathType Leaf)) { throw 'Incomplete release. Extract the whole ZIP first.' }
if (($Root -and -not $Layout) -or ($Layout -and -not $Root)) { throw 'Provide both -Root and -Layout, or omit both to configure later in your agent.' }
if (-not $Platform) {
    if ($DryRun) { $Platform = 'all' } else {
        $choice = Read-Host 'Platform: 1 Codex, 2 Antigravity, 3 Claude Code, 4 All'
        $Platform = switch ($choice) { '1' {'codex'} '2' {'antigravity'} '3' {'claude-code'} '4' {'all'} default {throw 'Invalid platform'} }
    }
}
$targets = if ($Platform -eq 'all') { @('codex','antigravity','antigravity-cli','claude-code') } elseif ($Platform -eq 'antigravity') { @('antigravity','antigravity-cli') } else { @($Platform) }
if ($DryRun) {
    [pscustomobject]@{Platform=$Platform; Runtime=$toolsDir; Python=$pythonUrl; CLI=$larkUrl; Root=$Root; Layout=$Layout; Authorize=[bool]$Authorize; Changes='none'} | ConvertTo-Json
    exit 0
}
if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw 'This bootstrap supports Windows x64 only. Use install.ps1 with an existing Python on other Windows architectures.' }
# Validate every ancestor: never install through a junction/symlink.
$cursor = [IO.Path]::GetFullPath($toolsDir)
while ($cursor) {
    if (Test-Path -LiteralPath $cursor) {
        $item = Get-Item -LiteralPath $cursor -Force
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Reparse point rejected: $cursor" }
    }
    $parent = Split-Path -Parent $cursor
    if ($parent -eq $cursor) { break }
    $cursor = $parent
}
New-Item -ItemType Directory -Path $toolsDir -Force | Out-Null

function Get-VerifiedArchive([string]$Url, [string]$Expected) {
    $work = Join-Path $toolsDir ('download-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $work | Out-Null
    $archive = Join-Path $work 'package.zip'
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $Url -OutFile $archive -UseBasicParsing -TimeoutSec 180
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Expected) { throw 'Download checksum mismatch; nothing from this archive was executed.' }
    $unpacked = Join-Path $work 'unpacked'
    Expand-Archive -LiteralPath $archive -DestinationPath $unpacked
    return $unpacked
}

if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
    if (Test-Path -LiteralPath $pythonDir) { throw "Incomplete Python runtime exists: $pythonDir. Keep it for diagnosis; no overwrite performed." }
    $unpackedPython = Get-VerifiedArchive $pythonUrl $pythonHash
    # Copy only a verified archive into a new, fixed runtime directory.
    Copy-Item -LiteralPath $unpackedPython -Destination $pythonDir -Recurse
}
& $pythonExe -c 'import sqlite3,ssl,sys; print(sys.version)'
if ($LASTEXITCODE -ne 0) { throw 'Python runtime verification failed' }
if (-not (Test-Path -LiteralPath $larkExe -PathType Leaf)) {
    $unpackedCli = Get-VerifiedArchive $larkUrl $larkHash
    $bins = @(Get-ChildItem -LiteralPath $unpackedCli -Filter lark-cli.exe -File -Recurse)
    if ($bins.Count -ne 1) { throw 'Expected exactly one official CLI executable' }
    Copy-Item -LiteralPath $bins[0].FullName -Destination $larkExe
    Get-ChildItem -LiteralPath $unpackedCli -Filter LICENSE -File -Recurse | ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $toolsDir 'LARK-CLI-LICENSE') }
}
& $larkExe --version
if ($LASTEXITCODE -ne 0) { throw 'CLI verification failed' }
foreach ($target in $targets) {
    & $pythonExe -X utf8 (Join-Path $skill 'scripts\install_or_update.py') --source $skill --platform $target
    if ($LASTEXITCODE -ne 0) { throw "Skill installation failed: $target" }
}
if ($Root -and $Layout) {
    & $pythonExe -X utf8 (Join-Path $skill 'scripts\setup_colleague.py') --root $Root --layout $Layout
    if ($LASTEXITCODE -ne 0) { throw 'Path setup incomplete. Existing configuration was preserved.' }
} else {
    Write-Host 'Personal path setup deferred to your agent. Any existing configuration is preserved.'
}
if ($Authorize) {
    & $pythonExe -X utf8 (Join-Path $skill 'scripts\onboard.py') --cli $larkExe
    if ($LASTEXITCODE -ne 0) { throw 'Authorization incomplete; do not reset App Secret. See the reported missing scope or resource permission.' }
}
if ($Authorize) {
    Write-Host 'Authorization wizard completed. Your agent must also verify personal path configuration before uploading.'
} else {
    Write-Host 'Skill files and runtime installed. Feishu authorization was NOT performed by this command.'
}
Write-Host 'Open a NEW session in your chosen agent and ask: Configure TTOC video intake for this computer.'
Write-Host 'Your agent will guide Feishu authorization and ask for your video root and one example file path.'
Write-Host 'No videos were uploaded by setup.'
