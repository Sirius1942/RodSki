# RodSki 核心设计约束

**版本**: v11.16.0
**日期**: 2026-12-17

本文档记录 RodSki 框架的核心设计决策与约束规则，所有后续开发必须遵循。

> ⚠️ **不可违反约束**：本文档与 `TEST_CASE_WRITING_GUIDE.md` 是每个迭代的实现**绝对不能违反**的约束基准（详见附录 A）。

---

## 版本更新记录

| 版本 | 日期 | 主要变更 |
|------|------|---------|
| v11.16.0 | 2026-12-17 | 数据表 CSV 格式（SSPEC-019 C-1 / C-2，§2.1、§2.4.1、§7.3、§7.8.3、§11.1 同步）：与 `data.sqlite` 并存按模块二选一、推荐 CSV（`data/_tables.csv` + `<表名>.csv`）；同一模块两种同时存在报 `data_format_mixed`（SKI209）；`rodski data` 全部子命令支持 CSV（写操作保持行顺序、diff 最小），新增 `data format` / `data convert`，`rodski init` 默认 CSV（`--data-format sqlite` 旧格式）；两种格式运行时行为一致；17 个关键字、XSD 不变 |
| v11.15.0 | 2026-12-07 | 移动端 `launch` 实现（GitLab rodski#1，§1.3）：android / ios / harmony / mobile 模型按数据行 `app_package`（iOS `bundle_id`、鸿蒙 `bundle_name`）启动，可选 `app_activity` / `restart` / `clear_data`，iOS 不支持清数据并明确报错，不再静默成功；XSD 报错先给「文件:行号、元素路径、非法值」再给中文原因（rodski#2）；data.sqlite 表列不一致与 `type` 批量输入缺字段报错带模型名 / 元素名 / 列名与修复建议（rodski#3）；密文与脱敏（SREQ-012 / SSPEC-012 C-1～C-3，§4.8 新增）：`ENC:v1:<Fernet token>`、密钥 `RODSKI_SECRET_KEY` → `RODSKI_SECRET_KEY_FILE` → `~/.rodski/secret.key`、使用时解密（SKI103）、明文在日志 / 结果 / 报告中替换为 `***`；`rodski secret gen-key|encrypt|check`；lint R-4 明文密码 WARNING；新增依赖 `cryptography>=41` |
| v11.14.0 | 2026-12-03 | 鸿蒙 HarmonyOS NEXT 适配（REQ-019 / SREQ-010 / SSPEC-010；17 个关键字、`result.xsd` 不变）：`driver_type` / `Mobile.Platform` / `location@platform` / `--platform` / `gui_agent.platform` 新增 `harmony`，不认识的平台名报「不支持的平台」，不再退回 android（§11.1）；`app://harmony/{bundleName}[/{abilityName}]`（§1.3）；`model.xsd` 新增定位类型 `desc` / `description` / `type`（鸿蒙专用，§2.5.1）；HarmonyDriver（hmdriver2，可选依赖 `rodski[harmony]`）；设备号为 hdc 连接键，只有一台在线时自动选用；gui_step 后鸿蒙连接失效自动重连一次 |
| v11.13.0 | 2026-11-20 | GUI Agent 集成（REQ-018 / SSPEC-001-D，§25 新增；17 个关键字不变）：`case.xsd` 新增 `<description format="markdown">` 与 `<gui_step title timeout>`，只有描述的用例整条交 gui-agent 执行，`rodski run --by-description` 强制按描述执行；`model.xsd` `driver_type` 新增 `gui_agent`，未知 `driver_type` 加载即报错；感知后端 `gui_agent`（entry point，只在显式指定时使用）；多定位器 E-7 两层兜底（§2.5.4）；`result.xsd` 新增 `judged_by` / `ai_cause` / `agent_trace`；ERROR 计入退出码 1；截图外发须 `GUI_AGENT_ALLOW_SCREENSHOT_EGRESS=1`；能力 `gui-<os>`；`rodski[gui-agent]` 可选依赖 |
| v11.9.0 | 2026-10-19 | 计划级数据驱动（§7.8 新增，不新增关键字，`case.xsd` 不变）：`plan.xsd` `<case data_driven="表名">`；`data.sqlite` 新增 `table_kind='driver'` 数据驱动表（计划 / 用例 / 步骤对应关系表，只存 DataID）；用例保留基础 DataID，按 `表名.基础DataID` 列替换；实例 `用例ID[DataID]` 隔离；`--data-id` / `--exclude-data-id` 实例过滤可与 `@plan_id` 同用 |
| v11.11.0 | 2026-10-28 | 测试计划测试套与分发清单（REQ-016，§7.9 新增，不新增关键字，`case.xsd` 不变）：`plan.xsd` 新增 `<suite id title execute tags>` 与 `test_plan@max_parallel`；**套内顺序执行、套与套之间可并发分配**；用例能力 `requires`（web/android/ios/desktop）按整条用例聚合，混合用例不拆分；数据驱动实例跟随模板用例所在套；`rodski plan compile` 输出分发清单 `rodski.plan-manifest/1`（含 digest）；`rodski run @plan --suite / --expect-digest`；`--workers` 按套调度并受 `max_parallel` 限制（§23.3）；设备队列的调度单元从计划改为测试套，无需设备的套由本地 worker 执行（§11.5） |
| v11.10.0 | 2026-10-22 | `AutoWait` 默认值（REQ-015，Owner 决策，取代 v11.7.1）：**不设置或空值 = 默认最多等待 10000ms**，只有显式 `0` 关闭自动等待；所有 AutoWait（默认与显式、DOM / 原生 / 视觉）统一**每 1000ms 探测一次**（第一次立即探测）；SKI326 错误信息写明探测间隔与次数，使用默认值时标注"未设置，使用默认值"并提示配置位置；`rodski init` 模板写 `AutoWait=10000`（§13、§4.6.5、§7.4） |
| v11.10.0（文档修订） | 2026-10-22 | 按代码逐条核实补齐约束（不改变实现）：接口 Return 结构与"比较字段数为 0 即失败"（§3.2、§4.7.4）；`launch` 平台范围（§1.3）；新增 `assert` 约束（§1.6）、控制流容器约束（§7.2.1）、DB 关键字约束（§24）、错误码表（附录 B）、待 Owner 决定事项（附录 C）；条件分支表与评估失败语义（§12）；控制值表按关键字拆列（§4.1）；plan `kind=load` / `<debug>` / plan 生成命令（§7.7）；标出与约束不符的当前实现（O1~O11） |
| v11.8.1 ~ v11.8.32 | 2026-10-15 ~ 10-19 | iteration-66 修复 33 个"静默错误 / 与文档不符"缺陷（BUG-A01~A33），升级须知 18 项见 CHANGELOG [11.8.32]；对应约束：接口 verify 字段范围与 `status` 语义（§3.2、§4.7.4）、`NONE` 跳过（§4.1）、空串不清空输入框（§4.1）、条件分支求值（§12）、`key_press` 先聚焦（§1.2）、Web `launch` 只接受 http(s)（§1.3）、图片断言失败即 FAIL（§1.6）、`wait_for_response` 语义（§1.4）、selector 语义（§7.7）、plan 生成命令写 `file`（§7.7）、压测 `mode=browser` 报 SKI605（§21）、`data import` 校验字段集合（§2.4.1）；rodski-demo 按 `<环境>/<模块>` 重组（§14.2） |
| v11.8.0 | 2026-10-14 | REQ-012 调试：`--break-at` / `--start-from` / `--stop-at` / `--step-mode` / `--driver-level`；调试计划 `kind=scenario_debug/step_debug` 与 `<debug>`（§7.7）。调试参数的 selector 归属未定义（待 Owner 决定：O9） |
| v11.7.1 | 2026-09-30 | ~~`AutoWait` 取消隐含默认时长~~（v11.10.0 已取代）：**不设置或 `0` = 不自动等待**，要自动等待必须在 `globalvalue.xml` 显式写时长（如 `5000`）；`rodski init` 模板默认写 `AutoWait=5000`；rodski-demo 全部模块显式配置 |
| v11.7.0 | 2026-09-30 | 自动等待统一接管元素查找（不新增关键字，`case.xsd` / `model.xsd` 不变）：`DefaultValue.AutoWait`（毫秒）成为所有驱动、所有查找测试对象步骤（`type` 每个字段、`verify`、`get`、`clear`、`upload_file`、视觉定位）的唯一等待上限；§13 重写（原"智能等待"从未接通）；删除 `smart_wait_*` 等死配置；驱动禁止内部等待与 force/JS 降级；新增 SKI326 / SKI327 |
| v11.6.0 | 2026-09-29 | AI 编写效率、断言可靠性与执行性能（不新增关键字，`case.xsd` 不变）：`verify` 新增 `$count` / `$count_gte` / `$count_lte` / `$exists` / `$visible` 元素级操作符，0 匹配按实际数量 0 判定（§4.6）；UI 模型 `verify` 默认自动重试到期望值（自动等待 `DefaultValue.AutoWait`，毫秒，默认 5000——v11.7.1 起取消，v11.10.0 起默认 10000，§4.6.5）；`model.xsd` 新增定位类型 `page`（url/title/path/dialog）与 `<location frame="...">` 属性（§2.5.6）；原生 dialog 策略 `DialogPolicy`；`evaluate` 支持 `file:` 引用模块内脚本（§1.5）；`run` 内置函数 `save_auth_state` / `use_auth_state`（§1.4）；`WaitTime` 与 `step_wait` 统一为毫秒、`SessionMode` / `EvidenceMode` / `--workers` / `--report junit`（§7.4、§23） |
| v11.5.0 | 2026-09-29 | `case/` 支持任意多级嵌套目录，递归发现用例（§6.5 新增）；用例完整标识改为 `case_file + case.id`，ID 只要求文件内唯一（§7.2）；`result.xsd` 新增 `case_file`（§7.6）；`plan.xsd` 的 `case@file` 必填（单文件模块兼容例外）、新增 `case_dir`，`--case-id` 加入 `@plan_id` 互斥 selector 清单（§7.7）；结果目录按 `case/` 目录结构镜像，截图/录像路径随之改变（Agent 契约摘要） |
| v11.4.0 | 2026-09-27 | 业务模型场景法约束：Case 显式选择业务流、普通 SQLite Data/Verify 数据表、XML Schema 与 debug-only 独立执行边界 |
| v11.3.0 | 2026-09-14 | iOS 真机纳入设备发现（devicectl）、真机+模拟器混跑约束（§11.5 追加）、移动端导航两条硬约束（§11.5 追加） |
| v11.2.0 | 2026-09-10 | 移动端多设备并发约束（§11.5）：计划不可拆分、动态领取、`--udid` 覆盖顺序、并发端口分槽 |
| v9.2.3 | 2026-08-14 | 探索式测试架构约束、ConfigManager 序列化规范、Playwright 驱动初始化规范 |
| v7.1.1 | 2026-05-29 | 移动端测试能力、录像架构 |
| v6.0.0 | 2026-03-15 | data.sqlite 统一数据源 |

---

## 1. 关键字职责划分

### 1.1 三大核心关键字

| 关键字 | 职责 | 适用范围 |
|--------|------|---------|
| **type** | UI 批量输入 | PC Web / Android / iOS / 桌面端 — 所有 UI 平台统一 |
| **send** | 接口请求发送 | REST API 接口测试 |
| **verify** | 批量验证 | UI 验证 + 接口响应验证 — 通用 |

**约束**：

- `type` 只做 UI，`send` 只做接口，二者不混用
- `verify` 是通用的，按模型类别 `model@type`（`ui` / `interface` / `database`）决定实际值来源：`ui` 从界面读值，`interface` / `database` 从 `${Return[-1]}`（上一步 `send` / `DB` 的返回）读值。`model@type` 缺省时由元素推断：元素 `type="interface"` 或定位类型为 `field` / `static` → `interface`，否则 `ui`（`model_parser.py` `_infer_model_type`）。UI 模型用哪个驱动读值由 `model@driver_type` 决定（§11.1）
- 不存在 `http_get`、`http_post`、`http_put`、`http_delete`、`assert_json`、`assert_status` 等独立 HTTP 关键字

### 1.2 UI 原子动作不作为独立关键字

以下操作**不出现在 Case XML 的 action 属性中**，只能作为数据表字段值，由 `type` 批量模式自动识别执行：

```
click / double_click / right_click / hover / select【值】
key_press【按键】 / drag【目标】 / scroll / scroll【x,y】
```

**约束**：`SUPPORTED` 列表中不包含这些关键字，测试用例中不允许写 `click` 或 `hover` 等作为动作。

**动作值的执行规则**（`keyword_engine.py` `_execute_element_action`，已核实）：

1. 动作作用于该字段对应的模型元素，元素先经 AutoWait 定位（§13）。
2. `key_press【按键】`（v11.8.27）：驱动支持时**先聚焦该字段元素再按键**（iframe 内同样），不再发往当前焦点；macOS 上组合键中处于修饰位的 `Control`（如 `Control+A`）映射为 Playwright `ControlOrMeta`（按 Command 执行），单独按 `Control` 不映射（需 Playwright ≥ 1.45）。
3. `scroll` / `scroll【x,y】` 是页面级滚动（默认 `0,300`），不会把该元素滚入可视区。当前实现用 `startswith('scroll')` 识别，以 `scroll` 开头的普通文本（如 `scrolling`）会被当成滚动而不输入（代码缺陷，待修复：O13）。
4. iframe 内元素（`location@frame`，§2.5.6）支持 `click` / `double_click` / `right_click` / `hover` / `select【】` / `key_press【】` / 文本输入；写 `scroll` 或 `drag【】` 直接报参数错误（SKI312），不得静默忽略。
5. `vision` / `vision_image` 坐标命中的元素只支持 `click` / `double_click` / `right_click` / `hover` 与文本输入（点击聚焦 → 全选清空 → 输入）；其他动作值按文本输入处理（`_act_at_bbox`）。

### 1.3 navigate / launch — 应用启动（场景化双关键字）

**`navigate`** 和 **`launch`** 在功能上完全相同，都是"启动或切换到目标应用/页面"，只是适用场景不同：

| 关键字 | 适用场景 | 参数格式 | 行为 |
|--------|---------|---------|------|
| **navigate** | Web / Mobile | URL 地址或 App URI | 如果当前没有浏览器实例 → 自动通过 `driver_factory` 创建；如果已有浏览器实例 → 复用现有实例，导航到目标 URL。Mobile 场景下支持 App URI 格式启动原生 App |
| **launch** | Desktop (Windows/macOS) / Mobile（v11.15.0） | DataID（数据行给应用路径 / 包名等） | 如果应用未运行 → 启动应用；如果应用已运行 → 切换到该应用窗口。移动端可按数据行要求先重启 / 清数据再启动 |

**Mobile App URI 格式（v7.0.0）**：
- `app://android/{package}/{activity}` — 启动 Android App 指定 Activity
- `app://android/{package}` — 启动 Android App 默认 Activity
- `app://ios/{bundleId}` — 启动 iOS App
- `app://harmony/{bundleName}/{abilityName}` — 启动鸿蒙应用指定 Ability（v11.14.0）
- `app://harmony/{bundleName}` — 启动鸿蒙应用主 Ability（v11.14.0）

**约束**：
- `navigate` 替代了 `open`（已废弃）
- `navigate` 与 `launch` 是场景化的一对关键字，但在 `SUPPORTED` 中**各占一项**，17 个关键字的计数把二者分开计算（§5）
- 桌面端不使用 `navigate`；Web 不使用 `launch` 启动应用，避免语义混淆
- 移动端两种都可以：只需打开 App 用 `navigate app://...`；需要**重启**或**清数据**、或希望包名 / Activity 写在数据表里时用 `launch`（v11.15.0，GitLab rodski#1）

**`launch` 的平台范围（v11.8.26 起，已核实 `keyword_engine.py` `_kw_launch`、`playwright_driver.py` `launch`）**：

| 模型 | 行为 |
|------|------|
| Web 模型或 `model=""` | `data` 以 `http://` / `https://` 开头时等同 `navigate`（不推荐，应直接用 `navigate`）；应用名、其他协议、漏写协议一律报参数错误（SKI312），不得静默成功 |
| 桌面模型（`driver_type="windows"` / `"macos"`） | `data` 是 DataID，从该模型数据行的 `app_path` / `app_name` 字段读取目标；两者都缺报 SKI312 |
| 接口模型 | 报 SKI312，提示改用 `send` |
| 移动端模型（`android` / `ios` / `harmony` / `mobile`，v11.15.0） | `data` 是 DataID，从该模型数据行读取：android `app_package`（必填）/ `app_activity`（可选，`.Name` 相对包名、`com.x.ui.Name` 完整类名原样使用、留空 = 按包名启动默认入口）；ios `bundle_id`（必填）；harmony `bundle_name`（必填）/ `ability_name`。可选 `restart`、`clear_data`（真值 `true`/`是`/`1`/`yes`，假值 `false`/`否`/`0`/`no`/空/`BLANK`，其他值报 SKI312）。`restart`=先结束应用再启动；`clear_data`=清除应用数据（Android 先 Appium `mobile: clearApp`、失败再 `adb pm clear`；鸿蒙 `clear_app`）后启动，清数据本身会结束应用。**iOS 不支持 `clear_data`**，置真即报错（提示改用 `fullReset` 或重装）。缺必填字段、启动失败、清数据失败都报错（SKI302 / SKI312），不得静默成功（v11.15.0 前 `AppiumDriver.launch` 是空操作） |

### 1.4 run = 脚本调用能力

`run` 是与 `type`/`verify`/`send` 同级的通用关键字，为框架提供脚本调用能力：

**定义**：
- 在独立子进程中执行 Python 脚本
- 代码以工程形式组织在 `fun/` 目录下（与 `case/` 同级）
- 脚本 stdout 自动保存为步骤返回值（优先 JSON 解析）
- 目前仅支持 Python

**定位**：
- 是用例执行时预留的扩展能力
- 与其他关键字级别相同，任何平台都可使用
- 用于处理框架内置关键字无法覆盖的场景

**使用示例**：
```xml
<test_step action="run" model="" data="fun/utils/data_process.py"/>
```

**外部脚本约束**（`keyword_engine.py` `_kw_run`，已核实）：

- `model` 为 `fun/` 下的工程名（可空），`data` 为脚本路径，其后以空白分隔的部分作为命令行参数；`data` 开头的 `fun/` 前缀会被去掉，避免 `fun/fun/`。
- 脚本路径解析后必须位于模块 `fun/` 目录内，越界（`..`、绝对路径、符号链接指向外部）报 SKI312；文件不存在报 SKI312。
- 以当前 Python 解释器在子进程中执行，工作目录为工程目录（`model` 为空时为 `fun/`）；子进程设 `PYTHONUNBUFFERED=1`、`PYTHONIOENCODING=utf-8`，输出按 UTF-8 解码。
- 超时（v11.12.0）：`test_step` 的 `timeout` 属性（秒，> 0）优先，其次 `DefaultValue.RunTimeout`（秒），都不设为 300s；非法值报 SKI312。`timeout` 属性只能写在 `action="run"` 且调用外部脚本的步骤上，写在其他关键字上解析报错，写在内置函数调用上报 SKI312。超时报 SKI302，错误信息带超时前脚本已输出的 stdout / stderr。
- 退出码非 0 时步骤失败（SKI302）；错误信息带退出码以及 stderr、stdout 各自的末尾部分（各最多 30 行 / 3000 字符，被截断时注明），完整输出（每路末尾最多 20000 字符）写入执行日志。成功但有 stderr 时 stderr 以 INFO 写入日志；stdout 非空时优先按 JSON 解析后写入 Return，否则存原文本，stdout 为空时 Return 为 `None`。

**in-process 内置函数扩展点（v6.7.6）**：

`run` 在执行脚本前会先查找内置函数注册表。如果 `data` 匹配已注册的内置函数名，则在当前进程内直接调用（不走子进程）。

已注册内置函数（共 7 个，以 `rodski/builtin_ops/__init__.py` 的注册为准）：
- `mock_route(url_pattern, status=200, body='', content_type='application/json')` — Mock API 响应（仅 Playwright）。`url_pattern` 默认按 Playwright glob 匹配，`re:` 前缀表示正则。`headers` 参数在 XML 中无法传入（`run` 参数解析不支持字典字面量），不要使用
- `wait_for_response(url_pattern, timeout=30)` — 等待**调用之后**到达、URL **包含** `url_pattern`（子串匹配，不是 glob）的响应；`timeout` 单位为**秒**。调用前已返回的响应不会被匹配，触发请求的动作必须晚于本步骤开始（例如先用 `evaluate` 安排延迟请求）。只有 Playwright 超时才报"等待网络响应超时"，其他异常按原因报错。Return 为 `{url, status, body, json?}`（v11.8.28）
- `clear_routes()` — 清除所有 mock route（需 Playwright ≥ 1.29，否则返回 False）
- `start_js_coverage()` — 启动 JavaScript 代码覆盖率收集（仅 Playwright Chromium；非 Chromium 不抛异常，返回 `success=False` 与原因）
- `stop_js_coverage(output='coverage.json')` — 停止覆盖率收集并保存到文件（相对路径按当前工作目录解析；未启动或非 Chromium 时统计为空）
- `save_auth_state(name)` — 把当前浏览器 context 的 storage state（cookie + localStorage）以 `name` 保存到**本次 run 的内存**中（v11.6.0，仅 Playwright）
- `use_auth_state(name)` — 为**当前用例的新 context** 加载已保存的 storage state，之后可直接 `navigate` 到登录后的页面（v11.6.0，仅 Playwright）

`reset_request_log()` / `get_request_log()` **未实现、未注册**（待 Owner 决定实现或删除：O2）。当前调用它们会被当作 `fun/` 下的外部脚本，报 SKI312"代码文件不存在"；用例不得使用。

用法示例：
```xml
<test_step action="run" model="" data="mock_route(url_pattern='/api/users', status=200, body='{&quot;users&quot;:[]}')"/>
```

**约束**：内置函数需要访问进程内 driver 实例，因此不走子进程。扩展新内置函数通过 `builtin_ops/` 模块注册。调用内置函数时 `model` **必须为空**（`model=""`），否则 `model` 会被当作 `fun/` 下的工程名、按外部脚本处理。

**登录态复用约束（v11.6.0，`save_auth_state` / `use_auth_state`）**：

```xml
<!-- 登录用例：UI 登录后保存 -->
<test_step action="type" model="Login" data="L_ADMIN"/>
<test_step action="run" model="" data="save_auth_state(name='admin')"/>

<!-- 后续用例：pre_process 中先加载，再 navigate -->
<pre_process>
  <test_step action="run" model="" data="use_auth_state(name='admin')"/>
  <test_step action="navigate" model="" data="GlobalValue.Site.URL/home.html"/>
</pre_process>
```

1. 状态只保存在**本次 run 的内存**中，不写入结果目录、`data.sqlite` 或仓库，run 结束即失效，避免凭据残留。
2. `use_auth_state` 必须写在该用例第一个 `navigate` **之前**：它作用于当前用例即将创建的新 context；当前用例已经打开页面后再调用会报错并提示调整顺序。
3. 找不到命名状态时报错，提示需要先执行保存该状态的用例（配合 plan / 用例文件内顺序保证先后）。
4. 保存的是 context 级 storage state，不共享页面或内存变量；它是 §22「RuntimeContext 不跨 case 共享」之外唯一**允许依赖**的跨用例数据，且只能通过这两个内置函数显式传递（Return 历史 / set 变量当前实际会跨用例累积，但用例不得依赖，见 §22，待 Owner 决定：O1）。
5. `--workers N` 并行时状态按 worker 进程隔离：保存与使用该状态的用例必须位于同一个用例文件中（同文件用例在同一 worker 内顺序执行，见 §23.3）。

### 1.5 evaluate = 逃生舱（v11.6.0 明确）

`evaluate` 在 Web 页面执行 JavaScript，是**逃生舱**而非常规断言手段：

- 元素数量 / 存在 / 可见 / URL / 标题的断言**优先**使用 `verify` 原生断言（§4.6 操作符 + §2.5.6 `page` 定位类型）。`evaluate` 里写 `querySelectorAll(...).length`、`location.pathname` 做断言时，选择器失效往往静默通过，`rodski case lint` 会给出 WARNING。
- 原生弹窗优先使用 `DialogPolicy` 与 `page=dialog` 元素（§2.5.6），不要在 `evaluate` 中写 `window.confirm = ...` / `window.alert = ...` 垫片（lint WARNING）。
- **`file:` 引用脚本**：`data` 以 `file:` 开头时，从**模块目录**（`case/` 的上级）读取脚本文件内容执行，推荐放在 `fun/js/*.js`，从而绕开 XML 属性转义（`&&`、`<`、引号）：

  ```xml
  <test_step action="evaluate" model="" data="file:fun/js/check_rows.js"/>
  ```

  路径只允许位于模块目录内；绝对路径、`..` 越界或符号链接指向模块外时直接报错，不执行。脚本文件不存在时报错并给出解析后的路径。
- XML 解析失败且错误位置位于属性值内、含 `&` / `<` 时，报错附带提示：「属性中请写成 `&amp;&amp;`，或把脚本移到 `fun/js/*.js` 用 `file:` 引用」。

### 1.6 assert = 图片 / 视频视觉断言（v11.8.17 起失败即 FAIL）

`assert` 只做**图片 / 视频视觉断言**，不是值断言；值断言一律用 `verify`（§3.3、§4.6）。实现：`keyword_engine.py` `_kw_assert`、`core/assertion/`（已核实）。

```xml
<test_step action="assert" model="" data="assert[type=image,reference=login_ok.png,threshold=0.85]"/>
<test_step action="assert" model="" data="assert[type=video,reference=modal.png,video_source=recording,position=end]"/>
```

| 参数 | 适用 | 默认 | 说明 |
|------|------|------|------|
| `type` | 全部 | `image` | `image` \| `video`，其他值报 SKI312 |
| `reference` | 全部 | 必填 | 预期图片；相对路径以模块目录下 `images/assert/` 为根，也可写绝对路径；文件不存在时报错 |
| `threshold` | 全部 | `0.8` | 相似度阈值 |
| `scope` | 全部 | `full` | `full`（全屏）\| `element`（配合 `element_bbox=x,y,w,h`） |
| `wait` | 全部 | `0` | 单位**秒**（整数），`>0` 时在该时长内轮询；与 AutoWait（毫秒）无关，不受 AutoWait 控制（单位不统一，待 Owner 决定：O10） |
| `video_source` | video | `recording` | `recording`（本次录像）或视频文件路径 |
| `position` | video | `any` | `start` / `middle` / `end` / `any` |
| `time_range` | video | — | `start,end`（秒） |

约束：

1. 相似度低于 `threshold` **必须**抛 `AssertionFailedError`（SKI331），错误信息含相似度与阈值，步骤失败；不得只返回 False 记为 PASS。图片断言失败截图写入模块 `images/assert/failures/`，视频断言失败附录像路径。
2. 依赖 OpenCV / NumPy，缺失时报错提示安装（提示文案中的 `rodski[vision]` extra 当前未在 `pyproject.toml` 中定义，实际需手动安装 `opencv-python` 与 `numpy`——缺陷，待修复）。
3. `case.xsd` 的 `test_step` 没有 `condition` 属性，`assert` 不支持表达式断言（如 `${len(Return[-1])} == 5`）。
4. `model.xsd` 定义了元素子节点 `<assertion>`（`AssertionDetailType`），但当前运行时**不读取**该节点；断言参数只能写在步骤 `data` 中。

---

## 2. 数据表命名与引用规则

### 2.1 数据表文件组织方式

> **版本说明**：v6.0.0 之前，测试数据通过 `data.xml` / `data_verify.xml` 编写；v6.0.0 起完全废弃，统一使用 `data.sqlite`。

**实际实现**（v11.16.0 起两种格式按模块二选一，推荐 CSV；同一模块不能混用）：

```
CSV 格式（推荐）：
data/_tables.csv       ← 表登记（table_name,table_kind,model_name,row_mode,remark）
data/<表名>.csv        ← 每表一个文件（首列 DataID，可选第二列 _remark，其余为字段）
data/globalvalue.xml   ← 全局变量（独立）
旧格式：
data/data.sqlite       ← 测试数据文件（与 CSV 二选一）
data/globalvalue.xml   ← 全局变量（独立）
```

**约束**：
- 模型名与逻辑表名（`rs_datatable.table_name`）必须一致（`table_kind='data'` / `'verify'`）
- `table_kind` 只有三种：`data`（模型输入表）、`verify`（模型期望表，`模型名_verify`）、`driver`（数据驱动表，v11.9.0，见 §7.8）。`driver` 表不对应任何模型，只存 DataID，不得被 `type/send/verify/DB/business_call` 当作数据表读取
- 数据表格式按模块判断：`data/_tables.csv` 存在即 CSV，只有 `data.sqlite` 即 SQLite；两者同时存在报 `data_format_mixed`，不按优先级猜；`data.xml` / `data_verify.xml` 已在 v6.0.0 废弃
- 若 `data.xml` 或 `data_verify.xml` 存在，运行时报错，必须先执行 `rodski data import <module>` 迁移
- `globalvalue.xml` 不进入数据表，继续独立解析

### 2.2 验证数据表自动拼接 `_verify` 后缀

```
verify Login V001 → 自动查找表名为 "Login_verify" 的数据表
verify LoginAPI V001 → 自动查找表名为 "LoginAPI_verify" 的数据表
```

**注意**：验证数据表（`_verify` 后缀）与输入数据表统一存储在同一数据源（CSV 或 `data.sqlite`）中，`table_kind='verify'`。

`verify` 步骤的 `model` 必须写**模型名**（如 `Login`），不能写 `Login_verify`：框架按模型名查找模型定义，`Login_verify` 不是模型，会报"模型不存在"（SKI312）。

### 2.3 数据列只写 DataID

Case XML 的 data 属性中，只需要写 DataID，不需要写表名前缀：

```
✅ type  Login    L001      → 在逻辑表 `Login` 中查找 id="L001"
✅ send  LoginAPI D001      → 在逻辑表 `LoginAPI` 中查找 id="D001"
✅ verify Login    V001      → 在逻辑表 `Login_verify` 中查找 id="V001"

❌ type  Login    LoginData.L001   ← 不需要写表名
```

### 2.4 元素名 = 数据表字段名

模型 XML 中的 `element name` 必须与数据表 XML 中 `<field name="...">` 完全一致（区分大小写），这是 `type`/`send`/`verify` 批量模式的匹配基础。

### 2.4.1 数据表约束（CSV / SQLite 相同）

- 同一模块只允许一种格式（CSV 或 `data.sqlite`），混用报 `data_format_mixed`；`data.xml` / `data_verify.xml` 已废弃
- 同一逻辑表必须显式声明 schema，且所有数据行字段集合完全一致（CSV 表头即字段集合，每行列数必须与表头相同）
- 若 `data.xml` 或 `data_verify.xml` 存在，运行时立即报错，不加载任何数据
- v6.7.6 起，缺字段不再静默跳过，而是直接报错。必须显式填写 BLANK/NULL/NONE 表示跳过。CSV 空单元格等同空字符串（保证无损互转），`rodski data validate` 给出 `empty_cell` 警告
- **`rodski data import` 先校验后写入**（v11.8.23，A17）：写库前逐表检查各行字段集合，不一致时逐行报 `[SKI203] 表.行: missing=[...]`，整体不写入 `data.sqlite`，退出码 1。
- **行级编辑（v11.6.0）**：`rodski data set <module> <table> <data_id> field=value [...]` 修改已有行的字段值；`rodski data add-row` / `rodski data delete-row` 增删行。`set` 只能修改 schema 中已声明的字段（未知字段报错并列出合法字段）；`add-row` 必须提供完整字段集合（缺字段报错并提示填 BLANK/NULL/NONE）。这些命令直接写 `data.sqlite`，不引入任何文本数据源，修改期望值后可直接重跑，无需 `rodski data import`。

---

### 2.5 定位器类型（完整）

RodSki 的定位器类型以 `rodski/schemas/model.xsd` 的 `LocatorType` 枚举为准，分为传统定位器、页面属性定位器（`page`，v11.6.0）和视觉定位器三类。

