# Feynman Stack 产线架构图纸（v0.1 · Android & Flutter 专版）

> **设计目标**：以 **Antigravity 对话**作为统一总控入口，将日常研发中的 `A(需求梳理) → B(可插拔编码，默认 Codex) → C(真机/模拟器 + 破坏者验证) → D(多方异构对抗评审闭环 ≤3 轮) → E(人工终审)` 串成一条**自动流转、仅在关键歧义与高危闸门请求人工介入**的工业级自动化流水线。

---

## 一、 整体流水线拓扑图

```mermaid
flowchart TD
    Input(["输入：需求 URL / PRD / 技术优化目标"]) --> StepA

    subgraph StageA["工位 A · 需求梳理与规约固化 (Codex 执行 / Antigravity 纽带)"]
        StepA["Antigravity 调度 Codex (Chrome / Computer Use)<br/>读取已打开网页 + 补充文档 + 代码仓上下文"] --> Clarify{"Codex 识别出业务歧义<br/>或架构取舍未决？"}
        Clarify -- "是 (挂起流水线)" --> HumanA(["👤 人工确认 Clarification"])
        HumanA --> StepA
        Clarify -- "否 (锁定契约)" --> SpecOut["产出 01-spec.md<br/>(业务意图 + 边界不变量 + 验收反例)"]
    end

    SpecOut --> StepB

    subgraph StageB["工位 B · 可插拔编码机头 (默认 Codex + 反防御夹具)"]
        StepB["Coder Adapter 统一调度<br/>默认: Codex | 可插拔切换: Claude(GLM) / OpenCode / Antigravity"]
        FixtureB["加载 Android(Kt/Java) & Flutter(Dart)<br/>反过度防御工程规范 + 编译/单测自检"]
        FixtureB -. "强约束 (专治 Codex 过度防御)" .-> StepB
    end

    StepB --> StepC1

    subgraph StageC["工位 C · 双模测功与破坏者试验台 (Device & Chaos Harness)"]
        StepC1["C1. 正向契约试车<br/>真机/模拟器 UI 走查 + 关键截图归档"] --> StepC2
        StepC2["C2. 破坏者 (Saboteur) 混沌扰动演练<br/>生命周期撕裂 / 连点竞态 / 断网超时 / 边界注入"] --> StepC3
        StepC3["C3. 运行态铁证扫描 (Log & APM Gauge)<br/>adb logcat + flutter logs + gfxinfo/meminfo"]
        StepC3 --> VerifyPass{"编译 & 正向 & 扰动<br/>是否通过？"}
        VerifyPass -- "发现崩溃/状态撕裂 (自动记录台账)" --> StepB
    end

    VerifyPass -- "通过 (附截图与日志证据)" --> StepD

    subgraph StageD["工位 D · 零复制粘贴多模型对抗评审 (Adversarial Quorum, ≤3 轮)"]
        StepD["并行扇出异构评委团 (共享 .feynman 本地工件托盘)"]
        StepD --> R1["评委 α · Antigravity<br/>工程品味 & 反过度防御审查 (克制 Codex 防御冗余)"]
        StepD --> R2["评委 β · OpenCode (+ Codex 自检)<br/>并发竞态 / 生命周期 / APM 隐患审查"]
        StepD --> R3["评委 γ · Claude CLI (挂载 GLM 模型)<br/>意图账本对齐 & 业务逻辑防漂移审查"]
        R1 & R2 & R3 --> Arbiter["仲裁官 · Codex (可配置)<br/>去重 + 驳回过度防御吹毛求疵 + 分级裁决"]
        Arbiter --> Triage{"仲裁结果？"}
        Triage -- "有真问题 & 轮次 < 3<br/>(自动派单给工位 B 机头修改)" --> StepB
        Triage -- "涉及重大业务/架构争议" --> HumanD(["👤 人工裁决争议点"])
        HumanD --> StepB
    end

    Triage -- "0 阻塞问题 或 满 3 轮收敛" --> StepE

    subgraph StageE["工位 E · 人工终审交付包 (Human Sign-off Gate)"]
        StepE["自动组装 05-delivery-brief.md<br/>(意图对齐表 + 破坏者演练截图/日志 + 3轮评审仲裁台账)"] --> FinalHuman(["👤 人工最终 Code Review & 合入"])
    end
```

