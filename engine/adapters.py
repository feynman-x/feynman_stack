"""Pluggable Agent Adapters for Stage B (Coder) and Stage D (Reviewers & Arbiter).

Supported engines on local workstation:
- codex       : /opt/homebrew/bin/codex exec (Default Coder & Arbiter, supports --output-schema)
- claude      : ~/.local/bin/claude -p (Configured with GLM model; Reviewer & swappable Coder)
- opencode    : /opt/homebrew/bin/opencode run (Reviewer & swappable Coder)
- antigravity : Host Agent bridge via shared .feynman tray JSON files
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from .task_bus import TaskTray, build_augmented_env


@dataclass
class AgentResult:
    ok: bool
    agent_id: str
    raw_text: str
    parsed_json: Optional[Dict[str, Any]]
    duration_sec: float
    error: str = ""
    command_summary: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def extract_json_object(
    text: str,
    required_keys: Optional[List[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Tolerantly extract the final matching JSON object from CLI stdout (handles tool logs, fences & <think> blocks)."""
    if not text or not text.strip():
        return None
    stripped = text.strip()

    # Strip <think>...</think> blocks emitted by reasoning models (e.g., GLM / DeepSeek / Qwen)
    stripped = re.sub(r"<think>.*?</think>", "", stripped, flags=re.DOTALL).strip()

    def _matches(candidate_obj: Any) -> bool:
        if not isinstance(candidate_obj, dict):
            return False
        if required_keys and not all(k in candidate_obj for k in required_keys):
            return False
        return True

    # 1. Direct parse
    try:
        obj = json.loads(stripped)
        if isinstance(obj, dict):
            # Handle Claude Code --output-format json wrapper if used
            if "result" in obj and isinstance(obj["result"], str) and "reviewer_id" not in obj:
                inner = extract_json_object(obj["result"], required_keys=required_keys)
                if inner:
                    return inner
            if _matches(obj):
                return obj
    except json.JSONDecodeError:
        pass

    # 2. Fenced ```json ... ``` blocks (take last valid matching block)
    fenced_matches = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", stripped, flags=re.DOTALL)
    for candidate in reversed(fenced_matches):
        try:
            obj = json.loads(candidate)
            if _matches(obj):
                return obj
        except json.JSONDecodeError:
            continue

    # 3. Top-level balanced brace scan across stdout (return LAST matching object so earlier tool-log JSON is ignored)
    decoder = json.JSONDecoder()
    candidates: List[Dict[str, Any]] = []
    idx = 0
    n = len(stripped)
    while idx < n:
        if stripped[idx] == "{":
            try:
                obj, end_offset = decoder.raw_decode(stripped[idx:])
                if _matches(obj):
                    candidates.append(obj)
                idx += max(1, end_offset)
                continue
            except json.JSONDecodeError:
                pass
        idx += 1
    return candidates[-1] if candidates else None


def _resolve_worktree_main_git_dir(repo_dir: Path) -> Optional[Path]:
    """If repo_dir is a git worktree, return the parent main .git directory so sandboxed CLIs can run git diff/show."""
    dot_git = repo_dir / ".git"
    if dot_git.is_file():
        txt = dot_git.read_text(encoding="utf-8", errors="ignore").strip()
        if txt.startswith("gitdir:"):
            gitdir_path = (repo_dir / txt.split("gitdir:", 1)[1].strip()).resolve()
            main_git_dir = gitdir_path.parent.parent if gitdir_path.parent.name == "worktrees" else gitdir_path
            if main_git_dir.exists():
                return main_git_dir
    return None


def _coerce_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, bytes):
        return val.decode("utf-8", errors="replace")
    return str(val)


def _resolve_bin(name: str) -> Optional[str]:
    env = build_augmented_env()
    return shutil.which(name, path=env.get("PATH"))