### 2.5.1 传统定位器

| 类型 | 格式 | 说明 | 示例 |
|------|------|------|------|
| `id` | CSS ID | 转换为 `[id="值"]`（等价于 `#值`） | `<location type="id">username</location>` → `[id="username"]` |
| `class` | CSS Class | 转换为 `.值`；空格分隔的多个类名转换为 `.a.b`（同时具备） | `<location type="class">btn primary</location>` → `.btn.primary` |
| `css` | CSS 选择器 | 原样使用 | `<location type="css">input[name="user"]</location>` |
| `xpath` | XPath | 原样使用 | `<location type="xpath">//input[@id='user']</location>` |
| `text` | 文本匹配 | Playwright `text=...` | `<location type="text">登录</location>` → `text=登录` |
| `tag` | 标签名 | HTML 标签名选择器 | `<location type="tag">button</location>` → `button` |
| `name` | name 属性 | 按 name 属性定位 | `<location type="name">username</location>` |
| `static` | 静态值 | 字面量，不定位 | 用于接口 `_method` 等 |
| `field` | 字段映射 | 接口请求字段 | 用于接口 body/query |
| `predicate` | iOS NSPredicate 字符串 | **iOS 专用**，映射 Appium `IOS_PREDICATE` | `<location type="predicate" platform="ios">label == '登录'</location>` |
| `class_chain` | iOS XCUITest Class Chain | **iOS 专用**，映射 Appium `IOS_CLASS_CHAIN` | `<location type="class_chain" platform="ios">**/XCUIElementTypeButton[`label == '登录'`]</location>` |
| `desc` / `description` | 控件描述 | **鸿蒙专用**（v11.14.0），映射 hmdriver2 `description` | `<location type="desc" platform="harmony">提交</location>` |
| `type` | 控件类型 | **鸿蒙专用**（v11.14.0），映射 hmdriver2 `type`；鸿蒙下 `class` 等价于 `type` | `<location type="type" platform="harmony">Button</location>` |
| `page` | 页面属性名 | **Web 专用**（v11.6.0），值只能是 `url` / `title` / `path` / `dialog`，不定位 DOM 元素，见 §2.5.6 | `<location type="page">path</location>` |

**iOS 专用定位器说明（v7.2.x，WI-55）**：

- `predicate`：NSPredicate 字符串，功能与 Android resource-id 类似，可按属性精确匹配（`label == '登录'`、`type == 'XCUIElementTypeButton' AND enabled == true` 等），性能优于 XPath
- `class_chain`：XCUITest 原生路径语法，比 XPath 更快，支持索引和条件筛选

二者仅对 `platform="ios"` 的模型元素生效（通过 `location.platform="ios"` 声明），跨平台 `mobile` 模型可同时保留 Android id 定位器。

```xml
<!-- 跨平台模型示例：Android + iOS 并存 -->
<element name="loginBtn" type="mobile">
    <type>button</type>
    <location type="id" platform="android" priority="1">com.rodski.demo:id/loginBtn</location>
    <location type="id" platform="ios" priority="1">login_button</location>
    <location type="predicate" platform="ios" priority="2">label == '登录'</location>
    <location type="text" priority="3">登录</location>
</element>
```

### 2.5.2 视觉定位器

| 类型 | 格式 | 说明 | 示例 |
|------|------|------|------|
| `vision` | 语义描述 | 通过 rodski-perception 插件调用 VLM（默认 Qwen3-VL via ollama）语义匹配定位；移动端优先 Accessibility Tree 文本匹配 | `<location type="vision">登录按钮</location>` |
| `vision_image` | 参考图路径 | **rodski 核心** OpenCV 模板匹配（多尺度），离线、毫秒级、像素精确 | `<location type="vision_image">../assets/login_btn.png</location>` |
| `ocr` | 文字识别 | 通过注入的 OCR provider 识别文字定位（核心未内置 OCR 引擎，见下） | `<location type="ocr">登录</location>` |
| `vision_bbox` | 坐标定位 | 直接使用坐标 `x1,y1,x2,y2`，零依赖 | `<location type="vision_bbox">100,200,150,250</location>` |

**视觉定位器说明**：

- **`vision` 语义定位器（v7.1.0 重构）**：
  - 值为语义描述文本（如"登录按钮"、"搜索输入框"）
  - 通过 rodski-perception 插件（LocalBackend / RemoteBackend）调用 VLM 定位
  - 移动端优先通过 Accessibility Tree 文本匹配（快速路径），失败后降级到 VLM
  - **需要安装 perception 插件**：`pip install rodski[perception]` + 本地 ollama
  - 适用于：动态 ID/class 的元素、无明显属性的元素、跨语言测试、缺少参考图

- **`vision_image` 图片模板匹配定位器（v7.1.0 新增）**：
  - 值为参考图路径（相对 model.xml 目录或绝对路径，支持 `${var}` 变量）
  - 通过 OpenCV `matchTemplate` + 多尺度匹配 (TM_CCOEFF_NORMED)
  - **rodski 核心实现**，仅依赖 opencv-python，不需要 perception 插件
  - 默认相似度阈值 0.85，匹配延迟 < 50ms（1920×1080）
  - 适用于：UI 稳定、有参考截图、需要极速且像素级精度
  - 副产物：每次成功匹配产生（截图, element_type, bbox）三元组，可作为后续训练自有 YOLO 的标注数据来源

- **`ocr` 文字定位器**：
  - 值为要识别的文字内容
  - 不走 perception 插件；rodski 核心只提供 OCR provider 协议层（`vision/ocr_locator.py` 的 `OCRLocator`，v7.1.0 起与 OmniParser 解耦）。**当前实现**：核心未内置 OCR 引擎，未注入 provider 时调用报 RuntimeError
  - 适用于：按钮文字、标签、链接文字

- **`vision_bbox` 坐标定位器**：
  - 值为坐标 `x1,y1,x2,y2`（逗号分隔）
  - 无任何 AI 调用，性能最高
  - Web 用页面像素坐标，Desktop 用屏幕绝对坐标
  - 适用于：坐标固定的元素、调试兜底

**视觉定位器与 rodski-perception 插件的关系**：

```
┌─────────────┬─────────────────────────┬───────────────────┐
│ 定位器       │ 实现位置                │ 需要 perception ? │
├─────────────┼─────────────────────────┼───────────────────┤
│ vision      │ rodski-perception 插件   │ ✅ 是              │
│ vision_image│ rodski 核心 (OpenCV)    │ ❌ 否              │
│ ocr         │ rodski 核心 (provider)  │ ❌ 否              │
│ vision_bbox │ rodski 核心 (坐标解析)  │ ❌ 否              │
└─────────────┴─────────────────────────┴───────────────────┘
```

**正交原则**：rodski 核心不依赖 perception 插件。未安装 perception 时，`vision_image` / `ocr` / `vision_bbox` 仍可正常使用；仅 `vision` 在执行时报 `PerceptionUnavailableError`。

### 2.5.3 定位器格式约束

**格式规范**：
1. 所有定位器使用 `<location type="类型">值</location>` 格式
2. `type` 属性必须为 LocatorType 枚举值之一
3. 值写在 location 标签内容中
4. `<location>` 可选属性：`priority`（§2.5.4）、`platform`（android/ios/harmony）、`item`、`frame`（v11.6.0，iframe 内定位，§2.5.6）。这些属性只修饰定位方式，不改变「`<location>` 子节点是唯一格式」这一约束

**约束规则**：
```xml
<!-- ✅ 正确：完整格式（唯一支持的格式） -->
<element name="loginBtn" type="web">
    <type>button</type>
    <location type="id">loginBtn</location>
</element>

<!-- ❌ 已移除（v5.4.0）：简化格式不再支持 -->
<!-- <element name="loginBtn" type="id" value="loginBtn"/> -->

<!-- ❌ 错误：不要使用 locator 属性 -->
<!-- <element name="loginBtn" locator="vision:登录按钮"/> -->
```

> **⚠️ v5.4.0 变更**：简化格式 `type="定位类型" value="值"` 和 `locator="前缀:值"` 已从解析器中移除。所有定位器必须使用 `<location type="类型">值</location>` 子节点格式。

### 2.5.4 多定位器格式

每个元素可定义多个定位器。根据 `priority` 是否声明，**触发两种不同语义**：

#### 模式一：顺序回退（priority 各不相同，v6.x 已有）

```xml
<element name="loginBtn" type="button">
    <location type="vision_image" priority="1">../assets/login_btn.png</location>
    <location type="ocr"          priority="2">登录</location>
    <location type="vision"       priority="3">登录按钮</location>
</element>
```

**切换规则**：
1. 按 `priority` 从小到大依次尝试
2. 当前定位器定位失败时，自动切换到下一个
3. 所有定位器都失败时，抛出 `ElementNotFoundError`

**使用场景**：稳定主路径 + 柔性兜底。

#### 模式二：融合裁决（无 priority 或同 priority，v7.1.0 新增）

```xml
<element name="loginBtn" type="button">
    <location type="vision_image">../assets/login_btn.png</location>
    <location type="ocr">登录</location>
    <location type="vision">登录按钮</location>
</element>
```

**裁决规则**：
1. 所有定位器**并行**执行，各自得到 bbox + confidence
2. 计算两两 bbox 的 IoU，**IoU > 0.5 的归为一组（共识）**
3. 每组得分 = `Σ (confidence_i × weight[type_i])`
   - 默认权重：`vision_image`: 1.0，`ocr`: 0.8，`vision`: 0.6
   - element 的 `type` 属性（button/input/text/...）作为先验透传给 backend，与之一致的命中 +0.2 加成
4. 返回最高分聚类的中心点 + 综合 `confidence`
5. 所有定位器都失败 → `ElementNotFoundError`

**置信度判定**：
- 3 个定位器达成共识 → 高置信度（≥ 0.85）
- 2 个定位器共识 → 中置信度，记录偏离项供调优
- 0 个共识 → 取最高分单项，warning 日志

**使用场景**：UI 稳定性未知、需要更高定位精度、自动产出高质量标注数据用于未来训练 YOLO 等小模型。

**判定方法（解析层）**：
- 所有 `<location>` 都有显式 `priority` 且不全相同 → 模式一（实现只判断"不全相同"，部分相同的值按 priority 排序后顺序回退）
- 全部缺省 `priority` 或全部相同 → 模式二
- 部分有部分无 → 不允许混用：由 `ModelParser` 在加载模型时报 `ModelParseError`（SKI202）。XSD 无法拦截（`priority` 在 XSD 中有默认值 1），判定依据是 XML 中是否**显式写出** `priority`

#### E-7：非 GUI 定位器优先、vision 兜底（v11.13.0，DEC-20261120-3）

同一元素同时有 `vision`（GUI Agent / 感知后端看图定位）与其他定位器时，按两层执行：

1. **第一层**：除 `vision` 外的定位器（`id` / `css` / `xpath` / `text` / `ocr` / `vision_image` / `vision_bbox` …），按 `priority` 顺序（未写 priority 时按文档顺序），用本元素的 AutoWait 预算；
2. **第二层**：第一层等待超时或全部定位器当前驱动不支持时，改用 `vision` 兜底，**新开一个 AutoWait 预算**，日志 WARNING 记录切换原因。

| 写法 | 行为 |
|------|------|
| 不写 priority，混有 `vision` 与 `id`/`css` 等非视觉定位器 | 不做融合裁决，按上面两层执行 |
| 不写 priority，全是视觉类（`vision` / `ocr` / `vision_image` / `vision_bbox`） | 仍为模式二融合裁决（与 11.12.0 相同） |
| 显式 priority，`vision` 排在非 GUI 定位器之后（或之间） | 两层执行 |
| 显式 priority，`vision` 的 priority **小于全部**非 GUI 定位器 | 尊重作者显式顺序：按 priority 顺序回退，不分层（与 11.12.0 相同） |
| 只有一层（全是非 GUI 或只有 `vision`） | 与 11.12.0 相同 |

`GuiAgentError`（如未授权外发 `no_egress`）不进入重试，也不触发切换，直接判 ERROR。实现：`keyword_engine.py` `_run_element_layered` / `_fused_as_layered` / `_gui_explicitly_first`，测试 `tests/unit/test_locator_gui_fallback_order.py`。

### 2.5.5 示例对比

同一个登录按钮的四种定位方式：

```xml
<!-- 方式1: vision_image 图片模板匹配（v7.1.0 新增，rodski 核心，离线、极速） -->
<element name="loginBtn" type="button">
    <location type="vision_image">../assets/login_btn.png</location>
</element>

<!-- 方式2: vision 语义定位（需要 rodski-perception 插件 + ollama VLM） -->
<element name="loginBtn" type="button">
    <location type="vision">登录按钮</location>
</element>

<!-- 方式3: OCR 文字识别 - 识别"登录"二字 -->
<element name="loginBtn" type="button">
    <location type="ocr">登录</location>
</element>

<!-- 方式4: 融合裁决（v7.1.0 新增）- 三种定位器并行，共识裁决 -->
<element name="loginBtn" type="button">
    <location type="vision_image">../assets/login_btn.png</location>
    <location type="ocr">登录</location>
    <location type="vision">登录按钮</location>
</element>

<!-- 方式5: 坐标定位 - 固定位置兜底 -->
<element name="loginBtn" type="button">
    <location type="vision_bbox">100,200,150,250</location>
</element>
```

### 2.5.6 页面属性定位器 `page` 与 iframe 属性 `frame`（v11.6.0）

**`page` 定位类型**：在 UI 模型中声明「页面属性元素」，用普通 `verify` + 已有操作符断言页面状态，替代 `evaluate` 里的 `location.pathname` 等断言。

| 值 | `verify` 读取的实际值 | `type` 中该字段的含义 |
|----|------------------------|----------------------|
| `url` | 当前页面完整 URL | 只读，必须填 `BLANK` |
| `title` | `document.title` | 只读，必须填 `BLANK` |
| `path` | URL 的 pathname（不含 origin、query、hash），如 `/login.html` | 只读，必须填 `BLANK` |
| `dialog` | **最近一次**原生弹窗（alert / confirm / prompt / beforeunload）的文本；本用例尚未出现弹窗时为空字符串 | 为**下一次**出现的弹窗注册一次性处理器：`accept` / `dismiss` / `accept:输入文本`（prompt 用）；`BLANK` 表示不注册 |

```xml
<model name="PageInfo" type="ui">
    <element name="currentPath" type="web">
        <location type="page">path</location>
    </element>
    <element name="pageTitle" type="web">
        <location type="page">title</location>
    </element>
</model>

<!-- dialog 元素必须排在触发弹窗的元素之前（type 按模型元素顺序执行） -->
<model name="DialogPage" type="ui">
    <element name="dialog" type="web">
        <location type="page">dialog</location>
    </element>
    <element name="deleteBtn" type="web">
        <location type="id">deleteBtn</location>
    </element>
</model>
```

约束：

1. `page` 的值只能是 `url` / `title` / `path` / `dialog`，其他值在 XSD / ModelParser 阶段报错。
2. `page` 定位器不参与元素查找、自动等待（§13）和多定位器回退；同一 `<element>` 内不得与其他定位器混用，也不得带 `frame` 属性。
3. `$count` / `$count_gte` / `$count_lte` / `$exists` / `$visible` 不适用于 `page` 元素（它们不是 DOM 元素）；`page` 元素使用等值或 `$contains` 等已有操作符。
4. `dialog` 的一次性处理器只对下一次弹窗生效，用过即清除（用例结束时未被使用的处理器同样清除，不影响下一个用例）；未注册处理器时按全局 `DefaultValue.DialogPolicy`（`accept` | `dismiss` | `fail`，默认 `fail`，见 §7.4）处理。`fail` 时出现弹窗的步骤立即失败，错误信息包含弹窗文本，不会卡住等待，也不会静默吞掉。补充（已核实 `playwright_driver.py` `_on_dialog`）：`accept`（全局策略或一次性处理器未带文本）遇到 prompt 时**以 prompt 默认值确认**（v11.8.18，不再以空串确认）；`fail` 时框架先关闭弹窗，再由当前步骤抛 `UnexpectedDialogError`（SKI325，不参与 AutoWait 重试）。
5. UI 原子动作仍只写在数据表字段值中（§1.2）：`accept` / `dismiss` / `accept:文本` 是 `page=dialog` 字段的取值，不是关键字，也不是新的动作语法。

**`frame` 属性（iframe 内定位）**：

```xml
<element name="payBtn" type="web">
    <location type="css" frame="#payFrame">button.pay</location>
</element>

<!-- 多层嵌套：用 >> 串联，从外到内 -->
<element name="cardNo" type="web">
    <location type="css" frame="#outerFrame >> #payFrame">#cardNo</location>
</element>
```

1. `frame` 的值是定位 `<iframe>` 元素的 **CSS 选择器**；多层嵌套用 ` >> ` 从外到内串联。
2. 只对 Web DOM 定位类型（`id` / `class` / `css` / `xpath` / `text` / `tag` / `name`）有效；视觉定位器与 `page` 不接受 `frame`。
3. 读、写、计数（`$count` 等）都在该 frame 内进行；frame 本身找不到时按定位失败报错，并在错误信息中指出是哪一层 frame。
4. 不存在「切换 frame」的关键字或步骤（`switch_frame` 不是关键字），frame 只作为定位器属性声明在模型中。

---

### 2.6 Perception 插件机制（v7.1.0）

### 2.6.1 设计原则

**正交插件，rodski 核心不依赖**：

- rodski 核心**不依赖**任何 perception 实现。未安装任何 backend 时，rodski 其他能力（DB、Web、Mobile、Desktop、vision_image、ocr、vision_bbox）**全部正常**；仅 `<location type="vision">` 在执行时报 `PerceptionUnavailableError`。
- 未来新增 backend（如远程 omni、第三方 backend）**不需要修改 rodski 源码**——通过 Python `entry_points` 注册即可被发现。
- 接口契约稳定后，rodski 和 rodski-perception 可独立迭代版本。

### 2.6.2 抽象接口（rodski/vision/perception_interface.py）

```python
@dataclass
class PerceptionResult:
    bbox: tuple[int, int, int, int]   # 千分比 [0, 1000]
    coordinates: tuple[int, int]       # 像素坐标（中心点）
    target_description: str
    confidence: float | None = None
    consensus_count: int = 0           # 融合裁决中达成共识的 hint 数
    latency_ms: int = 0

class PerceptionBackend(ABC):
    name: str = "abstract"
    capabilities: set[str] = set()     # {"locate", "locate_many", "locate_fused"}

    @abstractmethod
    def is_available(self) -> bool: ...

    @abstractmethod
    def locate(self, image_path, description) -> PerceptionResult | None: ...

    def locate_many(self, image_path, descriptions) -> list[...]:
        """默认实现为多次 locate；backend 可重载为单次推理。"""

    def locate_fused(self, image_path, hints, element_type=None) -> PerceptionResult | None:
        """融合裁决：hints = [{'type': 'ocr'|'vision_image'|'vision', 'value': '...'}, ...]"""
```

### 2.6.3 插件发现（entry_points）

backend 项目通过 `pyproject.toml` 注册：

```toml
# rodski-perception/pyproject.toml
[project.entry-points."rodski.perception_backends"]
local = "rodski_perception.backend:LocalPerceptionBackend"

# 未来 - rodski-omni-client
[project.entry-points."rodski.perception_backends"]
remote = "rodski_omni_client.backend:RemotePerceptionBackend"
```

rodski 运行时通过 `importlib.metadata.entry_points(group="rodski.perception_backends")` 自动发现。

### 2.6.4 backend 选择策略

```
优先级：globalvalue.xml 显式指定 > local（自动发现） > remote（自动发现） > 报错
```

配置项（`perception_backend`：`local` | `remote`；`perception_model`：local 用，如 `qwen3-vl:2b`；`ollama_host`；`perception_server`：remote 用）。

**v11.13.0 起**：`perception_backend` 依次取 global_vars 顶层 → `DefaultValue` 组 → `gui_agent` 组（`keyword_engine.py` `_perception_config`），因此可以写在 `globalvalue.xml` 的 `DefaultValue` 或 `gui_agent` 组中；`perception_model` / `ollama_host` 等其余项取顶层或 `DefaultValue` 组。下面是 v11.12.0 及以前的情况（O5 其余部分仍待 Owner 决定）：

**v11.12.0 及以前的缺陷（待 Owner 决定配置所在组：O5）**：代码从 `global_vars` 的**顶层键**读取上述配置（`keyword_engine.py` `_locate_by_perception`），而合法的 `globalvalue.xml` 顶层只能是 `<group>`（顶层键即组名），因此**无法通过 globalvalue.xml 配置这些项**；`<global><var .../></global>` 写法不符合 `globalvalue.xsd`，加载时报 SKI204，不可使用。定案前请使用下面的环境变量。

环境变量：`RODSKI_PERCEPTION_BACKEND`（rodski 核心 `vision/registry.py` 读取）、`RODSKI_PERCEPTION_MODEL` / `OLLAMA_HOST`（rodski-perception local backend 读取）。`RODSKI_PERCEPTION_SERVER` 当前无读取点（remote backend 未实现）

### 2.6.5 内置 backend

| backend | 来源项目 | 实现 | 状态 |
|---------|---------|------|------|
| `local` | rodski-perception | 本地 ollama + Qwen3-VL（默认 2B） | v7.1.0 交付 |
| `remote` | rodski-omni-client（独立项目） | HTTP 调用 omni 服务端 | v7.1.0 仅契约，实现后置 |
| `gui_agent` | rodski 自带（`vision/backends/gui_agent_backend.py`，entry point `rodski.perception_backends`），依赖 `rodski[gui-agent]` | 截图交 rodski-gui-agent SDK `locate` | v11.13.0；**只在显式指定时使用**（`perception_backend=gui_agent`，可写在 `DefaultValue` 或 `gui_agent` 组，或环境变量 `RODSKI_PERCEPTION_BACKEND`），不参与自动选择；未授权外发 → ERROR（`ai_cause=no_egress`） |

### 2.6.6 安装方式

```bash
# 仅核心（vision_image / ocr / vision_bbox 可用，vision 不可用）
pip install rodski

# 核心 + 本地 perception
pip install rodski[perception]
brew install ollama && brew services start ollama
ollama pull qwen3-vl:2b

# 核心 + 远程 perception（未来）
pip install rodski[perception-remote]
# 配置 perception_server 地址
```

### 2.6.7 与定位器的对应关系

| 定位器 | 是否走 backend | 走哪个接口 |
|--------|---------------|-----------|
| `vision_bbox` | ❌ 不走 | 直接解析坐标 |
| `vision_image` | ❌ 不走 | rodski 核心 ImageTemplateMatcher (OpenCV) |
| `ocr` | ❌ 不走 | rodski 核心 OCRLocator |
| `vision` (单 location) | ✅ 走 | `backend.locate()` |
| 多 location 顺序回退 (有 priority) | 各自走自己的路径 | 仅 vision 那一项走 backend |
| 多 location 融合裁决 (无 priority) | ✅ 走 | `backend.locate_fused(hints)` |

### 2.6.8 错误处理约束

- 未安装 backend + 用 `vision` → `PerceptionUnavailableError`（含安装指引），**不允许**抛 `ImportError` 栈
- 已安装 backend + ollama 不可达 → `OllamaUnreachableError`（含启动指引），CLI 退出码 3
- 融合裁决所有 hints 都失败 → 返回 `None`，由 driver 抛 `ElementNotFoundError`
- `vision_image` 参考图不存在 → 明确文件路径错误，**不允许**抛 OpenCV 底层栈

详细设计见 `.pb/specs/v7.1.0-perception-design.md`。

---

### 2.7 业务模型（Business Model）约束

业务模型是基于黑盒测试场景法的业务流程图，不是普通工作流执行器，也不是测试用例集合。必须遵守以下约束：

1. **职责分离**：业务模型定义业务节点、条件边、结束节点以及有稳定 ID 的基本流/备选流/异常流；Case 定义本次测试意图、输入数据和期望结果。业务模型不得把“选择 flow”实现为跳过条件判断或强制改道。
2. **显式路径选择**：Case 只有在 `business_call` 中同时指定 `ref`、`flow`、`input`、`expect` 才能正式执行业务模型。`flow` 是测试目标和断言，实际路径必须由节点执行结果与条件边自然决定；实际路径与目标路径不一致时，Case 必须失败。
3. **必须嵌套执行**：业务模型不得作为无测试意图的独立正式测试计划自动执行；正式运行必须嵌套于 Case。独立 `business` CLI 仅用于 list、validate、graph、coverage 和 debug，不构成正式测试结果。
4. **数据唯一来源**：业务模型输入和输出只能使用 RodSki 现有 SQLite `data.sqlite` 的普通 Data/Verify 逻辑表。业务 XML 不得重复声明 `username`、`password`、端口或自定义字段；业务模型名与数据表的对应关系必须明确，字段由数据表定义。
5. **XML Schema 强校验**：业务 XML 必须通过 `business.xsd`；根元素、模型 ID、节点 ID、边引用、条件边、流程类型、flow 路径以及 `business_call` 的必填属性必须满足 Schema 和静态图校验。流程图不得含环、不可达节点或悬空引用。
6. **可追溯结果**：执行结果必须记录目标 flow、实际路径、输入/期望数据引用及路径/字段断言结果；coverage 只能从正式 Case 结果汇总，不能用模型静态定义冒充执行覆盖。
7. **目录与表名约定**：业务模型放在测试模块下可选的 `business/*.xml`（`business_model@id` 在模块内唯一）。模型 `B` 的输入表固定为普通 `B`（`table_kind='data'`），期望表固定为 `B_verify`（`table_kind='verify'`）；`expected_path` 是 Verify 表保留字段，与实际路径比较。禁止业务专用元表或额外 `table_kind`。（v11.9.0 的 `driver` 表属于测试计划的数据驱动，Web / 接口 / 业务用例通用，不是业务专用元表，见 §7.8.6。）
8. **不新增关键字**：`<business_call>` 是 Case 结构元素（与 `scenario`/`if`/`loop` 同级），不属于 SUPPORTED 关键字；节点内步骤必须复用现有 `test_step` 与关键字实现，不得为业务模型另造关键字体系。
9. **浏览器判定与业务模型一致**（v11.16.0）：`rodski run` 判断是否启用浏览器时，除用例自身的 `test_step` 外，还展开 `<business_call>` 引用的 `business/*.xml`（按 `business_model@id`，含三阶段 / `scenario` / `if` / `loop` 内），对业务模型节点步骤应用与普通步骤相同的 driver_type 跳过规则（唯一实现在 `core/browser_need.py`，`rodski_cli/run.py` 与 `ski_run.py` 共用）。
9. **确定性分支**：图必须单入口、无环、无不可达节点；多出边节点的每条出边都必须有 `condition`。边条件只允许白名单 AST（比较、`and/or/not`、常量、`${Business.Actual.*}` 等变量），禁止 `eval` 或任意代码。运行时每个节点的出边必须恰好命中 1 条，0 条或多条均失败，不得默认取第一条。
10. **校验先于副作用**：Schema 校验和图静态校验必须在启动浏览器、调用接口或执行脚本之前完成；定义无效时不得产生任何外部副作用。
11. **flow 类型**（`business.xsd` `FlowTypeName`，已核实）：`basic`（基本流）/ `alternative`（备选流）/ `exception`（异常流）/ `boundary`（边界流）四种。`business_model@lifecycle`（字符串）与 `@idempotent`（布尔）是 XSD 允许的描述性属性，当前运行时**不读取**。
12. **期望比较**（`business_model.py` `execute`）：`expect` 行的**每一列**都与实际输出按字符串比较（实际输出可以多于期望列，即按期望列取子集比较）；`expected_path` 列与实际路径（`节点>节点`）比较。BLANK / NULL / NONE 在业务期望表中**不作控制值处理**，会按字面字符串比较。
13. **节点步骤的关键字校验**：节点内 `test_step@action` 在 `business.xsd` 中是 `xs:string`，当前**没有**在执行前对照 SUPPORTED 校验，写错的关键字要到执行该节点时才报 `UnknownKeywordError`（SKI311），此前节点的副作用已经产生。这违反第 10 条，属当前实现缺陷（待修复）。
14. 业务 XML 不符合 XSD 时抛 `BusinessModelParseError`（无 SKI 码，见附录 B）。

## 3. 接口测试设计约束

### 3.1 接口模型定义请求属性

接口模型在 model.xml 中通过特殊命名的元素定义 HTTP 请求属性：

| 元素名 | 作用 | 说明 |
|--------|------|------|
| `_method` | 请求方式 | GET / POST / PUT / DELETE，模型中定义默认值 |
| `_url` | 请求地址 | 绝对 URL 或相对路径 |
| `_header_*` | 请求头 | 如 `_header_Authorization`、`_header_Content-Type` |
| 其他元素 | 请求体字段 | POST/PUT/PATCH → JSON body；其余方法（GET/DELETE 等）→ 查询参数 |

**send 的隐含行为**（`keyword_engine.py` `_batch_send`，已核实）：

- 字段值先做 `${...}` 解析，再去掉首尾空白；空串或只含空格的值**不发送**；以 `[` / `{` 开头的值尝试按 JSON 解析后发送。
- 数据行未写某个模型元素时，使用模型元素自带的值（如 `_method` / `_url` 的默认值）。
- 当前 Web 驱动有 `get_cookies()` 时，`send` 会**自动携带浏览器 cookies**（共享 UI 登录态）；同一用例先 UI 登录再 `send`，请求会带上登录 cookie。
- `_url` 缺失报 SKI312；网络层异常报 SKI302。

### 3.2 send 的响应存储格式

`send` 的 Return 由 `rodski/api/rest_helper.py` 的 `build_http_result()` **唯一组装**（`send` 与压测驱动共用，v11.8.12 起）：

| 响应体 | Return |
|--------|--------|
| JSON 对象 | 字段平铺到顶层，另加 `status` = HTTP 状态码：`{"status": 200, "token": "abc123", ...}` |
| JSON 对象且自带 `status` 字段 | 顶层 `status` **仍是 HTTP 状态码**，不被覆盖；完整响应体放在 `body` 下，用 `body.status` / `${Return[-1].body.status}` 读取响应体的 status |
| 非对象 JSON（数组、数字）或文本 | `{"status": <HTTP 码>, "body": <响应体>}` |
| 空响应（空串 / `null` / `{}`） | 只有 `status` |

约束：`status` **恒为 HTTP 状态码**；任何组装 Return 的代码不得另写一套逻辑。模型声明了 `<auto_capture trigger="send">` 时，提取结果写入同一条 Return 的 `_capture` 字段（不新增 Return 条目）。

### 3.3 verify 的接口验证

`verify` 在接口场景下从 `${Return[-1]}`（即 `send` 的响应）读取实际值，与 `_verify` 数据表中的期望值逐字段比较。`_verify` 数据表中 `status` 列用于验证 HTTP 状态码（§3.2）。比较的字段范围见 §4.7.4 第 6 条：只比较 `_verify` 行中写出、且模型已声明的字段（`status` 例外，恒比较），`_` 前缀控制元素不比较；参与比较的字段任一不一致立即判定该步骤失败（SKI331），并使 case FAIL；**参与比较的字段数为 0 时同样失败**（§4.7.4 第 7 条）。接口 verify 不自动重试，只比对一次（§4.6.5）。

---

## 4. 特殊值约定

### 4.1 数据表中的控制值

按关键字与模型类别分别核实（`keyword_engine.py`：`_batch_type`、`_batch_send`、`_verify_fields_once`、`_batch_verify_db`）。BLANK / NULL / NONE 判断时忽略大小写与首尾空白。

| 值 | `type`（UI） | `send`（接口） | `verify` UI 模型 | `verify` 接口模型 | `verify` DB 模型 |
|----|-------------|---------------|------------------|-------------------|------------------|
| 空串 | 跳过，**不清空**输入框（v11.8.21） | 不发送该字段 | 期望实际文本为空串 | 期望空串（实际值为 null 时也视为空串） | 期望空串（实际值为 null 时也视为空串） |
| 只含空格 | 照常输入这些空格 | 不发送该字段 | 期望该空格串 | 期望该空格串 | 期望该空格串 |
| `BLANK` | 跳过 | 发送空字符串 | 跳过该字段 | 期望空字符串 | 跳过该字段 |
| `NULL` | 跳过 | 发送 `null` | 跳过该字段 | 期望 null | 期望 null |
| `NONE` | 跳过 | 不发送该字段 | 跳过该字段 | 跳过该字段（v11.8.15） | 跳过该字段 |
| `.Password` 后缀 | 去掉后缀后输入，日志显示 `***` | 无特殊处理，原样发送（含后缀） | — | — | — |

