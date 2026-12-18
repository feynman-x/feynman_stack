"""End-to-end unit & integration test suite for feynman_stack engine and schemas."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

STACK_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STACK_ROOT))

from engine.adapters import extract_json_object  # noqa: E402
from engine.delivery import build_delivery_brief  # noqa: E402
from engine.mobile_saboteur import execute_chaos_plan  # noqa: E402
from engine.review_quorum import _build_reviewer_prompt, deposit_host_review, format_fix_instructions  # noqa: E402
from engine.task_bus import SCHEMAS_DIR, TaskTray  # noqa: E402


def _assert_openai_strict_schema(node: dict, path: str = "$") -> None:
    """Verify every object node complies with Codex/OpenAI strict structured output rules."""
    if node.get("type") == "object":
        assert node.get("additionalProperties") is False, f"{path} missing additionalProperties: false"
        props = node.get("properties", {})
        req = node.get("required", [])
        assert set(props.keys()) == set(req), f"{path} required {req} != properties {list(props.keys())}"
        for k, v in props.items():
            _assert_openai_strict_schema(v, f"{path}.{k}")
    elif node.get("type") == "array" and isinstance(node.get("items"), dict):
        _assert_openai_strict_schema(node["items"], f"{path}[]")


class FeynmanStackEngineTests(unittest.TestCase):
    def test_all_json_schemas_are_strict_compatible(self) -> None:
        schema_files = list(SCHEMAS_DIR.glob("*.schema.json"))
        self.assertGreaterEqual(len(schema_files), 4)
        for sf in schema_files:
            data = json.loads(sf.read_text(encoding="utf-8"))
            _assert_openai_strict_schema(data, sf.name)

    def test_extract_json_object_handles_glm_think_and_fences(self) -> None:
        noisy = (
            "<think>\nLet me analyze Kotlin null safety...\n{\"ignored\": true}\n</think>\n"
            "Here is my review:\n```json\n"
            '{"reviewer_id": "claude", "overall_assessment": "APPROVE", "findings": []}\n```\n'
        )
        parsed = extract_json_object(noisy)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["reviewer_id"], "claude")
        self.assertEqual(parsed["overall_assessment"], "APPROVE")

    def test_extract_json_object_ignores_earlier_tool_transcript_json(self) -> None:
        transcript = (
            '> plan · deepseek-v4-pro\n'
            '$ cat config.json\n'
            '{"version": 1, "debug": true}\n'
            '$ git show --stat HEAD\n'
            '{"reviewer_id": "opencode", "role_focus": "Lifecycle", '
            '"overall_assessment": "APPROVE", "intent_drift_detected": false, "findings": []}\n'
        )
        parsed = extract_json_object(transcript, required_keys=["overall_assessment", "findings"])
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["reviewer_id"], "opencode")

    def test_pointer_based_review_prompt_excludes_giant_inline_diff(self) -> None:
        with tempfile.TemporaryDirectory(prefix="feynman_pointer_repo_") as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=repo, check=True)
            (repo / "App.kt").write_text("class App { val secretMarker = 111 }\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "base"], cwd=repo, check=True)

            tray = TaskTray.create(repo_dir=repo, slug="ptr-test", title="Pointer Review Test")
            (repo / "App.kt").write_text("class App { val uniqueInlineBodyLine = 999999 }\n", encoding="utf-8")
            (repo / "NewRepo.kt").write_text("object NewRepo\n", encoding="utf-8")

            # 1. Working-tree mode pointer
            wt_ptr = tray.describe_change_pointer()
            self.assertEqual(wt_ptr["mode"], "working_tree")
            paths = {item["path"]: item["status"] for item in wt_ptr["changed_files"]}
            self.assertEqual(paths["App.kt"], "M")
            self.assertEqual(paths["NewRepo.kt"], "UNTRACKED_NEW")

            schema_json = (SCHEMAS_DIR / "review-report.schema.json").read_text(encoding="utf-8")
            wt_prompt = _build_reviewer_prompt("claude", tray, wt_ptr, schema_json, round_num=1)
            self.assertIn("App.kt", wt_prompt)
            self.assertIn("NewRepo.kt", wt_prompt)
            self.assertIn("00-rules/anti-defensive-mobile-rules.md", wt_prompt)
            self.assertNotIn("uniqueInlineBodyLine", wt_prompt, "Inline diff lines must not bloat prompt")

            # 2. Committed mode pointer
            subprocess.run(["git", "add", "App.kt", "NewRepo.kt"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "feat(TEST-1): pointer commit"], cwd=repo, check=True)
            cm_ptr = tray.describe_change_pointer()
            self.assertEqual(cm_ptr["mode"], "committed")
            self.assertNotEqual(cm_ptr["base_ref"], cm_ptr["head_commit"])
            self.assertIn("feat(TEST-1): pointer commit", cm_ptr["head_subject"])

    def test_end_to_end_tray_git_isolation_chaos_dry_run_and_delivery(self) -> None:
        with tempfile.TemporaryDirectory(prefix="feynman_test_repo_") as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=repo, check=True)

            (repo / "pubspec.yaml").write_text("name: sample_app\n", encoding="utf-8")
            (repo / "lib").mkdir()
            (repo / "lib" / "checkout_page.dart").write_text(
                "class CheckoutPage {\n  void submit() {}\n}\n", encoding="utf-8"
            )
            subprocess.run(["git", "add", "."], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)

            # 1. Stage A: Initialize tray
            tray = TaskTray.create(
                repo_dir=repo,
                slug="checkout-retry",
                title="订单提交弱网重试与防连点",
                source_url="https://internal.example/prd/123",
                coder="codex",
                package_name="com.example.shop",
                entry_activity=".MainActivity",
                compile_cmd="echo 'analyze ok'",
            )
            self.assertTrue(tray.spec_path.exists())

            # Verify .feynman/ is invisible to `git status --porcelain`!
            gs = subprocess.run(
                ["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True, check=True
            )
            self.assertEqual(gs.stdout.strip(), "", ".feynman/ should be excluded via .git/info/exclude")

            # 2. Simulate Stage B code edit + new file creation
            (repo / "lib" / "checkout_page.dart").write_text(
                "class CheckoutPage {\n  bool _submitting = false;\n  Future<void> submit() async {}\n}\n",
                encoding="utf-8",
            )
            (repo / "lib" / "retry_policy.dart").write_text(
                "class RetryPolicy { final int maxAttempts = 2; }\n",
                encoding="utf-8",
            )
            diff_text = tray.collect_git_diff()
            self.assertIn("checkout_page.dart", diff_text)
            self.assertIn("retry_policy.dart", diff_text)
            self.assertNotIn(".feynman", diff_text)

            # 3. Stage C: Dry-run Saboteur chaos plan execution
            sample_plan = {
                "target_summary": "Checkout submit button & network drop",
                "scenarios": [
                    {
                        "id": "CHAOS-1",
                        "category": "UI_RACE_AND_DEBOUNCE",
                        "title": "极速连点 4 次提交按钮",
                        "hypothesis_what_breaks": "并发提交导致重复下单",
                        "primitive": "rapid_tap_burst",
                        "primitive_args_json": '{"x": 540, "y": 1600, "count": 4}',
                        "expected_resilience": "仅发出 1 次请求",
                        "log_red_flags": ["DuplicateOrderException"],
                    }
                ],
            }
            tray.chaos_plan_path.write_text(json.dumps(sample_plan), encoding="utf-8")
            creport = execute_chaos_plan(tray, dry_run=True)
            self.assertTrue(creport["overall_passed"])
            self.assertEqual(len(creport["results"]), 1)

            # 4. Stage D: Deposit Antigravity review & simulate Round 1 + Round 2 Arbiter convergence
            deposit_host_review(
                tray,
                round_num=1,
                review_obj={
                    "reviewer_id": "antigravity",
                    "role_focus": "Taste & Anti-Defensive",
                    "overall_assessment": "REQUEST_CHANGES",
                    "intent_drift_detected": False,
                    "findings": [
                        {
                            "id": "AG-1",
                            "severity": "HIGH",
                            "category": "SILENT_EXCEPTION_SWALLOW",
                            "file": "lib/checkout_page.dart",
                            "line_hint": "L3",
                            "title": "禁止空 catch 吞异常",
                            "evidence": "catch (_) {}",
                            "suggested_fix": "映射为错误态 UI 并保留错误上报",
                        }
                    ],
                },
            )
            r1_decision = {
                "round": 1,
                "verdict": "FIX_REQUIRED",
                "summary": "需修复吞异常问题，同时驳回某评委要求在非空参数加判空的过度防御建议。",
                "must_fix": [
                    {
                        "id": "MF-1",
                        "source_reviewers": ["antigravity", "opencode"],
                        "category": "SILENT_EXCEPTION_SWALLOW",
                        "file": "lib/checkout_page.dart",
                        "line_hint": "L3",
                        "problem": "静默吞掉了网络超时异常",
                        "actionable_instruction": "将异常转换为 CheckoutErrorState 并触发重试提示",
                    }
                ],
                "rejected_findings": [
                    {
                        "source_reviewer": "codex",
                        "title": "建议对非空 RetryPolicy 再做 null 检查",
                        "rejection_reason_code": "REJECTED_OVER_DEFENSIVE",
                        "explanation": "Dart Sound Null Safety 已由编译器保证非空，拒绝冗余防御。",
                    }
                ],
                "human_escalations": [],
            }
            (tray.round_dir(1) / "arbiter-decision.json").write_text(
                json.dumps(r1_decision, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            fix_brief = format_fix_instructions(r1_decision)
            self.assertIn("MF-1", fix_brief)
            self.assertIn("REJECTED_OVER_DEFENSIVE", fix_brief)

            r2_decision = {
                "round": 2,
                "verdict": "APPROVED",
                "summary": "吞异常已修复且代码保持精简，三方意图对齐通过。",
                "must_fix": [],
                "rejected_findings": [],
                "human_escalations": [],
            }
            (tray.round_dir(2) / "arbiter-decision.json").write_text(
                json.dumps(r2_decision, ensure_ascii=False, indent=2), encoding="utf-8"
            )

            # 5. Stage E: Build delivery brief
            brief_path = build_delivery_brief(tray)
            self.assertTrue(brief_path.exists())
            brief_md = brief_path.read_text(encoding="utf-8")
            self.assertIn("REJECTED_OVER_DEFENSIVE", brief_md)
            self.assertIn("APPROVED", brief_md)
            self.assertIn("CHAOS-1", brief_md)


if __name__ == "__main__":
    unittest.main()
