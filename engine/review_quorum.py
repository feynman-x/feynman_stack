"""Stage D — Zero Copy-Paste Multi-Agent Adversarial Review Quorum (<= 3 Rounds) & Arbiter."""

from __future__ import annotations

import concurrent.futures
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from .adapters import AgentResult, invoke_coder, run_claude_glm, run_codex, run_opencode
from .task_bus import SCHEMAS_DIR, TaskTray, now_iso

REVIEWER_ROLES: Dict[str, Dict[str, str]] = {
    "antigravity": {
        "title": "架构品味与反过度防御审查官 (Architecture Taste & Anti-Defensive Judge)",
        "focus": (
            "重点猎杀 Codex 式过度防御冗余代码：非空类型内部的偏执判空、无业务恢复语义的静默 try-catch 吞异常、"
            "协程 CancellationException 误吞、多余的 Wrapper/Helper 抽象、违反项目既有 MVVM/Bloc/Riverpod 分层。"
        ),
    },
    "claude": {
        "title": "业务意图账本对齐与防漂移审查官 (GLM Model · Intent Alignment & Logic Judge)",
        "focus": (
            "逐条对照 01-spec.md 的《意图账本》与《异常态与回滚语义》，核查是否存在漏实现、边界条件被悄悄改松（Intent Drift）、"
            "乐观更新失败未回滚、或误触碰了【修改禁区】。"
        ),
    },
    "opencode": {
        "title": "移动端并发竞态、生命周期与 APM 守护官 (Mobile Lifecycle, Concurrency & APM Judge)",
        "focus": (
            "重点审查 Android Activity/Fragment/ViewModel 与 Flutter State/BuildContext 跨异步生命周期安全、"
            "连点防抖与重复请求竞态、MethodChannel 类型解包边界、主线程阻塞掉帧与内存/Listener/StreamSubscription 泄漏。"
        ),
    },
    "codex": {
        "title": "状态机反例与极端边界深潜审查官 (State Machine Counterexample Judge)",
        "focus": (
            "寻找在极端时序（网络超时、进程被杀重建、空列表/脏输入、并发写状态）下会导致真实崩溃或数据不一致的具体反例；"
            "严禁提出违反《反过度防御工程铁律》的冗余判空或静默 catch 建议。"
        ),
    },
}


REVIEW_REQUIRED_KEYS = ["overall_assessment", "findings"]
ARBITER_REQUIRED_KEYS = ["verdict", "must_fix", "rejected_findings"]


def _format_pointer_section(tray: TaskTray, pointer: Dict[str, Any], round_num: int) -> str:
    """Format the commit IDs, changed file list, and in-repo artifact paths into a compact navigation card."""
    tray.sync_in_repo_fixtures()
    rules_rel = tray.rel_to_repo(tray.rules_mirror_path)
    spec_rel = tray.rel_to_repo(tray.spec_path)
    rdir = tray.round_dir(round_num)
    patch_rel = tray.rel_to_repo(rdir / "diff.patch")

    ref_lines = [
        f"- **强制工装限位器（反过度防御工程铁律，必读！）**: `{rules_rel}`",
        f"- **任务公差图纸与意图账本（必读！）**: `{spec_rel}`",
    ]
    if tray.chaos_report_path.exists():
        ref_lines.append(f"- **Stage C 破坏者扰动报告**: `{tray.rel_to_repo(tray.chaos_report_path)}`")
    if tray.bug_ledger_path.exists():
        ref_lines.append(f"- **Stage C 真机/模拟器验证台账**: `{tray.rel_to_repo(tray.bug_ledger_path)}`")
    live_report = tray.verify_dir / "live-logged-in" / "verification-report.md"
    if live_report.exists():
        ref_lines.append(f"- **Stage C 登录态全链路实测报告**: `{tray.rel_to_repo(live_report)}`")
    if round_num > 1:
        prev_arb = tray.round_dir(round_num - 1) / "arbiter-decision.json"
        if prev_arb.exists():
            ref_lines.append(
                f"- **上一轮（第 {round_num - 1} 轮）首席仲裁官裁决单（核查必改项是否修干净、勿重复提已被驳回的过度防御建议）**: "
                f"`{tray.rel_to_repo(prev_arb)}`"
            )
    ref_lines.append(f"- **本轮完整统一补丁快照（可选按需查阅）**: `{patch_rel}`")

    file_lines = [
        f"  - `[{item['status']}]` `{item['path']}`"
        for item in (pointer.get("changed_files") or [])
    ] or ["  - (无文件变更记录，请运行 git status / git show HEAD 核查)"]

    cmd_lines = [f"  - `{c}`" for c in (pointer.get("git_inspect_commands") or [])]

    mode_desc = (
        f"已提交代码评审（Commit Range: `{pointer['base_ref'][:10]}..{pointer['head_commit'][:10]}`）"
        if pointer.get("mode") == "committed"
        else f"工作区未提交变更评审（基准 Base Commit: `{pointer['base_ref'][:10]}`，当前 HEAD: `{pointer['head_commit'][:10]}`）"
    )

    return f"""### 变更定位导航单（Pointer Manifest · 拒绝盲塞全量 Diff，请自主下钻探索！）
- **评审模式**: {mode_desc}
- **基准 Commit (`base_ref`)**: `{pointer['base_ref']}`
- **当前 HEAD Commit**: `{pointer['head_commit']}` (`{pointer.get('head_subject', '')}`)
- **推荐只读 Git 检视命令**:
{chr(10).join(cmd_lines)}

#### 本次变更文件清单（共 {len(pointer.get('changed_files') or [])} 个文件）
{chr(10).join(file_lines)}

#### 变更统计 (`git diff --stat`)
```text
{pointer.get('diffstat', '')}
```

#### 仓内必读参考文档路径（全部位于当前仓库内，可直接用 `Read` 读取）
{chr(10).join(ref_lines)}"""