- 依赖"空串清空输入框"的写法必须改为显式 `clear` 步骤（§4.1 不提供清空语义）。
- 跳过的字段不计入"比较字段数"；一行全部被跳过时按 §4.7.4 第 7 条失败。
- **`.Password` 脱敏范围（待 Owner 决定：O8）**：当前只有 `execution.log` 脱敏（v11.8.22）；`type` 写入的 Return、`execution_summary.json` 中仍是**带后缀的明文**。
### 4.2 Return 引用

- `${Return[-1]}`、`${Return[0]}` 等只应出现在**数据表 XML 的 field 值中**
- 使用的标准格式是 `${Return[x]}`：负索引从最近往前数，`-1` 是最近一次写入的返回值（上一个步骤的结果），`-2` 是再往前一个，以此类推；正索引从 Return 历史的**第一个**返回值开始数，`${Return[0]}` 是历史中的第 1 个返回值（不是"当前步骤"）。
- **Return 历史的范围（待 Owner 决定：O1）**：§22 规定每个 case 独立；**当前实现**中 Return 历史与 `set` 变量在同一次 run 内**跨用例累积**，只在数据驱动实例开始（§7.8.5）或驱动重建导致 KeywordEngine 重建时清空，因此 `${Return[0]}` 实际指"本次 run（或最近一次重建后）的第 1 个返回值"。定案前用例不得依赖跨用例的 Return / set 值，也不要使用正索引。
- 同一步骤可能写入不止一条 Return：`type` 所用模型声明了 `<auto_capture trigger="type">` 时，先写入输入值，再写入提取结果（`${Return[-1]}` 是提取结果，`${Return[-2]}` 是输入值）。
- 不要写在 Case XML 的 data 属性，否则会在进入关键字前被替换成字符串
- **与动态步骤的关系**：在「固定 + 动态」混合执行模型下，`${Return[-1]}` 的语义**仅绑定固定步骤管线**（见第 8 节）；动态插入步骤**暂不参与** `Return` 解析链，数据表中亦**不得**依赖动态步骤上的 `${Return[...]}`（见第 8.4 节）,但是动态步骤每一步的返回值也需要保存，区别于静态步骤的返回值

**暂停 / 插入**不改变上述「固定管线」语义：`${Return[-1]}` 仍指「最近一次完成执行的固定步骤」的返回值（插入步是否入栈见 8.4；若未入栈，则与插入前一致）。

### 4.3 verify 数据表中 ${Return} 的使用限制

**禁止：接口/DB 模型的 _verify 表中使用 ${Return[-1]}**

verify 对接口和数据库模型的实际值**自动从 Return[-1] 提取**（按模型元素的 locator 字段匹配）。
如果期望值也写 ${Return[-1]}，则期望值和实际值取自同一数据源，比较结果永远相等，
断言失去验证价值（"空校验"）。

**v6.7.6 起，此检查为硬性约束：框架检测到接口/DB _verify 表中存在 ${Return[-1]} 时直接失败（不再仅警告）。**

```xml
<!-- 禁止：接口/DB verify 的期望值引用 Return[-1]（自己比自己） -->
<datatable name="LoginAPI_verify">
  <row id="V001">
    <field name="token">${Return[-1].token}</field>    <!-- 空校验 -->
  </row>
</datatable>

<!-- 正确：写明具体的期望字面值 -->
<datatable name="LoginAPI_verify">
  <row id="V001">
    <field name="token">demo_token_123</field>         <!-- 真正断言 -->
  </row>
</datatable>
```

**允许：UI 模型的 _verify 表中引用 ${Return[-N]}（N >= 2 或跨模型）**

UI verify 的实际值从页面元素读取（不从 Return 取），期望值引用前序步骤的
Return 做跨源比对，这是合法的断言。

```xml
<!-- 允许：UI verify 的期望值引用前序步骤结果做跨源比对 -->
<datatable name="PageDisplay_verify">
  <row id="V001">
    <field name="displayToken">${Return[-2].token}</field>  <!-- 页面值 vs 接口值 -->
  </row>
</datatable>
```

**判断规则**：
- verify 模型的 `__model_type__` 为 `interface` 或 `database` → 禁止 `${Return[-1]}`
- verify 模型的 `__model_type__` 为 `ui` → 允许（实际值来源不同）

### 4.4 内置函数（v11.0.0）

支持 `${函数名(参数...)}` 格式的内置函数调用，运行时动态求值。

**v11.0.0 新增 5 个文本处理函数，当前共 15 个函数**（清单以 `rodski/data/builtin_functions.py` 的注册表为准）。

#### 4.4.1 支持的内置函数清单

**数据生成**（每次求值都不同 → 不可写在 Case XML `data` 属性，见规则 5）：
- `random(type, ...)` - 生成随机数据
- `date(type, ...)` - 获取时间数据
- `timestamp()` - Unix 时间戳（秒）
- `timestamp_ms()` - Unix 时间戳（毫秒）
- `timestamp36()` - 毫秒时间戳的 36 进制大写

**文本处理**（纯函数 → 可写在 Case XML `data` 属性）：
- `encodeURI(value)` / `encodeURIComponent(value)` - URL 编码
- `decodeURI(value)` - URL 解码
- `toUpperCase(text)` / `upper(text)` - 转大写（`upper` 为旧名，保留兼容）
- `toLowerCase(text)` / `lower(text)` - 转小写（`lower` 为旧名，保留兼容）
- `toString36(number)` - 转 36 进制（大写）
- `urlencode(value)` - `encodeURI` 的旧名，保留兼容
- `concat(str1, str2, ...)` - 字符串拼接（推荐用模板语法代替）

#### 4.4.2 `random(type, ...)` 可用 type

| type | 参数 | 说明 |
|------|------|------|
| `int` | min, max 或 length（单参数=位数） | 随机整数 |
| `float` | min, max, precision（默认2） | 随机浮点数 |
| `str` | length（默认8） | 随机字母数字串 |
| `digits` | length（默认6） | 纯数字串 |
| `phone` | 无 | 随机中国手机号 |
| `email` | 无 | 随机邮箱 |
| `choice` | 候选值列表 | 随机选取一个 |
| `uuid` | 无 | UUID v4 |

#### 4.4.3 `date(type, ...)` 可用 type

| type | 参数 | 说明 |
|------|------|------|
| `now` | format（可选） | 当前日期时间 |
| `today` | format（可选） | 当前日期 |
| `time` | format（可选） | 当前时间 |
| `timestamp` | 无 | Unix 时间戳（秒） |
| `timestamp_ms` | 无 | Unix 时间戳（毫秒） |
| `offset` | 偏移值, format（可选） | 日期偏移（数字=天，数字+h=小时） |

#### 4.4.4 新增函数使用示例

```xml
<!-- 1. URL 编码（高频场景） -->
<field name="_url">/api/list?store=${encodeURI(${storeId})}&amp;limit=50</field>

<!-- 2. 唯一编号生成（分步）—— 时间戳取自数据表，纯函数部分写在用例里 -->
<!--    data.sqlite 字段值： -->
<!--    orderId: ORD_${date(timestamp, %Y%m%d)}_${random(digits, 4)} -->
<!--    用例里再做纯函数加工： -->
<test_step action="set" model="" data="base36=${toString36(${Return[-1].orderId})}"/>
<test_step action="set" model="" data="uniqueId=${toUpperCase(${base36})}"/>

<!-- 3. 字符串拼接（现有能力） -->
<field name="orderId">ORD_${date(today, %Y%m%d)}_${random(digits, 4)}</field>
<!-- 输出示例：ORD_20260831_3847 -->

<!-- 4. URL 解码 -->
<field name="decodedUrl">${decodeURI(${encodedUrl})}</field>
```

> 注意示例 2：`${date(...)}` / `${random(...)}` 是**数据生成类**，不能写在 Case XML 的
> `data` 属性里（规则 5），所以它们留在数据表字段值中；`set` 只做纯函数加工。

#### 4.4.5 字符串拼接

`${...}` 可出现在字段值任意位置，前后可拼接静态文本，多个函数可串联：

```
user_${random(int, 4)}                    → user_3847
ORD_${date(today, %Y%m%d)}_${random(digits, 4)}  → ORD_20260512_3847
test_${random(str, 6)}@example.com        → test_aB3kP9@example.com
/api/search?q=${encodeURI(${keyword})}    → /api/search?q=hello%20world
```

#### 4.4.6 约束

1. **函数清单受控** — 当前 15 个函数（数据生成 5 + 文本处理 10），新增需架构评审
2. **不支持嵌套**（v11.0.0 强化） — `${encodeURI(${toUpperCase(x)})}` 不允许，使用分步 `set` 代替：
   ```xml
   <!-- 错误：嵌套函数 -->
   <!-- <field name="value">${encodeURI(${toUpperCase(${storeId})})}</field> -->
   
   <!-- 正确：分步替代 -->
   <test_step action="set" model="" data="upperStoreId=${toUpperCase(${storeId})}"/>
   <test_step action="set" model="" data="encodedStoreId=${encodeURI(${upperStoreId})}"/>
   ```
3. **纯函数无副作用** — 内置函数只生成值，不修改任何状态
4. **运行时求值** — 每次执行时重新计算，不缓存结果
5. **按确定性分域使用**（v11.3.0 明确） — 内置函数分两类，**能写在哪儿取决于它是否可复现**：

   | 类别 | 函数 | 性质 | 数据表字段值 | Case XML `data` 属性 |
   |------|------|------|:---:|:---:|
   | **数据生成** | `random` `date` `timestamp` `timestamp_ms` `timestamp36` | 每次求值都不同 | ✅ | ❌ **报错** |
   | **纯函数** | `encodeURI` `encodeURIComponent` `decodeURI` `toUpperCase` `toLowerCase` `toString36` `upper` `lower` `urlencode` `concat` | 同输入同输出 | ✅ | ✅ |

   **数据生成类为什么不能在 Case XML**：用例会不可复现。`loop` 每轮重新解析、失败重跑重新解析，同一用例两次跑出不同的值；而 `result.xml` 的步骤记录里 `data` 是空的（不落解析后的值），事后无从对账。它们应写在 data.sqlite 字段值中 —— 数据行本就是「执行时现取」的语义。

   **纯函数类为什么必须能在 Case XML**：`set` 的表达式只能来自 Case XML 的 `data` 属性（§4.4.4 示例 2/3、§4.4.6 规则 2 的分步写法都依赖它）。禁掉等于砍掉 v11.0.0 的表达式能力。

   对未注册的函数名（如 `${randomm(...)}`）本层不报错 —— 它不是内置函数调用，原样保留为普通文本（`data_resolver.py` `_resolve_functions`），拼写错误不会被发现，编写时需自查。
6. **解析优先级** — `${Return[N]}` 优先于内置函数，内置函数优先于 `${var}` 变量引用
7. **转义** — 需要字面量 `${` 时使用 `$${` 转义（`$${random(int, 1, 9)}` 不会被当作调用，也不会因规则 5 报错）

### 4.5 数组路径访问（v11.0.0）

`${Return[-1]}` 引用支持数组访问语法，用于从接口返回值中提取数组元素。

#### 4.5.1 支持的语法

| 语法 | 说明 | 示例 |
|------|------|------|
| `[n]` | 数组下标（0-based，支持负索引） | `${Return[-1].data[0].name}` |
| `.first()` | 取第一个元素（等价 `[0]`） | `${Return[-1].data.first().id}` |
| `.last()` | 取最后一个元素（等价 `[-1]`） | `${Return[-1].items.last().price}` |
| `.length` | 数组长度（返回整数） | `${Return[-1].data.length}` |

#### 4.5.2 使用示例

```xml
<!-- 场景 1：查列表取第一个元素 -->
<test_step action="send" model="ListBrands" data="D001"/>
<test_step action="set" model="" data="brandId=${Return[-1].data.data[0].id}"/>
<!-- 或使用 .first() 简写 -->
<test_step action="set" model="" data="brandId=${Return[-1].data.data.first().id}"/>

<!-- 场景 2：数组长度判断（结合断言操作符） -->
<test_step action="send" model="ListBrands" data="D001"/>
<test_step action="verify" model="ListBrands" data="V001"/>
<!-- _verify 表中：data.data.length 字段值为 {"$gt": 0} -->

<!-- 场景 3：多级嵌套 -->
<test_step action="send" model="GetOrders" data="D001"/>
<test_step action="set" model="" data="firstProductId=${Return[-1].orders[0].items.first().productId}"/>

<!-- 场景 4：取最后一个元素 -->
<test_step action="send" model="GetHistory" data="D001"/>
<test_step action="set" model="" data="latestTimestamp=${Return[-1].records.last().timestamp}"/>
```

#### 4.5.3 错误处理

- **索引越界**：返回 `None`（不抛异常），后续引用该值时可能导致空值错误
- **对非数组使用数组操作**：返回 `None`
- **空数组**：`.first()` 和 `.last()` 返回 `None`，`.length` 返回 `0`

```xml
<!-- 数组只有 2 个元素，访问 [5] -->
<test_step action="set" model="" data="value=${Return[-1].data[5]}"/>
<!-- value = None，后续使用会报错 -->

<!-- 正确做法：先判断长度 -->
<test_step action="verify" model="Response" data="V001"/>
<!-- V001: data.length 字段值为 {"$gte": 6} -->
<test_step action="set" model="" data="value=${Return[-1].data[5]}"/>
```

### 4.6 断言操作符（v11.0.0，v11.6.0 扩展）

`verify` 关键字支持断言操作符，用于非等值比较（数值比较、包含检查）以及元素级原生断言（数量、存在、可见）。

#### 4.6.1 支持的操作符（10 个）

**数值比较**（4 个）：
- `$gt` - 大于 (greater than)
- `$gte` - 大于等于 (greater than or equal)
- `$lt` - 小于 (less than)
- `$lte` - 小于等于 (less than or equal)

**包含检查**（1 个）：
- `$contains` - 字符串包含或数组包含元素

**元素级原生断言**（5 个，v11.6.0，仅适用于 UI 模型的 DOM 元素）：

| 操作符 | 含义 | `_verify` 字段值示例 |
|--------|------|------------------------|
| `$count` | 定位器匹配的元素数量等于 N | `{"$count": 10}` |
| `$count_gte` | 匹配数量 ≥ N | `{"$count_gte": 1}` |
| `$count_lte` | 匹配数量 ≤ N | `{"$count_lte": 5}` |
| `$exists` | 元素存在（`true`）/ 不存在（`false`） | `{"$exists": true}` |
| `$visible` | 元素可见（`true`）/ 不可见或不存在（`false`） | `{"$visible": false}` |

**防静默通过（硬约束）**：元素级断言在定位器匹配 0 个元素时，一律按「实际数量 0 / 不存在 / 不可见」判定，**不存在「没找到就跳过」的路径**。例如 `{"$count": 10}` 遇到改版后选择器失效，必须失败并报出「期望 10，实际 0」；`{"$exists": true}` 必须失败。元素级断言每轮读取数量时**不等待**（即时计数），只由 verify 的 AutoWait 轮询控制总时长（§4.6.5 / §13），等待只由 §4.6.5 的自动重试负责，避免 0 匹配时额外空等。

元素级操作符的定位来自该字段对应模型元素的 `<location>`（支持 `frame` 属性，§2.5.6），不能用于 `page` 元素，也不能用于接口 / DB 模型；接口返回数组的长度仍用 `字段.length` + 数值操作符（§4.5）。

**适用范围**（已核实 `_verify_fields_once` / `_batch_verify_db`）：

| 操作符 | UI 模型 | 接口模型 | DB 模型 |
|--------|---------|----------|---------|
| `$gt` `$gte` `$lt` `$lte` `$contains` | ✅ 对读取到的文本求值 | ✅ 对 Return 中的**原始值**求值（数组、数字不先转字符串） | ✅ 对查询结果的原始值求值（v11.8.16） |
| `$count*` `$exists` `$visible` | ✅ | ❌ 报 SKI312 | ❌ 报 SKI312 |

操作符的期望值格式非法（如 `$count` 给负数、`$exists` 给字符串）属于契约错误，报 SKI312，不进入自动重试。

#### 4.6.2 使用方式

操作符写在 `_verify` 数据表的字段值中，格式为 JSON 对象（单键字典）：

```bash
# data.sqlite: ListBrands_verify 表的 V001 行（字段须已在该表 schema 中声明）
rodski data set product/DEMO/demo_site ListBrands_verify V001 \
  'data.data.length={"$gt": 0}' \
  'count={"$gte": 10}' \
  'price={"$lte": 1000}' \
  'names={"$contains": "TestBrand"}'
```

#### 4.6.3 使用示例

```xml
<!-- 场景 1：接口返回数组非空判断 -->
<test_step action="send" model="ListBrands" data="D001"/>
<test_step action="verify" model="ListBrands" data="V001"/>
<!-- V001: data.data.length = {"$gt": 0} -->

<!-- 场景 2：数值范围检查 -->
<test_step action="send" model="GetProduct" data="D001"/>
<test_step action="verify" model="GetProduct" data="V001"/>
<!-- V001: data.price = {"$gte": 100}, data.stock = {"$lte": 1000} -->

<!-- 场景 3：字符串包含 -->
<test_step action="send" model="GetNames" data="D001"/>
<test_step action="verify" model="GetNames" data="V001"/>
<!-- V001: names = {"$contains": "TestBrand"} -->

<!-- 场景 4：数组包含元素 -->
<test_step action="send" model="GetIds" data="D001"/>
<test_step action="verify" model="GetIds" data="V001"/>
<!-- V001: ids = {"$contains": 123} -->
```

#### 4.6.4 约束

1. **单操作符限制** — 每个字段值只能包含一个操作符，不支持 `$and` / `$or` / `$not` 组合
2. **类型要求** — 数值操作符要求可转数值类型，`$contains` 要求字符串或数组；`$count*` 的值为非负整数，`$exists` / `$visible` 的值为 JSON 布尔 `true` / `false`
3. **不支持嵌套** — 操作符值必须是字面量，不支持嵌套操作符
4. **字面量期望值** — 操作符右侧必须是具体值，不支持 `${Return[-1]}` 等引用（避免自引用）

```xml
<!-- 正确：操作符 + 字面量 -->
<field name="count">{"$gt": 0}</field>

<!-- 错误：操作符组合 -->
<!-- <field name="count">{"$gte": 10, "$lte": 100}</field> -->

<!-- 错误：嵌套操作符 -->
<!-- <field name="count">{"$gt": {"$add": 5}}</field> -->

<!-- 正确替代：多个字段分别验证 -->
<field name="count_gte">{"$gte": 10}</field>
<field name="count_lte">{"$lte": 100}</field>
```

#### 4.6.5 UI `verify` 自动重试到期望值（v11.6.0，Owner 决策 D1）

**语义**：UI 模型（`type="ui"`）的 `verify` 在自动等待 `AutoWait` 毫秒内按 1000ms 间隔轮询（v11.10.0 起与元素查找同一间隔）：每轮重新读取**全部**字段的实际值并比对，**全部字段**匹配即通过；超时后按**最后一次**读到的实际值判定失败，错误信息逐字段列出期望 / 实际。

| 项 | 约定 |
|----|------|
| 配置 | `globalvalue.xml` → `DefaultValue.AutoWait`（自动等待），单位**毫秒**；不设置或空值 = 默认 10000（v11.10.0，REQ-015）；开发期名称 `VerifyTimeout` 已废弃，出现即在执行前报错并提示改名 |
| 关闭 | `AutoWait=0`：恢复单次比对（v11.5 及之前的行为） |
| 适用范围 | 仅 UI 模型的 `verify`（含 `check`，含视觉定位字段，v11.7.0 起视觉字段按 1000ms 间隔轮询）；**接口 / DB 模型的 `verify` 始终单次比对**（结果是一次性的，重试没有意义） |
| 读取失败 | 轮询期间元素暂时找不到、文本为空等视为「本轮未匹配」继续重试，不中断；超时后才报失败 |
| 总等待上限 | 由 `AutoWait` 决定；轮询期间驱动每轮即时读取（不叠加驱动自身等待），与元素查找同属自动等待机制（§13） |
| 与 `expect_fail` | 预期失败的用例同样要等到超时才判定失败，负向用例的耗时 ≈ `AutoWait` |

**目的**：替代用例中「`wait 1` + `verify`」的固定等待写法。异步渲染的表格、提交后跳转的页面，直接写 `verify` 即可；要等元素消失，写 `{"$exists": false}` / `{"$visible": false}`。

**约束**：

1. 自动重试只重复「读取 + 比对」，不重复执行任何写操作，不产生额外的 Return 历史条目；一个 `verify` 步骤仍只写入一次 history（§22）。
2. 自动重试不改变比对规则：strict / subset（§4.7）、控制值（§4.1）、操作符（§4.6.1）与单次比对完全一致。
3. 失败信息必须包含每个不匹配字段的期望值与最后一次实际值；元素级断言 0 匹配时写明「实际 0」。

### 4.7 部分字段匹配（v11.0.0）

`verify` 步骤支持 `match_mode` 属性，控制字段匹配策略。

#### 4.7.1 match_mode 属性

- `match_mode="strict"`（默认）— 严格模式，`_verify` 行必须包含模型的所有字段（**仅 UI 模型**；接口模型见 §4.7.4 第 6 条，DB 模型见第 8 条）
- `match_mode="subset"` — 子集模式，只校验 `_verify` 表中声明的字段，忽略其他字段
- 其他取值报 SKI312

#### 4.7.2 使用场景

**严格模式**（默认）：适用于响应结构稳定、需要全字段校验的场景。

```xml
<!-- 严格模式（默认）：必须验证所有模型字段 -->
<test_step action="verify" model="Login" data="V001"/>

<!-- Login_verify 表必须包含 Login 模型的所有字段 -->
<!-- 否则报错：字段 'xxx' 在验证数据行 'V001' 中缺失 -->
```

**子集模式**：适用于只关心部分字段、响应包含大量冗余字段的场景。

```xml
<!-- 子集模式：只验证部分字段 -->
<test_step action="verify" model="Login" data="V001" match_mode="subset"/>
```

```text
Login_verify 表（子集模式）的 V001 行只声明关心的字段：
  data.token = dummy_token
  data.userId = dummy_user
模型中其他字段（roles、timestamp、permissions 等）不参与比较
```

#### 4.7.3 使用示例

```xml
<!-- 场景 1：登录响应包含大量字段，只关心 token 和 userId -->
<test_step action="send" model="Login" data="D001"/>
<test_step action="verify" model="Login" data="V001" match_mode="subset"/>
<!-- V001 只声明 data.token 和 data.userId -->

<!-- 场景 2：结合断言操作符使用 -->
<test_step action="send" model="ListBrands" data="D001"/>
<test_step action="verify" model="ListBrands" data="V001" match_mode="subset"/>
<!-- V001 只声明 data.data.length = {"$gt": 0}，不验证具体元素内容 -->

<!-- 场景 3：严格模式（默认）保持向后兼容 -->
<test_step action="verify" model="GetProduct" data="V001"/>
<!-- V001 必须包含 GetProduct 模型的所有字段 -->
```

#### 4.7.4 约束

1. **默认向后兼容** — 不指定 `match_mode` 时默认 `strict`，保持 v10 行为
2. **仅适用于 verify** — `match_mode` 属性只对 `verify` 关键字有效，其他关键字忽略
3. **字段存在性检查** — `subset` 模式下，`_verify` 表中声明的字段必须在模型中存在（否则跳过该字段）
4. **不改变比较逻辑** — 两种模式使用相同的比较逻辑（等值或断言操作符），只影响迭代策略
5. **缺字段报错附带修复提示**（v11.6.0，C4） — strict 模式下 UI 模型的 `_verify` 行缺少模型字段时报 SKI312，错误信息必须附带：「若只想校验部分字段，使用 `match_mode="subset"`；或在该字段填 `BLANK` 跳过」（UI 模型中 `BLANK` 表示跳过该字段，见 §4.1）
6. **接口模型只比较行内字段**（v11.8.14） — 接口模型同时声明请求字段与响应字段，strict 的"全部字段"要求只适用于 UI / DB 模型。接口模型无论 strict 还是 subset，都只比较 `_verify` 行中出现、且在模型中声明的字段；`status` 列即使模型未声明 `status` 元素，也按 HTTP 状态码比较（§4.1）；`_` 前缀的控制元素（`_method` / `_url` / `_header_*` 等）任何模式下都不参与比较
7. **比较字段数为 0 即失败**（v11.8.14） — 任何模型类别、任何 `match_mode` 下，最终参与比较的字段数为 0（例如接口 `_verify` 行只剩 `_` 控制元素、或全部字段被 BLANK / NONE 跳过）时，抛 `AssertionFailedError`（SKI331）「verify 失败: 比较字段数为 0，不允许空校验通过」，不允许空校验通过（`keyword_engine.py` `_batch_verify` / `_batch_verify_db`）
8. **DB 模型由 `_verify` 行驱动**（已核实 `_batch_verify_db`） — DB 模型的 verify 在 `match_mode` 判断之前进入 DB 分支，**忽略 `match_mode`**：只比较 `_verify` 行中写出的字段（`__` 前缀除外，BLANK / NONE 跳过）。实际值取 `${Return[-1]}`：为 list 时只取第一行；为 `None` 或空 list 时直接失败（SKI331「查询结果为空」）；结果中缺少期望字段时失败（SKI331）。查询结果超过 1000 行被截断为字典（§24），此时按字段比较会失败

### 4.8 密文（`ENC:v1:`）与输出脱敏（v11.15.0，SREQ-012 / SSPEC-012）

| 项 | 约束 |
|----|------|
| 格式（C-1） | **整个值**以 `ENC:v1:` 开头，后接 Fernet token（`cryptography` 库）。只认整值前缀；值中间出现 `ENC:v1:` 不算密文 |
| 生成 | `rodski secret gen-key` 生成密钥；`rodski secret encrypt` 从 stdin（管道）或交互输入（不回显、输两次）读明文，输出密文 |
| 密钥（C-2） | 依次取：① 环境变量 `RODSKI_SECRET_KEY`（逗号分隔多把：第一把加密，全部可解密，MultiFernet 轮换）② `RODSKI_SECRET_KEY_FILE` 指向的文件（逗号或换行分隔）③ `~/.rodski/secret.key`；取到第一个来源即停 |
| 解密范围（C-3） | `GlobalValue.组.变量` 引用解析出的值、数据表单元格引用 GlobalValue / 其他表解析出的值、直接写在数据表单元格里的密文、DB 连接配置（globalvalue 中的连接组）各字段 |
| 解密时机 | **用到该值的步骤**才解密；缺密钥或解密失败抛 `SecretDecryptError`（SKI103），信息为中文、不含密文与明文，只让该步骤失败；加载 globalvalue / 数据表阶段不解密、不整体失败 |
| 脱敏 | 解密得到的明文按值登记为敏感值（同时登记 HTML / JSON 转义形式），日志（LogRecord 生成时）、`result.xml`、`execution_summary.json`、HTML 报告、`--output` / `--format json` 结果、返回值历史、并行 worker 回传结果中一律替换为 `***`；**长度 < 4 的明文不做按值替换**（避免把数字、短词整体抹掉） |
| 自检 | `rodski secret check <module>` 用当前密钥逐个试解 globalvalue.xml 与 data.sqlite 中的密文，只输出位置与 OK / 失败，有失败时退出码 1 |
| lint R-4 | globalvalue 变量名 / 数据表字段名含 `password` / `passwd` / `pwd` / `密码`（不区分大小写），值非空、非 `BLANK/NULL/NONE`、不是 `${...}`、不含 `GlobalValue.x.y` 引用、不是 `ENC:v1:` 密文 → WARNING「建议改为密文（rodski secret encrypt）」 |

约束：

- 密钥不得写进用例仓库；执行机（含工厂执行器）通过环境变量或密钥文件注入。
- 截图、录屏是像素内容，不做脱敏；`run` 脚本收到的 `GlobalValue` 仍是密文，脚本自行解密时须自负脱敏。
- 旧的「以 `.Password` 结尾的引用名替换为 `***`」规则保留。

---

## 5. 当前关键字清单（17 个）

```
SUPPORTED = [
    "close", "type", "verify", "wait", "navigate", "launch",
    "assert", "evaluate", "screenshot",
    "upload_file", "clear", "get_text", "get",
    "send", "set", "DB", "run",
]
```

加上兼容关键字：`check`（等同 `verify`）。

**设计原则**：关键字数量应保持精简，新增关键字前需评估是否可以通过现有批量模式（数据表字段值）实现。

**场景化关键字**：`navigate` 和 `launch` 是按场景区分的一对启动关键字（见 §1.3），在 `SUPPORTED` 中各占一项，上面的 17 个已分别计入。

**`gui_step` 不是关键字**（v11.13.0）：它是与 `test_step` 并列的步骤元素（§25.2），不在 `SUPPORTED` 与 `ActionType` 中，17 个关键字不变。

**`assert` 不是值断言**：它只做图片 / 视频视觉断言（§1.6），值断言用 `verify`。

**`wait` 的单位是秒**（`data="2"` 等待 2 秒，`keyword_engine.py` `_kw_wait`），与 `AutoWait` / `WaitTime` 的毫秒不同（单位不统一，待 Owner 决定：O10）。

**v11.6.0 说明**：原生断言、自动重试、dialog、iframe、登录态复用、会话复用、并行、简洁记录模式**均未新增关键字**，只通过 `verify` 操作符（§4.6）、`model.xsd` 的 `page` 定位类型与 `location@frame`（§2.5.6）、数据表字段值、`run` 内置函数（§1.4）、`globalvalue` 配置（§7.4）和 CLI 参数（§23）实现。`action` 不在清单中时（如 `click`、`hover`、`switch_frame`），XSD / 解析报错必须附带提示：「`click/hover/select` 等是 `type` 数据表里的字段值，不是关键字（§1.2）」，并给出最小示例。

---

## 6. 目录结构约束（强制）

### 6.1 产品目录层级

```
product/                           ← 产品根目录（顶层）
└── {测试项目名}/                   ← 测试项目（如 DEMO）
    └── {测试模块名}/               ← 测试模块/业务（如 demo_site）
        ├── case/                  ← 测试用例 XML 文件，支持任意多级子目录（v11.5.0 起，递归发现，见 §6.5）
        │   ├── *.xml
        │   └── {业务域}/.../*.xml ← 可继续嵌套；子目录名不得使用保留目录名
        ├── model/                 ← 模型 XML 文件
        │   └── model.xml
        ├── fun/                   ← 代码工程目录（run 关键字使用）
        │   └── {工程名}/
        │       └── *.py
        ├── data/                  ← 测试数据 + 全局变量
        │   ├── globalvalue.xml    ← 全局变量（固定文件名）
        │   ├── _tables.csv + <表名>.csv  ← CSV 数据表（推荐，v11.16.0）
        │   └── data.sqlite        ← 旧格式数据文件（与 CSV 二选一）
        ├── plan/                  ← 测试计划 XML 文件
        │   └── *.xml
        ├── business/              ← 可选：业务模型 XML（v11.4，使用 business_call 时需要）
        │   └── business.xml
        ├── result/                ← 测试结果（框架自动生成）
        │   └── rodski_{时间戳}/result.xml
        ├── perf/                  ← 可选：压测预编译产物（kind=load 时生成）
        └── knowledge/             ← 可选：首次写入漫游测试地图时自动生成
            ├── test_map.json
            └── test_map.json.lock
```

### 6.2 层级说明

