#!/usr/bin/env bash
set -euo pipefail

CONFIG_ROOT="${ANTIGRAVITY_CONFIG_ROOT:-$HOME/.gemini/config}"
PYTHON_BIN="${PYTHON_BIN:-$(command -v python3 || command -v python || true)}"
PURGE_STATE="${1:-}"

HOOKS_JSON="$CONFIG_ROOT/hooks.json"
if [[ -f "$HOOKS_JSON" ]]; then
  if [[ -z "$PYTHON_BIN" ]]; then
    echo "Error: python3 required to cleanly edit $HOOKS_JSON" >&2
    exit 1
  fi
  "$PYTHON_BIN" - "$HOOKS_JSON" <<'PY'
import json
import sys
from pathlib import Path

p = Path(sys.argv[1])
data = json.loads(p.read_text(encoding="utf-8-sig"))
if isinstance(data, dict) and "codex-context-anchor" in data:
    del data["codex-context-anchor"]
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
PY
fi

rm -f "$CONFIG_ROOT/hooks/codex_anchor.py" "$CONFIG_ROOT/rules/codex-context-anchor.md"
if [[ "$PURGE_STATE" == "--purge-state" ]]; then
  rm -rf "$CONFIG_ROOT/hooks/anchor_state"
fi

echo "Uninstalled codex-context-anchor from $CONFIG_ROOT"
