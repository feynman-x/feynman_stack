#!/usr/bin/env python3
"""Unified CLI entrypoint for `feynman_stack` (invoked by Antigravity Skill or directly in terminal)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Allow running directly via `python3 /path/to/feynman_stack/engine/cli.py ...`
STACK_ROOT = Path(__file__).resolve().parent.parent
if str(STACK_ROOT) not in sys.path:
    sys.path.insert(0, str(STACK_ROOT))

from engine.adapters import invoke_coder  # noqa: E402
from engine.delivery import build_delivery_brief  # noqa: E402
from engine.mobile_saboteur import (  # noqa: E402
    execute_chaos_plan,
    generate_chaos_plan,
    list_connected_devices,
)
from engine.review_quorum import (  # noqa: E402
    deposit_host_review,
    execute_review_round,
    format_fix_instructions,
    run_automated_review_loop,
)
from engine.stage_a_spec import run_stage_a_codex_spec  # noqa: E402
from engine.task_bus import TaskTray  # noqa: E402


def _emit(payload: dict) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def cmd_init(args: argparse.Namespace) -> int:
    reviewers = [r.strip() for r in args.reviewers.split(",") if r.strip()] if args.reviewers else None
    tray = TaskTray.create(
        repo_dir=Path(args.repo),
        slug=args.slug or args.title,
        title=args.title,
        source_url=args.url or "",
        coder=args.coder,
        reviewers=reviewers,
        arbiter=args.arbiter,
        max_review_rounds=args.max_rounds,
        package_name=args.package or "",
        entry_activity=args.activity or "",
        compile_cmd=args.compile_cmd,
    )
    _emit(
        {
            "ok": True,
            "task_id": tray.task_id,
            "tray_dir": str(tray.root),
            "spec_path": str(tray.spec_path),
            "meta": tray.load_meta(),
        }
    )
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    tray = TaskTray.load(Path(args.repo), args.task)
    _emit(
        {
            "ok": True,
            "task_id": tray.task_id,
            "tray_dir": str(tray.root),
            "connected_devices": list_connected_devices(),
            "meta": tray.load_meta(),
        }
    )
    return 0


def cmd_spec(args: argparse.Namespace) -> int:
    tray = TaskTray.load(Path(args.repo), args.task)
    notes = ""
    if args.notes_file:
        notes = Path(args.notes_file).read_text(encoding="utf-8")
    elif args.notes:
        notes = args.notes
    out = run_stage_a_codex_spec(
        tray,
        supplementary_notes=notes,
        clarification_answers=args.answers or "",
        timeout=args.timeout,
    )
    _emit(out)
    return 0 if out.get("ok") else 1


def cmd_set_coder(args: argparse.Namespace) -> int:
    tray = TaskTray.load(Path(args.repo), args.task)
    meta = tray.load_meta()
    old = meta.get("coder")
    meta["coder"] = args.coder
    tray.save_meta(meta)
    tray.record_event("CODER_SWITCHED", f"{old} -> {args.coder}")
    _emit({"ok": True, "task_id": tray.task_id, "previous_coder": old, "new_coder": args.coder})
    return 0


def cmd_code(args: argparse.Namespace) -> int:
    tray = TaskTray.load(Path(args.repo), args.task)
    fix_text = ""
    if args.fix_from_round:
        arb_path = tray.round_dir(args.fix_from_round) / "arbiter-decision.json"
        decision = json.loads(arb_path.read_text(encoding="utf-8"))
        fix_text = format_fix_instructions(decision)
    elif args.fix_note:
        fix_text = args.fix_note

    res = invoke_coder(tray, coder_id=args.coder, fix_instructions=fix_text, timeout=args.timeout)
    compile_res = tray.run_compile_gate() if not args.skip_compile else {"skipped": True, "ok": True}
    _emit(
        {
            "ok": res.ok and compile_res.get("ok", True),
            "coder_result": res.to_dict(),
            "compile_gate": compile_res,
        }
    )
    return 0 if res.ok else 1


def cmd_chaos_plan(args: argparse.Namespace) -> int:
    tray = TaskTray.load(Path(args.repo), args.task)
    res = generate_chaos_plan(tray)
    _emit(
        {
            "ok": res.ok,
            "chaos_plan_path": str(tray.chaos_plan_path),
            "plan": res.parsed_json,
            "error": res.error,
        }
    )
    return 0 if res.ok else 1


def cmd_chaos_run(args: argparse.Namespace) -> int:
    tray = TaskTray.load(Path(args.repo), args.task)
    report = execute_chaos_plan(tray, serial=args.serial, dry_run=args.dry_run)
    _emit(
        {
            "ok": True,
            "chaos_report_path": str(tray.chaos_report_path),
            "bug_ledger_path": str(tray.bug_ledger_path),
            "report": report,
        }
    )
    return 0


def cmd_deposit_review(args: argparse.Namespace) -> int:
    tray = TaskTray.load(Path(args.repo), args.task)
    if args.json_file:
        review_obj = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
    else:
        review_obj = json.loads(sys.stdin.read())
    meta = tray.load_meta()
    rnum = args.round or (int(meta.get("current_review_round", 0)) + 1)
    saved = deposit_host_review(tray, rnum, review_obj, reviewer_id=args.reviewer)
    _emit({"ok": True, "round": rnum, "reviewer": args.reviewer, "saved_path": str(saved)})
    return 0


def cmd_review_round(args: argparse.Namespace) -> int:
    tray = TaskTray.load(Path(args.repo), args.task)
    reviewers = [r.strip() for r in args.reviewers.split(",") if r.strip()] if args.reviewers else None
    out = execute_review_round(
        tray,
        round_num=args.round,
        reviewers_override=reviewers,
        timeout_per_reviewer=args.timeout,
    )
    _emit(out)
    return 0 if out.get("ok") else 1


def cmd_review_loop(args: argparse.Namespace) -> int:
    tray = TaskTray.load(Path(args.repo), args.task)
    reviewers = [r.strip() for r in args.reviewers.split(",") if r.strip()] if args.reviewers else None
    out = run_automated_review_loop(
        tray,
        max_rounds=args.max_rounds,
        coder_override=args.coder,
        reviewers_override=reviewers,
    )
    _emit(out)
    return 0 if out.get("ok") else 1


def cmd_deliver(args: argparse.Namespace) -> int:
    tray = TaskTray.load(Path(args.repo), args.task)
    brief = build_delivery_brief(tray)
    _emit({"ok": True, "delivery_brief_path": str(brief)})
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Feynman Stack — Industrial AI Mobile Engineering Pipeline")
    sub = p.add_subparsers(dest="subcommand", required=True)

    p_init = sub.add_parser("init", help="Initialize a task tray (.feynman/tasks/<id>/) in target repo")
    p_init.add_argument("--repo", default=".", help="Target Android/Flutter repository path")
    p_init.add_argument("--title", required=True, help="Short human-readable task title")
    p_init.add_argument("--slug", default="", help="ASCII slug for task directory")
    p_init.add_argument("--url", default="", help="Requirement PRD / Jira / Feishu URL")
    p_init.add_argument("--coder", default="codex", choices=["codex", "claude", "opencode", "antigravity"])
    p_init.add_argument("--reviewers", default="antigravity,claude,opencode,codex")
    p_init.add_argument("--arbiter", default="codex")
    p_init.add_argument("--max-rounds", type=int, default=3)
    p_init.add_argument("--package", default="", help="Android applicationId / package name")
    p_init.add_argument("--activity", default="", help="Main or target Activity / route")
    p_init.add_argument("--compile-cmd", default=None, help="Override deterministic compile/analyze command")
    p_init.set_defaults(func=cmd_init)

    p_status = sub.add_parser("status", help="Inspect current task status and connected adb devices")
    p_status.add_argument("--repo", default=".")
    p_status.add_argument("--task", default=None)
    p_status.set_defaults(func=cmd_status)

    p_spec = sub.add_parser("spec", help="Stage A: Dispatch Codex (Chrome/Computer-Use) to extract spec & clarifications")
    p_spec.add_argument("--repo", default=".")
    p_spec.add_argument("--task", default=None)
    p_spec.add_argument("--notes", default="", help="Inline supplementary notes / API docs")
    p_spec.add_argument("--notes-file", default=None, help="Path to supplementary notes Markdown file")
    p_spec.add_argument("--answers", default="", help="User's answers to previous Stage A clarification questions")
    p_spec.add_argument("--timeout", type=int, default=600)
    p_spec.set_defaults(func=cmd_spec)

    p_sc = sub.add_parser("set-coder", help="Hot-swap Stage B coding engine (codex/claude/opencode/antigravity)")
    p_sc.add_argument("--repo", default=".")
    p_sc.add_argument("--task", default=None)
    p_sc.add_argument("--coder", required=True, choices=["codex", "claude", "opencode", "antigravity"])
    p_sc.set_defaults(func=cmd_set_coder)

    p_code = sub.add_parser("code", help="Run Stage B pluggable coder (initial implementation or surgical fix)")
    p_code.add_argument("--repo", default=".")
    p_code.add_argument("--task", default=None)
    p_code.add_argument("--coder", default=None, choices=["codex", "claude", "opencode", "antigravity"])
    p_code.add_argument("--fix-from-round", type=int, default=None, help="Apply must_fix from arbiter round N")
    p_code.add_argument("--fix-note", default="", help="Custom fix instruction string")
    p_code.add_argument("--skip-compile", action="store_true")
    p_code.add_argument("--timeout", type=int, default=900)
    p_code.set_defaults(func=cmd_code)

    p_cp = sub.add_parser("chaos-plan", help="Stage C: Generate Saboteur mobile perturbation scenarios")
    p_cp.add_argument("--repo", default=".")
    p_cp.add_argument("--task", default=None)
    p_cp.set_defaults(func=cmd_chaos_plan)

    p_cr = sub.add_parser("chaos-run", help="Stage C: Execute Saboteur perturbations & scan logcat/APM gauges")
    p_cr.add_argument("--repo", default=".")
    p_cr.add_argument("--task", default=None)
    p_cr.add_argument("--serial", default=None, help="Specific adb device serial")
    p_cr.add_argument("--dry-run", action="store_true", help="Validate chaos plan without firing adb commands")
    p_cr.set_defaults(func=cmd_chaos_run)

    p_dep = sub.add_parser("deposit-review", help="Stage D: Deposit Antigravity host review JSON into tray")
    p_dep.add_argument("--repo", default=".")
    p_dep.add_argument("--task", default=None)
    p_dep.add_argument("--round", type=int, default=None)
    p_dep.add_argument("--reviewer", default="antigravity")
    p_dep.add_argument("--json-file", default=None, help="Path to JSON file (otherwise reads stdin)")
    p_dep.set_defaults(func=cmd_deposit_review)

    p_rr = sub.add_parser("review-round", help="Stage D: Execute one parallel multi-agent review + arbiter round")
    p_rr.add_argument("--repo", default=".")
    p_rr.add_argument("--task", default=None)
    p_rr.add_argument("--round", type=int, default=None)
    p_rr.add_argument("--reviewers", default=None)
    p_rr.add_argument("--timeout", type=int, default=420)
    p_rr.set_defaults(func=cmd_review_round)

    p_rl = sub.add_parser("review-loop", help="Stage D: Automated <=3-round review + arbiter + coder fix loop")
    p_rl.add_argument("--repo", default=".")
    p_rl.add_argument("--task", default=None)
    p_rl.add_argument("--max-rounds", type=int, default=None)
    p_rl.add_argument("--coder", default=None)
    p_rl.add_argument("--reviewers", default=None)
    p_rl.set_defaults(func=cmd_review_loop)

    p_del = sub.add_parser("deliver", help="Stage E: Build 05-delivery-brief.md for final human review")
    p_del.add_argument("--repo", default=".")
    p_del.add_argument("--task", default=None)
    p_del.set_defaults(func=cmd_deliver)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