| 层级 | 说明 | 示例 |
|------|------|------|
| product/ | 产品根目录，固定名称，是最顶层目录 | `product/` |
| 测试项目 | 按产品/项目组织，可有多个 | `DEMO/`、`ERP/` |
| 测试模块 | 按业务模块划分，可有多个 | `demo_site/`、`user_module/` |
| 标准文件夹 | 测试模块的 6 个固定命名目录；按能力按需存在 | `case/`、`model/`、`fun/`、`data/`、`plan/`、`result/` |

### 6.3 固定文件夹职责

| 目录 | 职责 | 文件类型 |
|------|------|---------|
| `case/` | 存放测试用例定义；支持任意多级子目录，执行/解析/plan/lint 均递归查找（v11.5.0 起，见 §6.5） | `*.xml`（符合 case.xsd，可位于 `case/` 下任意深度） |
| `model/` | 存放页面/接口模型 | `model.xml`（符合 model.xsd） |
| `fun/` | 存放 run 关键字的代码工程 | `*.py` |
| `data/` | 存放数据表和全局变量 | `data.sqlite`（必须）、`globalvalue.xml`（符合 globalvalue.xsd） |
| `plan/` | 存放测试计划定义 | `*.xml`（符合 plan.xsd） |
| `result/` | 存放测试执行结果 | 每次运行一个 `rodski_{时间戳}/` 目录，内含 `result.xml`（符合 result.xsd，框架自动生成）等产物 |
| `business/` | 业务模型场景流，可选（v11.4.0 起，见 §2.7） | `*.xml`（符合 business.xsd） |
| `perf/` | 性能压测功能专属的预编译产物目录，可选 | `{plan_id}.py`、`{plan_id}.py.meta` |
| `knowledge/` | 漫游测试功能专属的知识目录，首次写入时自动创建，可选 | `test_map.json`、`test_map.json.lock` |

`case/`、`model/`、`fun/`、`data/`、`plan/`、`result/` 是标准模块布局中的 6 个固定目录名，但当前 `directory_structure` 合规硬检查只要求 `case/`、`model/`、`data/`。`fun/` 在使用 `run` 工程时需要，`plan/` 在按计划执行时需要，`result/` 由框架按输出需要生成。`perf/`、`knowledge/` 与 `business/` 都是功能专属目录（`business/` 见 §2.7）；尤其不得要求用户为了未启用漫游而手工创建 `knowledge/`。

### 6.4 禁止变更

- **product 必须是最顶层目录**，不可将项目/模块提升到 product 之上
- **标准文件夹名称不可更改**（case/model/fun/data/plan/result）；是否必须存在按上一节能力与合规规则判断
- **固定文件夹只出现在测试模块层级下**，不可出现在测试项目层级
- **model.xml 是唯一的模型文件名**，不可改名
- **不得把 `perf/` 或 `knowledge/` 加入 `REQUIRED_MODULE_DIRS`**；它们按功能需要生成
- **`case/` 子目录不得使用保留名**（`case/model/fun/data/plan/result/business/perf/knowledge`），否则报 `SKI206`（v11.5.0 起，见 §6.5）

### 6.5 case/ 递归发现与用例标识（v11.5.0 起）

`case/` 支持**任意多级子目录**；执行、解析、`plan`、`dry-run`、`rodski case lint` 等所有消费者统一通过 `rodski/core/case_discovery.py` 的 `discover_case_files()` 递归发现用例文件，不得自行 `glob("*.xml")` 只扫描一层。

| 规则 | 说明 |
|------|------|
| 递归 | `case/**/*.xml`，不限制层级 |
| 排序 | 按相对 `case/` 的 POSIX 路径逐段排序，跨平台结果确定；扁平目录顺序与旧版一致 |
| 忽略 | 以 `.` 开头的目录或文件（如 `.git/`、`.draft/`）；非 `.xml` 文件（如 `README.md`） |
| 保留名 | 子目录不得命名为 `case / model / fun / data / plan / result / business / perf / knowledge`，否则解析阶段报 `SKI206 ReservedCaseSubdirName` |
| 符号链接 | 不跟随目录符号链接（防循环、防跨模块引用） |
| XSD 校验 | 每个被发现的文件仍按 `case.xsd` 校验，与 §7.0 一致 |

**用例的完整标识 = 用例文件（相对 `case/` 的 POSIX 路径，即 `case_file`）+ 用例 ID**：

- `case.id` 只要求在**所属用例文件内**唯一（`execute="否"` 的用例也参与检查）；同一文件内重复报 `SKI205 DuplicateCaseIdInFile`，报错信息需指出文件与重复的 ID。
- **跨文件允许出现相同 ID**；框架内部以 `{case_file}::{case_id}` 作为完整标识。`plan`、`result`、CLI 均按"文件 + ID"定位用例，不再把 `case.id` 当作模块内全局唯一键（详见 §7.2、§7.6、§7.7）。
- `resolve_module_dir()` 向上查找最近的、名为 `case` 的祖先目录，其父目录即模块目录；有 §6.4 的保留名规则兜底，"最近的 `case` 祖先"在任意嵌套深度下都能唯一确定。
- 结果目录按用例文件路径镜像组织（用例级截图/录像），详见「Agent 契约摘要 · 截图目录规则」。
- 相关错误码：`SKI205`（文件内 ID 重复）、`SKI206`（保留子目录名）、`SKI207`（plan 省略必填 `file`，见 §7.7）、`SKI208`（`--case-id` 使用方式不当，见 §7.7）。所有错误必须在启动浏览器/驱动之前抛出（校验先于副作用）。

---

## 7. XML 文件格式约束

### 7.0 运行时 XSD 校验（强制）

框架在**读取**各类测试相关 XML 时，会按类型对照 `rodski/schemas/*.xsd` 做一次 **XML Schema 校验**（依赖 Python 包 `xmlschema`，见 `pyproject.toml` 基础依赖 / `rodski/requirements.txt`）：

| 读取时机 | 文档类型 | 不符合 Schema 时 |
|---------|---------|------------------|
| 解析 `case/**/*.xml`（递归发现的每个文件，见 §6.5） | 用例 | 抛出 `XmlSchemaValidationError`（错误码 `SKI204`） |
| 解析 `data/globalvalue.xml` | 全局变量 | 同上 |
| 解析 `plan/*.xml` | 测试计划 | 同上 |
| 加载 `model/model.xml` | 模型 | 同上 |
| 解析 `business/*.xml`（使用 `business_call` 时） | 业务模型 | 抛 `BusinessModelParseError`（包装 SKI204 校验错误，自身无 SKI 码，见附录 B） |
| 写入 `result/{run}/result.xml` 前 | 测试结果 | 同上（保证输出符合 `result.xsd`） |

公共类 **`RodskiXmlValidator`**（`core.xml_schema_validator`）封装校验逻辑，也可在工具链中单独调用：

```python
from core.xml_schema_validator import RodskiXmlValidator

RodskiXmlValidator.validate_file("path/to/case.xml", RodskiXmlValidator.KIND_CASE)
```

校验失败时，异常信息中包含 `xml_path`、`document_kind`、`schema_path` 及 `validation_errors` 明细（若有）。

### 7.1 文件类型与 Schema 对照

| 文件类型 | Schema 文件 | 存放目录 | 说明 |
|---------|------------|---------|------|
| 用例 XML | `schemas/case.xsd` | `case/`（支持任意多级子目录，递归发现，见 §6.5） | 用例定义（三阶段容器 + test_step） |
| 模型 XML | `schemas/model.xsd` | `model/` | 元素定位模型 |
| 全局变量 XML | `schemas/globalvalue.xsd` | `data/` | 全局变量定义 |
| 测试计划 XML | `schemas/plan.xsd` | `plan/` | 测试计划定义 |
| 业务模型 XML | `schemas/business.xsd` | `business/` | 业务流程图（§2.7），运行时校验 |
| 结果 XML | `schemas/result.xsd` | `result/` | 测试结果 + 测试摘要 |
| 旧版数据 XML | `schemas/data.xsd` | — | 只描述已废弃的 `data.xml` 格式（v6.0.0 前），运行时不使用；数据以 `data.sqlite` 为准（§2.1） |
| 漫游测试地图 JSON | 无 XSD/JSON Schema；应用层校验 | `knowledge/` | `test_map.json`，固定 `schema_version=1`；更高版本只读 |

### 7.2 Case XML 格式约束（三阶段 · 多 `test_step`）

每个 `<case>` 下**固定三个 XML 阶段容器**（XSD 顺序：`pre_process` → `test_case` → `post_process`）。启用漫游时，执行器在成功的 `test_case` 与 `post_process` 之间增加一个同步运行时阶段：

```text
pre_process → test_case → roaming（可选）→ post_process
```

漫游不是新的 XML 容器，不写入 case 文件；`post_process` 无论是否漫游都恰好执行一次。

| 阶段容器 | XSD | 说明 |
|---------|-----|------|
| `<pre_process>` | 可选（0～1 个元素） | 预处理：内层 **0 个或多个** `<test_step>` |
| `<test_case>` | **必选且恰好 1 个** | 用例阶段：内层 **至少 1 个** `<test_step>`（原「测试步骤 + 预期验证」等均写在此阶段，按顺序多条步骤） |
| `<post_process>` | 可选（0～1 个元素） | 后处理：内层 **0 个或多个** `<test_step>` |

**执行语义（框架保证）**：

- 各阶段内按 `<test_step>` 出现顺序依次执行。
- **预处理**若某步失败：跳过**用例阶段**，**仍执行后处理**（便于清理）。
- **用例阶段**若某步失败：**仍执行后处理**（关闭浏览器、回滚等清理步骤）。
- **用例阶段成功且漫游三层开关均满足**：同步执行漫游后再进入后处理；漫游发现/失败不改变基础用例 PASS/FAIL。
- **后处理**若失败：整条用例记为失败。

```xml
<?xml version="1.0" encoding="UTF-8"?>
<cases>
  <case execute="是" id="c001" title="登录测试" description="..." component_type="界面" roam="是">
    <pre_process>
      <test_step action="navigate" model="" data="GlobalValue.DefaultValue.URL/login"/>
    </pre_process>
    <test_case>
      <test_step action="type" model="Login" data="L001"/>
      <test_step action="verify" model="Login" data="V001"/>
    </test_case>
    <post_process>
      <test_step action="close" model="" data=""/>
    </post_process>
  </case>
</cases>
```

| 属性/元素 | 必需 | 说明 |
|-----------|------|------|
| `case.execute` | 是 | `是` 或 `否`，只有 `是` 才执行 |
| `case.id` | 是 | 用例编号；只要求**在所属用例文件内唯一**（v11.5.0 起，见 §6.5），`execute="否"` 的用例也参与检查；同文件内重复报 `SKI205`。用例的完整标识 = `case_file`（相对 `case/` 的 POSIX 路径）+ `case.id`，**跨文件允许相同 ID** |
| `case.title` | 是 | 用例标题 |
| `case.description` | 否 | 用例描述 |
| `case.component_type` | 否 | `界面` / `接口` / `数据库` |
| `case.roam` | 否 | `是` / `否`，默认 `否`；仅 `component_type=""` 或 `界面` 可设为 `是`，非空且非 `界面` 时抛 `SKI803` |
| `pre_process` | 否 | 预处理阶段容器；可省略或为空容器 |
| `test_case` | **是** | **每个 case 必须且仅有 1 个**；内至少 1 个 `test_step` |
| `post_process` | 否 | 后处理阶段容器 |
| `test_step`（子元素） | 每步 | `action` / `model` / `data` 与原先单行步骤含义相同 |
| `test_step.action` | 是 | 关键字名称（见第5节） |
| `test_step.model` | 否 | 模型名；DB 场景下也填写数据库模型名，由模型的 `connection` 属性指向连接组 |
| `test_step.data` | 否 | 数据引用或直接值 |
| `test_step.match_mode` | 否 | `strict`（默认）/ `subset`，只对 `verify` / `check` 有效（§4.7） |
| `test_step.timeout` | 否 | 秒（> 0），只对调用 `fun/` 外部脚本的 `run` 有效，覆盖 `DefaultValue.RunTimeout`（默认 300）；写在其他关键字上解析报错（v11.12.0，§2 run 外部脚本约束） |
| `case.expect_fail` | 否 | `是` / `否`，默认 `否`。为 `是` 时：用例失败记 `PASS`（错误信息前缀 `[预期失败]`），用例成功记 `FAIL`；`expect_fail="是"` 的用例不进入漫游（`ski_executor.py`） |
| `case.priority` | 否 | `P0` ~ `P3`；参与 `--priority` 选择（逗号分隔多值按 OR，§7.7） |
| `case.tags` / `cases.tags` | 否 | 逗号分隔；文件级 `<cases tags>` 与用例级 `<case tags>` 合并去重后作为用例标签，参与 `--tag` / `--exclude-tag`（v11.8.9） |
| `cases.step_wait` | 否 | 毫秒，覆盖 `DefaultValue.WaitTime`（§7.4） |
| `<metadata>` | 否 | 用例第一个子元素，属性 `created_by` / `created_at` / `updated_by` / `updated_at` / `success_rate` / `last_run`，供工具写入，不影响执行 |
| `<scenario>` / `<loop>` / `<if>` / `<elif>` / `<else>` / `<business_call>` | — | 结构容器，约束见 §7.2.1、§12、§2.7 |

#### 7.2.1 控制流容器约束（`case.xsd`，已核实 `case_parser.py` / `ski_executor.py`）

容器只是 XML 结构，不是关键字，不进入 SUPPORTED（§5）。

| 容器 | 允许出现的位置 | 可包含 | 约束 |
|------|---------------|--------|------|
| `<scenario id title group tag depends>` | **只能**在 `<test_case>` 内（不能在 pre/post_process，不能嵌套 scenario） | `test_step` / `business_call` / `if` / `elif` / `else` / `loop` | `id` 必填，同一用例内应唯一（当前不校验）；`tag` 逗号分隔，与文件 / 用例标签合并为有效标签；`group` 供 `--group` 精确匹配；`depends` 逗号分隔 scenario ID，依赖的 scenario 未 `PASS` 时本 scenario 记 `SKIP`（不报错）。某个 scenario 失败时记 `FAIL`，**后续 scenario 继续执行**（依赖它的记 `SKIP`），阶段结束后以第一个 scenario 错误使用例失败 |
| `<loop range var>` | 三个阶段内、scenario 内 | `test_step` / `business_call` / `if` / `elif` / `else`（**不能嵌套 loop**） | `range="1-5"` 为闭区间整数（5 次）；`range="1,2,3"` 为取值列表（`1,5` 只循环两次）；单个值循环一次。`var` 缺省为 `item`；每轮把变量写入条件变量与模板解析源，`data` 与条件中用 `${var}` 引用（v11.8.1）；loop 内允许 `if/elif/else`（v11.8.6）。loop 产生的是同一个用例结果，多组数据各出结果用数据驱动（§7.8） |
| `<if>` / `<elif>` / `<else>` | 三个阶段内、scenario 内、loop 内 | 见 §12.6 | `elif` / `else` 必须**紧跟** `if`（或前一个 `elif`）作为同级元素；也可把 `<else>` 写在 `<if>` 内部末尾 |
| `<business_call id ref flow input expect>` | 任意阶段、任意容器内 | — | `ref` / `flow` / `input` / `expect` 必填；`id` 可选，只用于结果记录；约束见 §2.7 |

**当前实现缺陷**：前面不是 `if` / `elif` 的孤立 `<elif>` / `<else>`（XSD 允许其作为同级元素出现）会被解析器**静默忽略**（`case_parser.py` `_parse_phase_steps`），不报错（待修复）。

### 7.3 数据格式约束（v6.0.0）

**固定文件组织**：
- `data.sqlite` 是旧格式数据文件（必须与 CSV 二选一；v11.16.0 起推荐 CSV：`data/_tables.csv` + `<表名>.csv`）
- `data.xml` / `data_verify.xml` 已废弃；若存在则运行时报错
- `globalvalue.xml` 独立维护，不进入数据表

**SQLite EAV 元表结构**：

| 元表 | 说明 |
|------|------|
| `rs_datatable` | 逻辑表注册：`table_name`（主键）、`model_name`、`table_kind`、`row_mode`、`remark`、`updated_at` |
| `rs_datatable_field` | 字段 schema：`table_name`、`field_name`、`field_order` |
| `rs_row` | 数据行：`table_name`、`data_id`、`remark`（行备注） |
| `rs_field` | 字段值：`table_name`、`data_id`、`field_name`、`field_value` |

DDL 以 `rodski/core/sqlite_schema.py` 为准。

**约束**：
- `rs_datatable.table_name` 必须与模型名一致（`verify` 表为 `模型名_verify`）
- 同一逻辑表所有行的字段集合必须完全一致（与 schema 一致）
- `table_kind` 只有三种：`'data'`（输入数据）、`'verify'`（验证数据）、`'driver'`（数据驱动表，v11.9.0，§7.8.3），与 §2.1 一致；`rodski data import` 按表名是否以 `_verify` 结尾判定 data / verify
- `model_name`：data / verify 表写入的是表名本身；driver 表为绑定用例 `case_file::case_id`（§7.8.3）
- `row_mode`：CHECK 允许 `standard` / `db_query` / `db_sql`，当前所有写入路径只写 `standard`，运行时不读取该列；DB 步骤的 SQL 来源由数据行的 `sql` / `query` 字段决定（§24）
- `remark`：表备注；driver 表必填（§7.8.7），其他表可空

**多行多列表示**：
- **多行**：在同一 `<datatable>` 中定义多个 `<row>`，每个 row 有不同的 `id`
- **多列**：在同一 `<row>` 中定义多个 `<field>`，每个 field 有不同的 `name`
- 历史 XML 数据中各行字段可能不一致；`rodski data import` 迁移时字段集合不一致的表整体拒绝写入（§2.4.1），必须先补齐 BLANK / NULL / NONE

**完整示例**：
```xml
<datatables>
  <datatable name="Login">
    <!-- 第1行：管理员登录（4个字段） -->
    <row id="L001" remark="管理员登录">
      <field name="username">admin</field>
      <field name="password">admin123</field>
      <field name="userType">select【admin】</field>
      <field name="loginBtn">click</field>
    </row>
    <!-- 第2行：普通用户登录（4个字段） -->
    <row id="L002" remark="普通用户">
      <field name="username">testuser</field>
      <field name="password">test123</field>
      <field name="userType">select【user】</field>
      <field name="loginBtn">click</field>
    </row>
  </datatable>

  <datatable name="Login_verify">
    <row id="V001">
      <field name="welcomeMsg">欢迎</field>
    </row>
    <row id="V002">
      <field name="errorMsg">登录失败</field>
    </row>
  </datatable>
</datatables>
```

### 7.4 GlobalValue XML 格式约束

```xml
<?xml version="1.0" encoding="UTF-8"?>
<globalvalue>
  <group name="DefaultValue">
    <var name="URL" value="http://127.0.0.1:5555"/>
    <var name="WaitTime" value="0"/>
  </group>
</globalvalue>
```

| 属性/元素 | 必需 | 说明 |
|-----------|------|------|
| `group.name` | 是 | 变量组名，组内唯一 |
| `var.name` | 是 | 变量名，组内唯一 |
| `var.value` | 是 | 变量值 |

**`DefaultValue` 执行策略键（v11.6.0）**：

| 键 | 取值 | 默认 | 说明 |
|----|------|------|------|
| `WaitTime` | 非负数，单位**毫秒** | `0` | 每个步骤执行后的固定等待（`wait` / `close` 步骤除外）。`<cases step_wait="...">` 同为毫秒，存在时覆盖本值。**过渡兼容（D3）**：值 `≤ 30`（不含 0）按**秒**解释，并在本次 run 中打印一次含「WaitTime」与「毫秒」的弃用告警，提示改写为毫秒；`> 30` 按毫秒解释 |
| `AutoWait` | 非负数，单位**毫秒** | `10000`（不设置或空值，v11.10.0） | 自动等待：**所有驱动、所有查找测试对象步骤**（type 每个字段、verify、get、clear、upload_file、视觉定位）的等待上限（§13），每 1000ms 探测一次；`0` = 关闭自动等待；不影响接口 / DB 模型 |
| `DialogPolicy` | `accept` \| `dismiss` \| `fail` | `fail` | 未注册一次性处理器的原生弹窗如何处理（§2.5.6）；`fail` 时步骤失败并报告弹窗文本 |
| `SessionMode` | `isolated` \| `shared_browser` \| `shared_session` | `isolated` | 浏览器会话复用方式（§23.1）；CLI `--session-mode` 覆盖 |
| `EvidenceMode` | `full` \| `concise` | `full` | 截图证据模式（§23.4）；CLI `--evidence` 覆盖 |
| `Platform` | `android` \| `ios` | — | 仅当 `Mobile.Platform` 未设置时作为 `driver_type="mobile"` 的平台回退（§11.1） |
| `URL` | URL | — | 框架不自动拼接到 `navigate`，只供 `GlobalValue.DefaultValue.URL` 引用；`kind=load` 压测计划未写 `<host>` 时作为默认 host（缺省 `http://localhost`，`load/locust_engine.py`） |

`globalvalue.xsd` 注释中提到的 `DefaultValue.BrowserType` / `Headless` **框架不读取**；浏览器类型与无头模式只由 CLI `--browser chromium|firefox|webkit`（默认 chromium）与 `--headless` 决定。

`var.value` 可写 `ENC:v1:` 密文（v11.15.0，§4.8），在使用处解密。

约束：

- 非法取值（如 `DialogPolicy=yes`、`WaitTime=abc`）在启动驱动前报错，错误信息列出合法取值，不静默回落默认值。
- 固定等待只用于演示或录屏；交互等待由自动等待 AutoWait（§13，含 `verify` 自动重试 §4.6.5）负责。新模块与 `rodski init` 模板一律写 `WaitTime=0`；`WaitTime > 0` 时 `rodski case lint` 给出 WARNING 并估算额外耗时（步数 × 等待时长）。
- 优先级：CLI 参数 > `globalvalue.xml` > 默认值；`step_wait` 只覆盖 `WaitTime`。
- **时间单位例外**：`wait` 关键字（§5）与 `assert` 的 `wait` 参数（§1.6）单位是**秒**，与本节"统一毫秒"不一致（待 Owner 决定：O10）。

### 7.5 Model XML 格式约束（不变）

model.xml 格式与之前版本保持一致，仅支持完整格式（`<location>` 子节点）。简化格式已于 v5.4.0 移除。v11.6.0 起 `LocatorType` 新增 `page`，`<location>` 新增可选属性 `frame`（§2.5.6）。详见 `schemas/model.xsd`。

**model.xsd 属性的运行时含义**（已核实 `model_parser.py` / `keyword_engine.py`）：

| 属性 / 元素 | 运行时含义 |
|-------------|-----------|
| `model@name` | 模型名，模块内唯一（重复报 SKI202），等于数据表名 |
| `model@type` | `ui` / `interface` / `database`，决定 verify 的取值来源（§1.1）；缺省时由元素推断 |
| `model@driver_type` | 决定 UI 模型使用的驱动（§11.1） |
| `model@connection` | 仅 `database` 模型：指向 globalvalue 中的数据库连接组（§24） |
| `model@servicename` | 保留属性，运行时不读取 |
| `<query name><sql>` | 仅 `database` 模型：命名 SQL（§24） |
| `<auto_capture trigger="type\|send">` | `type`：步骤成功后按 `<field><location>` 从界面取值，作为新的一条 Return 写入；`send`：按 `<field path>` 从响应取值，写入同一条 Return 的 `_capture`。取不到值抛 `AutoCaptureError`（SKI332） |
| `element@name` | 等于数据表字段名（区分大小写），同一模型内重复报 SKI202 |
| `element@type` | 元素类型提示；`interface` 用于推断接口模型；**不决定驱动**（§11.1） |
| `element@group` / `element@interfacename` / `element@desc` | 描述性属性，运行时不参与执行 |
| `<element><type>` / `<desc>` | 元素类型 / 描述，作为视觉定位的先验提示或文档 |
| `<element><assertion>` | XSD 允许，运行时不读取（§1.6） |
| `location@item` | 保留属性，运行时不读取 |
| `location@priority` / `@platform` / `@frame` | 见 §2.5.4、§2.5.1、§2.5.6 |

### 7.6 Result XML 格式约束

```xml
<?xml version="1.0" encoding="UTF-8"?>
<testresult>
  <summary total="2" passed="1" failed="1" pass_rate="50.0%" .../>
  <results>
    <result case_file="order/refund/refund_apply.xml" case_id="c001" title="登录测试" status="PASS" execution_time="2.345" .../>
  </results>
</testresult>
```

`case_file` 为可选属性（v11.5.0 起新增），记录该用例所属文件相对 `case/` 的 POSIX 路径；跨文件同 `case_id` 时用于消歧（见 §6.5）。trace 的 case span、`CaseReport` 同步携带该字段。

结果 XML 由框架自动生成，用户不需要手动编写。结构以 `result.xsd` 为准，Agent 消费时注意：

| 元素 / 属性 | 说明 |
|-------------|------|
| `<summary>` | `total` / `passed` / `failed` / `skipped` / `errors` / `pass_rate` / 时间统计；`evidence_mode` / `session_mode`（v11.6.0，§23.4，XSD 中为 `xs:string`，取值由执行器保证） |
| `<result>` 属性 | `case_id`、`case_file`、`title`、`status`（PASS / FAIL / SKIP / ERROR）、`execution_time`、`retries`、`error_type`、`error_message`（错误信息在属性上，不是子元素）、`screenshot_path`、`recording_path`；数据驱动实例另有 `instance_id` / `template_case_id` / `driver` / `data_id` / `instance_title` / `replacements`（§7.8.5）；压测有 `load_requests` / `load_failures` / `load_p95_ms` |
| `<result>/<steps>/<step>` | 可选，步骤级记录：`phase`、`index`、`action`、`model`、`data`、`status`、`error_message`、`screenshot`；`business_call` 步骤带 `<business_result>`（目标 flow、实际 / 期望路径、字段、节点、`assertion_errors`） |
| `<result>/<variables>` | 可选，`set` 变量快照 |
| `<result>/<recordings>` | 可选，录像分段 |
| `<load_summary>` | 可选，`kind=load` 压测汇总 |
| `judged_by` / `ai_cause` / `agent_trace`（v11.13.0） | `<result>` 与 `<step>` 上的可选属性：`judged_by` = `rule` / `ai`（结论由 gui-agent 判定时为 `ai`）；`ai_cause` 为 gui-agent 归因（`not_achieved` / `inconclusive` / `no_egress` / `model_error` / `config` / `execution_error` …）；`agent_trace` 为轨迹目录（相对结果目录）。旧结果没有这些属性仍合法（§25.4） |

### 7.7 Test Plan XML 格式约束（v6.3.0）

测试计划是执行配置，不是测试数据。v6.3.0 起，测试计划固定放在 `plan/*.xml`，每个 XML 文件对应一个测试计划。

**事实来源边界**：

| 信息 | 唯一事实来源 |
|------|--------------|
| 测试计划执行范围 | `plan/{测试目的}_{测试类型}.xml` |
| 用例、场景、步骤定义 | `case/**/*.xml`（支持任意多级子目录，递归发现，见 §6.5） |
| 模型定义 | `model/model.xml` |
| 测试数据 | `data/` 下的 CSV（推荐）或 `data/data.sqlite` |
| 全局变量 | `data/globalvalue.xml` |

**强制约束**：

- `plan/` 是测试模块下的固定目录，与 `case/`、`model/`、`data/` 同级。
- 一个测试计划一个 XML 文件，禁止使用单一 `plan/plan.xml` 聚合全部计划。
- 文件名采用 `{测试目的}_{测试类型}.xml`，文件名 stem 即计划 ID。
- `<test_plan id="...">` 必须与文件名 stem 一致。
- `plan/*.xml` 必须符合 `rodski/schemas/plan.xsd`。
- plan XML 只引用 case/scenario/step，不复制 title/group/tag/step 内容。
- plan XML 不得写入 `data/data.sqlite`，不得作为测试数据加载。
- 不新增 `rs_testsuite`、`rs_test_plan`、`rs_execution_plan` 等 SQLite 计划表。
- `rodski run` 未指定计划时，优先读取 `plan/project_full.xml`。
- 若不存在 `project_full.xml` 但 `plan/*_full.xml` 只有一个，可使用该 full 计划；若存在多个 full 计划，必须提示用户显式指定 `@plan_id`。
- **`<case>` 的 `file` 属性必填**（v11.5.0 起）：值为相对 `case/` 的 POSIX 路径。唯一兼容例外——模块 `case/` 下（递归）**只有一个用例文件**时可省略 `file`，自动指向该文件；存在多个用例文件而省略 `file` 时，解析报错 `SKI207 PlanCaseFileRequired`，提示为该 `id` 补充 `file` 并列出包含该 ID 的候选文件。若引用的 `id` 在任何文件中都不存在，记为 stale 引用（不报 SKI207）。
- **`<case>` 的 `id` 只需在其 `file` 指向的文件内唯一**，不再是模块内全局唯一键（见 §6.5）。
- 新增可选元素 `<case_dir path="..." execute="是"/>`：`path` 为相对 `case/` 的目录（递归选入，空字符串表示整个 `case/`），选中该目录下所有 `execute="是"` 的用例；同一用例同时被 `case_dir` 与显式 `case` 命中时，以 `case` 的显式配置为准。
- `file` 指向不存在的文件、`id` 在指定 `file` 内不存在、`case_dir.path` 指向不存在的目录或 `id` 引用的场景不存在时，均记为 stale 引用，只记录不崩溃（不变）。

**执行入口约束**：

| 入口 | 示例 | 执行范围来源 | 是否落盘 |
|------|------|--------------|----------|
| 显式 plan | `rodski run @project_full` | `plan/project_full.xml` | 是 |
| 临时 selector | `rodski run --tag smoke` | `case/**/*.xml` 中的 scenario 元数据 | 否 |

`@plan_id` 与 `--tag` / `--group` / `--exclude-tag` / `--priority` / `--case-id`（v11.5.0 起新增，见下）等执行范围 selector **固定互斥**。同一次 `rodski run` 只能选择一种执行范围来源，不能做隐式合并、交集过滤或优先级裁决。

该互斥是**硬约束**，不属于可跳过的合规项：冲突时必须在执行前以非 0 退出。**当前实现缺陷（待修复：O4）**：`--case-id` 与 `@plan_id` 同用时 CLI 直接报错（不可绕过）；但 `--tag` / `--group` / `--exclude-tag` / `--priority` 与 `@plan_id` 的冲突只作为 `on_run_start` 合规检查项 `plan_selector_conflict` 处理，加 `--force-compliance` 可被跳过而继续执行（`rodski_cli/run.py`，只有 `directory_structure` 不可跳过）。修复方向：`plan_selector_conflict` 与 `directory_structure` 同级，不受 `--force-compliance` 影响。

**selector 选择语义**（`core/test_plan_selection.py` `compile_from_selector`，v11.8.6~11.8.10 修正，已核实）：

1. 先按用例 `priority` 过滤（`--priority P0,P1` 多值按 OR）；
2. `--tag` 多值按 OR，匹配**有效标签** = 文件级 `<cases tags>` + 用例级 `<case tags>` + scenario `tag`；
3. `--group` 精确匹配 scenario 的 `group`（不含 scenario 的用例不会被 `--group` 选中）；
4. `--exclude-tag` 排除有效标签命中的项；
5. 含 scenario 的用例按 scenario 逐个选中；**不含 scenario 的用例**按用例级标签 / 优先级整条选中；
6. 不带路径的 `rodski run --tag ...` / `--group ...` 在当前模块全部用例上选择，**不解析默认计划**（因此不与默认计划冲突）；
7. `--case-id` 与 `--tag` / `--priority` 同用时，在指定用例内再按 selector 过滤。

```bash
# ✅ 显式 plan 模式
rodski run @project_full

# ✅ 临时 selector 模式
rodski run --tag smoke

# ✅ 文件 + --case-id（v11.5.0，见 §6.5；--case-id 必须与单个用例文件路径一起使用，可逗号分隔多个 ID）
rodski run case/order/refund/refund_apply.xml --case-id TC001

# ❌ 不支持：plan 与 selector 同时使用
rodski run @project_full --tag smoke
rodski run @project_full --group negative
rodski run @project_full --priority P0
rodski run @project_full --case-id TC001

# ❌ 不支持：--case-id 与目录一起使用（跨文件同 ID 会有歧义，报 SKI208）
rodski run case/order/ --case-id TC001

# ✅ 执行方式参数不是执行范围 selector，可与 @plan_id 同用（v11.6.0）
rodski run @project_full --workers 4 --session-mode shared_browser --evidence concise --report html,junit
```

