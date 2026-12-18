# 任务公差图纸（Spec & Intent Ledger）：{{TITLE}}

- **Task ID**: `{{TASK_ID}}`
- **需求来源 / URL**: {{SOURCE_URL}}
- **技术栈区域**: Android (`Java/Kotlin`) / Flutter (`Dart`) / 跨端桥接

---

## 1. 核心意图账本（Intent Ledger · 不可妥协的验收基线）
> 每一条必须可验证；后续任何代码修改与多轮 Review 修复均不得弱化或偏离以下意图（防 Intent Drift）。

1. **[INTENT-1]** 待填写核心业务/技术目标 1
2. **[INTENT-2]** 待填写核心业务/技术目标 2

## 2. 信任边界与输入不变量（Trust Boundaries & Invariants）
> 明确告诉编码机头“什么不需要写防御判空，什么必须在边界拦截”，根治过度防御代码。

- **上游已保证的不变量（内部无需重复防御）**：
  - 例如：进入该页面的 `orderId` 已在路由入口强校验为非空合法字符串；Repository 返回的领域模型字段均遵循非空类型声明。
- **外部不可信边界（必须在此处做一次性校验与错误态映射）**：
  - 例如：接口 `POST /api/...` 超时/5xx/空列表；`MethodChannel` 原生侧返回异常错误码。

## 3. 异常态与回滚语义（Failure Modes & Recovery）
- **网络/依赖失败时预期表现**：（如展示重试态 Toast/ErrorView，乐观更新需回滚到点击前状态，严禁静默吞掉无反馈）
- **APM / 埋点要求**：（如关键失败需走既有错误日志/APM 上报，严禁静默 `catch`）

## 4. 修改禁区（Out of Scope / Do Not Touch）
- 严禁触碰的周边模块或公共基础库：

## 5. 移动端「破坏者（Saboteur）」重点攻击面提示
- **目标包名 / 页面入口**: `package_name` / `Activity or Flutter Route`
- **高危状态撕裂点**: （如：请求发起后 200ms 内旋转屏幕/切后台/极速返回；提交按钮连点竞态；中途飞行模式断网）
