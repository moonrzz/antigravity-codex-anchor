#!/usr/bin/env python3
"""Codex-style post-compaction verbatim prompt & constraint anchor for Antigravity."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

DEFAULT_STATE_DIR = Path(__file__).resolve().parent / "anchor_state"
TAIL_READ_BYTES = 512 * 1024
MAX_STATE_FILES = 200
STATE_TTL_SECONDS = 30 * 24 * 60 * 60

MAX_VERBATIM_CHARS = 48_000
MAX_VERBATIM_PROMPTS = 60
MAX_FIRST_PROMPT_CHARS = 4_000
MAX_PINNED_CONSTRAINTS = 40
MAX_PINNED_CHARS = 6_000
MAX_MODIFIED_FILES = 25
MAX_ARTIFACTS = 10

USER_REQUEST_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.DOTALL)
ADDITIONAL_META_RE = re.compile(r"<ADDITIONAL_METADATA>.*?</ADDITIONAL_METADATA>", re.DOTALL)
CONSTRAINT_RE = re.compile(
    r"(?i)(?:必须|禁止|不要|切勿|只能|务必|严禁|不得|保持|遵循|约定|不能|不可"
    r"|\bmust\b|\bnever\b|\bdo not\b|\bdon't\b|\balways\b|\bonly\b|\bstrictly\b|\bforbid\b|\bdo not touch\b)"
)


def _emit(obj: dict[str, Any]) -> None:
    print(json.dumps(obj, ensure_ascii=False))


def _state_dir() -> Path:
    override = os.environ.get("CODEX_ANCHOR_STATE_DIR", "").strip()
    return Path(override) if override else DEFAULT_STATE_DIR


def _state_path(conv_id: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", conv_id)[:64]
    digest = hashlib.sha256(conv_id.encode("utf-8")).hexdigest()[:10]
    return _state_dir() / f"{safe}_{digest}.json"


def _load_state(path: Path) -> dict[str, Any]:
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {
                    "last_anchored_cp_step": int(data.get("last_anchored_cp_step", -1)),
                    "modified_files": list(data.get("modified_files") or []),
                    "updated_at": float(data.get("updated_at") or 0.0),
                }
        except Exception:
            pass
    return {
        "last_anchored_cp_step": -1,
        "modified_files": [],
        "updated_at": 0.0,
    }


def _prune_state_dir(sdir: Path, now: float) -> None:
    try:
        entries = [p for p in sdir.iterdir() if p.is_file() and p.suffix == ".json"]
        kept: list[tuple[float, Path]] = []
        for p in entries:
            try:
                mtime = p.stat().st_mtime
                if (now - mtime) > STATE_TTL_SECONDS:
                    p.unlink(missing_ok=True)
                else:
                    kept.append((mtime, p))
            except Exception:
                pass
        if len(kept) > MAX_STATE_FILES:
            kept.sort(key=lambda item: item[0], reverse=True)
            for _, old_p in kept[MAX_STATE_FILES:]:
                try:
                    old_p.unlink(missing_ok=True)
                except Exception:
                    pass
    except Exception:
        pass


def _save_state(path: Path, state: dict[str, Any]) -> None:
    sdir = path.parent
    sdir.mkdir(parents=True, exist_ok=True)
    now = time.time()
    state["updated_at"] = now
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except Exception:
                pass
    _prune_state_dir(sdir, now)


def _resolve_transcript(payload: dict[str, Any]) -> Path | None:
    tp = payload.get("transcriptPath")
    if isinstance(tp, str) and tp.strip():
        cand = Path(tp)
        if cand.is_file():
            return cand
    ad = payload.get("artifactDirectoryPath")
    if isinstance(ad, str) and ad.strip():
        cand = Path(ad) / ".system_generated" / "logs" / "transcript.jsonl"
        if cand.is_file():
            return cand
    return None


def _latest_checkpoint_step(transcript: Path) -> int:
    size = transcript.stat().st_size
    if size == 0:
        return -1

    def _scan(lines: list[str], skip_first: bool) -> int:
        start = 1 if skip_first and len(lines) > 1 else 0
        for raw in reversed(lines[start:]):
            s = raw.strip()
            if not s or "CHECKPOINT" not in s:
                continue
            try:
                obj = json.loads(s)
            except Exception:
                continue
            if (
                isinstance(obj, dict)
                and obj.get("type") == "CHECKPOINT"
                and obj.get("status") == "DONE"
            ):
                idx = obj.get("step_index")
                return int(idx) if isinstance(idx, int) else 0
        return -1

    if size > TAIL_READ_BYTES:
        with transcript.open("rb") as fh:
            fh.seek(-TAIL_READ_BYTES, os.SEEK_END)
            tail = fh.read().decode("utf-8", errors="replace").splitlines()
        found = _scan(tail, skip_first=True)
        if found >= 0:
            return found

    lines = transcript.read_bytes().decode("utf-8", errors="replace").splitlines()
    return _scan(lines, skip_first=False)


def _load_full_content_map(transcript: Path, needed_steps: set[int]) -> dict[int, str]:
    if not needed_steps:
        return {}
    full_path = transcript.with_name("transcript_full.jsonl")
    if not full_path.is_file():
        return {}
    result: dict[int, str] = {}
    with full_path.open("r", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            s = raw.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            step_idx = obj.get("step_index")
            if isinstance(step_idx, int) and step_idx in needed_steps:
                content = obj.get("content")
                if isinstance(content, str):
                    result[step_idx] = content
                if len(result) == len(needed_steps):
                    break
    return result


def _clean_user_text(raw_content: str) -> str:
    text = raw_content.strip()
    m = USER_REQUEST_RE.search(text)
    if m:
        text = m.group(1).strip()
    else:
        text = ADDITIONAL_META_RE.sub("", text).strip()

    if not text:
        return ""
    if text == "/compact":
        return ""
    if text.startswith("/compact "):
        focus = text[len("/compact "):].strip()
        return f"[compact focus] {focus}" if focus else ""
    return text


def _extract_user_prompts(transcript: Path) -> list[str]:
    raw_entries: list[tuple[int | None, str, bool]] = []
    needed_full: set[int] = set()

    with transcript.open("r", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            s = raw.strip()
            if not s or '"USER_INPUT"' not in s:
                continue
            try:
                obj = json.loads(s)
            except Exception:
                continue
            if not isinstance(obj, dict) or obj.get("type") != "USER_INPUT":
                continue
            src = obj.get("source")
            if src not in (None, "", "USER_EXPLICIT"):
                continue
            content = obj.get("content")
            if not isinstance(content, str):
                content = ""
            step_idx = obj.get("step_index")
            trunc = obj.get("truncated_fields")
            needs_full = (
                isinstance(step_idx, int)
                and isinstance(trunc, list)
                and "content" in trunc
            )
            if needs_full:
                needed_full.add(step_idx)
            raw_entries.append((step_idx if isinstance(step_idx, int) else None, content, needs_full))

    full_map = _load_full_content_map(transcript, needed_full)
    prompts: list[str] = []
    for step_idx, content, needs_full in raw_entries:
        if needs_full and step_idx is not None and step_idx in full_map:
            content = full_map[step_idx]
        cleaned = _clean_user_text(content)
        if not cleaned:
            continue
        if prompts and prompts[-1] == cleaned:
            continue
        prompts.append(cleaned)
    return prompts


def _select_verbatim_prompts(prompts: list[str]) -> list[tuple[int, str]]:
    if not prompts:
        return []

    first_text = prompts[0]
    if len(first_text) > MAX_FIRST_PROMPT_CHARS:
        first_text = first_text[:MAX_FIRST_PROMPT_CHARS] + "\n...[truncated]..."

    if len(prompts) == 1:
        return [(1, first_text)]

    used_chars = len(first_text)
    selected_tail: list[tuple[int, str]] = []
    for turn_num in range(len(prompts), 1, -1):
        p = prompts[turn_num - 1]
        if len(selected_tail) + 1 >= MAX_VERBATIM_PROMPTS:
            break
        if used_chars + len(p) > MAX_VERBATIM_CHARS and selected_tail:
            break
        selected_tail.append((turn_num, p))
        used_chars += len(p)

    selected_tail.reverse()
    return [(1, first_text)] + selected_tail


def _extract_pinned_constraints(prompts: list[str]) -> list[str]:
    pinned: list[str] = []
    seen: set[str] = set()
    total_chars = 0

    for prompt in prompts:
        for raw_line in prompt.splitlines():
            s = raw_line.strip()
            if not (4 <= len(s) <= 400):
                continue
            if not CONSTRAINT_RE.search(s):
                continue
            if s in seen:
                continue
            if len(pinned) >= MAX_PINNED_CONSTRAINTS or (total_chars + len(s)) > MAX_PINNED_CHARS:
                return pinned
            seen.add(s)
            pinned.append(s)
            total_chars += len(s)
    return pinned


def _collect_artifacts(payload: dict[str, Any]) -> list[str]:
    ad = payload.get("artifactDirectoryPath")
    if not isinstance(ad, str) or not ad.strip():
        return []
    art_dir = Path(ad)
    if not art_dir.is_dir():
        return []
    md_files: list[tuple[float, Path]] = []
    try:
        for p in art_dir.iterdir():
            if not p.is_file() or p.name.startswith(".") or p.suffix.lower() != ".md":
                continue
            try:
                md_files.append((p.stat().st_mtime, p))
            except Exception:
                pass
    except Exception:
        return []
    md_files.sort(key=lambda item: item[0], reverse=True)
    return [str(p) for _, p in md_files[:MAX_ARTIFACTS]]


def _build_anchor_message(
    cp_step: int,
    total_prompts: int,
    kept_prompts: list[tuple[int, str]],
    pinned_constraints: list[str],
    modified_files: list[str],
    artifacts: list[str],
) -> tuple[str, str]:
    lines = [
        f"[CODEX-STYLE POST-COMPACTION CONTEXT ANCHOR | checkpoint_step={cp_step}]",
        "Context compaction occurred. Treat the verbatim user requirements and constraints below as authoritative over compressed summary prose.",
    ]

    if pinned_constraints:
        lines.append("\n## Pinned Hard Constraints (Extracted Across All Turns)")
        lines.extend(f"- {item}" for item in pinned_constraints)

    if kept_prompts:
        lines.append(
            f"\n## Verbatim User Requirements Carryover ({len(kept_prompts)}/{total_prompts} turns, Turn #1 pinned)"
        )
        prev_turn = 0
        for turn_num, text in kept_prompts:
            if prev_turn and turn_num > prev_turn + 1:
                lines.append(f"... [{turn_num - prev_turn - 1} middle turn(s) omitted due to carryover budget] ...")
            lines.append(f"[Turn #{turn_num}]\n{text}")
            prev_turn = turn_num

    if modified_files:
        lines.append("\n## Recently Modified / Written Files")
        lines.extend(f"- {fp}" for fp in modified_files)

    if artifacts:
        lines.append("\n## Active Session Artifacts (Read if Detailed Plan/Ledger Needed)")
        lines.extend(f"- {ap}" for ap in artifacts)

    user_notice = (
        f"> ⚓ **Codex-Style 上下文锚定已触发**：检测到压缩 (`CHECKPOINT@#{cp_step}`)，"
        f"已自动回注本会话 **{len(kept_prompts)}/{total_prompts} 条历史用户需求原文**、"
        f"**{len(pinned_constraints)} 条硬约束**、**{len(modified_files)} 个修改文件**。"
    )
    return "\n".join(lines), user_notice


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    raw = sys.stdin.read()
    payload = json.loads(raw) if raw.strip() else {}
    if not isinstance(payload, dict):
        _emit({})
        return 0

    event = payload.get("hookEventName")
    transcript = _resolve_transcript(payload)
    conv_id = str(payload.get("conversationId") or transcript or "default")
    spath = _state_path(conv_id)
    state = _load_state(spath)

    if event == "PostToolUse":
        args = (payload.get("toolCall") or {}).get("args") or {}
        if isinstance(args, dict):
            fpath = (
                args.get("Path")
                or args.get("TargetFile")
                or args.get("path")
                or args.get("file_path")
            )
            if isinstance(fpath, str) and fpath.strip():
                clean_path = fpath.strip()
                files = [f for f in state["modified_files"] if f != clean_path]
                files.append(clean_path)
                state["modified_files"] = files[-MAX_MODIFIED_FILES:]
                _save_state(spath, state)
        _emit({})
        return 0

    if event == "PreInvocation":
        if transcript is None or not transcript.is_file():
            _emit({})
            return 0

        cp_step = _latest_checkpoint_step(transcript)
        prev_cp = int(state.get("last_anchored_cp_step", -1))
        if cp_step < 0 or cp_step <= prev_cp:
            _emit({})
            return 0

        prompts = _extract_user_prompts(transcript)
        kept_prompts = _select_verbatim_prompts(prompts)
        pinned_constraints = _extract_pinned_constraints(prompts)
        modified_files = list(state.get("modified_files") or [])[-MAX_MODIFIED_FILES:]
        artifacts = _collect_artifacts(payload)

        state["last_anchored_cp_step"] = cp_step
        _save_state(spath, state)

        if not prompts and not modified_files and not artifacts:
            _emit({})
            return 0

        anchor_text, user_notice = _build_anchor_message(
            cp_step=cp_step,
            total_prompts=len(prompts),
            kept_prompts=kept_prompts,
            pinned_constraints=pinned_constraints,
            modified_files=modified_files,
            artifacts=artifacts,
        )
        _emit(
            {
                "injectSteps": [
                    {
                        "systemMessage": {
                            "systemMessage": anchor_text,
                            "metadata": {
                                "user_markdown": user_notice,
                            },
                        }
                    }
                ],
                "terminationBehavior": "",
            }
        )
        return 0

    _emit({})
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print("{}")
        raise SystemExit(0)