def _build_reviewer_prompt(
    reviewer_id: str,
    tray: TaskTray,
    pointer: Dict[str, Any],
    schema_json: str,
    round_num: int,
) -> str:
    role_meta = REVIEWER_ROLES.get(
        reviewer_id,
        {
            "title": f"独立代码评审官 ({reviewer_id})",
            "focus": "审查逻辑正确性、移动端生命周期安全与工程规范。",
        },
    )
    pointer_section = _format_pointer_section(tray, pointer, round_num)
    return f"""你是 `feynman_stack` 工位 D（第 {round_num} 轮对抗评审）的【{role_meta['title']}】，评审代号 `{reviewer_id}`。

### 你的专属对抗职责（正交分工，切勿泛泛而谈）
{role_meta['focus']}

{pointer_section}

### 自主只读探索工作流（像顶尖人类 Tech Lead 一样审代码）
1. 先用 `Read` 阅读上方《反过度防御工程铁律》与《任务公差图纸 01-spec.md》（重点看意图账本、边界语义与修改禁区）。
2. 利用只读工具（`git diff` / `git show`、`Read`、`Grep`、`Glob`）检视本次变更代码，**并主动顺藤摸瓜查阅调用方、被调用方、并发/生命周期宿主或第三方库契约**，验证你怀疑的反例是否真实成立，而不是只盯着局部几行 Diff 臆测。
3. 保持聚焦高效（建议只读工具调用控制在 12 次以内，严禁执行任何编译打包命令，严禁修改任何文件）。

### 绝对禁令与输出契约
1. **反过度防御铁律**：若某变量在 Kotlin/Dart 类型契约中已是非空且不在外部 I/O 边界，**严禁**建议“多加一层判空或 try-catch 更安全”！相反，若发现此类过度防御或静默吞异常代码，应作为 `OVER_DEFENSIVE_CODE` 或 `SILENT_EXCEPTION_SWALLOW` 缺陷揪出来！
2. 每条 finding 必须给出经你查证属实的具体文件、行号范围与触发路径证据；若无实质缺陷，请诚实返回 `"overall_assessment": "APPROVE"` 且 `"findings": []`。
3. 探索完毕后，你的最终回复**必须只输出唯一一个合法的 JSON 对象**（严格符合下方 JSON Schema，确保 `reviewer_id` 为 `"{reviewer_id}"`）：

```json
{schema_json}
```
"""


