[CmdletBinding()]
param(
    [string]$CommitMessage = "chore: sync updates",
    [switch]$FromLive,
    [switch]$ToLive,
    [string]$ConfigRoot = "$env:USERPROFILE\.gemini\config",
    [string]$PythonPath = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot

if ($FromLive -and $ToLive) {
    throw "Specify either -FromLive or -ToLive, not both."
}

$LiveHook = Join-Path $ConfigRoot "hooks\codex_anchor.py"
$LiveRule = Join-Path $ConfigRoot "rules\codex-context-anchor.md"
$RepoHook = Join-Path $RepoRoot "hooks\codex_anchor.py"
$RepoRule = Join-Path $RepoRoot "rules\codex-context-anchor.md"

if ($FromLive) {
    if (Test-Path $LiveHook) { Copy-Item $LiveHook $RepoHook -Force }
    if (Test-Path $LiveRule) { Copy-Item $LiveRule $RepoRule -Force }
    Write-Host "Synced live ~/.gemini/config -> repo" -ForegroundColor Cyan
} elseif ($ToLive) {
    New-Item -ItemType Directory -Force -Path (Split-Path $LiveHook), (Split-Path $LiveRule) | Out-Null
    Copy-Item $RepoHook $LiveHook -Force
    Copy-Item $RepoRule $LiveRule -Force
    Write-Host "Synced repo -> live ~/.gemini/config" -ForegroundColor Cyan
}

$Py = if ($PythonPath) { $PythonPath } else {
    $c = Get-Command python -ErrorAction SilentlyContinue
    if ($c -and $c.Source -notlike "*WindowsApps*") { $c.Source }
    elseif ($env:CONDA_PREFIX -and (Test-Path "$env:CONDA_PREFIX\python.exe")) { "$env:CONDA_PREFIX\python.exe" }
    else { "python" }
}

Push-Location $RepoRoot
try {
    & $Py -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) {
        throw "Unit tests failed; aborting push."
    }

    git add -A
    $Pending = git status --porcelain
    if ($Pending) {
        git commit -m $CommitMessage
        git push origin main
        Write-Host "Committed and pushed to origin/main." -ForegroundColor Green
    } else {
        Write-Host "Working tree clean; pushing any unpushed commits..." -ForegroundColor DarkGray
        git push origin main
    }
} finally {
    Pop-Location
}
