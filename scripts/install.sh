#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
CONFIG_ROOT="${ANTIGRAVITY_CONFIG_ROOT:-$HOME/.gemini/config}"
PYTHON_BIN="${PYTHON_BIN:-$(command -v python3 || command -v python || true)}"

if [[ -z "$PYTHON_BIN" ]]; then
  echo "Error: python3 not found. Set PYTHON_BIN=/path/to/python3 and retry." >&2
  exit 1
fi

HOOKS_DIR="$CONFIG_ROOT/hooks"
RULES_DIR="$CONFIG_ROOT/rules"
HOOKS_JSON="$CONFIG_ROOT/hooks.json"

mkdir -p "$HOOKS_DIR" "$RULES_DIR"

cp "$REPO_ROOT/hooks/codex_anchor.py" "$HOOKS_DIR/codex_anchor.py"
chmod +x "$HOOKS_DIR/codex_anchor.py"
cp "$REPO_ROOT/rules/codex-context-anchor.md" "$RULES_DIR/codex-context-anchor.md"

if [[ -f "$HOOKS_JSON" ]]; then
  cp "$HOOKS_JSON" "$HOOKS_JSON.pre-codex-anchor.bak"
  echo "Backed up hooks.json -> $HOOKS_JSON.pre-codex-anchor.bak"
fi

"$PYTHON_BIN" - "$HOOKS_JSON" "$PYTHON_BIN" <<'PY'
import json
import sys
from pathlib import Path

hooks_json = Path(sys.argv[1])
python_bin = sys.argv[2]

data = {}
if hooks_json.is_file():
    raw = hooks_json.read_text(encoding="utf-8-sig").strip()
    if raw:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("hooks.json root must be a JSON object")

cmd = f"{python_bin} hooks/codex_anchor.py"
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
PY

echo "Installed codex-context-anchor into $CONFIG_ROOT"
echo "Restart Antigravity App / IDE (or start a new CLI session) for hooks.json changes to take effect."