`--workers`、`--session-mode`、`--evidence`、`--report`、`--headless`、`--record*` 等只改变「怎么执行 / 产出什么」，不改变「执行哪些用例」，因此**不属于**执行范围 selector，不受上述互斥约束。

`--data-id` / `--exclude-data-id`（v11.9.0）只在计划已选中的数据驱动用例内部过滤实例，不改变计划选中哪些用例，**不属于**执行范围 selector，可与 `@plan_id` 同用（见 §7.8.5）；**不带 `@plan_id` 使用时报错**并以非 0 退出。

REQ-012 调试参数 `--break-at` / `--start-from` / `--stop-at` / `--step-mode` / `--driver-level`（v11.8.0）**是否属于执行范围 selector、能否与 `@plan_id` 同用，尚未定义**（待 Owner 决定：O9）。当前实现不把它们视为 selector（不参与互斥检查）；其中 `--start-from` / `--stop-at` 实际会改变执行的步骤范围。交互断点能力尚未完成（REQ-012 验收 1/37）。`--debug` 只对 `kind=scenario_debug` / `step_debug` 计划生效。

若 selector 结果需要长期复用，必须先生成 plan XML，再以显式 plan 模式执行：

```bash
rodski plan create invoice_tax_point_smoke --kind suite --from-tag smoke
rodski run @invoice_tax_point_smoke
```

**生成 plan 的命令必须写出 `<case file>`**（v11.8.30，A11）：`plan create --from-tag/--from-group`、`plan add-scenario`、`plan debug-scenario`、`plan debug-step` 新建的 `<case>` 都带 `file`；未显式给 `--file` 时按用例 ID 在 `case/` 中唯一定位，同一 ID 出现在多个用例文件中时报错并要求 `--file <相对 case/ 的路径>`，不生成会触发 SKI207 的计划。`plan create --kind` 只接受 `suite` / `scenario_debug` / `step_debug`，压测计划（`kind=load`）需手写。

**plan kind 约束**：

| kind | 用途 |
|------|------|
| `suite` | 常规测试计划，选择执行哪些 case/scenario/step；唯一允许 `data_driven` 的 kind（§7.8.1） |
| `scenario_debug` | 单用例按 scenario 调试（配合 `<debug>` 与 `--debug`） |
| `step_debug` | 单用例按 step 调试（配合 `<debug>` 与 `--debug`） |
| `load` | 性能压测计划，走独立执行路径（§21），使用 `<load_profile>` 与 `case@weight` |

**plan.xsd 元素归属**（已核实 `plan.xsd`）：

| 元素 / 属性 | 只用于 | 说明 |
|-------------|--------|------|
| `<debug prepare step_mode cleanup>` | `scenario_debug` / `step_debug`，且需 `--debug` | 位于 `<test_plan>` 第一个子元素。`prepare`：`auto`（默认，执行 pre_process；`step_debug` 的 `from` / `only` 还会先执行目标 step 之前的步骤）/ `case`（只执行 pre_process）/ `none`（跳过 pre_process，v11.8.32 起可用）。`step_mode`：`all`（默认，执行整个 scenario）/ `from`（从目标 step 执行到 scenario 末尾）/ `only`（只执行目标 step）。`cleanup`：默认 `否`，**默认不执行 post_process**，`是` 才执行 |
| `<load_profile mode>` | `load` | `concurrency`、`duration_seconds` 必填，`ramp_up_seconds`、`think_time_ms@min/max`、`max_rps`、`host` 可选；`mode` 只有 `api` 可执行（§21）。`max_rps` 当前**未实现**（运行时不读取） |
| `case@weight` | `load` | 任务权重，默认 1 |
| `case@data_driven` | `suite` | §7.8 |
| `<suite id title execute tags>` | `suite` | v11.11.0，§7.9。计划顶层要么全是 `<suite>`，要么全是 `<case>` / `<case_dir>`（XSD 强制）；`<suite>` 内可写 `<case>` / `<case_dir>`，语义与顶层相同；不能与 `default_execute="是"` 同用 |
| `test_plan@max_parallel` | `suite` | v11.11.0，§7.9。同一计划同时执行的测试套数量上限（正整数），不写 = 不限 |

不加 `--debug` 运行调试计划时，按普通计划的选择规则执行（不应用 `<debug>`）。

**执行优先级约束**：

```text
case XML 中 <case execute="否">
  > test_plan.execute="否"
  > plan case execute="否"
  > plan scenario execute="否"
  > plan step execute="否"
  > test_plan.default_execute
```

只要上层关闭，下层即使显式开启也不得执行。

**v6.3.0 suite plan 执行语义**：

- `rodski run @plan_id` 从当前测试模块的 `plan/{plan_id}.xml` 读取显式计划，并把选择结果传入 `SKIExecutor`；`--dry-run` 必须输出 selected / skipped / stale references，不执行关键字。
- `default_execute="是"`：suite plan 中未显式配置的 case/scenario 默认执行。
- `default_execute="否"`：只执行 plan 中显式 `execute="是"` 的 case/scenario/step；未选中的 case 返回 `SKIP`，未选中的 scenario 记录 scenario 级 `SKIP`。
- plan 中 `case` / `scenario` / `step` 的 `execute="否"` 均不得执行，并应写入可追溯的 skip reason。
- stale 引用（不存在的 case/scenario/step）必须记录在 selection / dry-run 输出中，不得导致执行崩溃。
- step 选择的 `no` 是 scenario 内直接 `<test_step>` 的 1-based 序号；v6.3.0 首版只过滤 scenario 直接子步骤，不递归选择 `if` / `loop` 内部子步骤。
- 裸 `<test_step>` 维持兼容规则：只要其所属 case 被执行，裸步骤不受 scenario 选择过滤影响。

---

### 7.8 计划级数据驱动约束（v11.9.0）

同一个用例流程用多组数据各执行一次、每组得到独立结果。数据驱动**只在测试计划中声明**，用例 XML 与业务模型 XML 不感知数据驱动。

#### 7.8.1 声明位置

```xml
<!-- plan/login_matrix.xml -->
<test_plan id="login_matrix" kind="suite">
  <case file="login/flow.xml" id="LOGIN_FLOW" data_driven="LoginFlow_matrix"/>
</test_plan>
```

- `plan.xsd` `<case>` 的可选属性 `data_driven` = 数据驱动表名；计划 XML 只写表名，不写行、列、DataID。
- Case XML、业务模型 XML **不得**声明数据驱动，不得出现 `${row}` 之类的行引用。
- 只有 `kind="suite"` 计划可以使用 `data_driven`；调试计划（`scenario_debug` / `step_debug`）与压测计划（`load`）使用时报错。

#### 7.8.2 基础 DataID

- 用例必须带基础 DataID，不经计划也能独立运行（只执行一次，全部使用基础 DataID）。
- 数据驱动只覆盖需要变化的引用；驱动表中没有列出的引用、或单元格为 `BLANK` 的，继续使用基础 DataID。

#### 7.8.3 数据驱动表（`table_kind='driver'`）

数据驱动表是**测试计划、测试用例、测试步骤三者的对应关系表**，存放在数据表（CSV 或 `data/data.sqlite`，两种格式字段语义相同）：

| 元表 | 含义 |
|------|------|
| `rs_datatable` | `table_kind='driver'`；`model_name` = 绑定用例 `case_file::case_id`；`row_mode='standard'`；`remark` **必填**（目的、所属计划） |
| `rs_datatable_field` | 列 = `表名.基础DataID`（表名为该处引用实际读取的数据表：`type/send/DB` 为模型名，`verify` 为 `模型名_verify`，`business_call` 输入为 `ref`、期望为 `ref_verify`） |
| `rs_row` | 行 = 实例；`data_id` 为实例 DataID，`remark` 为实例标题 |
| `rs_field` | 单元格 = 替换后的 DataID 或 `BLANK` |

- 单元格**只能是** DataID（必须存在于该列的表中）或 `BLANK`；不得写字段值、表达式、`${...}`。
- 字段集合一致约束同样适用：每行必须有全部列。
- 一张驱动表只绑定一个用例；同一用例可以有多张驱动表，由不同计划挂载。
- 驱动表名不得与模型名、`模型名_verify`、业务模型 ID 同名。
- 驱动表是测试数据，不是计划表；计划 XML 仍不写入 `data.sqlite`（§7.7）。

#### 7.8.4 替换规则

- 一个模型对应一张数据表**不变**：替换只改变读取的行，不改变读取的表。
- 只替换用例 XML 中三阶段（含 `scenario` / `if` / `loop` 内）`type` / `send` / `DB` / `verify`（`check`）步骤 `data` 的**字面 DataID**，以及 `business_call@input` / `@expect`；`navigate` / `launch` 的 data 是 URL / 应用路径，不参与替换。
- 不替换：动态 DataID（`${...}`、`L00${i}` 拼接、GlobalValue）、数据字段值中的 `表名.DataID.字段`、业务模型节点 XML 内的字面 DataID、`business_call@flow`。
- 同一 `表名.基础DataID` 在用例中出现多次时一起替换。

#### 7.8.5 实例

- 驱动表每一行展开为一个实例，实例 ID = `用例ID[DataID]`，按行顺序执行。
- 实例之间隔离：浏览器 / 移动端会话、Return 历史、`set` 变量（每个实例开始时清空 Return 历史，`set` 变量恢复为该用例第一个实例开始前的快照）；一个实例失败不影响后续实例。注意：普通用例之间当前**没有**这种隔离（§22，待 Owner 决定：O1）。
- 驱动表 0 行报错，不允许 0 个实例静默通过。
- `--data-id a,b` / `--exclude-data-id c` 只过滤数据驱动实例（值可写 `DataID` 或 `用例ID[DataID]`），可与 `@plan_id` 同用；`--data-id` 的值匹配不到任何实例时报错，计划中没有数据驱动用例时使用二者也报错；`--case-id` 仍是与 `@plan_id` 互斥的 selector。
- 同一用例在一个计划中只能挂一张驱动表；驱动表的实例 DataID 必须是字面值（不含空格、逗号、方括号、点等）。
- 结果中每个实例一条记录：`case_id` 与 `instance_id` 均为 `用例ID[DataID]`，另带 `template_case_id`（模板用例 ID）、`driver`、`data_id`、`instance_title`（驱动表行备注）与 `replacements`（实际生效的替换，`表名.基础DataID=新DataID; ...`）。

#### 7.8.6 业务模型

- 数据驱动作用于**调用业务模型的用例**，不作用于业务模型本身；同一计划中调用同一业务模型的其他用例不受影响。
- 只替换 `business_call@input` / `@expect`；`flow` 是用例的测试意图，不随数据改变，某个实例实际路径与 `flow` 不一致即该实例失败。
- 业务模型节点内通过 `${Business.InputDataID}` 取得替换后的输入 DataID。

#### 7.8.7 备注

- 驱动表表备注必填（为空报错）；驱动表行备注作为实例标题。
- 被驱动表引用的模型数据行**鼓励**写备注（所属计划 / 驱动表、用途）；缺失时输出 WARN，不阻断执行。

#### 7.8.8 校验先于副作用

以下校验在计划编译阶段完成，失败时不启动任何浏览器 / App、不发送请求：驱动表存在且 `table_kind='driver'`、绑定用例与计划 `<case file id>` 一致、表备注非空、至少 1 行、列名格式与列表存在、列的基础 DataID 在该用例中被字面引用、单元格 DataID 存在。每张驱动表在一次运行中只从 SQLite 读取一次。

数据驱动配置错误统一抛 `DataDrivenError`（`core/data_driven.py`）。**当前实现缺陷**：`DataDrivenError` 直接继承 `Exception`，没有 SKI 错误码，与"报错带 SKI 码"的约定不符（待 Owner 决定：O11，见附录 B）；CLI 预检时以"错误: 数据驱动配置无效（未执行任何用例）"列出全部问题并以非 0 退出。

---

### 7.9 测试套与分发清单约束（v11.11.0）

**定位**：测试计划是"如何用执行器执行 rodski 用例"的唯一描述。计划自己声明怎么划分测试套、每个套需要什么执行能力、最多同时执行几个套。执行方（rodski-factory 等）是基础设施，只读取计划编译出的分发清单，按 `requires` 匹配执行器。**不得**把具体测试任务写进执行方的配置，也**不得**由执行方自行拆分用例。

#### 7.9.1 结构

```xml
<test_plan id="shop_full" kind="suite" title="商城全量" max_parallel="2">
    <suite id="order" title="下单流程" tags="冒烟">
        <case_dir path="order"/>
        <case file="order/create.xml" id="ORDER_1" data_driven="OrderMatrix"/>
    </suite>
    <suite id="archive" title="归档（停用）" execute="否">
        <case file="common/extra.xml" id="EXTRA"/>
    </suite>
</test_plan>
```

- **套内顺序执行，套与套之间可以并发分配**。一个套在一个执行器上整体执行，不再拆分。
- 计划顶层要么全是 `<suite>`，要么全是 `<case>` / `<case_dir>`，不得混用（XSD 强制）。不写 `<suite>` 时整个计划是一个**隐式套 `default`**：用例选择与顺序执行的结果与 v11.10 一致。有两处差别：`--workers` 只调度计划选中的用例文件（§7.9.6），设备队列里不需要设备的计划由本地 worker 执行，不再丢弃（§11.5 第 4a 条）。`--suite default` 在 `run` 与 `queue` 中都等于不过滤。
- `<suite>` 只能用于 `kind="suite"`；`max_parallel` 同样只能用于 `kind="suite"`；`<suite>` 不能与 `default_execute="是"` 同用（测试套划分必须显式）。
- `suite@id` 只允许 `[A-Za-z0-9_-]`，计划内唯一。
- `suite@execute="否"`：整套停用，套内用例记为 `SKIP`，skip reason 为 `suite_execute_false`。
- `suite@tags`：对执行环境的附加要求（逗号分隔），原样写入清单交给执行方匹配，rodski 不解释。
- `test_plan@max_parallel`：同一计划同时执行的套数上限（正整数），不写 = 不限（由执行方容量决定）。

#### 7.9.2 用例归属

一条用例只属于一个套。归属裁决优先级：

1. 显式 `<case>` 优先于 `<case_dir>`；
2. `<case_dir>` 之间，路径较长（更具体）的优先；
3. 同一优先级被多个套认领 → **报错**（列出冲突的套），不得按书写顺序默认归属。

`execute="否"` 的 `<case_dir>` 不参与认领。同一用例文件中的用例被拆到多个套时输出 `[WARN]`，因为文件内用例的先后依赖要由计划作者保证。

#### 7.9.3 能力聚合（混合用例不拆分）

- 能力只分 4 类粗分类：`web` / `android` / `ios` / `desktop`。接口（`interface`）与数据库（`database`）模型归入 `web`（本机即可执行）。
- 每条用例的 `requires` 按**整条用例的全部步骤**聚合：`pre_process` / `test_case` / `post_process`、`if` / `loop` 内的步骤、`business_call` 引用的业务模型节点内的步骤都计入；`navigate` / `launch`（不带 model 时）按目标判定（`app://android/...` → android，`app://ios/...` → ios，其他非空目标 → web）；data 整体写成 `GlobalValue.组.变量` 时先解析成变量值再判定，内嵌在其他文本中的引用不解析。`run` 步骤的 model 是 `fun/` 脚本工程名（或空，表示内置函数），不计入能力。
- `driver_type="mobile"` 按 `--platform` → `globalvalue` 的 `Mobile.Platform` → `DefaultValue.Platform` 确定平台，都没有时报错。桌面模型额外产生 `os:windows` / `os:macos` 标签，写入套的 `tags`。
- 套的 `requires` 是套内全部用例 `requires` 的并集。**同时需要 web、android、db 的用例需要能同时提供这些能力的执行器**，不得按能力把一条用例拆到多个执行器上。
- 一个套同时需要 `android` 与 `ios` 时报错（单台设备无法执行），`--allow-cross-platform-plan` 可显式放行。

#### 7.9.4 数据驱动

数据驱动位于计划之下、用例之上（§7.8）：实例跟随模板用例所在的套，套内按驱动表行顺序相邻执行，**不得**把一张驱动表的实例拆到不同套或不同执行器。

#### 7.9.5 分发清单 `rodski.plan-manifest/1`

`rodski plan compile @plan_id [--json]` 输出分发清单（在模块目录下执行）。不加 `--json` 时输出文本摘要。

```json
{
  "schema": "rodski.plan-manifest/1",
  "rodski_version": "11.11.0",
  "module": "product/shop/full",
  "plan_id": "shop_full",
  "digest": "sha256:...",
  "max_parallel": 2,
  "implicit_suite": false,
  "suites": [
    {"id": "order", "title": "下单流程", "execute": true, "requires": ["android", "web"],
     "tags": ["冒烟"], "weight": 12,
     "cases": [{"case_file": "order/create.xml", "case_id": "ORDER_1",
                "instance_id": "ORDER_1[base]", "requires": ["android", "web"]}]}
  ],
  "warnings": [],
  "skipped": [{"case_file": "common/extra.xml", "case_id": "EXTRA", "reason": "suite_execute_false", "suite_id": "archive"}],
  "stale_references": []
}
```

- `weight` 是套内用例 XML 中 `<test_step>` 数之和（不含业务模型节点内步骤），供执行方估算耗时，不影响执行语义。
- `digest` 覆盖计划文件、`model/model.xml`、被选中用例的文件、被引用的业务模型文件；**不覆盖** `data.sqlite` 与 `globalvalue.xml`（数据与环境变化不影响分发），与模块所在绝对路径无关。
- 编译失败时（结构错误、归属冲突、能力无法判定、跨平台套）清单只含 `schema` / `plan_id` / `errors`，命令非 0 退出。错误按阶段报告：计划解析失败或结构错误时只报这一阶段（结构错误一次列出）；结构通过后，归属冲突一次列出；归属通过后，能力与跨平台错误一次列出。修复一个阶段的错误后，下一阶段的错误才会出现。

#### 7.9.6 执行

| 方式 | 语义 |
|------|------|
| `rodski run @plan` | 按计划中套的顺序依次执行全部启用套；结果 `<result suite_id>`，`<summary plan_id suites digest>`（`result.xsd` 可选属性） |
| `rodski run @plan --suite a[,b]` | 只执行指定套（逗号分隔，去重保序）。只能与 `@plan_id` 同用；套不存在或已停用 → 报错 |
| `rodski run @plan --expect-digest D` | 当前编译 digest 与 D 不一致 → 报错（入队后计划 / 用例被改动） |
| `rodski run @plan --workers N` | 计划有 `<suite>` 时一套一 worker、套内顺序，并发数 = min(N, `max_parallel`, 启用套数)；能力判断只看本次执行的套（`--suite` 过滤后、启用的）；同时给了 `--model` 时不按套并发，回落顺序执行。隐式计划仍按用例文件调度，但只取计划选中的文件（§23.3） |
| `rodski queue --plans @plan` | 调度单元是测试套（§11.5）；子进程执行 `rodski run @plan --suite ID --expect-digest D`，`--allow-cross-platform-plan` 与 `--report` / `--data-id` 等执行参数一起透传 |
| `rodski run @plan`（自动转队列） | `globalvalue` 的 `Mobile` 组配置了多设备时，`run` 自动转 `queue`；本次要执行的套都不需要 `android` / `ios` 时不转，直接在本进程执行；`--no-queue` / `--udid` 也不转 |

`--suite` / `--expect-digest` 不是执行范围 selector，不受 `@plan_id` 与 selector 互斥规则（§7.7）约束；但它们只能与 `@plan_id` 同用。`--dry-run` 按套归属列出选择结果（每项带 `[套 id]`），给了 `--suite` 时只列出指定套。

队列只调度**启用且有可执行用例**的套：套内用例全部 `execute="否"` 时该套不入队，也不在 `summary.json` 中出现；这些用例在编译清单的 `skipped` 中列出。

#### 7.9.7 校验先于副作用

计划结构、用例归属、能力判定、跨平台、`--suite` 合法性、`--expect-digest` 校验全部在编译 / 预检阶段完成。失败时不启动浏览器 / App、不发送请求、不创建结果目录，CLI 列出全部问题并非 0 退出。

测试套错误以普通异常（`PlanSuiteError` / `CapabilityError`，`ValueError` 子类）报告，没有 SKI 码（同 O11，见附录 B）。

---

## 8. 固定与动态测试步骤（架构规划）

本节描述在「Case XML 固定步骤」与「CLI/运行时插入的动态步骤」并存时的**架构原则与约束**。实现可落在分支 `feature/dynamic-case-refactor` 上，落地前以本文为准。

### 8.1 目标与边界

| 能力 | 说明 |
|------|------|
| 固定步骤 | 来自 `case/**/*.xml` 的 `<test_step>`，顺序与内容在运行前已知 |
| 动态步骤 | 由 CLI 指令、扩展点或运行时策略在**执行过程中**插入的、与 Case 文件非一一对应的步骤 |
| 混合执行 | 同一用例阶段内，执行序列为「固定步骤流」与「动态步骤」的**可组合序列**（插入位置由策略决定，例如某固定步前后、或某关键字回调后） |
| 运行时控制 | 在固定步骤**执行过程中**，允许通过外部命令（如 CLI / 服务端下发）进行**暂停**、**插入**、**终止**，以改变后续执行路径（见 8.6） |

**非目标（首版可明确不做）**：在数据表 XML 中根据「动态步骤」解析 `Return[...]`（见 8.4）。

### 8.2 推荐设计模式（保障架构清晰）

| 模式 | 用途 |
|------|------|
| **Command（命令）** | 将单步执行抽象为统一对象（如 `StepCommand`）：携带 `action` / `model` / `data` 及元数据），`SKIExecutor` 只调用「执行一步」，不区分来源。 |
| **Strategy（策略）** | **步骤来源策略**：`StaticStepSource`（解析 XML）、`DynamicStepSource`（CLI/插件/钩子注入）。执行引擎依赖策略接口，而非具体来源。 |
| **Iterator / Pipeline（流水线）** | 对外表现为**统一的步骤迭代器**：先展开固定步骤，再在约定锚点**插入**动态步骤；遍历即执行，避免在执行循环里散落 `if cli` 分支。 |
| **Template Method（模板方法）** | `_run_steps` / `execute_case` 保持「阶段 → 遍历步骤 → 执行单步」骨架不变；**变化点**下放到「如何生成下一步」的策略与插入点配置。 |
| **Facade（可选）** | CLI / GUI 入口通过薄封装统一构造「策略组合 + 执行器」，避免调用方直接操作内部列表。 |

**原则**：执行主路径**只认「步骤序列」**，不认「文件行号」；XML 与 CLI 都**适配成同一套步骤描述结构**后再进入引擎。

### 8.3 步骤编号与结果留存（双轨）

为避免「动态插入」打乱追溯，采用**双轨编号**（实现时字段名可映射到代码/result 扩展）：

| 概念 | 含义 | 典型用途 |
|------|------|----------|
| **逻辑序号（固定）** | 仅针对 Case XML 中**固定** `<test_step>` 的顺序编号（如 1…N，可按阶段分别计数或全局计数，实现时需统一一种规则并文档化） | 与用例文件对齐、**Return 正索引**若表示「第 k 个固定步骤」则与此轨对齐 |
| **运行时序号** | 实际执行顺序的单调递增序号（1…M），**包含**所有固定 + 动态步骤 | 日志、自动截图命名、未来步骤级结果明细 |

**结果 XML（`result.xsd`）**：当前以**用例级**结果为主；若需步骤级追溯，应在后续版本中扩展 schema（例如每条用例下可选 `<steps>`，子节点带 `logical`、`runtime`、`source`），且须通过 XSD 校验。**不得**在未扩展 schema 的情况下写入非约定结构。

### 8.4 Return 关键字与 `-1` 语义（过渡期约束）

- **`${Return[-1]}`**：表示**固定步骤管线**中「上一步」的返回值（与当前 `KeywordEngine._return_values` 追加语义一致），**不**跨越动态插入步去指「物理上的上一步」，除非将来明确定义并实现「动态步是否入栈」。
- **动态步骤数据表**：**暂不支持**在数据表 XML 中使用 `${Return[...]}`引用动态步骤产生的数据；若需传参，首版应通过 **GlobalValue / 显式 set** 等既有机制传递。
- **正索引 `${Return[0]}` 等**：继续表示固定返回队列中的槽位；与动态步骤混跑时，**不得**假设与「运行时序号」一一对应。

### 8.5 CLI 与扩展点（约束）

- CLI 传入的动态命令应被解析为与 Case 同构的**步骤描述**（同一套关键字与参数规则），再进入 `StepCommand` 流水线。
- 插入点（在哪些固定步前后允许插入）应有**白名单或配置**，避免任意位置插入破坏预处理/用例/后处理语义。

### 8.6 运行时控制命令：暂停、插入、终止（CLI / 服务端控制入口未实现：O7）

> **当前实现**（`core/runtime_control.py`，已核实）：进程内命令队列已实现 pause / resume / insert / terminate / force_terminate，均在**步骤边界**处理；**CLI / GUI / 服务端下发控制命令的入口未实现**（待 Owner 决定：O7）。本节下文是目标设计。

在**固定步骤执行过程中**，执行器应支持一类**控制命令**（来源可为 CLI、本地 GUI、或**服务端**远程下发），用于改变测试执行行为。与「普通测试步骤」不同，控制命令属于**元操作**，不占用 Case XML 中的固定 `<test_step>` 行号。

| 命令 | 语义 | 实现要点 |
|------|------|----------|
| **暂停（pause）** | 当前执行流在**安全边界**（见 8.7）停住，不再继续执行后续步骤，直至收到**继续（resume）**或**终止** | 执行循环需可中断、可恢复；暂停期间可接受新命令（如插入） |
| **插入（insert）** | 在**当前固定步骤流**中插入一条或多条**新测试步骤**，立即执行或排队执行（由策略决定） | 插入的步骤**格式与现有 `<test_step>` 一致**（`action` / `model` / `data` 语义不变）；可附带**临时** `model` 片段与**临时**数据表（内存或临时目录中的 XML），经与正式模块相同的解析与校验流程后进入引擎 |
| **终止（terminate）** | 结束当前用例或当前执行会话 | 区分**正常终止**（在**当前步骤执行完成后**停止）与**强制终止**（见 8.7） |

**插入步骤的格式约束**：

- 与 Case XML 中 `test_step` **同一套**关键字与参数模型；不得引入第二套「动态专用」语法。
- 若使用临时模型 / 数据：应在执行上下文中**注册为临时资源**（生命周期限于本次插入或本会话），避免污染磁盘上的正式 `model/`、`data/`；或写入约定临时目录并在会话结束后清理。

### 8.7 服务端命令与「当前步骤执行中」的时序（默认排队；强制终止"不等当前步骤"未实现：O7）

> **当前实现**：`force_terminate` 同样只在步骤边界抛出 `ForceRunTermination`，**要等当前步骤结束**；下表"强制终止不要求等待当前步骤自然结束"尚未实现（待 Owner 决定：O7）。

当**服务端**（或远程控制端）下发控制命令，而**当前测试步骤正在执行**（例如一次 `type` 批量、一次 `send`、一次 `run` 子进程尚未返回）时：

| 情形 | 默认行为 |
|------|----------|
| **一般命令**（暂停、插入、非强制的终止） | **等待当前步骤执行结束**（进入关键字后的整步执行完成）后，再处理该命令。即命令进入**队列**，按到达顺序在**步骤边界**生效。 |
| **强制终止** | **不要求**等待当前步骤自然结束；执行器应在**安全前提下**尽快中止（如取消后续步骤、关闭浏览器/会话、必要时终止子进程）。具体可中断点与资源清理顺序需在实现中明确并文档化。 |

**设计理由**：

- 步骤内部往往是对驱动、子进程、数据库事务的**原子意图**；中途打断易导致状态不一致。
- 强制终止是**显式**的例外路径，用于卡死、超时或人工紧急停止。

**执行器侧**建议抽象「步骤边界」：单步 `execute_step` 前后为**可接受控制命令**的时机；步内除非强制终止，不处理队列中的暂停/插入。

---

### 8.8 动态机制中的多模态问题判别（规划，未来实现）

在动态用例机制下，框架应支持一个“问题判别器（Issue Classifier）”接口，用于判断失败根因，服务于自动处置策略。

#### 8.8.1 输入证据（可扩展）

- 步骤上下文：`case_id`、phase、action/model/data、运行时序号
- 执行证据：错误码、异常栈、日志片段
- 界面证据：失败截图（必要时可含前后对比）
- 网络/接口证据：请求与响应摘要（状态码、关键字段）
- 历史证据：同用例最近 N 次运行结果与变化趋势

#### 8.8.2 输出分类（标准化）

- `CASE_DEFECT`：用例/数据/断言定义问题
- `ENV_DEFECT`：环境或依赖服务异常
- `PRODUCT_DEFECT`：疑似产品缺陷
- `UNKNOWN`：证据不足，需人工确认

判别输出必须包含：

- `category`（上述分类）
- `confidence`（0~1）
- `evidence_refs`（引用的日志/截图/响应证据）
- `recommended_action`（建议动作：insert/pause/terminate/escalate）

#### 8.8.3 设计约束

- 判别器是**可替换组件**：可先规则引擎，再替换为多模态 LLM。
- 若接入多模态 LLM，必须保留“证据引用 + 置信度”，禁止裸结论。
- 低置信度（如 < 0.6）不得自动执行高风险动作（如 `force_terminate`），需降级为人工确认或仅 `pause`。
- 判别结果属于“策略输入”，不直接改写原始执行结果；最终状态仍由执行器语义决定（PASS/FAIL/SKIP/ERROR）。

---

### 8.9 漫游测试执行约束（v8.3.0）

漫游是成功 `test_case` 与恰好一次 `post_process` 之间的**同步可选阶段**，不是 §8.6 的外部运行时控制命令。进入漫游必须同时满足：

1. `globalvalue.xml` 中 `Roam.Enabled=是`
2. 当前 `case.roam="是"`
3. CLI 显式使用 `rodski roam --case-file --case-id`（v11.5.0 起，原 `--case` 拆分为文件 + ID，见 §6.5/§7.7）或 `rodski run --roam`

单用例命令对找不到或不满足条件的目标分别报告 `SKI801`/`SKI802`；批量 `--roam` 对不满足条件的用例静默跳过。`case.roam="是"` 仅允许 `component_type` 为空或为 `界面`，否则抛 `SKI803`。

**决策引擎**（v8.4.0 架构解耦）：`rodski/core/` 不含任何具体决策引擎实现。进程内 `on_case_pass_roam_ready` Hook 必须注入决策引擎；没有有效 Handler 时以 `stopped_reason="no_handler"` 正常结束。CLI 可通过 `--roam-engine path/to/module.py` 加载引擎模块（模块须导出 `create_engine()` 工厂函数），适用于 subprocess 场景。

**步骤执行**：`_run_roam_session()` 把每个可执行动作转换为普通 test-step 字典，并同步调用 `_run_steps([step], "漫游")`。临时资源采用“快照 → `apply_insert_resources` → `_run_steps` → `finally` 恢复”流程。漫游步骤**不得**通过运行时控制命令的 insert 通道执行。

**安全守卫**：不可逆动作和低于 `MinConfidenceToAct` 的动作只记录不执行；同一 `(action, model, data)` 不重复执行；变体数、时长、token 或成本预算耗尽只写入 `stopped_reason`，不抛异常。`rodski/core/` 不提供任何默认决策引擎（`core/roam/` 只有类型定义与测试地图）；外部注入的引擎可回报 token/cost usage 并受同一预算约束。

**结果边界**：漫游 finding 或执行失败均不改变基础用例 PASS/FAIL。`roam_summary` 附加到结果字典并通过 JSON formatter 透传；v8.4.0 起同时写入 `CaseReport.roam`（`RoamReport` dataclass）；XSD 已定义 `RoamSummaryType`/`RoamFindingType`，HTML 报告扩展留后续迭代。

