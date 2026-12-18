"""Stage C — Android (adb) & Flutter Saboteur Perturbation Harness + Runtime Log/APM Gauge."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .adapters import AgentResult, run_codex
from .task_bus import SCHEMAS_DIR, TaskTray, build_augmented_env, now_iso

DEFAULT_LOG_RED_FLAGS = [
    r"FATAL EXCEPTION",
    r"AndroidRuntime:\s+FATAL",
    r"ANR in ",
    r"FlutterError",
    r"RenderFlex overflowed",
    r"setState\(\) called after dispose\(\)",
    r"Unhandled Exception:",
    r"StrictMode policy violation",
]

SAFE_ADB_SHELL_PREFIXES = (
    "input ",
    "sleep ",
    "am start",
    "am force-stop",
    "am kill",
    "cmd connectivity",
    "cmd statusbar",
    "pm revoke",
    "pm grant",
    "wm size",
    "wm density",
    "dumpsys ",
    "settings put system user_rotation",
    "settings put system accelerometer_rotation",
)


def _adb_bin() -> Optional[str]:
    env = build_augmented_env()
    return shutil.which("adb", path=env.get("PATH"))


def _run_adb(args: List[str], serial: Optional[str] = None, timeout: int = 25) -> subprocess.CompletedProcess:
    adb = _adb_bin()
    if not adb:
        raise RuntimeError("adb binary not found on PATH")
    cmd = [adb]
    if serial:
        cmd.extend(["-s", serial])
    cmd.extend(args)
    return subprocess.run(cmd, env=build_augmented_env(), capture_output=True, text=True, timeout=timeout)


def list_connected_devices() -> List[Dict[str, str]]:
    """Return list of online Android devices/emulators from `adb devices -l`."""
    adb = _adb_bin()
    if not adb:
        return []
    res = _run_adb(["devices", "-l"], timeout=10)
    devices: List[Dict[str, str]] = []
    for line in res.stdout.splitlines()[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            devices.append({"serial": parts[0], "info": " ".join(parts[2:])})
    return devices


def capture_screenshot(dest_png: Path, serial: Optional[str] = None) -> bool:
    """Capture device screenshot via `adb exec-out screencap -p`."""
    adb = _adb_bin()
    if not adb:
        return False
    dest_png.parent.mkdir(parents=True, exist_ok=True)
    cmd = [adb] + (["-s", serial] if serial else []) + ["exec-out", "screencap", "-p"]
    try:
        proc = subprocess.run(cmd, env=build_augmented_env(), capture_output=True, timeout=15)
        if proc.returncode == 0 and proc.stdout.startswith(b"\x89PNG"):
            dest_png.write_bytes(proc.stdout)
            return True
    except Exception:
        pass
    return False


def clear_logcat(serial: Optional[str] = None) -> None:
    try:
        _run_adb(["logcat", "-c"], serial=serial, timeout=10)
    except Exception:
        pass


def scan_logcat_gauge(
    extra_red_flags: Optional[List[str]] = None,
    package_name: str = "",
    serial: Optional[str] = None,
) -> Dict[str, Any]:
    """Deterministic Log Gauge: inspect logcat buffer for crashes, FlutterError, overflow, ANRs."""
    res = _run_adb(["logcat", "-d", "-v", "time"], serial=serial, timeout=20)
    raw_log = res.stdout or ""
    patterns = list(DEFAULT_LOG_RED_FLAGS)
    for flag in extra_red_flags or []:
        if flag and flag not in patterns:
            patterns.append(re.escape(flag))

    combined_re = re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE)
    lines = raw_log.splitlines()
    hits: List[str] = []
    for i, line in enumerate(lines):
        if combined_re.search(line):
            # If package_name is specified, keep global Flutter/FATAL errors or lines mentioning package
            context_window = "\n".join(lines[max(0, i - 1) : min(len(lines), i + 12)])
            if not package_name or (
                package_name in context_window
                or "flutter" in context_window.lower()
                or "FATAL EXCEPTION" in context_window
            ):
                hits.append(context_window)
                if len(hits) >= 8:
                    break

    return {
        "passed": len(hits) == 0,
        "hit_count": len(hits),
        "excerpts": hits,
        "total_log_lines": len(lines),
    }


def collect_apm_metrics(package_name: str, serial: Optional[str] = None) -> Dict[str, Any]:
    """Collect deterministic frame-jank (`gfxinfo`) and memory (`meminfo`) gauges."""
    if not package_name:
        return {"skipped": True, "reason": "No package_name provided"}
    gfx = _run_adb(["shell", "dumpsys", "gfxinfo", package_name], serial=serial, timeout=15).stdout
    mem = _run_adb(["shell", "dumpsys", "meminfo", package_name], serial=serial, timeout=15).stdout

    total_frames = _extract_int(r"Total frames rendered:\s*(\d+)", gfx)
    janky_frames = _extract_int(r"Janky frames:\s*(\d+)", gfx)
    total_pss_kb = _extract_int(r"TOTAL PSS:\s*(\d+)", mem) or _extract_int(r"TOTAL\s+(\d+)", mem)
    activities = _extract_int(r"Activities:\s*(\d+)", mem)

    jank_ratio = round((janky_frames / total_frames) * 100.0, 2) if (total_frames and janky_frames is not None) else 0.0
    return {
        "skipped": False,
        "package_name": package_name,
        "total_frames": total_frames,
        "janky_frames": janky_frames,
        "jank_percent": jank_ratio,
        "total_pss_kb": total_pss_kb,
        "activities_count": activities,
    }


def _extract_int(pattern: str, text: str) -> Optional[int]:
    m = re.search(pattern, text)
    return int(m.group(1)) if m else None


def generate_chaos_plan(tray: TaskTray) -> AgentResult:
    """Ask Saboteur Agent (Codex read-only + strict schema) to design targeted mobile failure attacks."""
    meta = tray.load_meta()
    spec_md = tray.load_spec()
    diff_text = tray.collect_git_diff(max_chars=70_000)
    pkg = meta.get("package_name") or "<target_package>"
    act = meta.get("entry_activity") or "<entry_activity_or_route>"

    prompt = f"""你是 `feynman_stack` 工位 C 的【移动端破坏者（Mobile Saboteur & Chaos Engineer）】。