def deposit_host_review(tray: TaskTray, round_num: int, review_obj: Dict[str, Any], reviewer_id: str = "antigravity") -> Path:
    """Allow Antigravity host agent to deposit its structured review directly into the shared tray."""
    rdir = tray.round_dir(round_num)
    target = rdir / f"{reviewer_id}-review.json"
    target.write_text(json.dumps(review_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def _run_single_cli_reviewer(
    reviewer_id: str,
    tray: TaskTray,
    round_num: int,
    prompt: str,
    timeout: int,
) -> Dict[str, Any]:
    rdir = tray.round_dir(round_num)
    out_json_path = rdir / f"{reviewer_id}-review.json"
    raw_out_path = rdir / f"{reviewer_id}-raw.txt"
    schema_path = SCHEMAS_DIR / "review-report.schema.json"

    if reviewer_id == "antigravity":
        if out_json_path.exists():
            data = json.loads(out_json_path.read_text(encoding="utf-8"))
            return {"reviewer_id": "antigravity", "ok": True, "source": "host_tray", "report": data}
        return {
            "reviewer_id": "antigravity",
            "ok": False,
            "error": f"Host review not yet deposited at {out_json_path}. Deposit via `cli.py deposit-review`.",
        }

    if reviewer_id == "codex":
        meta = tray.load_meta()
        res = run_codex(
            tray.repo_dir,
            prompt,
            mode="read-only",
            schema_path=schema_path,
            output_file=raw_out_path,
            timeout=timeout,
            model=meta.get("codex_model", "gpt-6.3-astra"),
            reasoning_effort=meta.get("codex_review_effort", "high"),
            required_keys=REVIEW_REQUIRED_KEYS,
        )
    elif reviewer_id == "claude":
        res = run_claude_glm(
            tray.repo_dir,
            prompt,
            mode="read-only",
            output_file=raw_out_path,
            timeout=timeout,
            required_keys=REVIEW_REQUIRED_KEYS,
        )
    elif reviewer_id == "opencode":
        res = run_opencode(
            tray.repo_dir,
            prompt,
            mode="read-only",
            output_file=raw_out_path,
            timeout=timeout,
            required_keys=REVIEW_REQUIRED_KEYS,
        )
    else:
        return {"reviewer_id": reviewer_id, "ok": False, "error": f"Unknown reviewer: {reviewer_id}"}

    if res.parsed_json:
        # Normalize reviewer_id field if model left a generic string
        res.parsed_json.setdefault("reviewer_id", reviewer_id)
        out_json_path.write_text(
            json.dumps(res.parsed_json, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return {
            "reviewer_id": reviewer_id,
            "ok": True,
            "duration_sec": res.duration_sec,
            "report": res.parsed_json,
        }

    return {
        "reviewer_id": reviewer_id,
        "ok": False,
        "duration_sec": res.duration_sec,
        "error": res.error or "Failed to parse JSON review output from CLI stdout.",
        "raw_excerpt": res.raw_text[-600:] if res.raw_text else "",
    }


def run_arbiter(
    tray: TaskTray,
    round_num: int,
    collected_reviews: List[Dict[str, Any]],
    pointer: Optional[Dict[str, Any]] = None,
    timeout: int = 420,
) -> Dict[str, Any]:
    """Run Codex Arbiter with read-only workspace access to verify claims, reject over-defensive advice, and decide next step."""
    rdir = tray.round_dir(round_num)
    arbiter_path = rdir / "arbiter-decision.json"
    schema_path = SCHEMAS_DIR / "arbiter-decision.schema.json"

    effective_pointer = pointer or tray.describe_change_pointer()
    pointer_section = _format_pointer_section(tray, effective_pointer, round_num)
    reviews_bundle = json.dumps(collected_reviews, ensure_ascii=False, indent=2)

    prompt = f"""你是 `feynman_stack` 工位 D 的【首席仲裁官（Chief Arbiter）】，当前正在裁决第 {round_num} 轮多方代码评审结果。

### 你的核心仲裁铁律
1. **源码实证核查（拒绝盲信评委）**：请使用只读工具直接阅读《反过度防御工程铁律》、《任务公差图纸 01-spec.md》及争议源码/调用链/基线实现，逐条核实各评委指出的问题是否真实成立！
2. **去重合并**：多个评委指出同一处实质缺陷时，合并为一条 `must_fix`，并在 `source_reviewers` 中列出所有发现者。
3. **反过度防御一票否决（关键！）**：如果某评委建议“在非空内部方法多加一层 null check”、“加个兜底 try-catch 防止崩溃但无明确业务恢复”，你必须依据《反过度防御工程铁律》将其打入 `rejected_findings`，标记 `"rejection_reason_code": "REJECTED_OVER_DEFENSIVE"`！绝不允许代码在多轮 Review 中越改越防御、越改越臃肿！
4. **精准识别过度防御缺陷**：相反，如果评委指出了代码里现有的无脑 `try-catch` 吞异常或偏执冗余判空，这属于真正的工程质量缺陷，必须放入 `must_fix` 要求编码机头清理干净！
5. **人机责权边界**：如果发现评委之间存在重大业务语义分歧、`01-spec.md` 未定义的产品取舍、或高危权限/计费/架构破坏性改动，放入 `human_escalations` 并将 `verdict` 设为 `"ESCALATE_TO_HUMAN"`。
6. 若无任何值得阻塞交付的真问题（`must_fix` 为空且 `human_escalations` 为空），将 `verdict` 设为 `"APPROVED"`；否则设为 `"FIX_REQUIRED"`。

{pointer_section}

---
### 第 {round_num} 轮各异构评委原始报告
```json
{reviews_bundle}
```
"""
    (rdir / "arbiter-prompt.md").write_text(prompt, encoding="utf-8")
    meta = tray.load_meta()
    res = run_codex(
        tray.repo_dir,
        prompt,
        mode="read-only",
        schema_path=schema_path,
        output_file=arbiter_path,
        timeout=timeout,
        model=meta.get("codex_model", "gpt-6.3-astra"),
        reasoning_effort=meta.get("codex_review_effort", "high"),
        required_keys=ARBITER_REQUIRED_KEYS,
    )
    if res.parsed_json:
        arbiter_path.write_text(
            json.dumps(res.parsed_json, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return {"ok": True, "duration_sec": res.duration_sec, "decision": res.parsed_json}

    return {
        "ok": False,
        "duration_sec": res.duration_sec,
        "error": res.error or "Arbiter failed to return structured JSON decision.",
        "raw_excerpt": res.raw_text[-600:],
    }


def execute_review_round(
    tray: TaskTray,
    round_num: Optional[int] = None,
    reviewers_override: Optional[List[str]] = None,
    timeout_per_reviewer: int = 660,
) -> Dict[str, Any]:
    """Run all configured reviewers in parallel for a single round, then run the Codex Arbiter."""
    meta = tray.load_meta()
    rnum = round_num if round_num is not None else (int(meta.get("current_review_round", 0)) + 1)
    roster = reviewers_override or meta.get("reviewers") or ["antigravity", "claude", "opencode", "codex"]

    diff_text = tray.collect_git_diff()
    pointer = tray.describe_change_pointer()
    schema_json = (SCHEMAS_DIR / "review-report.schema.json").read_text(encoding="utf-8")

    # Save diff snapshot & pointer manifest for this round for traceability
    rdir = tray.round_dir(rnum)
    (rdir / "diff.patch").write_text(diff_text + "\n", encoding="utf-8")
    (rdir / "change-pointer.json").write_text(
        json.dumps(pointer, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    prompts = {}
    for rid in roster:
        prompts[rid] = _build_reviewer_prompt(rid, tray, pointer, schema_json, rnum)
        if rid != "antigravity":
            (rdir / f"{rid}-prompt.md").write_text(prompts[rid], encoding="utf-8")

    reviewer_outcomes: List[Dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(roster))) as pool:
        future_map = {
            pool.submit(_run_single_cli_reviewer, rid, tray, rnum, prompts[rid], timeout_per_reviewer): rid
            for rid in roster
        }
        for fut in concurrent.futures.as_completed(future_map):
            reviewer_outcomes.append(fut.result())

    # Preserve configured roster ordering
    order_index = {rid: idx for idx, rid in enumerate(roster)}
    reviewer_outcomes.sort(key=lambda x: order_index.get(x.get("reviewer_id", ""), 99))

    valid_reports = [r["report"] for r in reviewer_outcomes if r.get("ok") and r.get("report")]
    meta["current_review_round"] = rnum
    meta["current_stage"] = f"D_REVIEW_ROUND_{rnum}"
    tray.save_meta(meta)

    if not valid_reports:
        summary = {
            "ok": False,
            "round": rnum,
            "error": "No reviewer succeeded in producing a structured report.",
            "reviewer_outcomes": reviewer_outcomes,
        }
        tray.record_event("STAGE_D_ROUND_FAILED", f"round={rnum} valid=0")
        return summary

    arbiter_res = run_arbiter(tray, rnum, valid_reports, pointer=pointer)
    verdict = (arbiter_res.get("decision") or {}).get("verdict", "ERROR")
    must_fix_count = len((arbiter_res.get("decision") or {}).get("must_fix") or [])
    tray.record_event(
        "STAGE_D_ROUND_COMPLETED",
        f"round={rnum} valid_reviewers={len(valid_reports)}/{len(roster)} verdict={verdict} must_fix={must_fix_count}",
    )

    return {
        "ok": arbiter_res.get("ok", False),
        "round": rnum,
        "valid_reviewer_count": len(valid_reports),
        "total_reviewer_count": len(roster),
        "reviewer_outcomes": reviewer_outcomes,
        "arbiter": arbiter_res,
    }


def format_fix_instructions(decision: Dict[str, Any]) -> str:
    """Turn Arbiter's `must_fix` items into a surgical fix brief for Stage B's pluggable coder."""
    lines = [
        f"第 {decision.get('round')} 轮异构评委团仲裁结果：`FIX_REQUIRED`（共 {len(decision.get('must_fix', []))} 项必改问题）。",
        "请只针对以下 `must_fix` 条目做精准的外科手术式修改，**严禁**重新引入已被驳回的过度防御代码：\n",
    ]
    for item in decision.get("must_fix", []):
        lines.append(
            f"- **[{item.get('id')}] ({item.get('category')}) `{item.get('file')}` ({item.get('line_hint')})**\n"
            f"  - 问题：{item.get('problem')}\n"
            f"  - 修复要求：{item.get('actionable_instruction')}"
        )
    rejected = decision.get("rejected_findings") or []
    if rejected:
        lines.append("\n### 以下评审建议已被仲裁官明确驳回（请勿采纳！）")
        for rej in rejected:
            lines.append(
                f"- ❌ [{rej.get('rejection_reason_code')}] {rej.get('title')} — {rej.get('explanation')}"
            )
    return "\n".join(lines)


def run_automated_review_loop(
    tray: TaskTray,
    max_rounds: Optional[int] = None,
    coder_override: Optional[str] = None,
    reviewers_override: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Run up to `max_rounds` (default 3) of Review -> Arbiter -> Stage B Fix -> Compile Gate."""
    meta = tray.load_meta()
    limit = max_rounds if max_rounds is not None else int(meta.get("max_review_rounds", 3))
    start_round = int(meta.get("current_review_round", 0)) + 1
    rounds_log: List[Dict[str, Any]] = []

    for rnum in range(start_round, limit + 1):
        round_res = execute_review_round(tray, round_num=rnum, reviewers_override=reviewers_override)
        rounds_log.append(round_res)
        if not round_res.get("ok"):
            return {"ok": False, "stopped_reason": "ROUND_EXECUTION_ERROR", "rounds": rounds_log}

        decision = round_res["arbiter"]["decision"]
        verdict = decision.get("verdict")

        if verdict == "APPROVED":
            tray.record_event("STAGE_D_CONVERGED", f"Approved at round {rnum}", stage="E_DELIVERY")
            return {"ok": True, "final_verdict": "APPROVED", "converged_at_round": rnum, "rounds": rounds_log}

        if verdict == "ESCALATE_TO_HUMAN":
            tray.record_event("STAGE_D_HUMAN_ESCALATION", f"Escalated at round {rnum}")
            return {
                "ok": True,
                "final_verdict": "ESCALATE_TO_HUMAN",
                "stopped_at_round": rnum,
                "human_escalations": decision.get("human_escalations", []),
                "rounds": rounds_log,
            }

        # FIX_REQUIRED
        if rnum >= limit:
            tray.record_event(
                "STAGE_D_MAX_ROUNDS_REACHED",
                f"Reached max_rounds={limit} with remaining items",
                stage="E_DELIVERY",
            )
            return {
                "ok": True,
                "final_verdict": "MAX_ROUNDS_REACHED",
                "stopped_at_round": rnum,
                "remaining_must_fix": decision.get("must_fix", []),
                "rounds": rounds_log,
            }

        # Dispatch surgical fix to Stage B Pluggable Coder + run Compile Gate
        fix_brief = format_fix_instructions(decision)
        (tray.round_dir(rnum) / "fix-dispatch.md").write_text(fix_brief + "\n", encoding="utf-8")
        coder_res = invoke_coder(tray, coder_id=coder_override, fix_instructions=fix_brief)
        compile_res = tray.run_compile_gate()
        round_res["auto_fix"] = {
            "coder": coder_res.agent_id,
            "coder_ok": coder_res.ok,
            "duration_sec": coder_res.duration_sec,
            "compile_gate": compile_res,
        }
        if coder_res.parsed_json and coder_res.parsed_json.get("delegated_to_host"):
            return {
                "ok": True,
                "final_verdict": "AWAITING_HOST_CODER_FIX",
                "stopped_at_round": rnum,
                "fix_instructions": fix_brief,
                "rounds": rounds_log,
            }

    return {"ok": True, "final_verdict": "COMPLETED", "rounds": rounds_log}
