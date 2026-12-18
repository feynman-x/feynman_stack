# Android (Java/Kotlin) & Flutter (Dart) 反过度防御工程铁律 (Anti-Defensive Engineering Fixture)

> **工业定位**：本规约是 `feynman_stack` 工位 B（编码机头，尤其是 Codex）与工位 D（对抗评审与仲裁官）的**强制工装限位器（Poka-yoke）**。违反本规约的“防御性代码”将被视为工程缺陷直接打回；评委若提出违反本规约的“加冗余判空 / 加吞异常”建议，仲裁官必须直接驳回（`REJECTED_OVER_DEFENSIVE`）。

## 1. 信任类型契约，严禁偏执判空（Trust Type Systems & Invariants）
- **Kotlin / Dart 空安全信任边界**：
  - 在 Kotlin 非空类型（`String`, `User`）与 Dart Sound Null Safety 非空参数内部调用链中，**严禁**添加“以防万一”的冗余空判断、无意义的 `?.let { ... }`、`?: return` 或层层 fallback 默认空对象。
  - **只在系统外部 I/O 边界做一次校验与净化**：网络 DTO 反序列化、`Intent` / `Bundle` 参数读取、`SharedPreferences` / 本地库读取、Flutter `MethodChannel` / `EventChannel` 跨端 Map 解包、用户输入表单。一旦跨过边界进入领域层 / ViewModel / State，必须收敛为强类型非空契约。
  - **外部 JSON 边界克制原则（严禁臆造字段级自定义 `TypeAdapter`）**：对接自家强类型后端接口时，DTO 边界兼容只需准确声明字段可空性（`?`）与默认值，复用项目既有公共 Gson / Moshi / `json_serializable` 解析管线。**除非** PRD、接口文档或既有代码明确记录了某接口存在非标多态/脏字符串格式，**严禁**为了防御“假想后端把 `Long`/`BigDecimal` 字段吐成 `"abc"` 弄崩整个列表”而手写字段级 `@JsonAdapter` / `TypeAdapter` / `JsonDeserializer`（同样严禁在工位 A 的 `01-spec.md` 中凭空编造此类假想单字段脏格式容错条款来变相绕过本铁律！）。
- **Java 互操作边界**：
  - Java 代码或 Kotlin 调用无注解平台类型（Platform Types `T!`）时，在桥接入口处使用 `@NonNull` / `@Nullable` 或 `requireNotNull(...)` 明确契约，严禁把 `if (x == null)` 扩散到下游每一层业务方法。

## 2. 严禁静默吞异常（No Silent Exception Swallowing · 守护 APM 现场）
- **严禁无脑包裹 `try-catch`**：
  - 绝不允许为了“不崩溃”而编写 `try { ... } catch (Exception e) { /* ignore or only Log.e */ }` 或在 Dart 中无差别 `catch (_)` 吞掉逻辑错误。
  - **允许捕获异常的唯一前提**：存在明确的**业务级恢复动作**（例如：网络超时切换到离线缓存/错误重试态 UI、解析第三方脏数据时降级展示并上报特定非致命埋点）。
  - **协程与异步取消安全**：在 Kotlin Coroutines 中捕获 `Throwable` / `Exception` 时，**必须重新抛出 `CancellationException`**（`if (e is CancellationException) throw e`），严禁吞掉协程取消信号导致状态机死锁或生命周期泄漏。

## 3. 生命周期与状态单向流动（Lifecycle & State Integrity）
- **拒绝用“判空补丁”掩盖生命周期竞态**：
  - 在 Android `Fragment` / `Activity` 或 Flutter `State` 中，异步任务应在对应生命周期作用域（`viewModelScope`、`lifecycleScope`、可取消的 `CancelableOperation` / `StreamSubscription`）中自动取消，而不是放任野协程/野 Future 跑完后靠一堆 `try-catch` 掩盖状态写入异常（Flutter `State` 异步 `await` 后仅在确需操作 `context` / `setState` 处做标准 `if (!mounted) return;` 检查）。
- **严守既有架构分层**：
  - 严格贴合目标仓库已有的架构模式（如 MVVM / MVI / Clean Architecture / Bloc / Riverpod / Provider）。
  - **最小侵入原则**：严禁为了一个小需求凭空新建多余的 `SafeUtils`、`DefensiveWrapper`、`BaseHelper` 或过度抽象的中间层。
  - **公共 UI 组件一致性纪律（严禁业务页私改通用组件内部视图）**：当仓库已有对应语义的公共组件（如通用 BottomSheet / Dialog / Spinner / Button）时，必须通过其标准公开参数调用，保持全 App 交互与视觉一致；**严禁**为了迁就单页设计稿与设计规范的几 dp 偏差，在业务页面里用 `findViewById` 侵入篡改公共组件内部子 View 的宽高、Padding 或 `TouchDelegate`（若设计稿与公共组件规范不一致，在工位 A 直接指出并默认沿用公共组件标准样式）。

## 4. 变更外科手术纪律（Surgical Diff Discipline）
- 只修改与 `01-spec.md`《意图账本》直接相关的代码路径。
- 严禁顺手格式化无关文件、重排无关 import、或篡改 `01-spec.md` 中声明的【禁区（Do Not Touch）】模块。