---

## 二、 核心底座：统一工件托盘（消灭复制粘贴的物理总线）

过去在步骤 D 需要在多个 Agent 窗口之间手动复制粘贴，本质上是因为没有**跨 Agent 共享的状态总线**。

`feynman_stack` 在目标项目下（或独立工作区映射目录中）为每个任务建立标准托盘 `.feynman/tasks/<YYYYMMDD-slug>/`：

```text
.feynman/tasks/20261216-checkout-retry/
├── task.yaml                  # 任务配置：当前选用的 Coder 机头、评委阵容、当前状态机阶段、第几轮 Review
├── 01-spec.md                 # [工位 A 产出] 意图账本 (Intent Ledger)、输入不变量、非目标禁区、破坏者测试提示
├── 02-coder-log.md            # [工位 B 产出] 编码实现摘要、关键架构决策、自测编译命令输出
├── 03-verification/           # [工位 C 产出] 真机/模拟器测功证据
│   ├── happy-path/            # 正向验收截图序列
│   ├── chaos-scenarios.json   # 破坏者生成的 m 个针对性扰动用例清单
│   ├── chaos-evidence/        # 扰动前后的截图 + logcat / flutter 异常切片 + meminfo/gfxinfo
│   └── bug-fix-ledger.md      # 验证阶段发现并自愈的问题记录台账
├── 04-reviews/                # [工位 D 产出] 多模型评审原始 JSON 与仲裁结果（彻底告别手动复制粘贴）
│   ├── round-1/
│   │   ├── claude-taste.json
│   │   ├── codex-safety.json
│   │   ├── glm-intent.json
│   │   └── arbiter-decision.json
│   └── round-2/...
└── 05-delivery-brief.md       # [工位 E 产出] 面向人类终审的一页式高密度质检报告
```

---

## 三、 五大工位工程规范与关键设计

### 1. 工位 A：需求梳理与「公差图纸」固化（Codex 主责，Antigravity 负责调度纽带）

- **职责切分（实战校准）**：**Antigravity 在工位 A 只充当调度纽带，不直接用内置浏览器去抢读外部需登录页面**；统一由 `cli.py spec` 调度本机已打通桌面 Chrome / Computer Use 的 **`Codex`** 读取你在 Chrome 打开的 Jira / PRD / 飞书页面、结合补充接口文档与目标代码仓做梳理，输出结构化 `01-spec.md` 与 `clarification_questions`，再由 Antigravity 在对话中向你汇报并收集确认。
- **新增关键防呆动作（Spec 编译器）**：进入工位 B 之前，必须将对话结论收敛为结构化的 `01-spec.md`，强制包含四栏：
  1. **核心意图账本（Intent Ledger）**：本次改动的 3～5 条不可妥协业务目标（供步骤 D 检测“意图漂移”）。
  2. **信任边界与不变量（Trust Boundaries & Invariants）**：明确哪些数据由上游保证非空/合法，哪些属于外部不可信输入（直接根治下游模型盲目写防御代码）。
  3. **禁区（Out of Scope / Do Not Touch）**：严禁顺手重构或修改的周边模块。
  4. **移动端高危面提示**：本次改动涉及哪些异步链路、页面跳转、MethodChannel 或性能敏感点（直接喂给步骤 C 的破坏者）。

---

### 2. 工位 B：可插拔编码机头 + 反过度防御工装夹具

#### (1) 可插拔机头适配器（`CoderAdapter`，当前默认 `codex`）

结合本机已安装的 CLI 工具链，通过统一适配器封装，默认使用 `codex` 作为主力编码机头，同时支持在配置或对话中随时一句话切换（如“这次换 `opencode` / `claude` / `antigravity` 写实现”）：

