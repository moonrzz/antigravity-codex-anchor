[CmdletBinding()]
param(
    [switch]$PurgeState,
    [string]$ConfigRoot = "$env:USERPROFILE\.gemini\config"
)

$ErrorActionPreference = "Stop"

$HooksJsonPath = Join-Path $ConfigRoot "hooks.json"
$HookScript = Join-Path $ConfigRoot "hooks\codex_anchor.py"
$RuleFile = Join-Path $ConfigRoot "rules\codex-context-anchor.md"
$StateDir = Join-Path $ConfigRoot "hooks\anchor_state"

if (Test-Path $HooksJsonPath) {
    $Py = Get-Command python -ErrorAction SilentlyContinue
    if (-not $Py) { $Py = Get-Command python3 -ErrorAction SilentlyContinue }
    if ($Py -and $Py.Source -notlike "*WindowsApps*") {
        $PyExe = $Py.Source
    } elseif ($env:CONDA_PREFIX -and (Test-Path "$env:CONDA_PREFIX\python.exe")) {
        $PyExe = "$env:CONDA_PREFIX\python.exe"
    } else {
        throw "Python executable required to cleanly update hooks.json."
    }

    @'
import json
import sys
from pathlib import Path

p = Path(sys.argv[1])
data = json.loads(p.read_text(encoding="utf-8-sig"))
if isinstance(data, dict) and "codex-context-anchor" in data:
    del data["codex-context-anchor"]
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
'@ | & $PyExe - $HooksJsonPath
}

if (Test-Path $HookScript) { Remove-Item $HookScript -Force }
if (Test-Path $RuleFile) { Remove-Item $RuleFile -Force }
if ($PurgeState -and (Test-Path $StateDir)) { Remove-Item $StateDir -Recurse -Force }

Write-Host "Uninstalled codex-context-anchor from $ConfigRoot" -ForegroundColor Green