你的目标不是证明这段 Android (Java/Kotlin) / Flutter (Dart) 代码“没写错”，而是**扮演挑剔的破坏者，设计 3～5 个最具杀伤力的扰动场景，逼它在沙箱/真机上暴露状态撕裂、崩溃、防抖击穿、回滚失败或布局溢出**！

目标包名: `{pkg}`
目标入口: `{act}`

可用的扰动原语 (`primitive`) 及 `primitive_args_json` (JSON 字符串格式) 参数约定：
1. `lifecycle_kill_and_restore`: `{{"package": "{pkg}", "activity": "{act}", "use_dont_keep_activities": true}}` — 测试异步切后台、不保留活动重建、进程被杀恢复后的状态撕裂。
2. `rotation_storm`: `{{"cycles": 2}}` — 快速横竖屏配置变更，测试重建与 Flutter/ViewModel 状态保持。
3. `rapid_tap_burst`: `{{"x": 540, "y": 1600, "count": 4}}` — 关键按钮无间隔连点，击穿缺失的防抖/并发锁。
4. `rapid_back_after_tap`: `{{"x": 540, "y": 1600, "delay_ms": 180}}` — 触发异步操作后 180ms 极速返回，诱发 `setState() called after dispose()` 或协程泄漏崩溃。
5. `network_airplane_flap`: `{{"offline_sec": 3}}` — 请求中途飞行模式断网再恢复，检验 Loading 卡死、错误态提示与乐观更新回滚。
6. `apm_gfx_mem_audit`: `{{"package": "{pkg}"}}` — 采集 `dumpsys gfxinfo` 掉帧率与 `meminfo` Activity/内存泄漏指标。
7. `custom_adb_sequence`: `{{"commands": ["input text '...'", "input keyevent 4"]}}` — 仅限安全的 `adb shell` 子命令（如极端超长文本注入、特殊按键序列）。

---
### 任务公差图纸 (01-spec.md)
{spec_md}

---
### 当前代码变更 (git diff)
```diff
{diff_text}
```

