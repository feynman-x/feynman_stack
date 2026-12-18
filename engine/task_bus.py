"""Task Artifact Bus (.feynman/tasks/<task-id>/) — eliminates manual copy-paste across agents."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

STACK_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = STACK_ROOT / "fixtures"
SCHEMAS_DIR = FIXTURES_DIR / "schemas"

IGNORE_DIFF_PREFIXES = (
    ".feynman/",
    "build/",
    ".gradle/",
    ".dart_tool/",
    ".idea/",
    "ios/Pods/",
)


def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff_-]+", "-", text.strip()).strip("-").lower()
    ascii_only = re.sub(r"[^a-z0-9_-]+", "", cleaned)
    return (ascii_only or "task")[:40].strip("-") or "task"


def ensure_git_exclude(repo_dir: Path) -> None:
    """Add .feynman/ to .git/info/exclude so task artifacts never pollute git status or diffs."""
    git_dir = repo_dir / ".git"
    if git_dir.is_file():
        # Worktree support: .git file points to real gitdir
        content = git_dir.read_text(encoding="utf-8", errors="ignore").strip()
        if content.startswith("gitdir:"):
            raw_target = content.split("gitdir:", 1)[1].strip()
            git_dir = (repo_dir / raw_target).resolve()
    exclude_file = git_dir / "info" / "exclude"
    if git_dir.is_dir():
        exclude_file.parent.mkdir(parents=True, exist_ok=True)
        existing = exclude_file.read_text(encoding="utf-8", errors="ignore") if exclude_file.exists() else ""
        if ".feynman/" not in existing.splitlines():
            prefix = "" if (not existing or existing.endswith("\n")) else "\n"
            exclude_file.write_text(existing + f"{prefix}.feynman/\n", encoding="utf-8")


def detect_project_compile_cmd(repo_dir: Path) -> str:
    """Auto-detect a fast deterministic compile/analyze gate for Android or Flutter repos."""
    if (repo_dir / "pubspec.yaml").exists():
        return "flutter analyze --no-fatal-infos"
    if (repo_dir / "gradlew").exists():
        return "./gradlew compileDebugKotlin --console=plain -q"
    return ""


class TaskTray:
    """Represents a single task's shared artifact tray under <repo>/.feynman/tasks/<task_id>/."""

    def __init__(self, repo_dir: Path, task_id: str):
        self.repo_dir = repo_dir.resolve()
        self.task_id = task_id
        self.root = self.repo_dir / ".feynman" / "tasks" / task_id
        self.rules_dir = self.root / "00-rules"
        self.rules_mirror_path = self.rules_dir / "anti-defensive-mobile-rules.md"
        self.task_json_path = self.root / "task.json"
        self.spec_path = self.root / "01-spec.md"
        self.coder_log_path = self.root / "02-coder-log.md"
        self.verify_dir = self.root / "03-verification"
        self.happy_dir = self.verify_dir / "happy-path"
        self.chaos_dir = self.verify_dir / "chaos-evidence"
        self.chaos_plan_path = self.verify_dir / "chaos-scenarios.json"
        self.chaos_report_path = self.verify_dir / "chaos-report.json"
        self.bug_ledger_path = self.verify_dir / "bug-fix-ledger.md"
        self.reviews_dir = self.root / "04-reviews"
        self.delivery_path = self.root / "05-delivery-brief.md"

    @classmethod
    def create(
        cls,
        repo_dir: Path,
        slug: str,
        title: str,
        source_url: str = "",
        coder: str = "codex",
        reviewers: Optional[List[str]] = None,
        arbiter: str = "codex",
        max_review_rounds: int = 3,
        package_name: str = "",
        entry_activity: str = "",
        compile_cmd: Optional[str] = None,
    ) -> "TaskTray":
        repo_dir = repo_dir.resolve()
        date_prefix = dt.datetime.now().strftime("%Y%m%d")
        task_id = f"{date_prefix}-{slugify(slug or title)}"
        tray = cls(repo_dir, task_id)
        ensure_git_exclude(repo_dir)

        for d in (tray.root, tray.rules_dir, tray.verify_dir, tray.happy_dir, tray.chaos_dir, tray.reviews_dir):
            d.mkdir(parents=True, exist_ok=True)
        tray.sync_in_repo_fixtures()

        if not tray.spec_path.exists():
            template = (FIXTURES_DIR / "spec-template.md").read_text(encoding="utf-8")
            rendered = (
                template.replace("{{TITLE}}", title)
                .replace("{{TASK_ID}}", task_id)
                .replace("{{SOURCE_URL}}", source_url or "N/A")
            )
            tray.spec_path.write_text(rendered, encoding="utf-8")

        if not tray.bug_ledger_path.exists():
            tray.bug_ledger_path.write_text(
                f"# 真机/模拟器与破坏者验证问题台账 ({task_id})\n\n"
                "| 时间 | 来源阶段 | 场景 / 扰动项 | 现象与日志证据 | 修复动作 | 复测状态 |\n"
                "| :--- | :--- | :--- | :--- | :--- | :--- |\n",
                encoding="utf-8",
            )

        meta: Dict[str, Any] = {
            "task_id": task_id,
            "title": title,
            "source_url": source_url,
            "repo_dir": str(repo_dir),
            "created_at": now_iso(),
            "updated_at": now_iso(),
            "coder": coder,
            "reviewers": reviewers or ["antigravity", "claude", "opencode", "codex"],
            "arbiter": arbiter,
            "max_review_rounds": max_review_rounds,
            "current_stage": "A_SPEC",
            "current_review_round": 0,
            "package_name": package_name,
            "entry_activity": entry_activity,
            "compile_cmd": compile_cmd if compile_cmd is not None else detect_project_compile_cmd(repo_dir),
            "base_head": tray._git_head(),
            "history": [
                {"time": now_iso(), "event": "TASK_INITIALIZED", "detail": f"coder={coder}"}
            ],
        }
        tray.save_meta(meta)

        latest_link = repo_dir / ".feynman" / "LATEST_TASK"
        latest_link.write_text(task_id, encoding="utf-8")
        return tray

    @classmethod
    def load(cls, repo_dir: Path, task_id: Optional[str] = None) -> "TaskTray":
        repo_dir = repo_dir.resolve()
        if not task_id:
            latest_file = repo_dir / ".feynman" / "LATEST_TASK"
            if not latest_file.exists():
                raise FileNotFoundError(f"No active Feynman task found in {repo_dir}/.feynman/")
            task_id = latest_file.read_text(encoding="utf-8").strip()
        tray = cls(repo_dir, task_id)
        if not tray.task_json_path.exists():
            raise FileNotFoundError(f"Task metadata not found: {tray.task_json_path}")
        return tray

    def load_meta(self) -> Dict[str, Any]:
        return json.loads(self.task_json_path.read_text(encoding="utf-8"))

    def save_meta(self, meta: Dict[str, Any]) -> None:
        meta["updated_at"] = now_iso()
        self.task_json_path.write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def record_event(self, event: str, detail: str = "", stage: Optional[str] = None) -> None:
        meta = self.load_meta()
        if stage:
            meta["current_stage"] = stage
        meta.setdefault("history", []).append(
            {"time": now_iso(), "event": event, "detail": detail}
        )
        self.save_meta(meta)

    def round_dir(self, round_num: int) -> Path:
        d = self.reviews_dir / f"round-{round_num}"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def load_anti_defensive_rules(self) -> str:
        return (FIXTURES_DIR / "anti-defensive-mobile-rules.md").read_text(encoding="utf-8")

    def sync_in_repo_fixtures(self) -> Path:
        """Mirror anti-defensive rules inside <repo>/.feynman/ so sandboxed CLIs can Read it as an in-repo path."""
        self.rules_dir.mkdir(parents=True, exist_ok=True)
        rules_text = self.load_anti_defensive_rules()
        self.rules_mirror_path.write_text(rules_text, encoding="utf-8")
        return self.rules_mirror_path

    def rel_to_repo(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self.repo_dir).as_posix()
        except ValueError:
            return str(path)

    def load_spec(self) -> str:
        return self.spec_path.read_text(encoding="utf-8") if self.spec_path.exists() else ""

    def _git_head(self) -> str:
        try:
            res = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=self.repo_dir,
                capture_output=True,
                text=True,
                timeout=5,
            )
            return res.stdout.strip() if res.returncode == 0 else ""
        except Exception:
            return ""

    def collect_git_diff(self, base_ref: Optional[str] = None, max_chars: int = 120_000) -> str:
        """Collect tracked + staged + untracked source changes while excluding .feynman/ and build outputs."""
        git_check = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
        )
        if git_check.returncode != 0:
            return "(Not a git repository; inspect workspace files directly.)"

        meta = self.load_meta()
        ref = base_ref or meta.get("base_head") or "HEAD"

        diff_cmd = ["git", "diff", ref, "--", "."]
        for prefix in IGNORE_DIFF_PREFIXES:
            diff_cmd.append(f":(exclude){prefix.rstrip('/')}")
        res = subprocess.run(diff_cmd, cwd=self.repo_dir, capture_output=True, text=True)
        diff_parts: List[str] = []
        if res.stdout.strip():
            diff_parts.append(res.stdout)

        # Also include untracked source files so brand-new Kotlin/Dart files are never missed by reviewers!
        untracked = subprocess.run(
            ["git", "ls-files", "--others", "--exclude-standard"],
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
        )
        for rel_path in untracked.stdout.splitlines():
            rel_path = rel_path.strip()
            if not rel_path or any(rel_path.startswith(p) for p in IGNORE_DIFF_PREFIXES):
                continue
            full = self.repo_dir / rel_path
            if full.is_file() and full.stat().st_size < 100_000:
                try:
                    body = full.read_text(encoding="utf-8")
                    numbered = "\n".join(f"+{line}" for line in body.splitlines())
                    diff_parts.append(
                        f"diff --git a/{rel_path} b/{rel_path}\n"
                        f"new file mode 100644\n--- /dev/null\n+++ b/{rel_path}\n{numbered}\n"
                    )
                except UnicodeDecodeError:
                    diff_parts.append(f"[Binary untracked file: {rel_path}]\n")

        combined = "\n".join(diff_parts).strip()
        if not combined:
            # Fallback: if working tree is clean because commits were made after base_head
            log_diff = subprocess.run(
                ["git", "show", "--stat", "--patch", "HEAD"],
                cwd=self.repo_dir,
                capture_output=True,
                text=True,
            )
            combined = log_diff.stdout.strip() or "(No diff detected)"

        if len(combined) > max_chars:
            return combined[:max_chars] + f"\n\n... [TRUNCATED diff at {max_chars} chars] ..."
        return combined

    def describe_change_pointer(self, base_ref: Optional[str] = None) -> Dict[str, Any]:
        """Build a lightweight commit/file pointer manifest so reviewers explore code autonomously instead of receiving giant inline diffs."""
        meta = self.load_meta()
        current_head = self._git_head() or "HEAD"
        configured_base = (base_ref or meta.get("base_head") or "").strip()

        subj_proc = subprocess.run(
            ["git", "log", "-1", "--pretty=%s", "HEAD"],
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
        )
        head_subject = subj_proc.stdout.strip() if subj_proc.returncode == 0 else ""

        # Check untracked source files (excluding .feynman/, build/, etc.)
        untracked_proc = subprocess.run(
            ["git", "ls-files", "--others", "--exclude-standard"],
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
        )
        untracked_files = [
            p.strip()
            for p in untracked_proc.stdout.splitlines()
            if p.strip() and not any(p.strip().startswith(pref) for pref in IGNORE_DIFF_PREFIXES)
        ]

        # Check whether working tree has unstaged/staged tracked modifications vs HEAD
        wt_cmd = ["git", "status", "--porcelain", "--untracked-files=no"]
        wt_proc = subprocess.run(wt_cmd, cwd=self.repo_dir, capture_output=True, text=True)
        dirty_tracked_lines = [
            ln
            for ln in wt_proc.stdout.splitlines()
            if ln.strip()
            and not any(ln[3:].strip().startswith(pref) for pref in IGNORE_DIFF_PREFIXES)
        ]
        has_working_tree_changes = bool(dirty_tracked_lines or untracked_files)

        effective_base = configured_base or "HEAD"
        if not has_working_tree_changes and effective_base == current_head:
            # Fallback if task was initialized after commit: compare parent commit HEAD~1..HEAD
            parent_proc = subprocess.run(
                ["git", "rev-parse", "HEAD~1"],
                cwd=self.repo_dir,
                capture_output=True,
                text=True,
            )
            if parent_proc.returncode == 0 and parent_proc.stdout.strip():
                effective_base = parent_proc.stdout.strip()

        exclude_args = [f":(exclude){pref.rstrip('/')}" for pref in IGNORE_DIFF_PREFIXES]
        if not has_working_tree_changes and effective_base != current_head:
            mode = "committed"
            range_spec = f"{effective_base}..{current_head}"
            stat_cmd = ["git", "diff", "--stat", range_spec, "--", "."] + exclude_args
            ns_cmd = ["git", "diff", "--name-status", range_spec, "--", "."] + exclude_args
            inspect_cmds = [
                f"git log --oneline {range_spec}",
                f"git show --stat {current_head}",
                f"git diff {range_spec} -- <file_path>",
            ]
        else:
            mode = "working_tree"
            stat_cmd = ["git", "diff", "--stat", effective_base, "--", "."] + exclude_args
            ns_cmd = ["git", "diff", "--name-status", effective_base, "--", "."] + exclude_args
            inspect_cmds = [
                f"git status --short",
                f"git diff {effective_base} -- <file_path>",
            ]
            if untracked_files:
                inspect_cmds.append("# 新增未跟踪文件请直接用 Read 工具读取完整源码")

        stat_proc = subprocess.run(stat_cmd, cwd=self.repo_dir, capture_output=True, text=True)
        ns_proc = subprocess.run(ns_cmd, cwd=self.repo_dir, capture_output=True, text=True)

        changed_files: List[Dict[str, str]] = []
        seen_paths = set()
        for line in ns_proc.stdout.splitlines():
            parts = line.strip().split("\t")
            if len(parts) >= 2:
                status_code = parts[0]
                rel_p = parts[-1]
                changed_files.append({"status": status_code, "path": rel_p})
                seen_paths.add(rel_p)
        for rel_p in untracked_files:
            if rel_p not in seen_paths:
                changed_files.append({"status": "UNTRACKED_NEW", "path": rel_p})
                seen_paths.add(rel_p)

        return {
            "mode": mode,
            "base_ref": effective_base,
            "head_commit": current_head,
            "head_subject": head_subject,
            "has_working_tree_changes": has_working_tree_changes,
            "changed_files": changed_files,
            "untracked_files": untracked_files,
            "diffstat": stat_proc.stdout.strip() or "(no tracked diffstat)",
            "git_inspect_commands": inspect_cmds,
        }

    def run_compile_gate(self, timeout: int = 300) -> Dict[str, Any]:
        """Run deterministic compile/static-analysis gate if configured."""
        meta = self.load_meta()
        cmd = (meta.get("compile_cmd") or "").strip()
        if not cmd:
            return {"skipped": True, "ok": True, "command": "", "output": "No compile_cmd configured."}
        env = build_augmented_env()
        try:
            proc = subprocess.run(
                cmd,
                shell=True,
                cwd=self.repo_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            out = (proc.stdout + "\n" + proc.stderr).strip()
            return {
                "skipped": False,
                "ok": proc.returncode == 0,
                "returncode": proc.returncode,
                "command": cmd,
                "output": out[-8000:],
            }
        except subprocess.TimeoutExpired:
            return {
                "skipped": False,
                "ok": False,
                "returncode": -1,
                "command": cmd,
                "output": f"Compile gate timed out after {timeout}s",
            }


def build_augmented_env() -> Dict[str, str]:
    """Ensure Android SDK, Flutter, Homebrew, and local agent CLIs are always on PATH."""
    env = os.environ.copy()
    home = Path.home()
    extra_paths = [
        "/opt/homebrew/bin",
        "/usr/local/bin",
        str(home / ".local" / "bin"),
        str(home / "Library" / "Android" / "sdk" / "platform-tools"),
        str(home / "Library" / "Android" / "sdk" / "emulator"),
        str(home / "flutter" / "bin"),
    ]
    nvm_dir = home / ".nvm" / "versions" / "node"
    if nvm_dir.is_dir():
        versions = sorted(nvm_dir.iterdir(), reverse=True)
        for v in versions[:1]:
            extra_paths.append(str(v / "bin"))

    current = env.get("PATH", "").split(os.pathsep)
    merged: List[str] = []
    for p in extra_paths + current:
        if p and p not in merged:
            merged.append(p)
    env["PATH"] = os.pathsep.join(merged)
    return env
