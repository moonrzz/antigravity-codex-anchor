[CmdletBinding()]
param(
    [string]$PythonPath = "",
    [string]$ConfigRoot = "$env:USERPROFILE\.gemini\config"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot

function Resolve-PythonExecutable {
    param([string]$Explicit)
    if ($Explicit) {
        if (Test-Path $Explicit) { return (Resolve-Path $Explicit).Path }
        throw "Specified PythonPath not found: $Explicit"
    }
    foreach ($cmd in @("python", "python3")) {
        $found = Get-Command $cmd -ErrorAction SilentlyContinue
        if ($found -and $found.Source -notlike "*WindowsApps*") {
            return $found.Source
        }
    }
    $pyLauncher = Get-Command "py" -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        $resolved = & py -3 -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $resolved -and (Test-Path $resolved.Trim())) {
            return $resolved.Trim()
        }
    }
    if ($env:CONDA_PREFIX -and (Test-Path "$env:CONDA_PREFIX\python.exe")) {
        return "$env:CONDA_PREFIX\python.exe"
    }
    throw "Could not auto-detect Python 3.10+. Re-run with -PythonPath <path-to-python.exe>."
}

$PythonExe = Resolve-PythonExecutable -Explicit $PythonPath
Write-Host "Using Python: $PythonExe" -ForegroundColor Cyan

$HooksDir = Join-Path $ConfigRoot "hooks"
$RulesDir = Join-Path $ConfigRoot "rules"
$HooksJsonPath = Join-Path $ConfigRoot "hooks.json"

New-Item -ItemType Directory -Force -Path $HooksDir, $RulesDir | Out-Null

Copy-Item -Path (Join-Path $RepoRoot "hooks\codex_anchor.py") -Destination (Join-Path $HooksDir "codex_anchor.py") -Force
Copy-Item -Path (Join-Path $RepoRoot "rules\codex-context-anchor.md") -Destination (Join-Path $RulesDir "codex-context-anchor.md") -Force

if (Test-Path $HooksJsonPath) {
    $BackupPath = "$HooksJsonPath.pre-codex-anchor.bak"
    Copy-Item -Path $HooksJsonPath -Destination $BackupPath -Force
    Write-Host "Backed up hooks.json -> $BackupPath" -ForegroundColor DarkGray
}

$MergeScript = @'
import json
import sys
from pathlib import Path

hooks_json = Path(sys.argv[1])
python_exe = sys.argv[2]

data = {}
if hooks_json.is_file():
    raw = hooks_json.read_text(encoding="utf-8-sig").strip()
    if raw:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("hooks.json root must be a JSON object")

cmd = f"{python_exe} hooks\\codex_anchor.py"
data["codex-context-anchor"] = {
    "enabled": True,
    "PreInvocation": [
        {"type": "command", "command": cmd, "timeout": 5}
    ],
    "PostToolUse": [
        {
            "matcher": "write_file|edit_file|replace_file_content|multi_replace_file_content",
            "hooks": [
                {"type": "command", "command": cmd, "timeout": 5}
            ],
        }
    ],
}
hooks_json.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
'@

$MergeScript | & $PythonExe - $HooksJsonPath $PythonExe
if ($LASTEXITCODE -ne 0) {
    throw "Failed to merge hooks.json"
}

Write-Host "Installed codex-context-anchor successfully into $ConfigRoot" -ForegroundColor Green
Write-Host "Restart Antigravity App / IDE (or open a new CLI session) for hooks.json changes to take effect." -ForegroundColor Yellow