请严格按 JSON Schema 输出针对性最强的 3～5 个破坏者测试场景。
"""
    schema_path = SCHEMAS_DIR / "chaos-plan.schema.json"
    res = run_codex(
        tray.repo_dir,
        prompt,
        mode="read-only",
        schema_path=schema_path,
        output_file=tray.chaos_plan_path,
        timeout=420,
        model=meta.get("codex_model", "gpt-6.3-astra"),
        reasoning_effort=meta.get("codex_review_effort", "high"),
    )
    tray.record_event(
        "STAGE_C_CHAOS_PLAN_GENERATED",
        f"ok={res.ok} duration={res.duration_sec}s",
        stage="C_VERIFY",
    )
    return res


def _run_primitive(
    primitive: str,
    args: Dict[str, Any],
    default_pkg: str,
    default_act: str,
    serial: Optional[str],
) -> Tuple[bool, str]:
    """Execute a single perturbation primitive with strict try/finally device state restoration."""
    pkg = args.get("package") or default_pkg
    act = args.get("activity") or default_act

    if primitive == "lifecycle_kill_and_restore":
        use_dka = bool(args.get("use_dont_keep_activities", False))
        try:
            if use_dka:
                _run_adb(["shell", "settings", "put", "global", "always_finish_activities", "1"], serial=serial)
            _run_adb(["shell", "input", "keyevent", "KEYCODE_HOME"], serial=serial)
            time.sleep(0.8)
            if pkg and pkg != "<target_package>":
                _run_adb(["shell", "am", "kill", pkg], serial=serial)
                time.sleep(0.6)
                if act and act != "<entry_activity_or_route>":
                    start_res = _run_adb(["shell", "am", "start", "-n", f"{pkg}/{act}"], serial=serial)
                    if start_res.returncode != 0 or "Exception" in (start_res.stderr + start_res.stdout):
                        _run_adb(
                            ["shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"],
                            serial=serial,
                        )
                else:
                    _run_adb(
                        ["shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"],
                        serial=serial,
                    )
                time.sleep(1.5)
            return True, f"Executed lifecycle background/kill/restore (dont_keep_activities={use_dka})"
        finally:
            if use_dka:
                _run_adb(["shell", "settings", "put", "global", "always_finish_activities", "0"], serial=serial)

    if primitive == "rotation_storm":
        cycles = min(max(int(args.get("cycles", 1)), 1), 4)
        try:
            _run_adb(["shell", "settings", "put", "system", "accelerometer_rotation", "0"], serial=serial)
            for _ in range(cycles):
                _run_adb(["shell", "settings", "put", "system", "user_rotation", "1"], serial=serial)
                time.sleep(0.7)
                _run_adb(["shell", "settings", "put", "system", "user_rotation", "0"], serial=serial)
                time.sleep(0.7)
            return True, f"Executed {cycles} portrait<->landscape rotation cycle(s)"
        finally:
            _run_adb(["shell", "settings", "put", "system", "user_rotation", "0"], serial=serial)

    if primitive == "rapid_tap_burst":
        x, y = int(args.get("x", 540)), int(args.get("y", 1200))
        count = min(max(int(args.get("count", 3)), 2), 8)
        chained = " && ".join([f"input tap {x} {y}"] * count)
        _run_adb(["shell", chained], serial=serial)
        time.sleep(1.0)
        return True, f"Fired {count} rapid taps at ({x}, {y})"

    if primitive == "rapid_back_after_tap":
        x, y = int(args.get("x", 540)), int(args.get("y", 1200))
        delay_sec = max(int(args.get("delay_ms", 180)), 50) / 1000.0
        _run_adb(["shell", "input", "tap", str(x), str(y)], serial=serial)
        time.sleep(delay_sec)
        _run_adb(["shell", "input", "keyevent", "KEYCODE_BACK"], serial=serial)
        time.sleep(1.0)
        return True, f"Tapped ({x}, {y}) then pressed BACK after {int(delay_sec*1000)}ms"

    if primitive == "network_airplane_flap":
        offline_sec = min(max(int(args.get("offline_sec", 3)), 1), 10)
        try:
            _run_adb(["shell", "cmd", "connectivity", "airplane-mode", "enable"], serial=serial)
            time.sleep(offline_sec)
        finally:
            _run_adb(["shell", "cmd", "connectivity", "airplane-mode", "disable"], serial=serial)
            time.sleep(1.5)
        return True, f"Toggled airplane mode offline for {offline_sec}s and restored"

    if primitive == "apm_gfx_mem_audit":
        metrics = collect_apm_metrics(pkg, serial=serial)
        return True, f"APM snapshot: {json.dumps(metrics, ensure_ascii=False)}"

    if primitive == "custom_adb_sequence":
        commands = args.get("commands") or []
        executed: List[str] = []
        for raw_cmd in commands[:8]:
            cmd_str = str(raw_cmd).strip()
            if not any(cmd_str.startswith(prefix) for prefix in SAFE_ADB_SHELL_PREFIXES):
                return False, f"Blocked unsafe custom adb shell command: {cmd_str}"
            _run_adb(["shell", cmd_str], serial=serial)
            executed.append(cmd_str)
            time.sleep(0.4)
        return True, f"Executed custom adb sequence: {executed}"

    return False, f"Unsupported primitive: {primitive}"


def execute_chaos_plan(
    tray: TaskTray,
    serial: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Execute `chaos-scenarios.json` on a connected Android device/emulator & evaluate Log/APM gauges."""
    if not tray.chaos_plan_path.exists():
        raise FileNotFoundError(f"Chaos plan not found at {tray.chaos_plan_path}; run chaos-plan first.")

    plan = json.loads(tray.chaos_plan_path.read_text(encoding="utf-8"))
    meta = tray.load_meta()
    default_pkg = meta.get("package_name") or ""
    default_act = meta.get("entry_activity") or ""

    devices = list_connected_devices()
    if not dry_run and not devices:
        report = {
            "executed_at": now_iso(),
            "device_connected": False,
            "overall_passed": False,
            "error": "No online Android device or emulator found via `adb devices`. Connect a device or pass --dry-run.",
            "results": [],
        }
        tray.chaos_report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return report

    chosen_serial = serial or (devices[0]["serial"] if devices else "dry-run-device")
    results: List[Dict[str, Any]] = []
    all_passed = True

    for scenario in plan.get("scenarios", []):
        sid = scenario.get("id", "SCENARIO")
        prim = scenario.get("primitive", "")
        try:
            prim_args = json.loads(scenario.get("primitive_args_json") or "{}")
        except json.JSONDecodeError:
            prim_args = {}

        before_png = tray.chaos_dir / f"{sid}_before.png"
        after_png = tray.chaos_dir / f"{sid}_after.png"

        if dry_run:
            results.append(
                {
                    "id": sid,
                    "title": scenario.get("title"),
                    "primitive": prim,
                    "args": prim_args,
                    "dry_run": True,
                    "passed": True,
                    "detail": "Dry-run validated scenario structure.",
                }
            )
            continue

        clear_logcat(serial=chosen_serial)
        capture_screenshot(before_png, serial=chosen_serial)
        exec_ok, detail = _run_primitive(prim, prim_args, default_pkg, default_act, chosen_serial)
        capture_screenshot(after_png, serial=chosen_serial)
        gauge = scan_logcat_gauge(
            extra_red_flags=scenario.get("log_red_flags"),
            package_name=default_pkg if default_pkg != "<target_package>" else "",
            serial=chosen_serial,
        )

        passed = exec_ok and gauge["passed"]
        if not passed:
            all_passed = False
            _append_bug_ledger(tray, sid, scenario.get("title", ""), detail, gauge)

        results.append(
            {
                "id": sid,
                "category": scenario.get("category"),
                "title": scenario.get("title"),
                "primitive": prim,
                "passed": passed,
                "execution_detail": detail,
                "before_screenshot": str(before_png) if before_png.exists() else "",
                "after_screenshot": str(after_png) if after_png.exists() else "",
                "log_gauge": gauge,
            }
        )

    apm_summary = (
        collect_apm_metrics(default_pkg, serial=chosen_serial)
        if (not dry_run and default_pkg and default_pkg != "<target_package>")
        else {"skipped": True}
    )

    report = {
        "executed_at": now_iso(),
        "device_connected": not dry_run,
        "device_serial": chosen_serial,
        "dry_run": dry_run,
        "overall_passed": all_passed,
        "apm_summary": apm_summary,
        "results": results,
    }
    tray.chaos_report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tray.record_event(
        "STAGE_C_CHAOS_EXECUTED",
        f"serial={chosen_serial} dry_run={dry_run} passed={all_passed} count={len(results)}",
        stage="C_VERIFY",
    )
    return report


def _append_bug_ledger(
    tray: TaskTray,
    scenario_id: str,
    title: str,
    detail: str,
    gauge: Dict[str, Any],
) -> None:
    excerpt_first_line = ""
    if gauge.get("excerpts"):
        excerpt_first_line = gauge["excerpts"][0].splitlines()[0][:120].replace("|", "/")
    row = (
        f"| {now_iso()} | Stage C Saboteur | `{scenario_id}` {title} | "
        f"{detail}; Log hits={gauge.get('hit_count', 0)} (`{excerpt_first_line}`) | 待修复 | ❌ FAILED |\n"
    )
    with tray.bug_ledger_path.open("a", encoding="utf-8") as f:
        f.write(row)
