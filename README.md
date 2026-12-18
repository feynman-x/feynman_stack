# Feynman Stack

> **愿景**：对标工业革命从「蒸汽动力（机械化）」走向「闭环控制、公差卡规与流水线（自动化）」的历史演进，探索并构建 AI 时代在真实工作中高频使用、持续迭代的软件工程自动化工作流（当前主力战场：**Android `Java/Kotlin` + Flutter `Dart`**）。

---

## 一、 核心文档体系

1. [01 · 从机械化到 AI 自动化：对标工业革命的软件工程演进](docs/01-mechanization-and-automation.md)
   - 7 轮原始思想碰撞精排存档、工业 7 层工程体系 vs. AI 自动化全景映射表，以及第 8 轮针对 Android/Flutter 研发流现状（A–E 工序）的工业化病因诊断。
2. [02 · Feynman Stack 产线架构图纸（v0.1 · Android & Flutter 专版）](docs/02-workflow-architecture.md)
   - 以 **Antigravity 对话**为总控入口的端到端自动化流水线拓扑、消灭复制粘贴的 `.feynman/tasks/` 工件总线、可插拔编码机头（默认 `codex`）+ 反过度防御夹具、移动端「破坏者（Saboteur）」5 维扰动试验台，以及 `≤ 3` 轮异构多模型对抗评审闭环。

---

## 二、 工程目录与核心组件

- **工装夹具与公差卡规 (`fixtures/`)**
  - [anti-defensive-mobile-rules.md](fixtures/anti-defensive-mobile-rules.md) —— 专治过度防御判空与静默 `try-catch` 吞异常的 Android/Flutter 硬性工程铁律。
  - [spec-template.md](fixtures/spec-template.md) —— 工位 A 标准公差图纸模板（意图账本 + 信任边界 + 破坏者攻击面提示）。
  - `fixtures/schemas/` —— 严格符合 Structured Output 规范的评审报告、首席仲裁与破坏者计划 JSON Schema。
- **自动化产线引擎 (`engine/`)**
  - [cli.py](engine/cli.py) —— 统一命令行入口（支持 `init`、`status`、`set-coder`、`code`、`chaos-plan`、`chaos-run`、`deposit-review`、`review-round`、`review-loop`、`deliver`）。
  - [task_bus.py](engine/task_bus.py) —— `.feynman/tasks/<id>/` 共享工件托盘（自动写入 `.git/info/exclude`，零污染业务仓库）。
  - [adapters.py](engine/adapters.py) —— `codex` / `claude(GLM)` / `opencode` / `antigravity` 可插拔机头适配器。
  - [mobile_saboteur.py](engine/mobile_saboteur.py) —— 工位 C 移动端破坏者扰动注入器（生命周期重建、旋转风暴、连点竞态、极速返回、飞行模式断网）与 `logcat`/`gfxinfo`/`meminfo` 确定性卡规。
  - [review_quorum.py](engine/review_quorum.py) —— 工位 D 多模型并行对抗评审 + Codex 首席仲裁 + 自动派回工位 B 修复闭环（`≤ 3` 轮）。
  - [delivery.py](engine/delivery.py) —— 工位 E 一页式高密度人工终审质检单生成器。
- **全局 Antigravity 技能 (`skill/feynman-stack/`)**
  - [SKILL.md](skill/feynman-stack/SKILL.md) —— 已软链注册至 `~/.gemini/config/skills/feynman-stack`，在任意 Android/Flutter 仓库打开 Antigravity 对话即可直接唤起。

---

## 三、 在日常工作中的唤起方式（Antigravity 对话直驱）

在任意 Android 或 Flutter 业务仓库中打开 Antigravity，直接用自然语言唤起即可：

- **跑完整 A→E 产线**：
  > `用 feynman 工作流做这个需求：<URL 或需求描述>`
- **代码已写完，直接跑工位 C 破坏者真机验证 + 工位 D 多模型循环 Review**：
  > `当前改动写好了，跑 feynman 破坏者测试和多模型自动 review（包名 com.xxx.app）`
- **只跑工位 D 零复制粘贴多方对抗 Review（最多 3 轮自动修复）**：
  > `对当前分支改动跑 feynman review`
- **随时热切换步骤 B 编码机头**：
  > `这次把 feynman 的编码机头切成 opencode（或 claude / antigravity / codex）`
