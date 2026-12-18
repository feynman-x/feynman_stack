"""Stage A — Codex-driven Requirement Analysis & Spec Compilation from 00-inputs/ Intake Tray.

Architecture Rule (Calibrated in Production):
1. Antigravity acts as the Intake Conveyor Belt ("纽带"): it fetches authenticated Jira/PRD pages
   (via built-in browser) and Figma design nodes/renders (via `figma_figma` MCP) into
   `<tray>/00-inputs/` (Markdown + PNG renders).
2. Fail-Fast Iron Rule: If an external source URL was given, `00-inputs/` is empty, and Codex cannot
   read the URL directly, Stage A MUST halt immediately without guessing PRD or UI details.
3. Codex reads all files and design images in `<tray>/00-inputs/` + inspects the target repo in
   read-only mode to compile `01-spec.md` and minimal `clarification_questions`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from .adapters import AgentResult, run_codex
from .task_bus import FIXTURES_DIR, SCHEMAS_DIR, TaskTray


def run_stage_a_codex_spec(
    tray: TaskTray,
    supplementary_notes: str = "",
    clarification_answers: str = "",
    timeout: int = 600,
) -> Dict[str, Any]:
    """Dispatch Stage A requirement analysis & clarification generation to Codex."""
    meta = tray.load_meta()
    url = meta.get("source_url") or ""
    template_md = (FIXTURES_DIR / "spec-template.md").read_text(encoding="utf-8")
    rules_md = tray.load_anti_defensive_rules()
    schema_path = SCHEMAS_DIR / "spec-analysis.schema.json"
    analysis_json_path = tray.root / "01-spec-analysis.json"

    inputs_dir = tray.root / "00-inputs"
    inputs_dir.mkdir(parents=True, exist_ok=True)
    bundled_docs: List[str] = []
    image_files: List[Path] = []
    for p in sorted(inputs_dir.iterdir()):
        if p.suffix.lower() in {".md", ".txt", ".json"} and p.is_file():
            bundled_docs.append(f"#### 进料文件 `{p.name}`\n\n" + p.read_text(encoding="utf-8"))
        elif p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"} and p.is_file():
            image_files.append(p)

    intake_section = (
        "\n\n---\n\n".join(bundled_docs)
        if bundled_docs
        else "（`00-inputs/` 暂无预抓取文件；若下方补充说明不足以还原完整 PRD，请立即置 `page_accessed=false` 并停止猜测！）"
    )

    prompt = f"""你是 `feynman_stack` 工位 A 的【首席需求梳理与规约架构师（Codex Stage A Analyst）】。

### 任务背景
- **任务标题**: {meta.get('title')}
- **Task ID**: `{tray.task_id}`
- **需求来源 URL**: {url or '无独立 URL'}
- **目标代码仓库**: `{tray.repo_dir}`
- **已附带设计稿渲染图数量**: {len(image_files)} 张（已通过 `-i` 图像通道挂载，请直接结合图像核对视觉细节！）

### 铁律（Fail-Fast 禁猜原则 & 反防御性规约污染原则）
- **严禁猜测 PRD 或 UI 细节**：如果既没有在下方【权威进料托盘 `00-inputs/`】中拿到完整的 PRD/设计信息，你也无法直接访问外部 URL，必须将 `page_accessed` 设为 `false`，在 `access_note` 中报错并立刻停止，不要编造默认 UI 方案！
- 如果下方【权威进料托盘 `00-inputs/`】已提供完整的 Jira + 原型 PRD + Figma 节点参数与渲染图，请将 `page_accessed` 设为 `true`，严格以进料原文与 Figma 设计参数为唯一真理源！
- **严禁在 `01-spec.md` 中夹带“假想脏格式防御”私货**：必须遵守下方《反过度防御工程铁律》！编写异常态与接口契约时，只覆盖真实业务边界（如未开户返回 `null`、空列表、网络失败/超时、并发快速切换竞态）；**严禁**在规约里凭空发明“假如自家强类型后端把某个 `Long`/`BigDecimal` 字段返回成非法字符串 `"abc"` 必须逐字段自定义 `TypeAdapter` 容错”之类的过度防御要求！

### 你的工作步骤
1. **交叉核对完整 PRD + Figma 设计参数 + 目标代码仓**：
   - 在目标代码仓 `{tray.repo_dir}` 中只读检索现有实现、多语言资源体系、公共弹窗/UI 组件与日夜间主题属性、构建变体（Flavor / Target）差异及异步状态链路（切勿修改任何业务源码！）。
2. **生成精确公差图纸 (`spec_markdown`)**：
   - 按《01-spec.md 公差图纸模板》输出完整开发规约，把所有 UI 文案、组件尺寸/圆角/边框与主题 Token、接口与字段映射、生命周期与并发防串数据机制、修改禁区与破坏者测试矩阵一次性写透。
3. **提炼真正需要人工拍板的 Clarification (`clarification_questions`)**：
   - 凡是 PRD 与 Figma 已经明确规定的事项（如弹窗样式、选项文案、状态联动），直接锁定进图纸，**不要**再反问用户！
   - 只保留 PRD/Figma 确实未定义、且在工程或产品上有分歧的关键确认项（控制在 1～3 个以内，附带 `recommended_default`）。

---
### 权威进料托盘 (`00-inputs/`) 内容
{intake_section}

---
### 用户额外补充说明
{supplementary_notes or '（已合并至上方进料包）'}

---
### 用户对 Clarification 的回复（若有）
{clarification_answers or '（首次完整图文梳理）'}

---
### 强制工装限位器（反过度防御工程铁律 · 写 Spec 时同样受此约束！）
{rules_md}

---
### 目标《01-spec.md 公差图纸模板》结构参考
{template_md}
"""

    res: AgentResult = run_codex(
        tray.repo_dir,
        prompt,
        mode="read-only",
        schema_path=schema_path,
        output_file=analysis_json_path,
        images=image_files[:4],
        timeout=timeout,
        model=meta.get("codex_model", "gpt-6.3-astra"),
        reasoning_effort=meta.get("codex_spec_effort", "ultra"),
    )

    if res.parsed_json:
        parsed = res.parsed_json
        analysis_json_path.write_text(
            json.dumps(parsed, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        spec_md = (parsed.get("spec_markdown") or "").strip()
        if spec_md:
            tray.spec_path.write_text(spec_md + "\n", encoding="utf-8")
        tray.record_event(
            "STAGE_A_CODEX_SPEC_ANALYZED",
            f"page_accessed={parsed.get('page_accessed')} images={len(image_files)} needs_clarification={parsed.get('needs_clarification')}",
            stage="A_SPEC",
        )
        return {
            "ok": True,
            "duration_sec": res.duration_sec,
            "spec_path": str(tray.spec_path),
            "analysis_path": str(analysis_json_path),
            "analysis": parsed,
        }

    tray.record_event("STAGE_A_CODEX_SPEC_FAILED", res.error or "No structured output")
    return {
        "ok": False,
        "duration_sec": res.duration_sec,
        "error": res.error or "Codex Stage A failed to return structured JSON",
        "raw_excerpt": res.raw_text[-800:] if res.raw_text else "",
    }