**测试地图**：`knowledge/` 只在首次写入时自动创建。`test_map.json` 使用 `schema_version=1`；标准库 Unix/Windows 文件锁超时 5 秒；锁内重新读取、按节点 `id` 和边 `(from,to,action)` 合并，再原子替换。读取到更高 schema 版本时只读，禁止旧实现覆盖。

---

## 9. 测试分层约束

### 9.1 原则

RodSki 的测试必须严格区分为两层：

1. **单元测试**：允许使用 `pytest`
2. **验收测试**：必须使用 `rodski-demo` 编写示例用例进行验收

**强制约束**：
- 单元测试只能用于验证局部实现、边界条件、异常语义、内部数据结构
- 验收测试必须通过 `rodski-demo` 的真实 Case / Model / Data 组织方式验证完整功能链路
- 一个迭代如果只有单元测试通过、没有 `rodski-demo` 验收用例，则**不能判定为验收完成**
- 迭代需求中的 `acceptance_tests.md` 必须在 `rodski-demo` 中落地为可执行或明确预留的示例用例

### 9.2 单元测试约束

| 规则 | 说明 |
|------|------|
| 允许 `pytest` | 可用于 `rodski/tests/` 下的单元测试 |
| 关注点 | 函数/类/模块级行为验证，不替代真实验收 |
| Mock | 允许使用 `unittest.mock` |
| 断言 | 使用 `pytest` / `assert` 均可 |

### 9.3 验收测试约束

| 规则 | 说明 |
|------|------|
| **必须使用 rodski-demo** | 验收测试必须落在 `rodski-demo/` 示例工程中 |
| **必须有 Case** | 至少补充或修改 `case/**/*.xml` 示例用例 |
| **必须有配套模型/数据** | 涉及新能力时，必须补充 `model/`、`data/` |
| **必须体现真实链路** | 必须以关键字 + 模型 + 数据的真实执行链路进行验证 |
| **可以分阶段启用** | 若 demo 页面/接口尚未准备好，可先 `execute="否"` 预留，但不能视为“已动态验收通过” |

### 9.4 完成判定

一个迭代要判定“开发完成”，至少需要同时满足：

1. 代码实现完成
2. 单元测试通过（如有）
3. `rodski-demo` 验收示例用例已补齐
4. 可执行的 `rodski-demo` 验收用例已实际运行并通过；若存在 `execute="否"` 的预留用例，则这些用例对应能力仅视为“示例已补齐，动态验收未完成”

---

## 10. 视觉定位设计约束

### 10.1 视觉定位的能力来源（v7.1.0 起）

> v7.1.0 之前本节以 OmniParser 为图像坐标识别核心；v7.1.0 起 rodski 核心已删除 OmniClient，各视觉定位器的实现以 §2.5.2 / §2.6 为准。

**架构原则**:
- `vision`（语义描述）由 rodski-perception 插件的 PerceptionBackend（默认本地 ollama + Qwen3-VL）提供，未安装时报 `PerceptionUnavailableError`（§2.6）
- `vision_image`（参考图）由 rodski 核心 OpenCV 模板匹配实现；`vision_bbox` 直接解析坐标；`ocr` 由注入的 OCR provider 实现（§2.5.2）
- 视觉定位作为**定位器类型**，不是独立关键字

### 10.2 视觉定位器类型（统一格式）

视觉定位通过扩展模型 `location type` 属性实现，不新增关键字：

| 定位器类型 | 格式 | 说明 | 示例 |
|-----------|------|------|------|
| `vision` | `<location type="vision">语义描述</location>` | perception 插件 VLM 语义匹配定位（§2.6） | `<location type="vision">登录按钮</location>` |
| `vision_image` | `<location type="vision_image">参考图路径</location>` | OpenCV 模板匹配（rodski 核心） | `<location type="vision_image">../assets/login_btn.png</location>` |
| `ocr` | `<location type="ocr">文字</location>` | OCR 文字识别定位（OCR provider，§2.5.2） | `<location type="ocr">登录</location>` |
| `vision_bbox` | `<location type="vision_bbox">x1,y1,x2,y2</location>` | 坐标定位（Agent 探索生成） | `<location type="vision_bbox">100,200,150,250</location>` |

### 10.3 模型定义格式

```xml
<!-- 语义定位（perception 插件 VLM 匹配） -->
<element name="loginBtn" type="web">
    <type>button</type>
    <location type="vision">登录按钮</location>
</element>

<!-- OCR文字定位 -->
<element name="loginBtn" type="web">
    <type>button</type>
    <location type="ocr">登录</location>
</element>

<!-- 坐标定位（Agent 探索后生成） -->
<element name="submitBtn" type="web">
    <type>button</type>
    <location type="vision_bbox">100,200,150,250</location>
</element>
```

**约束**：
- 使用 `<location type="类型">值</location>` 格式，与传统定位器一致
- `vision` 值为**语义描述文本**（与 §2.5.2 一致）；参考图路径写在 `vision_image`（相对 model.xml 所在目录或绝对路径）
- `ocr` 值为要识别的文字内容
- `vision_bbox` 坐标为像素坐标（Web）或屏幕绝对坐标（Desktop）

### 10.4 使用现有关键字

视觉定位复用现有关键字，不新增 `vision_click` 等：

```xml
<!-- 使用 type 关键字 -->
<test_step action="type" model="LoginPage" data="L001"/>
```

数据表：
```xml
<row id="L001">
  <field name="loginBtn">click</field>
  <field name="username">admin</field>
</row>
```

### 10.5 Agent 与 RodSki 的职责划分

**RodSki 的职责**：
- ✅ 执行 XML 定义的操作
- ✅ 支持视觉定位器类型（vision/vision_bbox）
- ✅ 返回结构化的执行结果
- ✅ 提供工具辅助 Agent 生成 XML

**Agent 的职责**：
- ✅ 探索页面/应用（使用自己的视觉能力）
- ✅ 生成模型 XML（使用 LLM 能力）
- ✅ 决策执行策略（选择用例、插入步骤）
- ✅ 处理执行结果并调整

**协作模式**：
```
1. Agent 探索 → 发现元素和操作路径
2. Agent 生成 XML → 记录为活文档
3. Agent 调用 RodSki → 执行 XML
4. RodSki 返回结果 → Agent 分析并决策下一步
```

### 10.6 辅助工具（可选）

RodSki 可提供工具辅助 Agent 生成 XML：

```bash
# 验证指定模型（在模块目录下执行）
rodski model validate LoginPage
# 按 XSD 校验整个模型文件
xmllint --noout --schema rodski/schemas/model.xsd model/model.xml
```

**注意**：这些是辅助工具，不是探索功能。探索由 Agent 完成。CLI 中没有 `rodski validate-model` / `rodski generate-model` 命令。

视觉定位的执行流程：

1. 框架读取模型定义，识别视觉定位类型（`vision` / `vision_image` / `ocr` / `vision_bbox`）
2. 截取当前屏幕 / 页面
3. 按定位类型匹配（`vision` 走 perception backend；`vision_image` 走 OpenCV；`ocr` 走 OCR provider；`vision_bbox` 直接用坐标）
4. 返回目标元素坐标
5. 使用坐标执行操作（点击 / 输入，§1.2 第 5 条）；每轮新截图，受 AutoWait 控制（§13）

### 10.7 约束规则

- ❌ 不新增 `vision_click`、`vision_input` 等关键字
- ❌ 不在 Case XML 中直接写坐标
- ✅ 视觉定位作为模型定位器类型
- ✅ 复用现有关键字（见 §5）
- ✅ 坐标信息记录在模型 XML 中

---

## 11. 桌面平台约束

### 11.1 平台标识

**驱动选择以 `model@driver_type` 为准**（`model_parser.py` `get_model_driver_type`，已核实）：`<model driver_type="...">` 决定该模型用哪个驱动；未写时接口模型按 `interface`、其余按 `web`（Playwright）。`element@type`（如 `type="windows"`）**不参与驱动选择**，只作为元素类型提示（`type="interface"` 例外：用于推断接口模型，§1.1）。桌面 / 移动端模型必须在 `<model>` 上写 `driver_type`。

`DriverType` 枚举中的 `web` / `interface` / `other`：`web` 为 Web 驱动（默认）；`interface` 表示接口模型（等价于 `model@type="interface"` 的驱动路由）；`other` 按非 Web 驱动路由到 DesktopDriver。

桌面平台使用操作系统类型作为 `driver_type`：

| driver_type | 说明 | 适用场景 |
|------------|------|---------|
| `windows` | Windows 桌面应用 | Win10/Win11 桌面自动化 |
| `macos` | macOS 桌面应用 | macOS 桌面自动化 |

移动端平台的 `driver_type` 枚举（见 `rodski/schemas/model.xsd` `DriverType`）：

| driver_type | 说明 | 适用场景 |
|------------|------|---------|
| `android` | Android 设备（Appium + UiAutomator2） | Android 真机 / AVD |
| `ios` | iOS 设备（Appium + XCUITest） | iPhone / iPad 真机 / Simulator |
| `harmony` | 鸿蒙 HarmonyOS NEXT 手机（hmdriver2 + hdc，v11.14.0） | 鸿蒙 NEXT 真机 / 模拟器 |
| `mobile` | 平台无关移动端标记，运行期通过 `globalvalue.xml Mobile.Platform` 解析为 `android` / `ios` / `harmony` | 跨平台共用模型 |

**`mobile` 平台解析规则（v7.0.0）**：

运行期 `_resolve_mobile_platform()` 读取顺序：
1. `--platform ios|android|harmony` CLI 参数（最高优先级；实现上由 CLI 写入 `Mobile.Platform` 覆盖 globalvalue）
2. `globalvalue.xml` `Mobile.Platform` 组变量
3. `globalvalue.xml` `DefaultValue.Platform` 变量
4. 都未填时默认 `android`；填了 `android` / `ios` / `harmony` 以外的值报「不支持的平台」（v11.14.0 起，SSPEC-010 C-1；此前回退 `android`）

**鸿蒙（v11.14.0，SSPEC-010）**：设备号为 `hdc list targets` 的连接键，来源 `--udid` > 工厂下发 > `Mobile.UDID`；只有一台在线时自动选用，多台在线未指定或指定的设备不在线时报错并列出在线设备号（C-2，`core/harmony_device.py`）。`Mobile.AppPackage` = bundleName，`Mobile.AppActivity` = abilityName（可空，C-4）。定位类型 id / text / desc|description / type|class / xpath 与视觉定位，其他类型报「鸿蒙不支持的定位类型」（C-3）。gui_step 之后第一次取鸿蒙驱动时先探活，失效自动重连一次（C-7，`keyword_engine.mark_gui_step_finished`）。依赖 `rodski[harmony]`（hmdriver2==1.4.4）懒导入，未安装只让鸿蒙用例失败。暂不支持 `select` 与驱动级录屏。

**当前实现不一致（待修复：O14）**：多设备调度 `core/device_scheduler.py` 解析平台时只读 `Mobile.Platform`，不回退 `DefaultValue.Platform`。

CLI 用法示例：
```bash
# 切换到 iOS Simulator 验收（不改 globalvalue.xml）
rodski run @ios_app_smoke --platform ios
```

### 11.2 桌面端设计原则

**核心原则**：
- ✅ 关键字统一：type/verify/launch 与 Web 平台完全相同
- ✅ 驱动分离：桌面使用 pyautogui + 视觉定位驱动（`DesktopDriver`）
- ✅ 视觉定位为主（vision/ocr/vision_bbox）
- ❌ 不支持接口测试（`send` 关键字不适用于桌面端）

**统一关键字示例**：

```xml
<!-- Web 平台 -->
<test_step action="navigate" model="WebApp" data="L001"/>
<test_step action="type" model="LoginPage" data="T001"/>

<!-- Desktop 平台（关键字完全相同） -->
<test_step action="launch" model="DesktopApp" data="L001"/>
<test_step action="type" model="LoginPage" data="T001"/>
```

**模型定义驱动类型**（驱动由 `model@driver_type` 决定，§11.1）：
```xml
<models>
  <!-- Web 模型（driver_type 缺省 = web） -->
  <model name="WebLogin" type="ui">
    <element name="loginBtn" type="web">
      <location type="id">loginBtn</location>
    </element>
  </model>

  <!-- Desktop 模型：必须在 model 上写 driver_type -->
  <model name="DesktopLogin" type="ui" driver_type="windows">
    <element name="loginBtn" type="windows">
      <location type="ocr">登录</location>
    </element>
  </model>
</models>
```

### 11.3 vision_bbox 坐标约定

桌面场景下 `vision_bbox` 使用**屏幕绝对坐标**：

```xml
<!-- 桌面应用元素 -->
<element name="closeBtn" type="windows">
    <type>button</type>
    <location type="vision_bbox">1850,50,1900,100</location>
</element>
```

**约束**：
- 坐标为屏幕绝对像素坐标（左上角为 0,0）
- 桌面应用执行时**默认全屏**，避免窗口位置变化导致坐标偏移
- 非全屏应用需在模型中记录窗口位置信息

### 11.4 Desktop 驱动实现

桌面驱动基于 pyautogui + rodski 视觉定位模块（v7.1.0 起不再依赖 OmniParser）：

| 功能 | 实现方式 |
|------|---------|
| 启动应用 | pyautogui 或 subprocess |
| 截图 | pyautogui.screenshot() |
| 定位元素 | `rodski.vision.locator.VisionLocator`：vision（perception backend）/ ocr（OCR provider）/ vision_bbox（坐标） |
| 点击 | pyautogui.click(x, y) |
| 输入 | pyautogui.typewrite(text) |
| 获取文字 | OCR provider（`ocr_region`） |

**约束**：
- 桌面驱动仅支持视觉定位器（vision/ocr/vision_bbox）
- 传统定位器（id/css/xpath）在桌面端不可用

### 11.5 移动端多设备并发约束（v11.2.0）

**核心约束（不可违反）**：

1. **默认单设备执行**：模块未配置任何 `Device*` 变量（或显式 `DeviceCount=1`）时，
   移动端行为与 v11.1.0 **逐字节相同** —— 不自动转队列、不注入并发端口。
   （v11.3.0 起，配置要求多设备时 `rodski run @plan` 会**自动转 `rodski queue`**；
   见下方「设备选择」。）
2. **一个调度单元只用一个 app 设备**（v11.11.0 起调度单元是**测试套**，§7.9）：计划写了 `<suite>` 时一个启用且非空的套是一个单元；不写 `<suite>` 时整个计划是一个单元（与 v11.10 相同）。**不得**把一个套的 case/step 拆到多台设备上执行。该约束由 `PlanQueue` 的粒度**结构性保证**（队列只装 `PlanTask`，每个 `PlanTask` 是一个计划或一个套，无任何 case 级发放 API），不是运行时校验。子进程执行 `rodski run @plan --suite ID --expect-digest D`，入队后计划被改动时子进程在副作用前拒绝执行。
3. **动态领取**：多设备并行时，每台设备从队列领取**一个调度单元**，先跑完的设备回头领下一个。**不得**采用静态均分（预先给每台设备分配固定数量的单元）。同一计划同时在跑的套数不超过该计划的 `max_parallel`（`PlanQueue.claim` 跳过已达上限的计划，领取后面计划的单元）。
4. **跨平台单元不得入队**：一个套（隐式套即整个计划）同时需要 `android` 与 `ios` 时拒绝入队（`--allow-cross-platform-plan` 可显式放行）；套需要的移动平台与队列 `--platform` 不一致时同样在入队前报错。能力按整条用例聚合（§7.9.3）。
4a. **无需设备的单元走本地 worker**（v11.11.0）：`requires` 不含 `android` / `ios` 的套（纯 Web / 接口 / DB / 桌面）不占设备，由本地 worker（`local-N`，数量 `--local-slots`，默认 min(单元数, 4)）以 `--no-queue` 执行；`summary.json` 中该单元 `device_udid` 为 null。
5. **`kind=load` 计划不得混入设备队列**：设备×计划 与 VU×时长 是两个正交的执行模型，串在一起会产生无意义的压测数据。

**`Mobile.UDID` 覆盖顺序（硬约束）**：

`--udid` 的写入**必须晚于** `--platform` 的平台 globalvalue 合并。`globalvalue_ios.xml` 自身带 `Mobile.UDID`，写早了会被静默改回文件里的设备——**不报错，只是打错机器**。实现集中在 `rodski/rodski_cli/run.py` 的 `_apply_mobile_cli_overrides()`。

**并发端口（v11.2.0）**：

`wdaLocalPort`（iOS）/ `systemPort`（Android）/ `mjpegServerPort` 的 Appium 默认值**与设备无关**（8100/8200/9100）。同机两个并发会话会**复用第一台设备的 WebDriverAgent**，表现为随机的元素定位失败。故**显式指定 UDID 时**必须按 UDID 分槽注入端口（`mobile_port_slot()`，基址 + 10×槽位）；**未指定 UDID 时不得注入**（保持单设备路径不变）。

**设备选择（v11.2.0 起，v11.3.0 扩展为执行层配置）**：

- 设备发现不得回落到 `devices[0]`。发现 0 台设备 → **硬报错并给出排查提示**，非 0 退出。
- 显式给 `--devices` 却给不出 `--platform` → **报错**，不得探测猜测（Android UDID 给 iOS 用不会报错，只会打错机器）。
- 「用几台、什么类别的设备」是**用例执行层配置**，写在模块 `data/globalvalue.xml`
  （或平台专属 `globalvalue_<platform>.xml`）的 `Mobile` 组里，随用例/计划一起版本化：

  | 变量 | 取值 | 语义 |
  |---|---|---|
  | `DeviceCount` | 正整数 | 期望设备数。**不写 = 用上全部发现的设备**（与 v11.2.0 逐字节相同） |
  | `DeviceMix` | `real,simulator` | 组合偏好，逗号分隔、**顺序即优先级**。是偏好不是门槛 |
  | `DeviceScope` | `all`\|`real`\|`simulator` | 只在某个设备类别里挑 |
  | `DeviceList` | UDID 或设备名列表 | 显式设备池，给定时跳过自动发现 |

  设备条目可以是 **UDID 或设备名**（设备名在同一个 target 上稳定，UDID 换台机器就失效）。
  Android 侧的类别由 adb serial 前缀判定（见下方「Android 设备发现」）。

- **零设备是唯一的硬失败**：发现结果为空才报错。数量不足、组合凑不齐、
  `DeviceScope` 过滤后为空 —— 一律**降级并打印 `[WARN]`**，交回过滤前的设备池继续执行。
  用户要求原话：「至少有一个模拟器或真机可以执行情况下就可以自动执行」。
  **不得**为凑组合而拒绝执行，也**不得**静默降级。
- `rodski run @plan` 检测到 `Mobile` 组里有非默认设备配置（`DeviceCount>=2`、
  `DeviceMix`、`DeviceScope`、`DeviceList` 任一）时，**自动转 `rodski queue`** 调度
  （复用同一条 handle，不复制调度逻辑）。`--udid` 或 `--no-queue` 显式退出该转换
  —— 点名一台设备就是不要并行。写死 `DeviceCount=1` 等同不写，**不得**触发转换。
- 显式设备池优先于自动发现；`--devices` CLI 覆盖优先于 `DeviceList` 配置。
- **未写 `DeviceMix` 时真机优先**（v11.3.0）：真机是更稀缺、更接近真实用户的资源，
  插上就该用上。若按发现顺序截断，本机 20+ 台模拟器会把真机挤出前 N 台 ——
  配置里明明有真机可用，实际一台都没用上。故无 `mix` 时排序键为
  （真机在前，同类内已就绪的在前）。`DeviceScope=simulator` 是显式排除真机，
  该优先级**不得**越过 scope。
- 模拟器排序必须**优先取已就绪的**（`Booted` 优先于 `Shutdown`）：本机常有 30+ 台
  Shutdown 模拟器，按枚举序截断会挑到需要现 boot 的那几台。

**iOS 设备发现必须覆盖真机（v11.3.0）**：

`discover_devices("ios")` 必须**同时**枚举模拟器（`simctl`）与真机（`devicectl`）。
只用 `simctl` 会把 USB 真机完全排除在自动发现之外，而「真机 + 模拟器同机混跑」
是常规场景 —— 真机不该被迫由调用方手动喂 UDID。

- `devicectl` 的输出必须读 `--json-output` 写出的 **JSON 文件**。stdout 面向人眼、
  Apple 不保证跨版本稳定，**不得**解析 stdout。
- 真机过滤条件：`platform == iOS` + `reality == physical` +
  `transportType == wired` + `pairingState == paired`。
- **`tunnelState` 不得作为可用性判据**：开发者模式刚打开、CoreDevice 隧道尚未建立
  时它是 `disconnected`；开发者模式**关闭**时它同样是 `disconnected` —— 两者无法
  靠 tunnelState 区分，用它过滤会把正常设备误杀。
- `devicectl` 不可用（未装 / 无真机）时必须**静默降级**为「只有模拟器」，
  不得报错 —— 只跑模拟器的既有环境不受影响。
- `simctl` 枚举必须**只保留 iOS 运行时**：同一份输出里还有 watchOS / tvOS 模拟器
  （本机有十几台 Apple Watch），它们装不了 iOS 应用，混进设备池会让
  `DeviceMix=simulator` 选中一台注定建不起会话的设备。

**Android 设备发现（v11.3.0）**：

`adb` 对实体设备与 AVD 用的是同一套通道，但两者在混跑里是**不同类别**，
`DeviceMix=real,simulator` 依赖这个区分才有意义。

- 判定**必须**按 adb serial 前缀：`emulator-`（如 `emulator-5554`）是 AVD，
  其余（`JTK5T19929003495`、`192.168.1.9:5555`）是实体设备。
- **不得**用 `model:` / `product:` 限定符或设备名当判据 —— 那些由设备端上报，
  换镜像或改名就没了；serial 的形式由 adb 保证。
- **不得**把所有 adb 设备一律标成真机：那会让 AVD 在 `--list-devices` 里显示成
  `[真机]`，混跑配置永远凑不出「一台真机 + 一台模拟器」。

**异构设备混跑（v11.3.0）**：

真机与模拟器**平台相同但设备类别不同**，走 Appium 内部两条不同的 XCUITest 路径
（真机需签名并部署 WebDriverAgent）。混跑是比双模拟器更强的验收，且必须验证：

- 两台设备都被实际调度到（不得出现「给两台但只用一台」）；
- 跨设备计划的时间区间**重叠 > 5s**（串行不可能产生重叠，这是并行唯一诚实的证据）；
- 真机与模拟器拿到**不同的并发端口槽**（iOS 同槽会复用对方的 WDA，Android 同槽会
  复用对方的 UiAutomator2 会话端口，均表现为偶发的建会话/定位失败）；
- 真机至少完整执行 1 个计划（真机链路真实生效，不是空跑）。

真机首次跑 XCUITest 需现编译并部署 WDA（数分钟），验收脚本必须把这次预热放在
**计时窗口之外**，否则测到的是「首次部署」而不是「调度」。

Android 侧另有一条易误判的失败：被测 App 的 `API_BASE_URL` 是**编译期常量**
`http://127.0.0.1:8000`，设备上的 `127.0.0.1` 不是宿主机，必须对**每一台**设备
各做一次 `adb reverse`。漏掉任何一台，那台上的用例会在登录页超时失败，而错误
信息看起来像「应用 bug」。设备侧端口固定 8000（改不了），宿主机侧端口可变 ——
脚本据此与占用 8000 的其它服务共存。

详见 `.pb/specs/v11.2.0-multi-device-plan-queue-design.md`。

**移动端导航的两条硬约束（v11.3.0，混跑实地暴露）**：

1. **`navigate app://android/...` 内部的 adb 调用必须带 `-s <serial>`**。
   `AppiumDriver.start_app` 走 `adb shell am start` —— 这是**独立于 Appium session
   的第二条通道**，adb 不知道当前 session 绑定的是哪台设备。多设备同时在线时，
   不带 `-s` 会被 adb 直接拒绝：

   ```
   $ adb shell am start -n com.rodski.demo/.LoginActivity
   adb: more than one device/emulator          # exit=1
   ```

   症状极具误导性：Appium 会话**建得好好的**，只有这一个跳转失效，后续表现为
   元素找不到。故 `AppiumDriver` 必须持有 `self.udid`（各平台驱动从 `kwargs["udid"]`
   写入）；无 udid 时不写 `-s`，单设备路径逐字节不变。

2. **`am start` 的退出码不可靠，且 `start_app` 失败不得被吞**。
   Activity 不存在时 `am start` 照样 `exit=0`，只在 stderr 打印 `Error type 3` ——
   判据必须是「退出码非 0 **或** stderr 命中失败标记（`Error type` /
   `does not exist` / `Permission Denial` / `SecurityException`）」。
   **不得**退化成裸的 `"Error" in stderr`：目标 Activity 已在最前时 `am start` 会打
   `Warning: ...` 且 `exit=0`，那是正常情况，宽判据会把成功的重复导航误判成失败。
   同时 `_kw_navigate` 在 `start_app` 返回假值时必须抛 `DriverError`：
   历史上它写的是 `result = start_app(...); store_return(True); return result`，
   于是日志里出现「`adb am start 失败`」与「`navigate 成功 status=OK`」相邻，
   真正的起因（没跳转）藏在几百行之前，人看到的是「元素定位失败」。

   **放大器是 `NoReset=true`**：UiAutomator2 建会话时会先查 `adb.processExists`，
   进程还在就跳过启动。于是同一台设备上的第二个计划（App 停在上一轮的页面上）
   完全依赖 `am start` 把它带回登录页 —— 这条链路一断，只有第二个计划失败，
   第一个因停在正确页面而侥幸通过。

详见 `.pb/specs/v11.3.0-real-device-mixed-demo-design.md` §9.5。

---

## 12. 流程控制：if/else 条件分支

### 12.1 设计决策

RodSki DSL 支持 `<if>/<else>` 条件分支。这是**声明式 DSL 的扩展，不是退化**。理由：
- 一个用例能看到完整业务流程，方便人类阅读
- Agent 探索结果直接沉淀到用例，不需要维护 case + 决策脚本两套
- 与 Karate/Gherkin 等业界 DSL 的条件语法一致

**核心约束**：if/else 只在 XML 结构层扩展，不污染 SUPPORTED 关键字列表。

### 12.2 XML 语法

```xml
<cases>
  <case id="inquiry_create" execute="是" title="询价创建">
    <test_case>
      <test_step action="send" model="InquiryAPI" data="I001"/>
      <test_step action="verify" model="InquiryAPI" data="V001"/>

      <if condition="element_exists(#append_dialog)">
        <test_step action="type" model="AppendDialog" data="A001"/>
      </if>
    </test_case>
  </case>
</cases>
```

**带 else 分支**（`<else>` 写在 `<if>` 内部末尾，或作为紧跟 `<if>` 的同级元素）：
```xml
<if condition="${Return[-1].msg contains '追加对话框'}">
  <test_step action="type" model="AppendDialog" data="A001"/>
  <test_step action="verify" model="AppendDialog" data="V002"/>
  <else>
    <test_step action="screenshot" model="" data="success.png"/>
  </else>
</if>
```

**多条件分支（elif）**：`<elif>` / `<else>` 是紧跟 `<if>` 的**同级**元素：
```xml
<if condition="${Return[-1].status} == 200">
  <test_step action="send" model="OrderAPI" data="D001"/>
</if>
<elif condition="${Return[-1].status} == 401">
  <test_step action="send" model="LoginAPI" data="D001"/>
</elif>
<else>
  <test_step action="set" model="" data="error_msg=unknown"/>
</else>
```

**嵌套 if（最多 2 层）**：
```xml
<if condition="${total} > 0">
  <test_step action="type" model="NavMenu" data="N001"/>
  <if condition="${total} >= 3">
    <test_step action="type" model="TestForm" data="T001"/>
  </if>
</if>
```

### 12.3 条件表达式语法

实现：`core/dynamic_executor.py` `evaluate_condition`（v11.8.2~11.8.6 修正，已核实）。

| condition 语法 | 说明 | 示例 |
|-------------|------|------|
| `verify_fail` | Return 历史最后一条是失败的 verify 结果（`passed=False`）；历史为空为 False | `<if condition="verify_fail">` |
| `${Return[N].字段} 运算符 值` | Return 字段比较（操作数写法） | `condition="${Return[-1].status} == 200"` |
| `${Return[N].字段 运算符 值}` | Return 字段比较（花括号内写法，同义） | `condition="${Return[-1].status == 200}"` |
| `${变量} 运算符 值` | `set` 变量或 `loop` 变量比较；`$变量` 写法兼容 | `condition="${total} >= 3"` |
| `element_exists(locator)` | 页面上存在匹配元素 | `condition="element_exists(#dialog)"` |
| `element_not_exists(locator)` | 页面上不存在匹配元素 | `condition="element_not_exists(.toast-error)"` |
| `text_contains(文本)` | 页面文本包含 | `condition="text_contains('成功')"` |
| `text_not_contains(文本)` | 页面文本不包含 | `condition="text_not_contains('失败')"` |
| `A AND B` / `A OR B` / `NOT A` | 逻辑组合（大小写不敏感） | `condition="verify_fail AND element_exists(#dialog)"` |

- **运算符**：`==` `!=` `>` `<` `>=` `<=` `contains`。`==` / `!=` / `contains` 按字符串比较；`>` `<` `>=` `<=` 按数值比较，无法转为数值时按"条件无法评估"处理。
- **操作数**：单 / 双引号包裹的是字面量；`${Return[N].a.b}` 取 Return 字段（字段不存在得空串）；`${name}` 依次查 loop 变量与 `set` 变量。
- **逻辑组合**：不支持括号分组；先按 `AND` 拆分、再按 `OR` 拆分（即 `A OR B AND C` 等价于 `(A OR B) AND C`），引号与括号内的 `AND` / `OR` 不拆分。需要复杂逻辑时用嵌套 if。
- **Locator 格式**：`id=` / `class=` / `css=` / `xpath=` / `text=` / `name=` / `tag=` 前缀加值（如 `xpath=//button[@id='btn']`），无前缀时按 CSS 选择器处理（如 `#dialog`、`.error`）。

### 12.4 执行语义

1. **解析阶段**：`<if>` 解析为 `{'type': 'if', 'condition': ..., 'steps': [...], 'elif_chain': [...], 'else_steps': [...]}`；紧跟的同级 `<elif>` / `<else>` 收入同一条件块。
2. **执行阶段**：按 `if` → 各 `elif` 顺序评估，第一个为 True 的分支执行；全部为 False 时执行 `else`（若有）。
3. **条件无法评估**（引用未定义变量、数值比较的操作数不是数字、`element_exists` 定位抛异常等）：
   - **约束**：if 或任一 elif 无法评估时，打印警告 + 截图，**跳过整个 if/elif/else 块**，继续执行块后的步骤；不得落入 else。
   - **当前实现（待 Owner 决定：O3）**：`if` 无法评估时符合上述约束（警告 + 截图 + 跳过整块）；`elif` 无法评估时只打印警告、**继续评估后续 elif，全部不成立时会落入 else**，且不截图。
4. **按 False 处理的情形（当前实现，O3）**：无法识别的条件写法（警告"未知条件类型"）、`${Return[N]}` 下标越界、`text_contains` / `text_not_contains` 读取页面文本出错、条件为空串（空串按 True）。这些情形不会报"无法评估"，而是直接走 False 分支（含 else），与第 3 条"静默改显式"的方向不一致，定案前不要依赖。

### 12.5 条件评估失败时的 Agent 提示

`if` 条件无法评估时，日志给出条件、错误原因与截图路径（`ski_executor.py` `_execute_if_block`）：

```text
[IF] 条件无法评估: condition=${count} > 0
   错误: 条件引用了未定义的变量: ${count}
   截图: result/.../if_cond_failed_xxxxxxxx.png
   建议: Agent 检查条件语法或页面状态
   可用操作: 调整条件 / 跳过此分支 / 插入 cleanup 步骤
```

### 12.6 约束规则

