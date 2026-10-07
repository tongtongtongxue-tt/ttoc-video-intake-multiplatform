param(
    [ValidateSet("codex", "antigravity", "claude-code", "all")]
    [string]$Platform = "all",

    [ValidateSet("user", "project")]
    [string]$Scope = "user",

    [string]$ProjectRoot,

    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillName = "lark-ttoc-video-intake"
$skillSource = Join-Path $repoRoot "skills\$skillName"
$installer = Join-Path $skillSource "scripts\install_or_update.py"
$python = Get-Command python -ErrorAction Stop

if (-not (Test-Path -LiteralPath $installer -PathType Leaf)) {
    throw "Installer not found: $installer"
}

if ($Scope -eq "project") {
    if (-not $ProjectRoot) {
        throw "Project scope requires -ProjectRoot."
    }
    $resolvedProject = (Resolve-Path -LiteralPath $ProjectRoot -ErrorAction Stop).Path
}

$requested = if ($Platform -eq "all") {
    @("codex", "antigravity", "claude-code")
} else {
    @($Platform)
}

$targets = @()
foreach ($item in $requested) {
    if ($Scope -eq "user") {
        switch ($item) {
            "codex" {
                $targets += @{ Platform = "codex"; Destination = $null }
            }
            "antigravity" {
                $targets += @{ Platform = "antigravity"; Destination = $null }
                $targets += @{ Platform = "antigravity-cli"; Destination = $null }
            }
            "claude-code" {
                $targets += @{ Platform = "claude-code"; Destination = $null }
            }
        }
    } else {
        $relative = switch ($item) {
            "codex" { ".codex\skills\$skillName" }
            "antigravity" { ".agents\skills\$skillName" }
            "claude-code" { ".claude\skills\$skillName" }
        }
        $targets += @{
            Platform = if ($item -eq "antigravity") { "antigravity" } else { $item }
            Destination = Join-Path $resolvedProject $relative
        }
    }
}

foreach ($target in $targets) {
    $arguments = @(
        "-X", "utf8", $installer,
        "--source", $skillSource,
        "--platform", $target.Platform
    )
    if ($target.Destination) {
        $arguments += @("--destination", $target.Destination)
    }
    if ($DryRun) {
        $arguments += "--dry-run"
    }

    & $python.Source @arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Installation failed: $($target.Platform)"
    }
}

Write-Host "All targets completed. Start a new agent session to load the Skill."
