"""Stage E — Assemble High-Signal Human Final Review Delivery Brief (05-delivery-brief.md)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from .task_bus import TaskTray, now_iso


def build_delivery_brief(tray: TaskTray) -> Path:
    """Compile Spec intents, Stage C Saboteur verification, and Stage D Review rounds into one brief."""
    meta = tray.load_meta()
    lines: List[str] = [
        f"# 工业出厂质检交付单：{meta.get('title')}",
        "",
        f"- **Task ID**: `{tray.task_id}`",
        f"- **生成时间**: `{now_iso()}`",
        f"- **目标仓库**: `{tray.repo_dir}`",
        f"- **编码机头 (Stage B)**: `{meta.get('coder')}`",
        f"- **异构评委团 (Stage D)**: `{', '.join(meta.get('reviewers', []))}` (仲裁官: `{meta.get('arbiter')}`)",
        "",
        "---",
        "",
        "## 一、 规约与意图账本快照 (Stage A)",
        "",
        f"详见完整图纸：[01-spec.md]({tray.spec_path.as_uri()})",
        "",
    ]

    # Compile gate check
    compile_res = tray.run_compile_gate()
    if compile_res.get("skipped"):
        lines.append("- **确定性编译/静态分析门禁**: 未配置 (`compile_cmd` 为空)")
    else:
        badge = "✅ 通过" if compile_res.get("ok") else "❌ 未通过"
        lines.append(f"- **确定性编译/静态分析门禁** (`{compile_res.get('command')}`): {badge}")

    # Stage C Chaos & Device Verification summary
    lines.extend(["", "---", "", "## 二、 真机/模拟器与「破坏者（Saboteur）」测功报告 (Stage C)", ""])
    if tray.chaos_report_path.exists():
        creport: Dict[str, Any] = json.loads(tray.chaos_report_path.read_text(encoding="utf-8"))
        cbadge = "✅ 全部扛住" if creport.get("overall_passed") else "⚠️ 发现异常（请核查问题台账）"
        mode_note = "Dry-Run 演练" if creport.get("dry_run") else f"设备 `{creport.get('device_serial')}`"
        lines.append(f"- **执行状态**: {cbadge}（{mode_note}）")
        apm = creport.get("apm_summary") or {}
        if not apm.get("skipped"):
            lines.append(
                f"- **APM 指标卡规**: 渲染总帧数 `{apm.get('total_frames')}` | 掉帧 `{apm.get('janky_frames')}` "
                f"(`{apm.get('jank_percent')}%`) | 内存 PSS `{apm.get('total_pss_kb')} KB` | Activities `{apm.get('activities_count')}`"
            )
        lines.extend(
            [
                "",
                "| 场景 ID | 类别 | 破坏者攻击标题 | 注入原语 | 结果 |",
                "| :--- | :--- | :--- | :--- | :--- |",
            ]
        )
        for item in creport.get("results", []):
            r_badge = "✅ PASS" if item.get("passed") else "❌ FAIL"
            lines.append(
                f"| `{item.get('id')}` | `{item.get('category', '-')}` | {item.get('title')} | `{item.get('primitive')}` | {r_badge} |"
            )
    else:
        lines.append("- 尚未记录破坏者自动化执行报告（若为纯逻辑或手动截图验证，请查看 `03-verification/`）。")

    if tray.bug_ledger_path.exists():
        lines.append(f"\n- **验证期问题与修复台账**: [bug-fix-ledger.md]({tray.bug_ledger_path.as_uri()})")

    # Stage D Multi-Agent Review Quorum summary
    lines.extend(["", "---", "", "## 三、 异构多模型对抗评审与仲裁台账 (Stage D)", ""])
    round_dirs = sorted(tray.reviews_dir.glob("round-*"))
    if not round_dirs:
        lines.append("- 尚未执行多模型评审轮次。")
    else:
        for rdir in round_dirs:
            arb_file = rdir / "arbiter-decision.json"
            lines.append(f"### {rdir.name.upper()}")
            if not arb_file.exists():
                lines.append("- 仲裁文件未生成。")
                continue
            arb = json.loads(arb_file.read_text(encoding="utf-8"))
            lines.append(f"- **仲裁结论**: **`{arb.get('verdict')}`** — {arb.get('summary')}")
            must_fix = arb.get("must_fix") or []
            rejected = arb.get("rejected_findings") or []
            escalations = arb.get("human_escalations") or []
            if must_fix:
                lines.append(f"- **本轮打回必改项 ({len(must_fix)} 项)**:")
                for mf in must_fix:
                    reviewers_str = ", ".join(mf.get("source_reviewers", []))
                    lines.append(
                        f"  - `[{mf.get('category')}]` `{mf.get('file')}` ({mf.get('line_hint')}) — {mf.get('problem')} *(发现者: {reviewers_str})*"
                    )
            if rejected:
                lines.append(f"- **仲裁驳回的过度防御 / 噪音建议 ({len(rejected)} 项)**:")
                for rj in rejected:
                    lines.append(
                        f"  - 🛡️ `[{rj.get('rejection_reason_code')}]` ({rj.get('source_reviewer')}): {rj.get('title')} — {rj.get('explanation')}"
                    )
            if escalations:
                lines.append(f"- **⚠️ 需人工拍板事项 ({len(escalations)} 项)**:")
                for esc in escalations:
                    lines.append(f"  - **{esc.get('question')}** — {esc.get('context')}")
            lines.append("")

    # Final human checklist
    lines.extend(
        [
            "---",
            "",
            "## 四、 人工终审签字清单 (Stage E · Human-in-the-Loop)",
            "",
            "- [ ] 业务意图与边界取舍符合预期，无隐性意图漂移",
            "- [ ] 代码干净克制，无冗余判空与静默吞异常（符合《反过度防御工程铁律》）",
            "- [ ] 真机/模拟器关键截图与破坏者扰动结果已确认",
        ]
    )

    content = "\n".join(lines) + "\n"
    tray.delivery_path.write_text(content, encoding="utf-8")
    tray.record_event("STAGE_E_DELIVERY_BRIEF_BUILT", str(tray.delivery_path), stage="E_DELIVERY")
    return tray.delivery_path
