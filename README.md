<div align="center">

<img src="docs/assets/hero-banner.svg" alt="Antigravity Codex Anchor Banner" width="100%" />

<br />
<br />

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg?style=flat-square)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg?style=flat-square&logo=python&logoColor=white)](hooks/codex_anchor.py)
[![Antigravity: App · IDE · CLI](https://img.shields.io/badge/Antigravity-App%20%C2%B7%20IDE%20%C2%B7%20CLI-38BDF8.svg?style=flat-square)](#3-how-it-works)
[![Dependencies: Zero](https://img.shields.io/badge/Dependencies-Stdlib%20Only-10B981.svg?style=flat-square)](#4-quick-start)
[![Steady-State Overhead: 0](https://img.shields.io/badge/Steady--State%20Cache%20Impact-0%25-818CF8.svg?style=flat-square)](#5-performance--boundaries)

<p>
  <strong>Bring OpenAI Codex's long-horizon constraint retention to Google Antigravity — zero-friction verbatim prompt carryover, hard-constraint pinning, and one-shot post-compaction re-anchoring with zero steady-state KV-cache overhead.</strong>
</p>

<p>
  🌐 <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a>
</p>

<p>
  <a href="#1-why-antigravity-codex-anchor">Why?</a> •
  <a href="#2-visual-overview">Visuals</a> •
  <a href="#3-how-it-works">Architecture</a> •
  <a href="#4-quick-start">Quick Start</a> •
  <a href="#5-performance--boundaries">Boundaries</a> •
  <a href="#6-sync--development">Sync &amp; Dev</a>
</p>

</div>

---

## 1. Why Antigravity Codex Anchor?

In long multi-turn coding sessions, **OpenAI Codex** remembers early requirements and negative constraints across 20+ context windows primarily for two architectural reasons:
1. It carries over up to **64k tokens of verbatim `user` prompts** (newest-first) on every compaction rather than relying solely on prose summaries;
2. It re-renders `WorldState` (`AGENTS.md`, policies, environment) after every compaction and places it at the **recency edge** right before the newest user message.

By contrast, **Google Antigravity** keeps `GEMINI.md` / `AGENTS.md` / `always_on` rules pinned, but ad-hoc constraints stated during chat live only in the conversation trajectory (`USER_INPUT` / `SYSTEM_MESSAGE`). When `CHECKPOINT` compresses 350k–530k tokens down to a ~4k–8k continuation summary, early chat constraints suffer generational drift.

**Antigravity Codex Anchor** replicates Codex's core retention mechanics cleanly using Antigravity's native `PreInvocation` + `PostToolUse` hooks and `always_on` global rules:

| Capability | Native Antigravity | OpenAI Codex | Antigravity + Codex Anchor |
|---|---|---|---|
| **Ad-hoc Chat Constraints** | Compressed into lossy `CHECKPOINT` prose | 64k-token verbatim `user` carryover | **Turn #1 pinned + 48k-char verbatim carryover + keyword-extracted constraints** |
| **Post-Compaction Re-Anchoring** | Only recent proportional user requests + summary | `WorldState` spliced at recency edge | **One-shot `injectSteps.systemMessage` right after every new `CHECKPOINT`** |
| **Steady-State KV-Cache Impact** | Baseline | Diffed `WorldState` (0 items if unchanged) | **Emits `{}` on every normal turn (~50 ms, 0 extra tokens)** |
| **Auto-Compact & `/compact` Support** | Native | Native | **Detects both `CP -> PR` and bare `/compact` (`CP -> USER_INPUT -> PR`)** |
| **Modified File & Artifact Tracking** | Relies on summary recall | Preserved in tool/reasoning state | **Incrementally tracked via `PostToolUse` + live session artifact scan** |

---

## 2. Visual Overview

<p align="center">
  <img src="docs/assets/before-after-comparison.svg" alt="Before and After Comparison" width="100%" />
</p>

<p align="center">
  <img src="docs/assets/ui-anchor-preview.svg" alt="Chat Canvas and Model Payload Preview" width="100%" />
</p>

---

## 3. How It Works

<p align="center">
  <img src="docs/assets/architecture-flow.svg" alt="4-Stage Execution Architecture" width="100%" />
</p>

1. **Zero-Cost Steady State (`PreInvocation` + `PostToolUse`)**:
   - On normal turns (no new `CHECKPOINT` with `status == "DONE"`), `codex_anchor.py` exits immediately with `{}` — zero context bloat and zero prompt-cache invalidation.
   - `PostToolUse` silently records paths edited via `write_file`, `edit_file`, `replace_file_content`, and `multi_replace_file_content` per `conversationId` (atomic `os.replace` writes).
2. **Compaction Detection (Auto + Manual `/compact`)**:
   - Tail-scans `transcriptPath` (512 KB tail read with full-file fallback) for the highest `CHECKPOINT (status="DONE")` `step_index`.
   - Compares against `last_anchored_cp_step` in `anchor_state/<conv>.json`, catching both auto-compaction (`CHECKPOINT -> PLANNER_RESPONSE`) and bare `/compact` (`CHECKPOINT -> USER_INPUT -> PLANNER_RESPONSE`).
3. **Verbatim Carryover & Truncated-Field Recovery**:
   - Extracts all explicit `USER_INPUT` turns from `transcript.jsonl`, automatically resolving sibling `transcript_full.jsonl` whenever `truncated_fields` includes `"content"`, and strips `<ADDITIONAL_METADATA>` boilerplate.
   - Pins **Turn #1** unconditionally, fills remaining budget newest-first up to `48,000` chars / `60` turns, and scans *all* turns for bilingual hard-constraint lines (`must`, `never`, `do not`, `必须`, `禁止`, `不要`, `只能`, etc.).
4. **One-Shot Recency Injection + Global Rule**:
   - Emits the minimal `injectSteps[0].systemMessage.systemMessage` payload once per compaction (starting with a concise `⚓` summary header), paired with the lightweight `always_on` rule [`rules/codex-context-anchor.md`](rules/codex-context-anchor.md).

---

## 4. Quick Start

### Windows (PowerShell)

```powershell
git clone https://github.com/moonrzz/antigravity-codex-anchor.git
cd antigravity-codex-anchor
.\scripts\install.ps1
```

> If Python is not on `PATH`, pass `-PythonPath "C:\path\to\python.exe"`.

### macOS / Linux (Bash)

```bash
git clone https://github.com/moonrzz/antigravity-codex-anchor.git
cd antigravity-codex-anchor
chmod +x scripts/install.sh scripts/uninstall.sh
./scripts/install.sh
```

Both installers automatically back up any existing `~/.gemini/config/hooks.json` to `hooks.json.pre-codex-anchor.bak` and merge `"codex-context-anchor"` non-destructively without touching your other hooks. **Restart Antigravity App / IDE (or start a new CLI session)** after installation.

### Manual `hooks.json` Snippet

<details>
<summary>Click to view manual configuration for <code>~/.gemini/config/hooks.json</code></summary>

Copy [`hooks/codex_anchor.py`](hooks/codex_anchor.py) to `~/.gemini/config/hooks/codex_anchor.py` and [`rules/codex-context-anchor.md`](rules/codex-context-anchor.md) to `~/.gemini/config/rules/codex-context-anchor.md`, then add:

```json
{
  "codex-context-anchor": {
    "enabled": true,
    "PreInvocation": [
      {
        "type": "command",
        "command": "python3 hooks/codex_anchor.py",
        "timeout": 5
      }
    ],
    "PostToolUse": [
      {
        "matcher": "write_file|edit_file|replace_file_content|multi_replace_file_content",
        "hooks": [
          {
            "type": "command",
            "command": "python3 hooks/codex_anchor.py",
            "timeout": 5
          }
        ]
      }
    ]
  }
}
```

</details>

---

## 5. Performance & Boundaries

### Tunable Constants ([`hooks/codex_anchor.py`](hooks/codex_anchor.py))

| Constant / Env Var | Default | Purpose |
|---|---|---|
| `MAX_VERBATIM_CHARS` | `48_000` | Total verbatim user-prompt carryover budget across compactions |
| `MAX_VERBATIM_PROMPTS` | `60` | Maximum number of user turns retained verbatim |
| `MAX_FIRST_PROMPT_CHARS` | `4_000` | Cap for pinned Turn #1 prompt |
| `MAX_PINNED_CONSTRAINTS` / `MAX_PINNED_CHARS` | `40` / `6_000` | Hard-constraint lines extracted across all turns |
| `MAX_MODIFIED_FILES` | `25` | Recently written/edited file paths kept per conversation |
| `CODEX_ANCHOR_STATE_DIR` | `hooks/anchor_state/` | Optional environment variable overriding state storage directory |

### Honest Platform Boundaries

- **What IS replicated (~95% parity):** Verbatim retention of user requirements and negative constraints across unlimited compactions, recency-edge re-anchoring right after compaction, modified-file & artifact pointers, and zero steady-state cache disruption.
- **What CANNOT be replicated 1:1:** OpenAI Codex's server-side `ResponseItem::Compaction { encrypted_content }` (a closed-source latent reasoning checkpoint jointly trained with OpenAI's Responses API). For deep pre-compaction tool outputs or source code details, the paired global rule instructs the agent to re-read files from the restored path list instead of guessing.
- **Deep Dive (Chinese):** See [`docs/architecture-research.zh-CN.md`](docs/architecture-research.zh-CN.md) for the complete technical comparison between Codex and Antigravity.

---

## 6. Sync & Development

Run the zero-dependency unit test suite:

```bash
python -m unittest discover -s tests -v
```

Sync local changes between your live `~/.gemini/config/` and this repository, run tests, and push to GitHub in one command:

```powershell
# Sync repo -> live ~/.gemini/config, run tests, commit & push to origin/main
.\scripts\sync-and-push.ps1 -ToLive -CommitMessage "feat: refine constraint extraction"

# Or pull edits made in live ~/.gemini/config -> repo, test & push
.\scripts\sync-and-push.ps1 -FromLive -CommitMessage "chore: sync live hook updates"
```

### Uninstall / Rollback

```powershell
# Windows (add -PurgeState to delete anchor_state/)
.\scripts\uninstall.ps1
```

```bash
# macOS / Linux (add --purge-state to delete anchor_state/)
./scripts/uninstall.sh
```

Or temporarily disable the hook in `~/.gemini/config/hooks.json` by setting `"enabled": false` under `"codex-context-anchor"`.

---

## License

MIT © 2026 [moonrzz](https://github.com/moonrzz)