1. `<if>` / `<elif>` 容器**必须有** `condition` 属性（XSD 强制）
2. `<else>` 是可选的，最多出现一次：写在 `<if>` 内部末尾，或作为紧跟 `<if>` / `<elif>` 的同级元素
3. `<elif>` 可出现 0～n 次，必须作为同级元素紧跟 `<if>` 或前一个 `<elif>`、在 `<else>` 之前；孤立的 `<elif>` / `<else>` 当前会被静默忽略（§7.2.1）
4. `<if>` 内可嵌套 `<if>`，**最多 2 层**（XSD `NestedIfType` 不允许再嵌套，解析器同样拒绝）；嵌套的内层 `<if>` 只能用内部 `<else>`，不支持 `<elif>`
5. `<if>` 可出现在三个阶段、`<scenario>`、`<loop>` 内（§7.2.1）
6. 条件表达式长度建议不超过 200 字符（**当前未做长度校验**）
7. 无法评估的条件按第 12.4 节第 3 条处理（待 Owner 决定：O3）；按 False 处理的情形见第 12.4 节第 4 条

---

## 13. 自动等待（AutoWait）机制（v11.7.0 重写；v11.10.0 默认值）

> v11.7.0 之前本节描述的"智能等待"（`smart_wait_*` 配置、BaseDriver 自动继承、30 × 0.3s = 9 秒）在代码中**从未接通**：
> 配置无任何读取点，各驱动实际使用各自硬编码的超时（Playwright 10s/5s/3s/30s、Appium 10s、桌面 0）。
> v11.7.0 以 `DefaultValue.AutoWait` 统一接管，并删除上述死配置。设计：`.pb/specs/v11.7.0-autowait-unified-design.md`。

### 13.1 定义与范围

`globalvalue.xml` → `DefaultValue.AutoWait`（**自动等待**，单位毫秒）是
**所有驱动（Web / Android / iOS / 桌面视觉）、所有"查找测试对象"步骤**的唯一等待上限：

| 步骤 | 受 AutoWait 控制的内容 |
|------|----------------------|
| `type` 单字段 / 批量 | **每一个字段**：文本输入、`click` / `double_click` / `right_click` / `hover` / `select【】`、`key_press【】` 的目标元素、`drag【】` 两端、`scroll` 目标 |
| `verify` / `check`（UI 模型） | 轮询读取全部字段直到匹配（§4.6.5），含视觉定位字段 |
| `get` / `get_text` / `type` 后自动取值 | 元素出现即读；AutoWait 内读不到 → 失败（不再静默返回空） |
| `clear` / `upload_file` | 目标元素出现且可操作 |
| 视觉定位（`vision` / `vision_image` / `ocr`） | 每轮新截图 + 一次匹配 |

**取值（v11.10.0，REQ-015，Owner 决策 2026-10-22；取代 v11.7.1 的"不设置 = 不等待"）**：

| 配置 | 行为 |
|------|------|
| 不设置 / 空值（含只有空格） | **默认最多等待 10000ms** |
| `0` | 关闭自动等待：每个定位器只尝试一次 |
| 正数 `N` | 最多等待 `N` 毫秒 |
| 负数 / 非数字（如 `default`）/ 旧键 `VerifyTimeout` | 执行前报错 |

- **探测间隔统一 1000ms**：默认值与显式配置、DOM / 原生控件 / 视觉定位都相同；第一次探测立即进行（元素已就绪不产生任何等待），之后约每 1s 一次，到达截止时间再探测最后一次后报超时（10000ms → 共 11 次，5000ms → 6 次）。UI `verify` 轮询使用同一间隔。
- 默认值只在 `core/auto_wait.py::DEFAULT_AUTO_WAIT_MS` 定义一处，间隔只在 `POLL_INTERVAL_S` 定义一处；`BaseDriver`（未收到 `set_auto_wait` 时）与 `KeywordEngine` 引用它们，不得另写默认值。
- `rodski init` 生成的模板写 `<var name="AutoWait" value="10000"/>` 并注释"不写本行默认 10000；填 0 关闭自动等待"。

不受 AutoWait 控制：`navigate` / `launch` 的页面加载、`wait` 关键字、`WaitTime` / `step_wait`（步后固定等待）、接口 / DB `verify`（单次比对）、截图（固定 10s 超时）。

### 13.2 实现形态（硬约束）

自动等待的本质是：**try 查找并执行 → catch "未找到 / 不可操作" → 等待 → 再执行；成功即跳出，超过 AutoWait 即失败**。
由公共层 `rodski/core/auto_wait.py` 的 `run_element` 唯一实现，关键字层与驱动共用：

```python
while True:
    for 定位器 in 该元素的全部 <location>（按 priority）:
        try:
            hit = driver.probe(定位器)                  # 即时查找，不等待
            if not hit: raise ElementNotFoundError
            return act(定位器, timeout=剩余预算)          # 执行一次动作
        except RETRYABLE_ERRORS:                       # 白名单
            记录最后错误，试下一个定位器
    if 超过 AutoWait: raise ElementWaitTimeoutError   # SKI326
    sleep(1000ms)                                      # 统一间隔（v11.10.0），第一次探测立即进行
```

1. **白名单捕获**：只有 `ElementNotFoundError` / `ElementNotInteractableError`（SKI327）/ `StaleElementError` / `TimeoutError`（SKI322）被捕获后等待重试；其余一切异常（参数错误、驱动已停止、未预期弹窗、`PerceptionUnavailableError`、选择器语法错误……）立即抛出。**禁止 `except Exception` 吞异常。**
2. **驱动以异常表示失败**：驱动方法不得返回 `False` 后内部降级；原生异常（Playwright TimeoutError、Selenium NoSuchElement / StaleElement / ElementNotInteractable、视觉未匹配）须转换为上述类型。动作返回 `False` 视为驱动契约违规（直接 DriverError）。
3. **禁止驱动内部等待与降级**：不得有 `WebDriverWait(driver, 10)`、implicit wait、`wait_for_selector` 吞异常、硬编码超时、force 点击、JS 点击 / JS 赋值等。Appium 启动时显式 `implicitly_wait(0)`。
4. **按元素计时**：`type` 批量中每个字段独立一份 AutoWait 预算；同一元素的多个 `<location>` **共享**这一份预算（失败耗时 ≈ 1 × AutoWait，不是 N ×）。
5. **重试单位是一个元素的一次查找 + 动作**，不是整个步骤——已执行的字段不会被重复输入 / 点击。
6. **驱动单次动作的超时 = 剩余预算**，下限 500ms（Playwright `timeout=0` 表示无限等待，严禁传 0；已找到的元素保底一次动作的执行时间）。
7. **命中即走**：元素已就绪时不产生额外等待。
8. `AutoWait=0`：每个定位器恰好尝试一次（不自动等待）；不设置 `AutoWait`：按默认 10000ms（v11.10.0）。

### 13.3 错误信息

超时抛 `ElementWaitTimeoutError`（SKI326，`ElementNotFoundError` 子类），格式：

```
元素 Login.submitBtn 在 AutoWait=5000ms 内未找到；每 1000ms 探测一次，共探测 6 次；尝试定位器: id=submit, text=提交；最后错误: ...
元素 Login.submitBtn 在 AutoWait=10000ms（未设置，使用默认值）内未找到；每 1000ms 探测一次，共探测 11 次；尝试定位器: ...；最后错误: ...
提示: 可在 data/globalvalue.xml 的 DefaultValue 组中设置 <var name="AutoWait" value="毫秒"/>；填 0 关闭自动等待
```

- 必须写明探测间隔与次数（v11.10.0）；`AutoWait=0` 时为"共探测 1 次"。
- 使用默认值时必须标注"（未设置，使用默认值）"并附提示行；显式配置时不出现这两项。
- 元素已找到但始终不可操作（被遮挡、disabled、不可见）时，"内未找到"改为"内不可操作"。
- UI `verify` 超时仍不匹配时报 SKI331，失败信息附"已自动重试等待 Nms（未设置时注明使用默认值），每 1000ms 读取一次，共 K 次"。

### 13.4 与其他机制的关系

| 机制 | 层级 | 作用 | 关系 |
|------|------|------|------|
| **AutoWait** | 公共层 `core/auto_wait.py` | 查找测试对象 | 唯一的元素等待 |
| `verify` 自动重试 | 关键字层 | 值匹配轮询（§4.6.5） | 同一 AutoWait 预算与间隔 |
| 步骤级重试 `retry_config` | KeywordEngine | 整步重跑，默认 0 次 | 与 AutoWait 是乘法关系；`ElementWaitTimeoutError` 不再步骤级重试 |
| `WaitTime` / `step_wait` | 执行器 | 每步之后固定等待 | 与 AutoWait 独立；推荐 0 |
| `wait` 关键字 | 关键字层 | 显式固定等待 | 仅用于演示 / 录屏 / 非元素类异步 |

### 13.5 已删除的死配置

`config.json` 的 `smart_wait_enabled` / `smart_wait_max_retries` / `smart_wait_retry_interval` / `smart_wait_log_retry` /
`element_wait_timeout` / `element_retry_interval` / `retry` / `retry_delay` / `retry_on_errors` 从未生效，v11.7.0 删除；
用户配置中仍存在时打印一次废弃警告，不报错。`BaseDriver.locate_element_with_retry` 改为按 AutoWait 走同一循环。

### 13.6 约束规则

- ✅ 新增驱动必须实现 `probe(locator, frame=None)`（即时探测）与带 `timeout_ms` 的动作方法，失败抛 13.2 规定的异常类型
- ✅ 新增"查找测试对象"的步骤必须经 `core/auto_wait.run_element`，不得自建等待循环
- ❌ 驱动内部等待 / 降级 / 吞异常（13.2 第 3 条）
- ❌ 在用例中用 `wait` 等待元素出现（调大 AutoWait）
- 验收：`rodski-demo/local/autowait*`（Web 30 项）+ `rodski-demo/mobile/app/case/autowait.xml`（Android 模拟器）；桌面视觉以单元测试覆盖

## 14. 项目结构说明

### 14.1 核心框架代码

**位置**：`rodski/`

**包含模块**：
- `core/` - 核心引擎（解析器、执行器、关键字引擎）
- `drivers/` - 驱动层（浏览器、接口、数据库）
- `data/` - 数据处理模块
- `schemas/` - XML Schema 定义

**开发约束**：
- 所有核心功能修改必须保持向后兼容
- 新增关键字需要同步更新 `schemas/case.xsd`
- 修改数据格式需要更新相关文档

### 14.2 Demo 演示项目

**位置**：`rodski-demo/`

**组织方式**（v11.8.1 起）：`rodski-demo` 即 product 层，项目层按**运行环境**划分，模块层按功能域划分（`rodski-demo/<环境>/<模块>`）。总索引与全量回归入口见 `rodski-demo/README.md`、`rodski-demo/run_regression.py`。

- `_sites/demosite/` - 共享被测站点（FastAPI，:8000），不是测试模块
- `local/` - 无外部服务（data: URL、模块脚本自起的静态站、sqlite、run）
  - `control_flow/` 条件/循环/scenario；`expressions/` 内置函数与断言表达式；`hooks/`；`runtime_control/`；`roaming/`
  - `nested_case/`、`nested_case_single/`、`nested_case_dup_id/` - 嵌套目录用例（v11.5.0）
  - `authoring/`、`authoring_pitfalls/`、`authoring_no_retry/` - AI 编写契约与断言可靠性（v11.5.2+）
  - `autowait/`、`autowait_zero/`、`autowait_long/` - 自动等待验收（v11.7.x）
  - `debug_partial_execution/`、`debug_partial_execution_targets/` - 调试与局部执行（REQ-012）
- `demosite/` - 依赖共享站点 :8000
  - `full/` - 主回归：UI、接口、数据库、Return 引用、内置函数、录制、覆盖率（发布 Stage 2 子集）
  - `core_keywords/` - 关键字基础示例（SQLite、Set/Get、assert 图片、run 脚本）
  - `load/` 性能压测；`pause_takeover/` CDP 共享浏览器暂停接管
- `mock_api/business_model/` - 业务模型（自带 mock server）
- `mobile/app/`（Android/iOS 自建 App）、`mobile/qq_music/`
- `desktop_vision/perception/`（感知定位）、`desktop_vision/desktop/`（macOS 桌面自动化）
- `plugins/browser_plugin/`、`browser_plugin_baidu/`、`vscode_plugin/`、`website/`

**约束**：
- Demo 项目必须简单易懂，代码量最小化
- 每个 Demo 必须有独立的 README.md 说明
- Demo 用例必须能够独立运行
- 不依赖外部真实业务系统

### 14.3 业务测试项目

业务测试项目独立于 Demo，包含真实业务逻辑，可能依赖外部系统。当前仓库中无此类项目（历史上有 `cassmall/thdh/`，已移除）。

---

## 15. 功能发布测试流程

### 15.1 核心功能测试

**步骤**：

1. **单元测试**（如果有）
   ```bash
   python3 rodski/selftest.py
   ```

2. **Demo 项目验证**
   ```bash
   # 运行完整功能 Demo
   rodski run rodski-demo/demosite/full/case/demo_case.xml
   
   # 运行运行时控制 Demo
   rodski run rodski-demo/local/runtime_control/case/
   ```

3. **验收标准**
   - 所有 Demo 用例通过
   - 无异常错误
   - 结果文件正常生成

### 15.2 新功能测试

**添加新关键字时**：

1. 在 `schemas/case.xsd` 中添加关键字定义
2. 在 `rodski-demo/<环境>/<模块>/` 对应模块中添加演示用例
3. 更新相关文档（API_TESTING_GUIDE.md 等）
4. 运行完整测试验证

**添加新数据格式时**：

1. 更新相关 Schema 文件
2. 在 Demo 中添加示例
3. 更新 TEST_CASE_WRITING_GUIDE.md
4. 验证向后兼容性

### 15.3 回归测试

**每次发布前必须执行**：

```bash
# 1. 运行所有 Demo 项目
rodski run rodski-demo/demosite/full/case/
rodski run rodski-demo/local/runtime_control/case/

# 2. 检查结果
ls -la rodski-demo/*/result/

# 3. 验证关键功能
# - 登录流程
# - 接口测试
# - 数据库操作
# - Return 引用
# - 步骤等待时间
```

---

## 16. 测试数据管理

### 16.1 Demo 项目数据

**原则**：
- 使用本地数据（SQLite、本地服务）
- 数据可重复初始化
- 不依赖外部网络

**示例**：
```bash
# demosite/full 初始化数据库
cd rodski-demo/demosite/full
python3 init_db.py
```

### 16.2 业务项目数据

**原则**：
- 使用测试环境账号
- 在 `data/globalvalue.xml` 中配置
- 敏感信息不提交到代码库

**示例**：
```xml
<group name="test_account">
    <var name="username" value="test_user"/>
    <var name="password" value="test_pass"/>
</group>
```

### 16.3 多组数据（数据驱动）

同一流程多组数据各得独立结果时，使用计划级数据驱动（§7.8）：用例保留基础 DataID，在 `data.sqlite` 建 `driver` 表，由计划 `<case data_driven="表名">` 挂载。不要复制用例，也不要用 `loop` 拼 DataID 代替（loop 只产生一个结果）。

---

## 17. 持续集成建议

### 17.1 CI 流程

```yaml
# 示例 CI 配置
test:
  script:
    - python3 rodski/selftest.py
    - rodski run rodski-demo/demosite/full/case/ --headless --report junit
  artifacts:
    paths:
      - rodski-demo/*/result/
    reports:
      junit: rodski-demo/*/result/*/junit.xml
```

GitLab CI / GitHub Actions 的完整接入示例见 `TEST_CASE_WRITING_GUIDE.md` §9.9。

### 17.2 测试报告

**位置**：`{project}/result/`

**格式**：
- XML 格式结果文件（默认）
- HTML 报告（`rodski run case/ --report html` 或 `rodski report generate <result_dir>`）
- JUnit XML（v11.6.0，`rodski run case/ --report junit`，可与 `html` 逗号并列：`--report html,junit`），在运行目录根生成 `junit.xml`

**JUnit XML 约定**（v11.6.0）：

| JUnit 元素 | 映射 |
|------------|------|
| `<testsuites>` | 本次运行 |
| `<testsuite name>` | 用例文件 `case_file`（相对 `case/` 的 POSIX 路径） |
| `<testcase classname name time>` | `classname = case_file`，`name = case_id`，`time` = 用例耗时（秒） |
| `<failure message>` | 结果为 `FAIL` / `ERROR` 的用例，消息取自 `result.xml` 的错误信息，正文附失败截图相对运行目录的路径 |
| `<skipped/>` | 结果为 `SKIP` 的用例 |

`expect_fail="是"` 且确实失败的用例按 `PASS` 记（与 `result.xml` 一致）。`junit.xml` 必须能通过通用 JUnit XML schema 校验，由 `result.xml` 派生，不另行收集数据。

**HTML 报告功能**（`rodski/report/`）：
- 通过率进度条 + 执行时间线可视化
- 步骤级详情表（PASS/FAIL 状态、耗时、错误信息）
- 单文件模式（`--single-file`，内联所有资源，便于邮件分发）
- 历史趋势（`rodski report trend --last 10`）
- 支持 Dark Mode

**内容**：
- 用例执行状态
- 执行时间
- 错误信息
- 截图路径（失败时）

---

## 18. 开发规范

### 18.1 代码提交前检查

- [ ] 运行 Demo 项目验证
- [ ] 更新相关文档
- [ ] 检查向后兼容性
- [ ] 添加必要的注释

### 18.2 文档更新

**必须同步更新的文档**：
- `rodski/docs/CORE_DESIGN_CONSTRAINTS.md`（核心设计约束）
- `rodski/docs/TEST_CASE_WRITING_GUIDE.md`（用例编写指南）
- `rodski/docs/DATA_FILE_ORGANIZATION.md`（数据文件组织）
- `README.md`（入门相关）

### 18.3 版本发布

**发布清单**：
1. 所有 Demo 测试通过
2. 文档已更新
3. CHANGELOG 已记录
4. 版本号已更新

---

## 19. 故障排查

### 19.1 Demo 失败排查

**常见问题**：
- 数据库未初始化 → 运行 `init_db.py`
- 端口被占用 → 检查 8000 端口
- 浏览器驱动问题 → 检查 Playwright 安装

### 19.2 业务测试失败排查

**常见问题**：
- 账号密码错误 → 检查 `globalvalue.xml`
- 网络连接问题 → 检查测试环境可访问性
- 页面元素变化 → 更新 `model.xml`

---

## 20. 最佳实践

### 20.1 Demo 项目开发

- 保持简单，一个 Demo 演示一个功能点
- 提供完整的运行脚本
- 包含详细的 README
- 数据可重复初始化

### 20.2 业务项目开发

- 独立目录，不混入 Demo
- 使用有意义的项目名称
- 配置文件与代码分离
- 定期维护测试数据

### 20.3 测试用例编写

- 用例 ID 有规律（TC001、TC002...）
- 标题清晰描述测试内容
- 添加 post_process 清理资源
- 合理使用全局等待时间

---

## Agent 契约摘要

本节汇总 Agent 在生成和消费 RodSki XML 时必须遵循的契约。

### 输入契约

| 项目 | 规范 |
|------|------|
| 用例格式 | XML（`case/**/*.xml`，支持任意多级子目录，v11.5.0 起递归发现，见 §6.5） |
| 模型格式 | XML（`model/model.xml`） |
| 数据格式 | CSV（推荐，`data/_tables.csv` + `<表名>.csv`）或 SQLite（`data/data.sqlite`），按模块二选一、不得混用（混用报 `data_format_mixed`）；逻辑表 `table_kind` = `data` / `verify` / `driver`（数据驱动表只存 DataID，v11.9.0，见 §7.8.3） |
| 全局变量 | XML（`data/globalvalue.xml`，`<globalvalue><group><var>`，不进入 SQLite） |
| 业务模型格式 | XML（可选 `business/*.xml`，符合 `business.xsd`，由 Case 中的 `<business_call>` 调用，见 §2.7） |
| 测试计划格式 | XML（`plan/*.xml`，每个文件一个测试计划；`<case>` 的 `file` 属性必填，见 §7.7；`kind` = suite / scenario_debug / step_debug / load；`<case data_driven>` 挂载数据驱动表，见 §7.8） |
| 定位器格式 | `<location type="类型">值</location>`（唯一格式，v5.4.0 起） |
| 关键字集合 | close / type / verify / wait / navigate / launch / assert / evaluate / screenshot / upload_file / clear / get_text / get / send / set / DB / run（共 17 个，见 §5） |

### 输出契约

| 项目 | 规范 |
|------|------|
| 结果文件 | `result/{run}/result.xml`（主结果文件，符合 `result.xsd`）<br>`result/{run}/execution_summary.json`（JSON 格式摘要）<br>`result/{run}/trace.json`（可选，执行轨迹） |
| 截图 | `result/{run}/case/{case_file 去 .xml}/screenshots/`（v11.5.0 起镜像 `case/` 目录结构；见下方截图目录规则） |
| 录像 | `result/{run}/case/{case_file 去 .xml}/recordings/`（同截图镜像规则） |
| 日志 | `result/{run}/execution.log` |
| HTML 报告 | `result/{run}/report.html`（可选，由报告生成器产生） |
| JUnit XML | `result/{run}/junit.xml`（可选，`--report junit`，v11.6.0，见 §17.2） |
| 记录模式标注 | `result.xml` 与 HTML 报告标注本次运行的 `EvidenceMode`（`full` / `concise`，v11.6.0，见 §23.4） |
| 数据驱动实例 | `result.xml` 每个实例一条 `<result>`：`case_id` = `instance_id` = `用例ID[DataID]`，另带 `template_case_id` / `driver` / `data_id` / `instance_title` / `replacements`（v11.9.0，§7.8.5） |
| 业务模型结果 | `<step>` 下的 `<business_result>`：目标 flow、实际 / 期望路径、字段与 `assertion_errors`（§2.7、§7.6） |
| Return 值 | 通过 `${Return[-1]}` 在数据表中引用；接口 Return 结构见 §3.2 |
| 错误码 | 见附录 B |
| 契约速查 | `rodski capabilities` 的 JSON 输出含 `pitfalls` 字段（v11.6.0），与 rodski-skills「契约速查」同源 |

#### 截图目录规则

一次运行目录（`result/rodski_{ts}/`）下，用例级产物按**用例文件路径**镜像存放在 `case/{case_file 去 .xml}/` 中（v11.5.0 起，见 §6.5、§7.7 附近的设计说明）；`case_file` 为该用例文件相对 `case/` 的 POSIX 路径。**此规则适用于所有用例文件，包括位于 `case/` 根目录的文件**，没有特例。截图**文件名格式不变**：

| 场景 | 存放路径 | 文件名格式 |
|------|---------|-----------|
| 非场景步骤（预处理/后处理/普通用例步骤） | `result/{run}/case/{case_file 去 .xml}/screenshots/` | `{caseid}_{stepindex}_{phase}_{timestamp}.png` |
| 场景步骤（`test_case` 内 `<scenario>` 容器中的步骤） | `result/{run}/case/{case_file 去 .xml}/screenshots/{caseid}_{scenarioid}_{scenariotitle}/` | `{stepindex}_{timestamp}.png` |
| 失败截图 | `result/{run}/case/{case_file 去 .xml}/screenshots/` | `{caseid}_{timestamp}_failure.png` |

`EvidenceMode=concise`（v11.6.0）时不产生前两行的逐步截图，只保留失败截图（含失败发生在场景内时写入场景子目录的失败截图，文件名仍含 `failure`）；目录与文件名规则不变。

例如 `case/order/refund/refund_apply.xml` 的截图落在 `result/rodski_{ts}/case/order/refund/refund_apply/screenshots/` 下。录像同理落在同目录的 `recordings/` 下。

**约束**：
- 场景截图必须保存在以 `{caseid}_{scenarioid}_{scenariotitle}` 命名的子目录中，同一用例的同一场景所有步骤截图集中在该目录
- 非场景步骤截图直接存放在所属用例文件镜像目录的 `screenshots/` 根目录，不创建额外子目录
- 截图路径中不允许出现 `/` 等路径分隔符（`phase` 字段中的 `/` 必须在生成文件名前替换为 `_`）
- 跨文件同 `case_id` 的用例分别写入各自文件的镜像目录，互不覆盖（这是引入镜像目录的主要动机之一）
- `result.xml`、`execution_summary.json`、`execution.log`、`trace.json`、HTML 报告等汇总产物保持在运行目录根，不随用例文件镜像；其中记录的截图/录像路径同步改为相对运行目录的新路径
- 消费方（HTML 报告、web、rodski-agent、browser-plugin、VSCode 插件）应优先读取结果中记录的路径，不要自行按旧规则拼接 `result/screenshots/...`

### 版本兼容性

| 框架版本 | 契约变更 |
|---------|---------|
| v5.4.0 | 移除简化定位器格式、移除 Excel 支持 |
| v5.6.0 | LLM 能力统一到 LLMClient |
| v5.7.0 | 文档叙事统一为执行引擎定位 |
| v6.3.0 | 新增 `plan/*.xml` 测试计划；显式 plan 与 selector 固定互斥 |
| v11.5.0 | `case/**/*.xml` 递归发现；用例标识 = `case_file + case.id`；截图/录像路径改为按 `case/` 目录镜像（不再是扁平 `result/screenshots/`）；`result.xsd` 新增 `case_file`；`--case-id` 加入 `@plan_id` 互斥 selector 清单 |
| v11.6.0 | 关键字仍为 17 个、`case.xsd` 不变；`model.xsd` 新增定位类型 `page` 与 `location@frame`；`verify` 新增 5 个元素级操作符且 UI `verify` 默认自动重试（`AutoWait=5000` 毫秒，v11.7.1 起取消该默认，v11.10.0 起默认 10000）；`WaitTime` 单位改为毫秒（旧值 ≤30 按秒兼容 + 告警）；新增 `junit.xml`、`EvidenceMode` 标注、`capabilities.pitfalls`；`--workers` 并行时结果仍合并到同一运行目录 |
| v11.7.0 / v11.7.1 | `DefaultValue.AutoWait`（毫秒）统一接管所有驱动的元素查找（§13）；去掉 force / JS 点击降级；新增 SKI326 / SKI327；v11.7.1 曾规定"不设置 = 不等待"（已被 v11.10.0 取代） |
| v11.8.0 | REQ-012 调试参数 `--break-at` / `--start-from` / `--stop-at` / `--step-mode` / `--driver-level`；调试计划 `kind=scenario_debug/step_debug` 与 `<debug>`（§7.7） |
| v11.8.1 ~ v11.8.32 | iteration-66 的 18 项行为修正（见 CHANGELOG [11.8.32] 升级须知）：接口 Return 的 `status` 恒为 HTTP 码、响应体同名字段放 `body`（§3.2）；接口 verify 只比较行内字段、比较字段数为 0 即失败（§4.7.4）；`NONE` 跳过、空串不清空输入框（§4.1）；条件分支按文档求值（§12）；`key_press` 先聚焦（§1.2）；Web `launch` 只接受 http(s)（§1.3）；图片断言失败即 FAIL（§1.6）；`wait_for_response` 只等调用之后的响应（§1.4）；selector 语义修正（§7.7）；plan 生成命令写 `file`（§7.7）；`mode=browser` 报 SKI605（§21.6）；`data import` 校验字段集合（§2.4.1）；rodski-demo 路径改为 `<环境>/<模块>` |
| v11.9.0 | 计划级数据驱动（§7.8）：`plan.xsd` `<case data_driven>`、`table_kind='driver'`、`result.xsd` 实例属性 `instance_id` / `template_case_id` / `driver` / `data_id` / `instance_title` / `replacements` |
| v11.10.0 | `AutoWait` 不设置 = 默认最多等待 10000ms（`0` 才关闭），统一每 1000ms 探测；SKI326 信息含探测间隔 / 次数与默认值标注（§13）；未配置 AutoWait 的模块，元素不存在时失败耗时由立即变为约 10s |

---

## 附录 A：核心文档不可违反约束

以下两份文档是每个迭代的实现**绝对不能违反**的约束基准：

| 文档 | 路径 | 说明 |
|------|------|------|
| **核心设计约束** | `rodski/docs/CORE_DESIGN_CONSTRAINTS.md`（本文档） | 框架核心设计决策与约束规则 |
| **用例编写指南** | `rodski/docs/TEST_CASE_WRITING_GUIDE.md` | 用例编写规范 |

### A.1 约束条款

1. **每次迭代的代码改动在上线前，必须逐一对照上述两份文档检查合规性**
2. **若发现文档描述与代码实现不一致，以文档为准**（文档是规范，代码必须服从）
3. **不允许在代码中实现与上述文档描述相矛盾的功能**
4. **新增关键字或变更关键字行为，必须同时更新** `CORE_DESIGN_CONSTRAINTS.md`
5. **新增或变更 XML Schema、XSD 约束，必须同时更新** `TEST_CASE_WRITING_GUIDE.md`

### A.2 合规检查清单

每次代码提交前，对照核心设计约束检查：

