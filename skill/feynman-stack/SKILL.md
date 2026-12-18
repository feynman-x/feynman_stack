---
name: feynman-stack
description: >-
  Industrial AI software engineering pipeline for Android (Java/Kotlin) and Flutter (Dart)
  development: orchestrates Stage A (requirement spec & intent ledger), Stage B (pluggable
  coder: codex/claude/opencode/antigravity with anti-defensive mobile engineering rules),
  Stage C (device/emulator verification + Saboteur chaos perturbations & logcat/APM gauges),
  Stage D (zero copy-paste multi-agent adversarial code review quorum <=3 rounds with Codex
  arbiter), and Stage E (human sign-off delivery brief). Activate whenever the user mentions
  "feynman", "feynman_stack", "破坏者测试", "多模型自动 review", or asks to run their
  automated mobile A-E engineering workflow.
---

# Feynman Stack — Automated Mobile Engineering Pipeline (A → E)

Engine root: `$HOME/slide_project/feynman_stack`
CLI entrypoint: `python3 $HOME/slide_project/feynman_stack/engine/cli.py`
Anti-defensive mobile fixture: `$HOME/slide_project/feynman_stack/fixtures/anti-defensive-mobile-rules.md`

## Core Operating Principle (Human-in-the-Loop Gates Only)

Run stages **automatically end-to-end** using the local `.feynman/tasks/<task_id>/` artifact tray (never ask the user to copy-paste between agents). Pause and ask the user **only** at three explicit gates:
1. **Stage A Clarification**: Genuine business/product ambiguity in the requirement.
2. **Stage D Escalation**: Arbiter returns `ESCALATE_TO_HUMAN` (conflicting product/architectural trade-offs or high-risk billing/permission changes).
3. **Stage E Sign-off**: Final human code review using `05-delivery-brief.md`.

Users may invoke the **full A→E pipeline** or jump into **any individual stage** (e.g., "对当前改动跑 feynman review" or "跑一轮破坏者测试").

---

## Stage-by-Stage Execution Runbook

### Stage A · Intake Tray (`00-inputs/`) + Codex Spec Compilation (`01-spec.md`)

> **Role Boundary & Fail-Fast Iron Rule**:
> - **Antigravity = Intake Conveyor Belt (进料纽带)**: Use Antigravity's built-in authenticated `browser` subagent (for Jira / Axure / Feishu PRD URLs) and `figma_figma` MCP (`get_design_context` following `figma-design-to-code`) to pull the complete verbatim PRD text, design tokens, and PNG renders into `<REPO>/.feynman/tasks/<TASK_ID>/00-inputs/`.
> - **Fail-Fast (禁猜铁律)**: If a required PRD or design URL cannot be loaded, **STOP IMMEDIATELY** and ask the user — NEVER guess UI layouts, copy strings, or missing PRD rules.
> - **Codex = Stage A Requirement & Spec Analyst**: Once `00-inputs/` holds the complete PRD + design artifacts, run `cli.py spec` so Codex cross-checks `00-inputs/` (including attached PNG images via `-i`) against the target repository and compiles `01-spec.md` + minimal `clarification_questions`.

1. Initialize the task tray in `<REPO>` (auto-excluded via `.git/info/exclude` so git status stays clean):
   ```bash
   python3 $HOME/slide_project/feynman_stack/engine/cli.py init \
     --repo "<REPO>" \
     --title "<TITLE>" \
     --slug "<ASCII_SLUG>" \
     --url "<URL_OR_EMPTY>" \
     --coder codex \
     --package "<ANDROID_PACKAGE_IF_KNOWN>" \
     --activity "<ENTRY_ACTIVITY_IF_KNOWN>"
   ```
2. Populate `<REPO>/.feynman/tasks/<TASK_ID>/00-inputs/` with the complete extracted PRD Markdown, Figma design tokens, and PNG screenshots.
3. Dispatch **Codex** to analyze `00-inputs/` + target repository context and produce `01-spec.md` and `01-spec-analysis.json`:
   ```bash
   python3 $HOME/slide_project/feynman_stack/engine/cli.py spec --repo "<REPO>"
   ```
4. Relay Codex's `clarification_questions` (if `needs_clarification: true`) concisely to the user in Antigravity chat. Once the user answers, re-run `cli.py spec --repo "<REPO>" --answers "<USER_ANSWERS>"` (or update `01-spec.md` directly) to lock the contract before Stage B.