def run_codex(
    repo_dir: Path,
    prompt: str,
    mode: str = "read-only",
    schema_path: Optional[Path] = None,
    output_file: Optional[Path] = None,
    images: Optional[List[Path]] = None,
    timeout: int = 600,
    model: Optional[str] = "gpt-6.3-astra",
    reasoning_effort: Optional[str] = None,
    required_keys: Optional[List[str]] = None,
) -> AgentResult:
    """Invoke `codex exec` non-interactively via stdin."""
    t0 = time.monotonic()
    bin_path = _resolve_bin("codex")
    if not bin_path:
        return AgentResult(False, "codex", "", None, 0.0, "codex CLI not found on PATH")

    env = build_augmented_env()
    with tempfile.NamedTemporaryFile(prefix="feynman_codex_", suffix=".out", delete=False) as tmp:
        last_msg_path = Path(tmp.name)

    cmd: List[str] = [
        bin_path,
        "exec",
        "-C",
        str(repo_dir),
        "--skip-git-repo-check",
        "--ephemeral",
        "--color",
        "never",
        "-o",
        str(last_msg_path),
    ]
    main_git_dir = _resolve_worktree_main_git_dir(repo_dir)
    if mode == "workspace-write":
        cmd.append("--approve-for-me")
        if main_git_dir:
            cmd.extend(["--add-dir", str(main_git_dir)])
        gradle_home = Path.home() / ".gradle"
        if gradle_home.exists():
            cmd.extend(["--add-dir", str(gradle_home)])
    else:
        cmd.extend(["-s", "read-only"])
        if main_git_dir:
            cmd.extend(["--add-dir", str(main_git_dir)])

    if model:
        cmd.extend(["-m", model])
    if reasoning_effort:
        cmd.extend(["-c", f'model_reasoning_effort="{reasoning_effort}"'])
    if schema_path:
        cmd.extend(["--output-schema", str(schema_path)])
    for img in images or []:
        if img.exists():
            cmd.extend(["-i", str(img)])
    cmd.append("-")  # Read prompt from stdin

    try:
        proc = subprocess.run(
            cmd,
            input=prompt,
            cwd=repo_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        dur = round(time.monotonic() - t0, 2)
        last_msg = (
            last_msg_path.read_text(encoding="utf-8", errors="replace").strip()
            if last_msg_path.exists()
            else ""
        )
        raw = last_msg or proc.stdout.strip()
        if output_file and raw:
            output_file.parent.mkdir(parents=True, exist_ok=True)
            output_file.write_text(raw + "\n", encoding="utf-8")

        parsed = extract_json_object(raw, required_keys=required_keys)
        if proc.returncode != 0 and not raw:
            return AgentResult(
                False,
                "codex",
                proc.stderr.strip(),
                None,
                dur,
                f"codex exited {proc.returncode}: {proc.stderr.strip()[-600:]}",
                " ".join(cmd[:6]),
            )
        return AgentResult(
            ok=(proc.returncode == 0 or bool(raw)),
            agent_id="codex",
            raw_text=raw,
            parsed_json=parsed,
            duration_sec=dur,
            error="" if proc.returncode == 0 else proc.stderr.strip()[-500:],
            command_summary=f"codex exec [{model or 'default'}:{reasoning_effort or 'config'}] ({mode})",
        )
    except subprocess.TimeoutExpired:
        return AgentResult(
            False, "codex", "", None, round(time.monotonic() - t0, 2), f"Timed out after {timeout}s"
        )
    finally:
        last_msg_path.unlink(missing_ok=True)


def run_claude_glm(
    repo_dir: Path,
    prompt: str,
    mode: str = "read-only",
    output_file: Optional[Path] = None,
    timeout: int = 660,
    required_keys: Optional[List[str]] = None,
) -> AgentResult:
    """Invoke `claude -p` (backed by user's GLM model configuration) with autonomous read-only exploration."""
    t0 = time.monotonic()
    bin_path = _resolve_bin("claude")
    if not bin_path:
        return AgentResult(False, "claude", "", None, 0.0, "claude CLI not found on PATH")

    env = build_augmented_env()
    perm_mode = "acceptEdits" if mode == "workspace-write" else "plan"
    cmd: List[str] = [
        bin_path,
        "-p",
        "--no-session-persistence",
        "--permission-mode",
        perm_mode,
        "--permission-prompts",
        "none",
    ]
    main_git_dir = _resolve_worktree_main_git_dir(repo_dir)
    if main_git_dir:
        cmd.extend(["--add-dir", str(main_git_dir)])

    if mode == "read-only":
        # Grant autonomous read-only file & git inspection tools while strictly blocking file mutations.
        cmd.extend(
            [
                "--tools",
                "Read,Grep,Glob,Bash",
                "--allowedTools",
                "Read,Grep,Glob,Bash(git status*),Bash(git diff*),Bash(git show*),Bash(git log*),Bash(git rev-parse*),Bash(git blame*)",
                "--disallowedTools",
                "Edit,Write,NotebookEdit",
            ]
        )

    try:
        proc = subprocess.run(
            cmd,
            input=prompt,
            cwd=repo_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        dur = round(time.monotonic() - t0, 2)
        raw = proc.stdout.strip()
        if output_file and (raw or proc.stderr.strip()):
            output_file.parent.mkdir(parents=True, exist_ok=True)
            persisted = raw if raw else f"[STDERR]\n{proc.stderr.strip()}"
            output_file.write_text(persisted + "\n", encoding="utf-8")

        parsed = extract_json_object(raw, required_keys=required_keys)
        if proc.returncode != 0 and not raw:
            return AgentResult(
                False,
                "claude",
                proc.stderr.strip(),
                None,
                dur,
                f"claude exited {proc.returncode}: {(proc.stderr or proc.stdout).strip()[-600:]}",
                f"claude -p ({perm_mode})",
            )
        return AgentResult(
            ok=(proc.returncode == 0 or bool(raw)),
            agent_id="claude",
            raw_text=raw,
            parsed_json=parsed,
            duration_sec=dur,
            error="" if proc.returncode == 0 else proc.stderr.strip()[-500:],
            command_summary=f"claude -p [GLM] ({perm_mode})",
        )
    except subprocess.TimeoutExpired as exc:
        if output_file and (exc.stdout or exc.stderr):
            output_file.parent.mkdir(parents=True, exist_ok=True)
            partial = (_coerce_str(exc.stdout) + "\n[TIMEOUT STDERR]\n" + _coerce_str(exc.stderr)).strip()
            output_file.write_text(partial + "\n", encoding="utf-8")
        return AgentResult(
            False, "claude", "", None, round(time.monotonic() - t0, 2), f"Timed out after {timeout}s"
        )


def run_opencode(
    repo_dir: Path,
    prompt: str,
    mode: str = "read-only",
    output_file: Optional[Path] = None,
    timeout: int = 660,
    required_keys: Optional[List[str]] = None,
) -> AgentResult:
    """Invoke `opencode run` non-interactively (uses native read-only `--agent plan` in review mode)."""
    t0 = time.monotonic()
    bin_path = _resolve_bin("opencode")
    if not bin_path:
        return AgentResult(False, "opencode", "", None, 0.0, "opencode CLI not found on PATH")

    env = build_augmented_env()
    prompt_file: Optional[Path] = None

    cmd: List[str] = [
        bin_path,
        "run",
        "--dir",
        str(repo_dir),
    ]
    if mode == "read-only":
        cmd.extend(["--agent", "plan"])
    elif mode == "workspace-write":
        cmd.append("--auto")

    # Lightweight pointer briefs (<= 16KB) are passed directly as message positionals to save an attachment Read turn.
    if len(prompt) <= 16_000:
        cmd.append(prompt)
    else:
        tmp_dir = repo_dir / ".feynman" / "tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=str(tmp_dir),
            prefix="opencode_prompt_",
            suffix=".md",
            mode="w",
            encoding="utf-8",
            delete=False,
        ) as tmp:
            tmp.write(prompt)
            prompt_file = Path(tmp.name)
        short_instruction = (
            "Read the attached prompt file completely and follow every instruction strictly. "
            + (
                "Do NOT modify any files; output ONLY the requested JSON object."
                if mode == "read-only"
                else "Apply the requested code modifications cleanly and summarize your changes."
            )
        )
        cmd.append(short_instruction)
        cmd.extend(["-f", str(prompt_file)])

    try:
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            cwd=repo_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        dur = round(time.monotonic() - t0, 2)
        # Strip ANSI escape sequences if opencode emits formatted output
        ansi_re = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
        raw = ansi_re.sub("", proc.stdout).strip()
        if output_file and (raw or proc.stderr.strip()):
            output_file.parent.mkdir(parents=True, exist_ok=True)
            persisted = raw if raw else f"[STDERR]\n{proc.stderr.strip()}"
            output_file.write_text(persisted + "\n", encoding="utf-8")

        parsed = extract_json_object(raw, required_keys=required_keys)
        if proc.returncode != 0 and not raw:
            return AgentResult(
                False,
                "opencode",
                proc.stderr.strip(),
                None,
                dur,
                f"opencode exited {proc.returncode}: {(proc.stderr or proc.stdout).strip()[-600:]}",
                f"opencode run ({mode})",
            )
        return AgentResult(
            ok=(proc.returncode == 0 or bool(raw)),
            agent_id="opencode",
            raw_text=raw,
            parsed_json=parsed,
            duration_sec=dur,
            error="" if proc.returncode == 0 else proc.stderr.strip()[-500:],
            command_summary=f"opencode run [{'plan' if mode == 'read-only' else mode}]",
        )
    except subprocess.TimeoutExpired as exc:
        if output_file and (exc.stdout or exc.stderr):
            output_file.parent.mkdir(parents=True, exist_ok=True)
            partial = (_coerce_str(exc.stdout) + "\n[TIMEOUT STDERR]\n" + _coerce_str(exc.stderr)).strip()
            output_file.write_text(partial + "\n", encoding="utf-8")
        return AgentResult(
            False, "opencode", "", None, round(time.monotonic() - t0, 2), f"Timed out after {timeout}s"
        )
    finally:
        if prompt_file:
            prompt_file.unlink(missing_ok=True)


def invoke_coder(
    tray: TaskTray,
    coder_id: Optional[str] = None,
    fix_instructions: str = "",
    timeout: int = 1800,
) -> AgentResult:
    """Unified Stage B Pluggable Coder Dispatcher (supports codex / claude / opencode)."""
    meta = tray.load_meta()
    selected = (coder_id or meta.get("coder") or "codex").lower()
    spec_md = tray.load_spec()
    rules_md = tray.load_anti_defensive_rules()

    task_mode_header = (
        "## 本次执行模式：工位 D/C 缺陷定向修复（Surgical Fix Pass）\n"
        f"{fix_instructions}\n"
        if fix_instructions
        else "## 本次执行模式：工位 B 初始编码实现（Initial Implementation）\n"
        "请严格依据下方《任务公差图纸 01-spec.md》完成代码实现与必要的单元/编译自检。\n"
    )

    compile_hint = (
        f"\n完成后请在仓库内运行确定性编译/静态检查命令验证：`{meta['compile_cmd']}`\n"
        if meta.get("compile_cmd")
        else ""
    )

    full_prompt = f"""你是 `feynman_stack` 自动化产线的【工位 B 编码工程师】（当前机头：`{selected}`）。

{task_mode_header}

---
### 强制工装限位器（违反即判定不合格！）
{rules_md}

---
### 任务公差图纸（01-spec.md）
{spec_md}
{compile_hint}
请直接在工作区修改代码，最后输出简洁的改动说明（修改了哪些文件、如何满足意图账本、如何遵守反过度防御规范）。
"""

    log_target = tray.coder_log_path
    inputs_dir = tray.root / "00-inputs"
    design_images = (
        sorted(
            p
            for p in inputs_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
        )[:4]
        if inputs_dir.is_dir()
        else []
    )
    if selected == "codex":
        codex_model = meta.get("codex_model", "gpt-6.3-astra")
        codex_coder_effort = meta.get("codex_coder_effort", "ultra")
        res = run_codex(
            tray.repo_dir,
            full_prompt,
            mode="workspace-write",
            output_file=log_target,
            images=design_images,
            timeout=timeout,
            model=codex_model,
            reasoning_effort=codex_coder_effort,
        )
    elif selected == "claude":
        res = run_claude_glm(
            tray.repo_dir,
            full_prompt,
            mode="workspace-write",
            output_file=log_target,
            timeout=timeout,
        )
    elif selected == "opencode":
        res = run_opencode(
            tray.repo_dir,
            full_prompt,
            mode="workspace-write",
            output_file=log_target,
            timeout=timeout,
        )
    elif selected == "antigravity":
        return AgentResult(
            ok=True,
            agent_id="antigravity",
            raw_text="DELEGATE_TO_HOST_ANTIGRAVITY: Host agent should apply edits directly following fixtures/anti-defensive-mobile-rules.md.",
            parsed_json={"delegated_to_host": True},
            duration_sec=0.0,
            command_summary="antigravity host coder",
        )
    else:
        return AgentResult(False, selected, "", None, 0.0, f"Unknown coder adapter: {selected}")

    tray.record_event(
        "STAGE_B_CODER_RUN",
        f"coder={selected} ok={res.ok} duration={res.duration_sec}s",
        stage="B_CODING",
    )
    return res