- [ ] SUPPORTED 关键字列表与文档一致（§5）
- [ ] UI 原子动作（click/hover 等）不在 SUPPORTED 中（§1.2）
- [ ] 目录结构符合 `product/项目/模块` 规范（§6）
- [ ] `directory_structure` 硬检查只要求 `case/model/data`；`fun/plan/result` 按能力需要，`perf/knowledge` 保持功能专属目录（§6）
- [ ] 测试计划只存放在 `plan/*.xml`，不进入 `data.sqlite`（§7.7）
- [ ] `@plan_id` 与 tag/group/exclude-tag/priority/`--case-id` selector 固定互斥，冲突时非 0 退出（§7.7）
- [ ] 数据表格式符合规范（§7.3）
- [ ] 视觉定位器类型符合规范（§2.5.2、§10）
- [ ] `case.roam` 仅用于 UI case，三层开关、四阶段时序和基础 PASS/FAIL 语义符合 §7.2/§8.9
- [ ] 漫游动作复用现有关键字和 `_run_steps`，未新增关键字或借用外部运行时 insert 通道
- [ ] `rodski/core/` 不含具体决策引擎实现；`on_case_pass_roam_ready` 或 `--roam-engine` 提供引擎（§8.9）
- [ ] `CaseReport.roam`（`RoamReport`）已在 `data_model.py` 声明，XSD 已定义 `RoamSummaryType`
- [ ] `case/` 全部消费者（parser/metadata/scheduler/CLI/plan/lint）通过 `case_discovery.discover_case_files()` 递归发现，未见新的 `glob("*.xml")` 单层扫描（§6.5）
- [ ] `case/` 子目录未使用保留名，违规触发 `SKI206`；同文件内 `case.id` 重复触发 `SKI205`（含 `execute="否"`），且在启动驱动前抛出（§6.5）
- [ ] 用例标识按 `case_file + case.id` 处理，未把 `case.id` 当模块内全局唯一键（§6.5、§7.2）
- [ ] `plan/*.xml` 的 `<case>` 已带必填 `file`（单文件模块兼容例外，即模块 `case/` 下递归只有一个用例文件时可省略，否则报 `SKI207`）；引用不存在的 ID 记为 stale 引用；`case_dir` 与 `case` 冲突时以 `case` 为准（§7.7）
- [ ] `--case-id` 只能与单个用例文件路径一起使用（目录报 `SKI208`），且与 `@plan_id` 互斥（§7.7）
- [ ] `result/{run}/` 下用例级截图/录像已按 `case/{case_file 去 .xml}/` 镜像存放，截图文件名规则未变，汇总产物仍在运行目录根（Agent 契约摘要 · 截图目录规则）
- [ ] v11.6.0 新能力未新增关键字，`case.xsd` 未变；`model.xsd` 的 `LocatorType` 含 `page`，`<location>` 含可选 `frame` 属性，并已同步 GUIDE §4.3（§2.5.6）
- [ ] 元素级操作符（`$count` / `$count_gte` / `$count_lte` / `$exists` / `$visible`）0 匹配按实际 0 判定，不存在跳过路径（§4.6.1）
- [ ] 所有查找测试对象的步骤经 `core/auto_wait.run_element`，驱动无内部等待 / force / JS 降级，失败抛白名单异常（§13）
- [ ] UI `verify` 自动重试受 `AutoWait` 控制（毫秒；不设置 = 默认 10000，`0` = 不重试；旧键 `VerifyTimeout` 报错），接口 / DB `verify` 仍为单次比对（§4.6.5）
- [ ] AutoWait 默认值只在 `core/auto_wait.py::DEFAULT_AUTO_WAIT_MS` 定义（10000），探测间隔只在 `POLL_INTERVAL_S` 定义（1s）；驱动与关键字层引用它们，不另写默认值（§13.1）
- [ ] `WaitTime` 与 `step_wait` 均按毫秒解释；`WaitTime ≤ 30` 按秒兼容并只告警一次（§7.4）
- [ ] `save_auth_state` / `use_auth_state` 只存本次 run 内存、不落盘；`use_auth_state` 在 `navigate` 之前（§1.4）
- [ ] `evaluate file:` 只允许读取模块目录内的脚本，越界拒绝（§1.5）
- [ ] `SessionMode=shared_browser` 下每个用例独立 BrowserContext；`--workers` 以用例文件为调度单位、结果合并到同一运行目录（§23）
- [ ] `--workers` / `--session-mode` / `--evidence` / `--report` 不作为执行范围 selector，可与 `@plan_id` 同用（§7.7）
- [ ] `EvidenceMode=concise` 只去掉逐步截图，不影响失败截图与录像，结果中标注记录模式（§23.4）
- [ ] 接口 Return 只由 `build_http_result` 组装，`status` 恒为 HTTP 状态码，响应体同名字段放 `body`（§3.2）
- [ ] 接口 verify 只比较 `_verify` 行中写出且模型已声明的字段 + `status`，`_` 控制元素不比较；任何 verify 比较字段数为 0 即失败（§4.7.4）
- [ ] 控制值按 §4.1 分关键字处理：`type` 空串跳过不清空、`NONE` 在 verify 中一律跳过
- [ ] Web `launch` 只接受 http(s)，其他目标报 SKI312，不得静默成功（§1.3）
- [ ] 移动端 `launch` 按数据行包名 / bundleId 启动，`restart` / `clear_data` 生效，iOS 清数据报错，启动失败报错不得静默成功（§1.3）
- [ ] 图片 / 视频 `assert` 相似度不足抛 SKI331，步骤失败（§1.6）
- [ ] `key_press【】` 先聚焦字段对应元素再按键（§1.2）
- [ ] `wait_for_response` 只等待调用之后到达的响应，仅真正超时才报超时（§1.4）
- [ ] 条件分支的运算符、变量、Return 两种写法按 §12.3 求值；无法评估时按 §12.4 处理（O3 定案前不新增依赖 elif 落入 else 的行为）
- [ ] selector 语义符合 §7.7（priority OR、用例级 tags、无 scenario 用例可选中、无路径 selector 不解析默认计划）
- [ ] `plan create --from-tag` / `add-scenario` / `debug-scenario` / `debug-step` 生成的 `<case>` 带 `file`，ID 跨文件重名要求 `--file`（§7.7）
- [ ] `--force-compliance` 不得绕过 `@plan_id` 与 selector 互斥（§7.7，当前缺陷 O4）
- [ ] 压测 `mode="browser"` 报 SKI605 并非 0 退出，不得静默按 api 执行（§21.6）
- [ ] `rodski data import` 字段集合不一致时整体不写入、退出码 1（§2.4.1）
- [ ] 数据驱动的校验在启动驱动、发送请求之前完成（§7.8.8）；业务模型 Schema 与图校验先于副作用（§2.7）
- [ ] 计划顶层 `<suite>` 与 `<case>` / `<case_dir>` 不混用；不写 `<suite>` 的计划行为与 v11.10 一致（隐式套 `default`）（§7.9.1）
- [ ] 用例归属按"显式 case > 长 case_dir > 短 case_dir"裁决，同级冲突报错（§7.9.2）
- [ ] 用例能力按整条用例聚合，混合用例不拆分；数据驱动实例不拆到不同套（§7.9.3、§7.9.4）
- [ ] 分发清单 schema 为 `rodski.plan-manifest/1`，digest 不覆盖 `data.sqlite` / `globalvalue.xml`（§7.9.5）
- [ ] 设备队列的调度单元是测试套，一个套只用一台设备；无需设备的套走本地 worker；同一计划并发套数不超过 `max_parallel`（§11.5）
- [ ] 测试套相关校验（结构 / 归属 / 能力 / `--suite` / `--expect-digest`）全部在副作用之前完成（§7.9.7）
- [ ] 新增错误码已登记到附录 B 与 `ERROR_CODE_MAP`，注册表键与 `error_code` 一致（附录 B）

---

## 21. 性能压测模式约束（v8.0）

### 21.1 独立执行模式
kind=load 与 kind=suite 是完全独立的执行路径：
- 功能测试 -> SKIExecutor；性能压测 -> LocustLoadEngine
- 切换依据：plan.xml 的 kind 属性

### 21.2 压测 plan.xml 必须存在
- 禁止无 plan 的临时压测（不支持 rodski run --load --concurrency N）
- 所有负载参数只在 plan/<plan_id>.xml 的 load_profile 中声明

### 21.3 预编译产物持久化（perf/）
- 产物存放在 perf/{plan_id}.py，可纳入版本管理
- perf/{plan_id}.py.meta 记录 hash，source=manual 时跳过自动覆盖
- 产物是标准 Locust locustfile.py，可脱离 RodSki 独立运行
- `--no-compile` 跳过预编译；预编译失败只告警，不中止压测

**当前实现与约束的差距（待 Owner 决定：O6）**：
- 运行时**不加载** `perf/` 产物：`rodski run @plan` 始终由 `LocustLoadEngine` 在进程内重新构建 User 类执行，终端打印的"模式: 预编译"不代表使用了产物；
- `verify` 失败**不计入**压测错误率（只统计 HTTP 请求失败）；
- `--dry-run` 不显示产物路径。

### 21.4 api 模式约束
- mode=api 计划只能引用 component_type=接口 的 case（违规 -> SKI602）
- 不引入新关键字（send/verify 语义不变）
- 压测时不截图，不执行 post_process 阶段
- 压测驱动中调用 UI 操作 → SKI601（`LoadModeUnsupportedError`）；未安装 locust → CLI 提示安装 locust 并以 1 退出（引擎层对应 SKI603 `LoadDependencyMissingError`，提示 `pip install rodski[load]`）
- `send` 的 Return 与功能测试同样由 `build_http_result` 组装（§3.2）
- 未写 `<host>` 时取 `DefaultValue.URL`，再缺省为 `http://localhost`（§7.4）
- 退出码：压测执行异常为 1；执行完成后错误率 > 5% 也返回 1，否则 0

### 21.5 目录结构新增 perf/
`perf/` 是 v8.0 新增的性能压测功能专属目录，仅在需要预编译压测计划时生成；它不改变 §6 定义的标准目录布局或 `case/model/data` 硬检查。漫游的 `knowledge/` 同样遵循这一可选/自动生成先例。

### 21.6 mode=browser 未实现（v11.8.29）
- `plan.xsd` 的 `load_profile@mode` 允许 `browser`，但当前版本只实现 `api`。声明 `mode="browser"` 时**必须**抛 `LoadBrowserModeNotSupportedError`（SKI605）并以非 0 退出，不得静默按 api 执行。
- SKI604（`LoadBrowserModeUnsupportedCaseError`，browser 模式引用非界面 case）已定义但当前无抛出点，预留给 browser 模式。
- **当前实现缺陷**：mode 检查发生在预编译之后，`mode="browser"` 的计划仍会先写出 `perf/{plan_id}.py` 再报 SKI605，违反"校验先于副作用"（待修复）。

## 22. 统一运行时上下文约束

- 每个 case 独立一个 `RuntimeContext`，不跨 case 共享（待 Owner 决定：O1）
  - **当前实现与此不符**：`KeywordEngine` 只在构造时创建一次 `RuntimeContext`（`keyword_engine.py`），`history`（Return）与 `named`（set 变量）在同一次 run 内**跨用例累积**，只在两种情况下清空：数据驱动实例开始（§7.8.5，`ski_executor.py` `_begin_data_driven_instance`），或驱动重建导致 KeywordEngine 重建。
  - 目标语义二选一，由 Owner 定案：(a) 每个用例开始时清空 history 与 named；(b) 允许跨用例累积，并在 §4.2 明确 `${Return[0]}` = 本次 run 的第 1 个返回值。
  - 定案前，用例**不得依赖**跨用例的 Return / set 值，也不要依赖它们"一定被清空"。
- 所有关键字执行后必须写入 `history`（步骤链连续约束）；`type` 带 `auto_capture` 时写入两条（输入值 + 提取结果，§4.2）
- `named` 通过 `set` 写入，通过 `get`（命名访问模式）读取
- `auto_capture` 是模型能力，规则定义在模型文件中，不在 case 步骤中声明
- 返回值来源优先级：auto_capture > get_named > evaluate > keyword_result
- `evaluate` 仅支持 Web 驱动，是低优先级逃生舱，不替代主路径能力
- 会话复用（§23.1）不改变上一条：`SessionMode` 只决定浏览器进程或页面是否共享，不改变 `RuntimeContext` 的生命周期（当前生命周期见上，O1）
- 唯一**允许依赖**的跨 case 数据通道是 `save_auth_state` / `use_auth_state`（§1.4），它只传递浏览器 storage state，且只存在于本次 run 内存中
- 断言优先使用 `verify` 原生能力（§4.6、§2.5.6），`evaluate` 断言与弹窗垫片会被 `rodski case lint` 提示（§1.5）

## 23. 执行性能与会话约束（v11.6.0）

### 23.1 SessionMode：浏览器会话复用（Owner 决策 D5）

| 模式 | 行为 | 隔离性 | 速度 |
|------|------|--------|------|
| `isolated`（默认） | 每个用例启动浏览器，`close` 关闭浏览器进程 | 完全隔离 | 慢 |
| `shared_browser`（推荐） | 整个 run 复用同一个浏览器进程；**每个用例新建 BrowserContext** | cookie / localStorage / 页面按用例隔离 | 快（省去每用例启动浏览器） |
| `shared_session` | 用例间共用同一 context 和页面（等价于以往「不写 `close`」的写法） | 不隔离 | 最快 |

- 配置：`DefaultValue.SessionMode`；CLI `--session-mode isolated|shared_browser|shared_session` 覆盖。
- `shared_browser` 下用例中的 `close` 关闭的是**当前用例的 context**，不关闭浏览器进程；run 结束时由执行器统一关闭浏览器。一次 run 内浏览器只启动一次（日志只出现一次浏览器启动记录）。
- `shared_browser` 下未调用 `use_auth_state` 的用例拿到的是全新 context，不继承前一个用例的 cookie / storage。
- 录像按 context 分段，与现有用例级录像分段一致，仍写入各用例文件的镜像目录（Agent 契约摘要 · 截图目录规则）。
- 会话模式只作用于 Web（Playwright）驱动；移动端、桌面端与接口 / DB 用例不受影响。

### 23.2 登录态复用

见 §1.4「登录态复用约束」。典型组合：`SessionMode=shared_browser` + 登录用例 `save_auth_state` + 后续用例 `pre_process` 中 `use_auth_state`。

### 23.3 run 级并行 `--workers N`

- 以**用例文件**为调度单位分给 N 个 worker 进程，每个 worker 独立的浏览器与驱动实例；同一文件内的用例在同一 worker 中按书写顺序执行，保证文件内依赖（共享会话、scenario `depends`、登录态）不被打乱。
- 结果合并到**同一个运行目录**：`result.xml` / `execution_summary.json` / `junit.xml` / HTML 报告汇总全部用例；用例级产物照常镜像到 `case/{case_file 去 .xml}/`，不同文件互不冲突。合并后的用例集合、状态与顺序执行一致，退出码规则不变。
- 与 `@plan_id` 兼容；`--workers` 不是执行范围 selector（§7.7）。v11.11.0 起计划模式只看计划**选中**的用例：计划写了 `<suite>` 时调度单位改为**测试套**（一套一 worker，套内顺序），并发数 = min(N, `max_parallel`, 启用套数)，合并结果按计划中套的顺序排列，停用套记 `SKIP`；隐式计划仍以用例文件为单位，但只调度计划选中的文件（§7.9.6）。
- `SessionMode=shared_session` 与 `--workers` 同时使用时，共享只发生在每个 worker 内部。
- 移动端多设备仍走现有队列机制（§11.5），`--workers` 只作用于 Web / 接口 / DB 用例；`--workers 1` 或不指定时为顺序执行。

### 23.4 EvidenceMode：简洁记录模式（Owner 决策 D4）

| 模式 | 截图行为 | 录像 |
|------|----------|------|
| `full`（默认） | 每步截图 + 失败截图（现状） | 不变 |
| `concise` | **按失败截图方式处理**：只在步骤失败时截图（含失败截图与失败时的场景子目录截图），不产生逐步截图 | 不变 |

- 配置：`DefaultValue.EvidenceMode`；CLI `--evidence full|concise` 覆盖。刻意不复用 `--record-mode`（它选择录像后端 auto/screen/playwright/off）。
- 两种模式下录像行为都不变：是否录像仍由 `--record` / `recording` 配置决定，`concise` 不会关闭或缩短录像。
- `result.xml` 与 HTML 报告标注本次运行使用的记录模式，避免排障时误以为截图缺失：`<summary evidence_mode="full|concise" session_mode="...">`（`result.xsd` 可选属性），HTML 报告页眉显示「记录模式 EvidenceMode / 会话模式 SessionMode」。
- 默认值保持 `full`：瞬间发生的问题截图来不及捕获时，靠录像定位，证据链不能削弱。

### 23.5 步骤固定等待

`DefaultValue.WaitTime` 与 `<cases step_wait>` 统一为**毫秒**，默认 `0`；过渡兼容与告警规则见 §7.4。交互等待交给自动等待 AutoWait（§13）。

## 24. DB 关键字与 database 模型约束

实现：`keyword_engine.py` `_kw_db` / `_batch_verify_db`、`model_parser.py` `_parse_queries`（已核实）。

### 24.1 模型与连接

```xml
<models>
  <model name="OrderQuery" type="database" connection="demodb">
    <query name="by_status" remark="按状态查订单">
      <sql>SELECT order_no, qty FROM orders WHERE status = :status</sql>
    </query>
  </model>
</models>
```

- DB 步骤只能使用 `type="database"` 的模型；用其他类别的模型报 SKI312。模型必须有 `connection`，缺失报 SKI312。
- `connection` 是 `globalvalue.xml` 中**连接组的组名**，组内键：`type`（`sqlite`（默认）/ `mysql` \| `mariadb` / `postgresql` \| `postgres` \| `pg` / `sqlserver` \| `mssql`）、`host`（默认 `localhost`）、`port`、`database`、`username`、`password`。`sqlite` 的相对 `database` 路径按**模块目录**解析。连接组不存在或连接失败报 SKI302。
- 同一连接组在一次 run 内复用连接（使用前做存活检测）。

### 24.2 步骤与数据行

```xml
<test_step action="DB" model="OrderQuery" data="Q001"/>
<test_step action="verify" model="OrderQuery" data="V001"/>
```

- `model` 写 database 模型名，`data` 只写 DataID；`data` 含 `.`（旧语法 `连接名.DataID` / `QuerySQL.Q001`）直接报 SKI312 并给出迁移提示。
- 数据行在与模型同名的表中查找（`OrderQuery`），SQL 来源二选一：
  - `sql` 字段（或 `SQL`）：直接写 SQL，`operation` 字段决定执行方式（缺省 `query`）；
  - `query` 字段：引用模型中 `<query name>` 的 SQL，SQL 以 `SELECT` 开头按查询执行，否则按更新执行。
  - 两个字段都存在时 `sql` 优先；BLANK / NULL / NONE / 空串视为未提供；两者都无效报 SKI312。字段集合一致约束（§2.4.1）下，不用的那一列填 BLANK。
- SQL 中的 `:参数名` 占位符用数据行同名字段替换：值为 `NULL` 时替换为 `NULL`；其余一律加单引号并转义单引号（`data.sqlite` 中的值都是文本，数字也会被加引号，依赖数据库的隐式转换）；引号内的内容与 `::` 类型转换不替换；参数名必须以字母或下划线开头；引用了数据行中不存在的字段报 SKI312。
- 查询结果（Return）：查询返回 `list[dict]`（每行一个字典）；超过 1000 行时截断并改为字典 `{_truncated, _total_rows, _limit, data}`；更新返回 `{"affected_rows": N}`。SQL 执行失败报 SKI302，Return 写入 `None`。
- DB 模型的 verify 规则见 §4.7.4 第 8 条；`_verify` 表中禁止 `${Return[-1]}`（§4.3）。

---

## 25. GUI Agent 集成约束（v11.13.0）

依据：SSPEC-001-D（rodski-solution）、DEC-20261120-2 / DEC-20261120-3。rodski 与 gui-agent SDK 的唯一接点是 `core/gui_agent_bridge.py`；SDK（`gui_agent_sdk`）只在用到时 import。

### 25.1 用例描述 `<description>`

- 位置：`<case>` 内 `<metadata>` 之后、`<pre_process>` 之前，最多 1 个；`format` 目前只有 `markdown`（默认）。与 `case@description` 属性无关。
- `test_case` 可以没有步骤，但用例必须"有步骤或有非空 `<description>`"（`case_parser` 语义校验，否则 `CaseParseError`）。
- **只有描述**（`test_case` 无步骤）：用例阶段改为一个描述步骤，整段文本交 `run_task`，`judged_by=ai`；`pre_process` / `post_process` 照常执行。
- **既有步骤又有描述**：默认按步骤执行；`rodski run --by-description` 强制按描述执行（没有描述的用例仍按步骤）。

### 25.2 `<gui_step>` 步骤元素

- 可出现在 `pre_process` / `test_case` / `post_process` 及 `if` / `elif` / `else` / `loop` / `scenario` 内；正文为非空自然语言任务，支持 `${变量}`。
- 属性：`title`（可选，结果中写入 step 的 `model`）、`timeout`（正整数秒，覆盖 policy `budget.seconds_per_intent`）。不接受 `action` 等其他属性。
- 结果：`<step action="gui_step" judged_by="ai">`；`gui_step` 不通过时中止所在阶段（与失败的 `test_step` 相同）。

### 25.3 结论映射与退出码

| gui-agent 结论 | rodski 状态 |
|----------------|------------|
| `passed` | PASS |
| `failed` | FAIL（`ai_cause` 如 `not_achieved`） |
| `error`（含 `inconclusive`）/ 未知结论 / SDK 异常 | ERROR |

- ERROR 不受 `expect_fail` 反转；`GuiAgentError` 不在关键字重试白名单内（重试不会改变 AI 结论，也会重复外发截图）。
- 用例级 `judged_by`：失败来自 AI 步骤或全部通过且有 AI 步骤 → `ai`；有 AI 步骤但失败来自规则步骤 → `rule`；未用 gui-agent 的用例不写该属性。
- **退出码仍只有 0 / 1**：有 FAIL 或 ERROR 即 1（v11.13.0 起 ERROR 计入失败；`--output` JSON 的 `summary.errors` 同步增加）。

### 25.4 轨迹

- 目录：`<结果目录>/case/<用例文件相对路径>/gui_agent/<step-id>/`；`step-id` = `<case_id>-<pre|test|post>-<序号>`，描述模式为 `<case_id>-description`。
- 保留策略 `gui_agent.keep_trace`：`failed`（默认，只保留不通过步骤的轨迹）/ `all` / `none`。保留的路径写入 `agent_trace`。

### 25.5 截图外发授权

- 只看环境变量 `GUI_AGENT_ALLOW_SCREENSHOT_EGRESS`：值严格等于 `1` 才授权。未授权时 rodski **不调用 SDK**，直接判 ERROR，`ai_cause=no_egress`。适用于 `gui_step`、描述执行、`vision` 经 `gui_agent` 后端或 `gui_agent` 驱动的定位。
- rodski 不读取、不记录模型服务的 Key 与地址（`GUI_AGENT_MODEL_*` 由 SDK 自己读）。

### 25.6 globalvalue `gui_agent` 组 → policy

| 变量 | 含义 / 转换 |
|------|-------------|
| `platform` | `linux`/`ubuntu`、`macos`、`windows`、`android`；缺省按本机；未知值报错 |
| `serial` | Android 设备序列号 |
| `allowed_apps` | `别名=启动命令 参数;别名2=命令` → `apps` |
| `allowed_hosts`（或 `url_hosts`） | 逗号分隔 → `network.url_hosts` |
| `allowed_keys` | 逗号分隔 → `keys.allowed` |
| `max_steps` / `max_seconds` / `max_model_calls` / `max_invalid_actions` | → `budget.steps_per_intent` / `seconds_per_intent` / `model_calls_per_run` / `invalid_actions` |
| `require_launch_window` | 布尔 → `window.require_launch` |
| `policy_file` | 策略 TOML（相对模块目录），作为基础，组内变量覆盖；需 Python ≥ 3.11 |
| `keep_trace` | §25.4 |
| `perception_backend` | `gui_agent` 时 `vision` 定位走 gui-agent（§2.6.5） |

未知变量、非法数值 / 布尔、未知平台在**启动驱动前**报错（ERROR，`ai_cause=config`）。什么都没配时 policy 为 `None`（SDK 默认策略）。

### 25.7 `driver_type="gui_agent"`

- `model.xsd` `DriverType` 新增 `gui_agent`；`DriverFactory`、`ModelParser`、能力解析均已登记。**未知 `driver_type` 加载模型即报 `ModelParseError`**（列出可选值）。
- 驱动 `drivers/gui_agent_driver.py`：截图与坐标动作经 SDK `open_io(platform, serial=...)`；定位器只支持 `vision`（SDK `locate`，需外发授权）与 `vision_bbox`；`launch` 启动应用；不支持 `navigate` / `hover` / `get` 读文本 / `select`（报错并提示改写）。
- `gui_agent` 驱动的用例并行（`--workers`）时回退为顺序执行；含 `<gui_step>` / `<description>` 的用例文件同样回退。

### 25.8 执行能力

用例满足以下任一条件时需要 `gui-<os>` 能力（`<os>` 取 `gui_agent.platform`，缺省 `linux`，即 `gui-linux`）：模型 `driver_type=gui_agent`；用例含 `<gui_step>` 或按描述执行；`perception_backend=gui_agent`。实现：`core/capability.py`。

### 25.9 安装

`pip install "rodski[gui-agent]"`（= `rodski-gui-agent>=0.3,<0.4`，需要 Python ≥ 3.11）。未安装时相关步骤 ERROR（`ai_cause=config`），信息含安装提示，不抛 ImportError 栈。

---

## 附录 B：错误码表

以 `rodski/core/exceptions.py` 为准（另含 `core/auto_wait.py` 的 SKI326、`vision/exceptions.py` 的 SKI500~506）。所有异常类继承 `SKIError`（除特别注明）。"注册表"指 `exceptions.py` 的 `ERROR_CODE_MAP`（`get_error_by_code()` 据此反查）。

**约束**：新增错误码必须同时在本表与 `ERROR_CODE_MAP` 登记，且注册表键必须等于异常类的 `error_code`。

| code | 异常类 | 含义 | 备注 |
|------|--------|------|------|
| SKI000 | `SKIError` | 框架基础异常 | |
| SKI001 | `ConfigurationError` | 配置错误 | |
| SKI101 | `ConfigFileNotFoundError` | 配置文件不存在 | |
| SKI102 | `InvalidConfigError` | 配置无效 | |
| SKI103 | `SecretDecryptError` | `ENC:v1:` 密文缺密钥 / 解密失败 / 密钥格式错误（v11.15.0，§4.8） | 继承 `ConfigurationError`；信息不含密文 |
| SKI200 | `ParseError` / `XmlSyntaxError` | 解析错误 / XML 语法错误 | 两个类共用 SKI200 |
| SKI201 | `CaseParseError` | 用例解析错误 | |
| SKI202 | `ModelParseError` | 模型解析错误（含同名模型 / 元素、priority 混用） | |
| SKI203 | `DataParseError` | 数据解析错误（`rodski data import` 字段集合不一致时也以 SKI203 报告） | |
| SKI204 | `XmlSchemaValidationError` | XML 不符合 XSD（§7.0） | |
| SKI205 | `DuplicateCaseIdInFileError` | 同一用例文件内 `case.id` 重复（§6.5） | |
| SKI206 | `ReservedCaseSubdirNameError` | `case/` 子目录使用保留名（§6.5） | |
| SKI207 | `PlanCaseFileRequiredError` | plan 的 `<case>` 省略必填 `file`（§7.7） | 未进注册表（O11） |
| SKI208 | `CaseIdRequiresFileError` | `--case-id` 未与单个用例文件同用（§7.7） | 未进注册表（O11） |
| SKI300 | `ExecutionError` | 执行错误 | |
| SKI301 | `KeywordError` | 关键字错误 | |
| SKI302 | `DriverError` | 驱动错误（含 `run` 脚本失败 / 超时、SQL 失败、HTTP 请求异常） | |
| SKI311 | `UnknownKeywordError` | 未知关键字 | |
| SKI312 | `InvalidParameterError` | 参数错误（契约错误，不重试） | |
| SKI313 | `RetryExhaustedError` | 步骤级重试耗尽 | |
| SKI321 | `ElementNotFoundError` | 元素未找到 | AutoWait 可重试 |
| SKI322 | `TimeoutError` | 驱动超时 | AutoWait 可重试 |
| SKI323 | `StaleElementError` | 元素已失效 | AutoWait 可重试 |
| SKI324 | `DriverStoppedError` | 驱动已停止 | CRITICAL |
| SKI325 | `UnexpectedDialogError` | `DialogPolicy=fail` 时出现未预期弹窗（§2.5.6） | 未进注册表（O11） |
| SKI326 | `ElementWaitTimeoutError`（`core/auto_wait.py`，`ElementNotFoundError` 子类） | AutoWait 超时（§13.3） | 未进注册表（O11） |
| SKI327 | `ElementNotInteractableError` | 元素存在但不可操作（§13.2） | 未进注册表（O11） |
| SKI331 | `AssertionFailedError` | 断言失败（verify 不匹配、比较字段数为 0、图片 / 视频断言失败） | |
| SKI332 | `AutoCaptureError` | auto_capture 取值失败 | 注册表键为 **SKI316**，与 code 不一致（O11） |
| SKI340 | `DiagnosisTimeoutError` | 诊断超时 | 注册表键为 **SKI315**，与 code 不一致（O11） |
| SKI400 | `ConnectionError` | 连接错误 | |
| SKI401 | `DatabaseConnectionError` | 数据库连接错误 | |
| SKI402 | `APIConnectionError` | 接口连接错误 | |
| SKI500 | `VisionError`（`vision/exceptions.py`） | 视觉定位基础异常 | 未进注册表（O11） |
| SKI501 | `vision.exceptions.ElementNotFoundError` | 视觉目标未找到 | 与 SKI321 的同名类不同；未进注册表 |
| SKI502 | `OmniParserError` | OmniParser 服务异常（v7.1.0 起核心已不使用 OmniParser） | 未进注册表 |
| SKI503 | `LLMAnalysisError` | LLM 调用失败 | 未进注册表 |
| SKI504 | `CoordinateError` | 坐标无效或超出屏幕范围 | 未进注册表 |
| SKI505 | `VisionTimeoutError` | 视觉定位超时 | 未进注册表 |
| SKI506 | `InvalidBBoxError` | bbox 格式无效 | 未进注册表 |
| SKI601 | `LoadModeUnsupportedError` | 压测驱动中调用 UI 操作（§21.4） | |
| SKI602 | `LoadModeUnsupportedCaseError` | api 压测计划引用非接口 case（§21.4） | |
| SKI603 | `LoadDependencyMissingError` | 未安装 locust（§21.4） | |
| SKI604 | `LoadBrowserModeUnsupportedCaseError` | browser 压测计划引用非界面 case | 当前无抛出点（§21.6） |
| SKI605 | `LoadBrowserModeNotSupportedError` | 压测计划声明 `mode="browser"`（§21.6） | |
| SKI701 | `HookDeniedError` | hook 拒绝执行 | |
| SKI702 | `HookTimeoutError` | hook 超时 | |
| SKI703 | `ComplianceCheckFailedError` | 合规检查失败 | |
| SKI801 | `RoamCaseNotFoundError` | 漫游目标用例不存在（§8.9） | |
| SKI802 | `RoamNotEligibleError` | 用例不满足漫游条件（§8.9） | |
| SKI803 | `RoamUnsupportedCaseError` | 非 UI 用例设置 `roam="是"`（§7.2） | |

**没有 SKI 码的框架异常**（与"报错带 SKI 码"的约定不符，待 Owner 决定：O11）：

| 异常类 | 位置 | 场景 |
|--------|------|------|
| `DataDrivenError` | `core/data_driven.py` | 数据驱动配置错误（§7.8.8） |
| `PlanSuiteError` / `CapabilityError`（`ValueError` 子类） | `core/plan_suites.py` / `core/capability.py` | 测试套结构 / 归属 / 能力判定错误（§7.9.7） |
| `AutoWaitConfigError`（`ValueError` 子类） | `core/auto_wait.py` | AutoWait 取值非法 / 旧键 `VerifyTimeout`（§13.1） |
| `BusinessModelError` 及子类（`ValueError` 子类） | `core/business_model.py` | 业务模型解析 / 校验 / 执行 / 断言失败（§2.7） |
| `PerceptionUnavailableError`（`RuntimeError` 子类） | `vision/perception_interface.py` | 未安装 perception backend 却使用 `vision`（§2.6.8） |

---

## 附录 C：待 Owner 决定事项（本文引用的 Oxx）

本文中标注"待 Owner 决定：Oxx"的条目，约束以正文为准，当前实现如下（2026-10-22 核实）：

| 编号 | 事项 | 当前实现 | 正文位置 |
|------|------|----------|----------|
| O1 | Return 历史 / set 变量是否按用例隔离 | 同一次 run 内跨用例累积；只在数据驱动实例开始或驱动重建时清空 | §4.2、§22 |
| O2 | `reset_request_log()` / `get_request_log()` | 未实现、未注册；调用报 SKI312 | §1.4 |
| O3 | 条件无法评估时 elif 的语义 | if 评估失败跳过整块；elif 评估失败继续并可能落入 else；无法识别的条件按 False | §12.4 |
| O4 | `--force-compliance` 可跳过 plan / selector 互斥检查 | 实现缺陷：除 `--case-id` 外的 selector 冲突可被绕过 | §7.7 |
| O5 | perception 配置项放在哪个 globalvalue 组 | 代码读 `global_vars` 顶层键，合法 globalvalue 无法配置 | §2.6.4 |
| O6 | 压测 `perf/` 产物运行时不加载、verify 失败不计入错误率、dry-run 不显示产物路径 | 如上 | §21.3 |
| O7 | 强制终止"不等当前步骤"、CLI / 服务端控制入口 | 未实现 | §8.6、§8.7 |
| O8 | `.Password` 在 Return / `execution_summary.json` 中为明文 | 只有 `execution.log` 已脱敏 | §4.1 |
| O9 | REQ-012 调试参数是否属于执行范围 selector、能否与 `@plan_id` 同用 | 未定义；不参与互斥检查 | §7.7 |
| O10 | `wait` 关键字与 `assert` 的 `wait` 单位为秒，与"统一毫秒"不一致 | 秒 | §1.6、§5、§7.4 |
| O11 | 错误码登记不一致 | `DataDrivenError` 等无 SKI 码；SKI340/SKI315、SKI332/SKI316 注册表键与 code 不一致；SKI207/208/325/326/327、SKI500~506 未进注册表 | 附录 B |
| O13 | `scroll` 动作值用 `startswith` 识别 | 以 `scroll` 开头的普通文本被当成滚动（代码缺陷） | §1.2 |
| O14 | `device_scheduler` 解析平台只读 `Mobile.Platform` | 不回退 `DefaultValue.Platform`（代码不一致） | §11.1 |

---

*文档版本: v11.10.0 | 最后更新: 2026-10-22*
