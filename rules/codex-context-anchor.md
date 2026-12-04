---
trigger: always_on
description: "Post-compaction constraint re-grounding protocol paired with codex-context-anchor hook."
---

# Post-Compaction Constraint Re-Grounding

1. Whenever a `[CODEX-STYLE POST-COMPACTION CONTEXT ANCHOR]` message appears after context compaction, treat the restored verbatim user requirements and pinned hard constraints as authoritative—they override any vague or compressed summary prose.
2. Never guess code details, error traces, or file contents lost to compaction: re-read relevant files from the restored modified-files list or active session artifacts before making edits.
3. For long multi-phase tasks with evolving architecture decisions, keep a brief `constraints_ledger.md` in the session artifact directory when helpful so critical decisions survive compaction deterministically.