---

### Stage B · Pluggable Coding Engine + Anti-Defensive Fixture

- For `codex` (default), `claude`, or `opencode`:
  ```bash
  python3 $HOME/slide_project/feynman_stack/engine/cli.py code --repo "<REPO>"
  ```
- If `coder == "antigravity"`, read `$HOME/slide_project/feynman_stack/fixtures/anti-defensive-mobile-rules.md` and `01-spec.md`, implement the changes directly with surgical precision, and run the project's compile/analyze gate (`flutter analyze` / `./gradlew compileDebugKotlin`).

---

### Stage C · Device/Emulator Verification & Saboteur Perturbation Harness

1. Check connected devices/emulators:
   ```bash
   python3 $HOME/slide_project/feynman_stack/engine/cli.py status --repo "<REPO>"
   ```
2. Generate targeted adversarial perturbation scenarios (`chaos-scenarios.json`) aimed at breaking lifecycle, rapid-tap debounce, mid-flight back navigation, network drops, or layout bounds:
   ```bash
   python3 $HOME/slide_project/feynman_stack/engine/cli.py chaos-plan --repo "<REPO>"
   ```
3. Execute perturbations & deterministic `logcat` / `gfxinfo` / `meminfo` gauges:
   - If an Android device or emulator is connected (ensure the latest debug build is installed/running first):
     ```bash
     python3 $HOME/slide_project/feynman_stack/engine/cli.py chaos-run --repo "<REPO>"
     ```
   - If no device is attached and user wants logic/review verification only, run with `--dry-run` and note in the brief that physical device execution was skipped.
4. If `chaos-run` detects crashes, `FlutterError`, `RenderFlex overflowed`, ANR, or state tearing (`overall_passed: false`), call `cli.py code --repo "<REPO>" --fix-note "<root cause from chaos-report.json>"` to fix, update `03-verification/bug-fix-ledger.md`, and re-run `chaos-run` before entering Stage D.

---

### Stage D · Zero Copy-Paste Adversarial Review Quorum (`<= 3` Rounds)

For each round `R` (`1` to `3`):

1. **Deposit Antigravity's Orthogonal Review** (Role: *Architecture Taste & Anti-Defensive Judge*):
   - Read `01-spec.md`, `$HOME/slide_project/feynman_stack/fixtures/anti-defensive-mobile-rules.md`, and `git diff`.
   - Hunt specifically for over-defensive null checks on non-null types, silent `try-catch` swallowing (especially `CancellationException`), redundant wrappers, and architectural violations.
   - Pipe a JSON object matching `$HOME/slide_project/feynman_stack/fixtures/schemas/review-report.schema.json` into:
     ```bash
     python3 $HOME/slide_project/feynman_stack/engine/cli.py deposit-review \
       --repo "<REPO>" --round <R> --reviewer antigravity
     ```
2. **Run Parallel External Reviewers (`claude` [GLM], `opencode`, `codex`) + Codex Chief Arbiter**:
   ```bash
   python3 $HOME/slide_project/feynman_stack/engine/cli.py review-round \
     --repo "<REPO>" --round <R>
   ```
3. **Branch on `arbiter.decision.verdict`**:
   - `"APPROVED"`: Converged! Proceed immediately to Stage E.
   - `"ESCALATE_TO_HUMAN"`: Pause and ask the user to decide on `human_escalations`.
   - `"FIX_REQUIRED"`:
     - If `R < 3`: automatically dispatch surgical fixes to Stage B's configured coder and run the compile gate:
       ```bash
       python3 $HOME/slide_project/feynman_stack/engine/cli.py code \
         --repo "<REPO>" --fix-from-round <R>
       ```
       (If Stage C device is online and UI/lifecycle logic changed, re-run `chaos-run` regression check), then proceed to round `R + 1`.
     - If `R == 3`: Stop looping and proceed to Stage E, surfacing any remaining items in the delivery brief.

---

### Stage E · Human Final Review Delivery Brief (`05-delivery-brief.md`)

1. Assemble the single-page sign-off report:
   ```bash
   python3 $HOME/slide_project/feynman_stack/engine/cli.py deliver --repo "<REPO>"
   ```
2. Present a concise summary to the user with clickable file links to `05-delivery-brief.md`, `01-spec.md`, and `03-verification/bug-fix-ledger.md`.