| 机头标识 | 底层调用通道（本机已就绪） | 当前产线定位 |
| :--- | :--- | :--- |
| `codex` *(默认)* | `/opt/homebrew/bin/codex exec` | **当前默认编码机头** + **工位 D 仲裁官**（通过强注入《反过度防御铁律》约束其编码工程性） |
| `antigravity` | Antigravity 宿主 / 原生子 Agent (`self`) | **产线总控台（对话唤起入口）** + **工位 D 工程品味与反过度防御主审** + 备选编码机头 |
| `claude` *(GLM)* | `~/.local/bin/claude -p` (底层接 GLM) | **工位 D 意图账本与业务逻辑主审** + 可插拔备选编码机头 |
| `opencode` | `/opt/homebrew/bin/opencode run` | **工位 D 移动端并发/生命周期/APM 主审** + 可插拔备选编码机头 |

#### (2) Android (`Java/Kotlin`) & Flutter (`Dart`) 反过度防御铁律（Anti-Defensive Fixture）

无论切换到哪个编码机头，工位 B 都会自动注入这份硬性工程夹具（并在工位 D 由专门评委对照执法）：

- **信任类型系统，拒绝偏执判空**：在 Kotlin 非空类型与 Dart Sound Null Safety 内部调用链中，严禁编写冗余的防御性 `?.let` / `if (x == null) return`；空值与非法格式只能在**系统外部边界**（JSON 反序列化、Intent/Bundle 读取、Platform `MethodChannel` 入参）一次性校验并收敛为领域模型。
- **严禁静默吞异常（Fail-Fast & APM 可观测）**：严禁无脑包裹 `try { ... } catch (Exception e) { /* ignore or just log */ }`！捕获异常必须有明确的业务恢复语义（如重试、降级 UI 状态）；非预期编程错误必须暴露或走既有 APM 错误上报通道，绝不掩盖崩溃现场。
- **最小侵入与架构贴合**：严格复用项目既有的状态管理（ViewModel / StateFlow / Bloc / Riverpod / Provider 等）、网络层与路由规范，不凭空发明新的 Wrapper、Helper 或防御性兜底分支。

---

### 3. 工位 C：真机/模拟器双模测功台 +「破坏者（Saboteur）」扰动引擎

这是补齐**痛点 2**的核心工位。验证不再只是“点一遍正常流程截图”，而是拆成 **正向试车（C1） + 破坏者攻击（C2） + 运行态铁证审计（C3）**：

#### C2. 破坏者（Saboteur）生成与执行机制

一个独立的 **Saboteur Agent** 读取 `01-spec.md` 与 `git diff`（注意：它只看改动点与状态机，目标是**证伪并搞垮这段代码**），从以下 **Android / Flutter 五大扰动武器库**中自动生成针对本次改动的 `m` 个破坏场景（例如选出最致命的 3～5 个执行）：

| 扰动维度 | 移动端典型故障模式 | 自动化注入手段 (`adb` / `flutter` / 脚本) |
| :--- | :--- | :--- |
| **1. 生命周期与状态撕裂** | 异步请求未返回时切后台被杀、旋转屏幕、页面销毁后回调触发 `IllegalStateException` 或 Flutter `setState() called after dispose()` | `adb shell settings put global always_finish_activities 1`（不保留活动开关）、`adb shell input keyevent HOME` + `am kill <pkg>` 后恢复、旋转屏幕指令、请求发出 200ms 内极速 `KEYCODE_BACK` 退出页面 |
| **2. 交互竞态与防抖击穿** | 支付/提交按钮极速双击导致重复发包、弹窗叠加、路由栈错乱；列表高速滑动时切换 Tab 引发索引越界 | `adb shell` 连续无间隔坐标连点（Double/Triple Tap Burst）、滑动 Fling 途中立即触发返回或 Tab 切换 |
| **3. 网络与外部依赖扰动** | 请求中途断网/弱网超时导致 Loading 卡死无法退出、重试按钮失效、乐观更新回滚失败导致本地 UI 与服务端状态撕裂 | `adb shell cmd connectivity airplane-mode enable/disable`（请求中途切飞行模式再恢复）、后台动态回收权限 `adb shell pm revoke <pkg> <perm>` 后切回前台 |
| **4. 边界脏数据冲击** | 空列表、超长单行无空格文本/Emoji 导致 Flutter `RenderFlex overflowed` 或原生布局截断、特殊字符编码异常 | 自动构造极端测试输入通过 `adb shell input text` / 剪贴板 / Mock 接口注入，并抓取页面布局溢出告警 |
| **5. APM 与性能劣化扫描** *(技术需求专项)* | 主线程卡顿掉帧、Activity / FlutterView 内存泄漏、高频重复渲染 | `adb shell dumpsys gfxinfo <pkg>` 检查 Janky frames、`dumpsys meminfo <pkg>` 进出页面前后对比 |

