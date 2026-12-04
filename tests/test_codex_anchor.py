import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOK_SCRIPT = REPO_ROOT / "hooks" / "codex_anchor.py"


def run_hook(payload: dict, state_dir: Path) -> dict:
    env = os.environ.copy()
    env["CODEX_ANCHOR_STATE_DIR"] = str(state_dir)
    proc = subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=json.dumps(payload, ensure_ascii=False),
        text=True,
        encoding="utf-8",
        capture_output=True,
        env=env,
        check=True,
    )
    return json.loads(proc.stdout.strip())


class TestCodexAnchor(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.state_dir = self.root / "state"
        self.art_dir = self.root / "artifacts"
        self.art_dir.mkdir(parents=True, exist_ok=True)
        (self.art_dir / "constraints_ledger.md").write_text(
            "# Constraints\n- Keep backward compatibility.\n", encoding="utf-8"
        )
        self.transcript = self.root / "transcript.jsonl"
        self.conv_id = "conv-unit-test"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _append(self, entries: list[dict]) -> None:
        with self.transcript.open("a", encoding="utf-8") as fh:
            for item in entries:
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")

    def test_1_normal_turn_emits_empty(self) -> None:
        self._append([
            {
                "step_index": 0,
                "source": "USER_EXPLICIT",
                "type": "USER_INPUT",
                "status": "DONE",
                "content": "<USER_REQUEST>\nBuild parser.\n</USER_REQUEST>",
            },
            {"step_index": 1, "source": "LLM", "type": "PLANNER_RESPONSE", "status": "DONE", "content": "ok"},
        ])
        out = run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": self.conv_id,
                "transcriptPath": str(self.transcript),
                "artifactDirectoryPath": str(self.art_dir),
            },
            self.state_dir,
        )
        self.assertEqual(out, {})

    def test_2_post_tool_use_tracks_and_dedups_files(self) -> None:
        self._append([{"step_index": 0, "type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "hi"}])
        for tool, args in [
            ("write_file", {"Path": "a.py"}),
            ("edit_file", {"TargetFile": "b.py"}),
            ("replace_file_content", {"path": "a.py"}),
            ("multi_replace_file_content", {"file_path": "c.py"}),
        ]:
            out = run_hook(
                {
                    "hookEventName": "PostToolUse",
                    "conversationId": self.conv_id,
                    "transcriptPath": str(self.transcript),
                    "toolCall": {"id": "t1", "name": tool, "args": args},
                },
                self.state_dir,
            )
            self.assertEqual(out, {})

    def test_10_utf8_stdin_chinese_paths_no_mojibake(self) -> None:
        self._append([
            {
                "step_index": 0,
                "source": "USER_EXPLICIT",
                "type": "USER_INPUT",
                "content": "<USER_REQUEST>\n更新中文路径模块。\n</USER_REQUEST>",
            }
        ])
        env = os.environ.copy()
        env["CODEX_ANCHOR_STATE_DIR"] = str(self.state_dir)
        env["PYTHONUTF8"] = "0"

        cn_path = r"E:\workspace\配置\主模块.py"
        raw_post = json.dumps(
            {
                "hookEventName": "PostToolUse",
                "conversationId": self.conv_id,
                "transcriptPath": str(self.transcript),
                "toolCall": {"id": "cn-1", "name": "write_file", "args": {"Path": cn_path}},
            },
            ensure_ascii=False,
        ).encode("utf-8")
        proc1 = subprocess.run(
            [sys.executable, str(HOOK_SCRIPT)],
            input=raw_post,
            capture_output=True,
            env=env,
            check=True,
        )
        self.assertEqual(json.loads(proc1.stdout.decode("utf-8").strip()), {})

        self._append([{"step_index": 12, "source": "SYSTEM", "type": "CHECKPOINT", "status": "DONE", "content": "sum"}])
        raw_pre = json.dumps(
            {
                "hookEventName": "PreInvocation",
                "conversationId": self.conv_id,
                "transcriptPath": str(self.transcript),
            },
            ensure_ascii=False,
        ).encode("utf-8")
        proc2 = subprocess.run(
            [sys.executable, str(HOOK_SCRIPT)],
            input=raw_pre,
            capture_output=True,
            env=env,
            check=True,
        )
        out2 = json.loads(proc2.stdout.decode("utf-8").strip())
        msg2 = out2["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn(cn_path, msg2)

        self._append([{"step_index": 5, "type": "CHECKPOINT", "status": "DONE", "content": "sum"}])
        out = run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": self.conv_id,
                "transcriptPath": str(self.transcript),
            },
            self.state_dir,
        )
        msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("- b.py\n- a.py\n- c.py", msg)

    def test_3_and_4_auto_compaction_once_only_and_strips_metadata(self) -> None:
        self._append([
            {
                "step_index": 0,
                "source": "USER_EXPLICIT",
                "type": "USER_INPUT",
                "status": "DONE",
                "content": (
                    "<USER_REQUEST>\nNever touch db/migrations.\n</USER_REQUEST>\n"
                    "<ADDITIONAL_METADATA>\nINTERNAL_BOILERPLATE\n</ADDITIONAL_METADATA>"
                ),
            },
            {"step_index": 10, "source": "SYSTEM", "type": "CHECKPOINT", "status": "DONE", "content": "summary"},
        ])
        out1 = run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": self.conv_id,
                "transcriptPath": str(self.transcript),
                "artifactDirectoryPath": str(self.art_dir),
            },
            self.state_dir,
        )
        sm = out1["injectSteps"][0]["systemMessage"]
        self.assertNotIn("terminationBehavior", out1)
        self.assertNotIn("metadata", sm)
        self.assertIn("Never touch db/migrations.", sm["systemMessage"])
        self.assertNotIn("INTERNAL_BOILERPLATE", sm["systemMessage"])
        self.assertIn("constraints_ledger.md", sm["systemMessage"])
        self.assertIn("CHECKPOINT@#10", sm["systemMessage"])
        self.assertIn("⚓", sm["systemMessage"])

        # Immediate repeat at same CHECKPOINT must emit {}
        out2 = run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": self.conv_id,
                "transcriptPath": str(self.transcript),
                "artifactDirectoryPath": str(self.art_dir),
            },
            self.state_dir,
        )
        self.assertEqual(out2, {})

    def test_5_bare_compact_followed_by_user_input(self) -> None:
        self._append([
            {
                "step_index": 0,
                "source": "USER_EXPLICIT",
                "type": "USER_INPUT",
                "content": "<USER_REQUEST>\nInitial goal.\n</USER_REQUEST>",
            },
            {"step_index": 20, "source": "SYSTEM", "type": "CHECKPOINT", "status": "DONE", "content": "sum"},
            {
                "step_index": 21,
                "source": "USER_EXPLICIT",
                "type": "USER_INPUT",
                "content": "<USER_REQUEST>\nContinue phase 2.\n</USER_REQUEST>",
            },
        ])
        out1 = run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": self.conv_id,
                "transcriptPath": str(self.transcript),
            },
            self.state_dir,
        )
        msg = out1["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("checkpoint_step=20", msg)
        self.assertIn("Continue phase 2.", msg)

        out2 = run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": self.conv_id,
                "transcriptPath": str(self.transcript),
            },
            self.state_dir,
        )
        self.assertEqual(out2, {})

    def test_6_compact_focus_vs_bare_compact(self) -> None:
        self._append([
            {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "<USER_REQUEST>\n/compact\n</USER_REQUEST>"},
            {"step_index": 1, "source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "<USER_REQUEST>\n/compact keep API routes\n</USER_REQUEST>"},
            {"step_index": 2, "source": "SYSTEM", "type": "CHECKPOINT", "status": "DONE", "content": "sum"},
        ])
        out = run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": self.conv_id,
                "transcriptPath": str(self.transcript),
            },
            self.state_dir,
        )
        msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("[compact focus] keep API routes", msg)
        self.assertIn("(1/1 turns", msg)

    def test_7_truncated_fields_loads_transcript_full(self) -> None:
        full_file = self.root / "transcript_full.jsonl"
        self._append([
            {
                "step_index": 0,
                "source": "USER_EXPLICIT",
                "type": "USER_INPUT",
                "content": "<USER_REQUEST>\nTRUNCATED...",
                "truncated_fields": ["content"],
            },
            {"step_index": 5, "source": "SYSTEM", "type": "CHECKPOINT", "status": "DONE", "content": "sum"},
        ])
        full_file.write_text(
            json.dumps({
                "step_index": 0,
                "source": "USER_EXPLICIT",
                "type": "USER_INPUT",
                "content": "<USER_REQUEST>\nFULL_UNTRUNCATED_REQUIREMENT_XYZ\n</USER_REQUEST>",
            }) + "\n",
            encoding="utf-8",
        )
        out = run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": self.conv_id,
                "transcriptPath": str(self.transcript),
            },
            self.state_dir,
        )
        msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("FULL_UNTRUNCATED_REQUIREMENT_XYZ", msg)

    def test_8_turn1_pinned_and_middle_constraints_preserved_when_evicted(self) -> None:
        entries = [
            {
                "step_index": 0,
                "source": "USER_EXPLICIT",
                "type": "USER_INPUT",
                "content": "<USER_REQUEST>\nFOUNDING_REQUIREMENT_ALPHA\n</USER_REQUEST>",
            }
        ]
        # Middle turn with a hard constraint + lots of filler so budget evicts middle turns
        entries.append({
            "step_index": 1,
            "source": "USER_EXPLICIT",
            "type": "USER_INPUT",
            "content": "<USER_REQUEST>\n必须严格禁止修改 auth_core.py。\n" + ("M" * 20_000) + "\n</USER_REQUEST>",
        })
        for i in range(2, 6):
            entries.append({
                "step_index": i,
                "source": "USER_EXPLICIT",
                "type": "USER_INPUT",
                "content": f"<USER_REQUEST>\nTurn {i}: " + ("Z" * 15_000) + "\n</USER_REQUEST>",
            })
        entries.append({"step_index": 99, "source": "SYSTEM", "type": "CHECKPOINT", "status": "DONE", "content": "sum"})
        self._append(entries)

        out = run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": self.conv_id,
                "transcriptPath": str(self.transcript),
            },
            self.state_dir,
        )
        msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("FOUNDING_REQUIREMENT_ALPHA", msg)
        self.assertIn("必须严格禁止修改 auth_core.py。", msg)
        self.assertIn("middle turn(s) omitted", msg)

    def test_9_fail_safe_on_missing_transcript_or_bad_stdin(self) -> None:
        env = os.environ.copy()
        env["CODEX_ANCHOR_STATE_DIR"] = str(self.state_dir)
        proc = subprocess.run(
            [sys.executable, str(HOOK_SCRIPT)],
            input="{broken-json",
            text=True,
            encoding="utf-8",
            capture_output=True,
            env=env,
            check=True,
        )
        self.assertEqual(json.loads(proc.stdout.strip()), {})

        out = run_hook(
            {
                "hookEventName": "PreInvocation",
                "conversationId": self.conv_id,
                "transcriptPath": str(self.root / "does_not_exist.jsonl"),
            },
            self.state_dir,
        )
        self.assertEqual(out, {})

    def test_10_utf8_stdin_chinese_paths_no_mojibake(self) -> None:
        self._append([
            {
                "step_index": 0,
                "source": "USER_EXPLICIT",
                "type": "USER_INPUT",
                "content": "<USER_REQUEST>\n更新中文路径模块。\n</USER_REQUEST>",
            }
        ])
        env = os.environ.copy()
        env["CODEX_ANCHOR_STATE_DIR"] = str(self.state_dir)
        env["PYTHONUTF8"] = "0"

        cn_path = r"E:\workspace\配置\主模块.py"
        raw_post = json.dumps(
            {
                "hookEventName": "PostToolUse",
                "conversationId": self.conv_id,
                "transcriptPath": str(self.transcript),
                "toolCall": {"id": "cn-1", "name": "write_file", "args": {"Path": cn_path}},
            },
            ensure_ascii=False,
        ).encode("utf-8")
        proc1 = subprocess.run(
            [sys.executable, str(HOOK_SCRIPT)],
            input=raw_post,
            capture_output=True,
            env=env,
            check=True,
        )
        self.assertEqual(json.loads(proc1.stdout.decode("utf-8").strip()), {})

        self._append([{"step_index": 12, "source": "SYSTEM", "type": "CHECKPOINT", "status": "DONE", "content": "sum"}])
        raw_pre = json.dumps(
            {
                "hookEventName": "PreInvocation",
                "conversationId": self.conv_id,
                "transcriptPath": str(self.transcript),
            },
            ensure_ascii=False,
        ).encode("utf-8")
        proc2 = subprocess.run(
            [sys.executable, str(HOOK_SCRIPT)],
            input=raw_pre,
            capture_output=True,
            env=env,
            check=True,
        )
        out2 = json.loads(proc2.stdout.decode("utf-8").strip())
        msg2 = out2["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn(cn_path, msg2)


if __name__ == "__main__":
    unittest.main()