#### C3. 确定性日志卡规（Runtime Log Gauge）

每次扰动执行前后，自动清空并截取该时间窗的 `adb logcat` 与 `flutter` 输出日志：
- 即使界面看似没闪退，只要日志中出现 **`FlutterError` / `RenderFlex overflowed` / 未捕获的 Coroutine `CancellationException` 误吞 / `ANR in` / `StrictMode` 违规 / 原生 Fatal & Error 堆栈**，直接判定该项扰动**不通过**，保留现场截图与日志切片写入 `bug-fix-ledger.md`，打回工位 B 修复后重测。

---

### 4. 工位 D：零复制粘贴的异构多模型对抗评审（`≤ 3` 轮）

这是彻底解决**痛点 1**的自动化闭环。编排器不再将几十 KB 的全量 `git diff` 硬塞进 Prompt，而是生成一份**轻量变更定位导航单（Pointer Manifest：基准与目标 Commit ID、变更文件清单、`01-spec.md` 与《反过度防御铁律》及 `03-verification/` 证据的仓内路径）**，在后台**并行调用各 Agent CLI 并开放只读工作区工具（`Read` / `Grep` / `Glob` / 只读 `git diff` & `git show`）**，让每位评委像人类 Tech Lead 一样自主下钻查阅调用链与库契约，全程无需人工搬运一条消息：

1. **异构评委团正交对抗分工（防“集体烂好人”与防“无效互喷”）**：
   - **评委 α（架构品味与反过度防御官 · `Antigravity`）**：专门针对 `Codex` 编码习性进行对抗审查——猎杀无脑防御判空、静默 `try-catch` 吞异常、冗余 Wrapper 与分层劣化。
   - **评委 β（移动端边界、并发与 APM 守护官 · `OpenCode` + `Codex` 独立自审视角）**：专门审查线程/协程/Isolate 安全、Activity/Flutter 生命周期泄漏、跨端通道类型安全、掉帧与内存隐患。
   - **评委 γ（业务意图对齐官 · `Claude CLI [底层接 GLM]`）**：逐条核对 `01-spec.md` 的意图账本，检查是否漏实现、是否为了过测试篡改了原有业务语义（Intent Drift）。
2. **仲裁官（Arbiter · 默认 `Codex`）**：
   - 收集三方结构化评审意见（JSON Schema 强制约束每条意见必须指明 `file`、`line`、`severity`、`category`、`evidence`）。
   - **核心过滤规则**：如果某评委建议“这里加个多余的判空或 try-catch 以防万一”，仲裁官会依据《反过度防御铁律》**自动驳回（`REJECTED_OVER_DEFENSIVE`）**，防止代码在多轮 Review 中越改越臃肿！
   - 将真正需要修复的缺陷列为 `MUST_FIX`，自动调用**工位 B 当前选定的编码模型**修改并执行工位 C 回归测试，进入下一轮 Review（硬上限 `max_rounds = 3`）。
   - 若遇到两个评委在重大业务语义或架构方案上冲突，标记 `ESCALATE_TO_HUMAN`，暂停流水线弹窗请人工拍板。

---

### 5. 工位 E：人工终审与「人机责权边界」

当工位 D 收敛（0 个 `MUST_FIX` 或达到 3 轮上限），自动生成 `05-delivery-brief.md` 交给你做最终人工 Review：
- **一页看清全局**：Spec 意图逐条勾选状态、关键正常/破坏者测试前后对比截图链接、验证中抓出并修掉的 Bug 台账、3 轮 Review 修了什么 & 驳回了什么。
- **全程只有 3 类情况会打断你**：
  1. 工位 A 发现需求本身有歧义；
  2. 工位 D 出现超出代码层面的业务/架构取舍冲突，或涉及高危变更（如核心权限、计费、线上强开关）；
  3. 工位 E 最终签字合入。
