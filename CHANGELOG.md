# Changelog


## [11.16.0] - 未发布（草稿，待 Owner 确认发布）

> 对应 rodski-solution SSPEC-019《Git 作为用例真源》C-1 / C-2（Confirmed），需求见 `.pb/requirements/REQ-020-csv-datatable.md`、迭代 `.pb/iterations/iteration-74/PLAN.md`。版本号建议 11.16.0（MINOR：新增数据表存储格式与 CLI 子命令；`data.sqlite` 旧模块行为不变，17 个关键字与 `case.xsd` / `model.xsd` / `result.xsd` 不变）。不打 tag、不发布。

### Added：数据表 CSV 格式（C-1）

- 同一模块可在 CSV 与 `data.sqlite` 两种格式中二选一（推荐 CSV，`rodski init` 默认生成 CSV）：
  - `data/_tables.csv`：表登记，表头固定 `table_name,table_kind,model_name,row_mode,remark`（与 `rs_datatable` 同义，不含 `updated_at`，由 Git 记录）；登记的每张表必须有同名 `<表名>.csv`，多出或缺少文件都是校验错误
  - `data/<表名>.csv`：首列固定 `DataID`，第二列可选 `_remark`（行备注），其余列为字段，表头顺序即字段顺序；系统列只有 `DataID` 和 `_remark` 两个，其他下划线开头的字段名（接口模型的 `_method` / `_url` / `_header_*` 等）照常允许（Owner 2026-12-17 决定）；驱动表列名仍为 `表名.基础DataID`，`model_name` 写绑定用例 `文件::用例ID`；行顺序 = 文件顺序（驱动表实例顺序即行顺序）
  - 值全部是文本，`BLANK` / `NULL` / `NONE`、Return 引用、UI 动作关键字、JSON 操作符、`ENC:v1:` 密文语义不变
  - 空单元格 = 空字符串（与 sqlite 一致、无损互转）；`rodski data validate` 给出 `empty_cell` 警告，建议改成 `BLANK` / `NULL` / `NONE`
  - UTF-8、换行 LF；写入不带 BOM，读取兼容 BOM（Excel 另存可读）；RFC 4180 转义（逗号、双引号、换行）
  - 两种格式加载进内存后的运行时行为完全一致（`DataTableParser`、计划级数据驱动、业务模型、密文扫描、合规检查、`LoadCompiler` 指纹、`case lint` / `model lint` 都走同一数据源抽象）
- **不混用**：同一模块同时存在 `data/_tables.csv` 与 `data/data.sqlite` 时报错误码 `data_format_mixed`（`DataFormatMixedError`，SKI209），`rodski run` / `--dry-run` / `data validate` 等执行前报错并提示删除其中一份，不按优先级猜；同一项目的不同模块可用不同格式
- 新增 `rodski data format <module> [--json]`：输出 `csv` / `sqlite` / `none` / `mixed`
- 新增 `rodski data convert <module> --to csv|sqlite [--check] [--keep-source] [--json]`（转换实现只有这一份）：
  - 往返校验：表登记、字段顺序、行顺序、值、行备注、驱动表行顺序一致；默认写目标格式并删除原格式（保证模块只剩一种）；`--check` 只校验不写文件；`--keep-source` 仅调试用（留下的模块处于混用状态，不能执行）
  - 退出码：`0` 成功；`1` 校验失败或往返不一致（输出差异清单，不写文件）；`2` 参数错误、模块不存在、已是目标格式、处于混用状态
  - `--json` 输出：`{"module","from","to","tables":[{"name","kind","rows","fields"}],"diff":[...],"warnings":[...]}`（失败时附 `"error"`）
- 现有 `data` 子命令全部支持 CSV：`list` / `schema` / `show` / `query` / `dump` / `validate` / `add-field` / `set` / `add-row` / `create-driver` / `delete-row`；CSV 写操作只改写对应 CSV 文件、保持行顺序与未改行的原文（diff 最小）
- `rodski init` 默认生成 CSV（`data/_tables.csv`）；`--data-format sqlite` 可选旧格式 `data.sqlite`；`--no-sqlite` 保留但给出废弃警告
- 文档与 skills 同步：GUIDE §5 / §10.10、CORE §2 / §7 / §11.1、`DATA_FILE_ORGANIZATION`、`AGENT_INTEGRATION`、`SKILL_REFERENCE`、`rodski-skills`（切片、脚本支持 CSV）；`rodski-vscode` 对 CSV 模块给出明确提示（完整 CSV 编辑记为后续项）
- 校验：`data validate` 新增 `_tables.csv` 与文件一一对应、表头无重复列、每行列数与表头一致、DataID 不重复、UTF-8 编码合法等检查

### 验证

- 新增 `rodski/tests/unit/test_csv_data_tables.py`（54 例）；更新 `test_init_cli.py` / `test_plan_and_init.py` 为 `init` 默认 CSV。
- 全量测试：`cd rodski && PYTHONPATH=<repo> python3 -m pytest tests -q` → 见提交与回传数字（基线 3390 passed）。

### Fixed：`rodski run` 单用例 / 计划 / 目录路径的 `business_call` 浏览器判定（v11.16.0）

- 现象：用例只含 `<business_call>`（不直接写浏览器 `<test_step>`）、引用的业务模型节点里有浏览器步骤（如 `navigate` / `type` / `click`）时，`rodski run <用例>` 打印“执行模式: 接口 / 浏览器: 未启用”，执行到该步骤报 `'NoneType' object has no attribute 'navigate'`；用 `rodski run @<计划>` 时若同模块 `case/` 里恰好有其他浏览器步骤的用例会被整目录扫描掩盖。
- 根因：`rodski_cli/run.py` 的 `_needs_browser(case_path, model_path)`（`rodski run` 实际使用）只扫 `root.iter('test_step')`，不展开 `business_call` 引用的 `business/*.xml` 业务模型；而 `ski_run.py` 的 `_needs_browser` 已处理业务模型（v11.4.0 `80d539f` 加入），两处判定从 v11.4.0 起就分叉。11.15.x 期间没有改动这两个函数（`git diff v11.14.0 v11.15.1` 的 `run.py` 仅加密文脱敏、`ski_run.py` 无变化）；Owner 在 11.14.0 复现同样可复现，11.14.0 可用的场景是模块/计划路径下存在其他浏览器步骤用例或使用的旧 `ski_run.py` 入口。
- 修复：新增 `core/browser_need.py`，全框架唯一一处“是否需要 Web 浏览器”判定；`rodski_cli/run.py::_needs_browser` 与 `ski_run.py::_needs_browser` 都委托给 `browser_need.needs_browser`，普通步骤与业务模型步骤统一按原有 driver_type 跳过规则（`interface` / `database` / 移动端 `android` / `ios` / `harmony` / `mobile` / `gui_agent`、桌面端仅跳过 `launch` / `type` / `verify` / `get` / `get_text` / `clear`、无 model 的 `navigate` 到 `app://android|ios|harmony` 不启用浏览器），`business_call` 按 `ref` 在 `business/*.xml` 的 `business_model@id` 中查找（一个 XML 可含多个业务模型），遍历三阶段（含 `scenario` / `if` / `loop` 内）所有 `business_call`；缺失 / 无效业务 XML 不抛错（由执行阶段报错）。
- 行为变化说明：`ski_run.py` 原实现对业务模型内浏览器动作不区分模型 `driver_type`（普通步骤却是按 `driver_type` 跳过），收敛后与 `rodski_cli/run.py` 的规则一致（接口模型上的 `navigate` / `click` 不启用浏览器；业务模型用 UI 模型的浏览器动作为需要浏览器）。`test_ski_run_business_browser_detection.py` 已按统一规则更新。
- 测试：新增 `tests/unit/test_run_business_browser_detection.py`（32 例：只有 business_call 的用例有浏览器步骤需启用；业务模型仅接口 / 数据库 / 移动端 / 桌面端 / gui_agent 不启用；嵌套 scenario / if / loop / pre / post；多业务模型共用 XML；计划与目录路径；`run.handle --dry-run` 输出“浏览器: chromium”）；全量 3487 passed, 2 skipped, 1 xfailed。

## [11.15.2] - 2026-12-17

### Fixed：`rodski run` 对只有 `business_call` 的用例按业务模型步骤判定是否启用浏览器

- 现象：用例只含 `<business_call>`（不直接写浏览器 `<test_step>`）、引用的业务模型节点里有浏览器步骤（如 `navigate` / `type` / `click`）时，`rodski run <用例>` 打印“执行模式: 接口 / 浏览器: 未启用”，执行到该步骤报 `'NoneType' object has no attribute 'navigate'`。
- 根因：`rodski_cli/run.py` 的 `_needs_browser` 只扫用例自身的 `test_step`，不展开 `business_call` 引用的 `business/*.xml` 业务模型；`ski_run.py` 的 `_needs_browser` 已处理业务模型，两处判定分叉。
- 修复：新增 `core/browser_need.py`，全框架唯一一处“是否需要 Web 浏览器”判定；`rodski_cli/run.py::_needs_browser` 与 `ski_run.py::_needs_browser` 都委托给 `browser_need.needs_browser`，普通步骤与业务模型步骤统一按原有 `driver_type` 跳过规则（`interface` / `database` / `android` / `ios` / `harmony` / `mobile` / `gui_agent` 不启用浏览器；桌面端 `windows` / `macos` / `other` 仅跳过 `launch` / `type` / `verify` / `get` / `get_text` / `clear`；无 model 的 `navigate` 到 `app://android|ios|harmony` 不启用浏览器）；`business_call` 按 `ref` 在 `business/*.xml` 的 `business_model@id` 中查找（一个 XML 可含多个业务模型），遍历三阶段（含 `scenario` / `if` / `loop` 内）所有 `business_call`；缺失 / 无效业务 XML 不抛错（由执行阶段报错）。
- 行为变化说明：`ski_run.py` 原实现对业务模型内浏览器动作不区分模型 `driver_type`（普通步骤却是按 `driver_type` 跳过），收敛后与 `rodski_cli/run.py` 的规则一致（接口模型上的 `navigate` / `click` 不启用浏览器；业务模型用 UI 模型的浏览器动作为需要浏览器）。`test_ski_run_business_browser_detection.py` 已按统一规则更新。
- 文档：`TEST_CASE_WRITING_GUIDE.md` §17.7、`CORE_DESIGN_CONSTRAINTS.md` §2.7 补充浏览器判定规则说明；`rodski-skills` 切片同步。

### 验证

- 新增 `tests/unit/test_run_business_browser_detection.py`（32 例：只有 business_call 的用例有浏览器步骤需启用；业务模型仅接口 / 数据库 / 移动端 / 桌面端 / gui_agent 不启用；嵌套 scenario / if / loop / pre / post；多业务模型共用 XML；计划与目录路径；`run.handle --dry-run` 输出“浏览器: chromium”）；更新 `test_ski_run_business_browser_detection.py`。
- 全量单测：`cd rodski && python3 -m pytest tests/ -q` → 3423 passed, 2 skipped, 1 xfailed。
- 端到端：/tmp 临时模块，用例仅含 `<business_call ref="open_page">`，业务模型节点 `navigate` 到本地静态页 + `verify` page 属性 / 文本，`rodski run case/x.xml --headless` → 1/1 通过，浏览器正常启动并关闭。

## [11.15.1] - 2026-12-09

### Fixed：verify 只断言 page 属性时自动等待读到跳转前的地址（RS-011）

- 现象：单页应用点击后在异步回调里 `history.replaceState`（如 vue-router `router.replace`），紧接着 `verify` 只含 `<location type="page">path</location>`（或 `url`）的模型，AutoWait 内每轮都读到跳转前的地址，判失败。11.10.0 起即有（rodski-solution SREQ-013 验收 ACC-CC-CO-011 发现）。
- 原因：Playwright 同步 API 只在调用 Playwright 方法期间处理浏览器事件，`page.url` 是本地缓存；verify 两轮之间只 `time.sleep`，不调用任何 Playwright 方法，`page.url` 不会刷新。`page=dialog` 同理：延迟出现的弹窗事件派发不到处理器，弹窗文本一直是空。
- 修复：`PlaywrightDriver.get_page_property` 的 `url` / `path` 改读 `page.evaluate("location.href")`，导航中执行上下文被销毁等读取失败时回退 `page.url`；`dialog` 读取前先与页面往返一次（未启动浏览器时不为此启动）。`title` 本来就是 Playwright 调用，不受影响。关键字语义、`result.xsd` 不变。
- 此前的绕过写法（在 page 断言前先断言一个 DOM 元素）不再需要，保留也不影响结果。

### 验证

- 新增 `tests/integration/test_rs011_page_property_refresh.py`（真实 headless Chromium + 本地 HTTP 服务，6 例：verify path / url / title / dialog，及读取前只 sleep 的 path / dialog）：修复前 5 例失败（title 通过），修复后全部通过；`test_v116_verify_assertions.py` 新增 4 例单测（读 location.href、evaluate 失败回退、dialog 先往返、无页面不启动浏览器）。
- 全量单测：3389 passed、2 skipped、1 xfailed；另 1 例 `test_import_identity` 只在 worktree 内失败（editable 安装指向主 checkout，未改动代码同样失败），与本修复无关。

## [11.15.0] - 2026-12-08

### Added：移动端 `launch`（GitLab rodski#1）

- `AppiumDriver.launch` 此前是空实现（静默成功）。现在 android / ios / harmony / mobile 模型的 `launch <模型> <DataID>` 按数据行启动应用：
  Android `app_package`（必填）+ 可选 `app_activity`（`.Main` / 完整类名 / 留空只按包名启动）；iOS `bundle_id`；鸿蒙 `bundle_name` + 可选 `ability_name`。
- 可选 `restart`（先结束再启动）、`clear_data`（Android `mobile: clearApp`，不支持时回落 `pm clear`；鸿蒙 `clear_app`）。iOS 不支持清数据，明确报错。取值 是/否/true/false/1/0，空 / BLANK / NONE 视为否。
- 启动 / 清数据失败抛 `DriverError`（SKI302），信息带 `am start` 原文与修复建议，不再静默成功。

### Changed：报错可读性（GitLab rodski#2 #3）

- XSD 校验报错首行给「文件:行号、元素路径、非法值」，再给中文原因与修复建议；英文 Reason 与 xsd 片段保留；`details.problems` 提供结构化明细，`str(e)` 不再重复两遍。
- `data.sqlite` 表 / 行字段不一致一次列出全部问题（最多 20 处），带表名（= 模型名）、DataID、缺少 / 多出的列与修复建议。
- `type` 批量输入缺列：报模型名、数据表名、DataID、全部缺失元素，并给出「补列填 BLANK / 从模型删除」的建议。

### Added：密文与脱敏（SREQ-012 / SSPEC-012 C-1～C-3，CORE §4.8、指南 §6.6）

- 密文格式 `ENC:v1:<Fernet token>`，只认整值前缀；密钥依次取 `RODSKI_SECRET_KEY`（逗号分隔多把，MultiFernet 轮换）→ `RODSKI_SECRET_KEY_FILE` → `~/.rodski/secret.key`。
- 使用时解密：GlobalValue 引用、数据表单元格（引用或直接写密文）、DB 连接配置。缺密钥 / 解密失败只让用到该值的步骤失败，`SecretDecryptError`（SKI103），中文且不含密文。
- 解密后的明文按值登记，日志、`result.xml`、`execution_summary.json`、HTML 报告、`--output` / `--format json`、并行 worker 回传结果中替换为 `***`（4 个字符以下不替换）。
- CLI：`rodski secret gen-key`、`rodski secret encrypt`（stdin 或不回显交互输入）、`rodski secret check <module>`（只报位置与 OK / 失败）。
- `rodski case lint` 规则 R-4：密码类字段（password / passwd / pwd / 密码）写明文 → WARNING；pitfalls 新增 `plaintext_password`。

### Fixed

- `start_app` 传入完整 Activity 类名时不再被截成 `.最后一段`（子包里的 Activity 会找不到）。

### 依赖

- 新增必选依赖 `cryptography>=41`（密文加解密）。

### 验证

- 单测：全量通过（见提交说明）；新增 `test_mobile_launch.py`、`test_error_messages_v1115.py`、`test_secret_store.py`。
- 真机（Android，Appium 3.4.2）：`com.android.settings` 启动 / 完整类名 Activity / restart（pid 变化）通过；`clear_data` 仅在 Appium 辅助应用 `io.appium.settings` 上验证（不对含个人数据的应用清数据）；不存在的 Activity 报错带原因。
- 本机端到端（接口模块，globalvalue 放 `ENC:v1:` 密码）：有密钥时登录成功、日志 / 结果 / JSON / 报告中搜不到明文；无密钥时只有引用密码的步骤报 SKI103，其他用例通过。
- 工厂 beta 联调：测试工厂 1.0.11.1 用本机构建的 11.15.0 wheel 在 beta 验证通过（流水线 27236）；Owner 2026-12-08 授权发布 PyPI。

## [11.14.0] - 2026-12-06

### Added：鸿蒙 HarmonyOS NEXT 手机（REQ-019 / SREQ-010 / SSPEC-010，17 个关键字、`result.xsd` 不变）

- **HarmonyDriver**（`drivers/harmony_driver.py`）：底层 hmdriver2==1.4.4（MIT），可选依赖 `pip install 'rodski[harmony]'`，另需本机 hdc（`PATH` 或 `HM_SDK_HOME`）。hmdriver2 懒导入：未安装时只有鸿蒙用例报错，信息含安装命令；其他平台导入不受影响。驱动遵守 AutoWait 契约（probe 即时、动作接受 `timeout_ms`）。
- **平台名 `harmony`**（C-1）：`model.xsd` `driver_type`、`location@platform`，`Mobile.Platform`，`--platform`（run / queue / plan compile / roam），`gui_agent.platform`，执行能力 `harmony` / `gui-harmony`。
- **`navigate app://harmony/{bundleName}[/{abilityName}]`**（C-4）：`Mobile.AppPackage` = bundleName，`Mobile.AppActivity` = abilityName（可空，空时启动主 Ability）；应用未安装时报错写明 bundleName 与设备号。
- **定位类型**（C-3）：id / text / `desc`|`description` / `type`|`class` / xpath，及视觉定位；`model.xsd` 新增 `desc`、`description`、`type`（鸿蒙专用）。其他类型报「鸿蒙不支持的定位类型」。
- **按键**：BACK / HOME / ENTER / DELETE / TAB / ESCAPE / MENU / SPACE / VOLUME_UP / VOLUME_DOWN 映射为鸿蒙键码，也接受数字键码。`type` 先点击聚焦再清空、输入。
- **设备号**（C-2，`core/harmony_device.py`）：hdc 连接键；`--udid` > 工厂下发 > `Mobile.UDID`；只有一台在线自动选用，多台在线未指定或指定设备不在线时报错并列出在线设备号。`rodski queue` 用 `hdc list targets` 发现设备（`ip:port` 计为模拟器）。
- **gui-agent 设备号透传**（C-2 / C-5）：`gui_agent.serial` 未填时 android / harmony 继承 `Mobile.UDID`；SDK `run_task` 支持 `serial` 时直接传，旧 SDK 改为 `open_io(platform, serial=...)` 后传入 io。`rodski[gui-agent]` 放宽为 `rodski-gui-agent>=0.3,<0.5`（鸿蒙需 ≥ 0.4.0.0）。
- **C-7**：gui_step 之后第一次取鸿蒙驱动时先探活，连接失效自动重连一次；重连失败按驱动停止（CRITICAL）处理。

### Changed：不认识的平台名报错

`Mobile.Platform` / `DefaultValue.Platform` / globalvalue 中填了 android / ios / harmony 以外的值，运行期、能力解析、`rodski queue` 平台推导一律报「不支持的平台」；此前静默退回 android。未填时仍默认 android。

### 暂不支持（鸿蒙）

`select`（下拉选择）与驱动级用例录屏（`--record-mode auto` 下鸿蒙用例不录像）。

### Fixed：鸿蒙用例关闭时停止应用

- 鸿蒙没有 Appium 会话，`close` 此前只断开 hmdriver2 连接，应用留在后台，下一条用例 `navigate` 会恢复到上次停留的页面。HarmonyDriver 现记录 `navigate` 启动过的 bundleName，`close` 时逐个停止。

### 验证

工厂 beta 联调验收：鸿蒙真机（PLA-AL10）执行 Run 1221 通过，回归 Run 1217 / 1220 通过（2026-12-06）。

### Changed：合入 v11.13.1 手机取证修复，鸿蒙驱动同步适配

- 本版本包含 v11.13.1 的全部修复（见下方 [11.13.1]）：截图 / 录像跟随当前活跃驱动、失败步骤入 steps、`screenshot` 关键字写结果目录、Appium 录屏 timeLimit 与分辨率回退。
- 鸿蒙用例按同一机制取证：步骤截图、失败截图与 `screenshot` 关键字都对 HarmonyDriver 截图（纯鸿蒙用例不为截图拉起 Playwright 空白浏览器）；用例驱动扫描认出无 model 的 `navigate app://harmony/...`。
- 录像判断改为看本用例的录像目标驱动（v11.13.1 起不再是 `self.driver`）：HarmonyDriver 声明 `recording_unsupported`，`--record-mode auto` 下鸿蒙用例不录像，也不会退回 screen 录本机桌面；显式 `--record-mode screen` 行为不变。

## [11.13.1] - 2026-12-03

### Fixed：手机用例取证（截图 / 录像 / 失败步骤）

- **截图跟随当前活跃驱动**：步骤截图、失败截图、`screenshot` 关键字都对当前步骤实际使用的驱动取证（手机用例为 Appium 驱动，混合用例跟随每步的驱动）。纯手机用例不再为截图拉起 Playwright 空白浏览器；录像关闭时手机步骤截图照常产出。
- **录像跟随手机驱动**：纯手机用例不再启动 Playwright 录像；手机驱动已缓存时，后续每个用例开始即在该驱动上启动录像（此前只有首个用例在驱动创建时补启动）。
- **Appium 录屏**：`start_recording_screen` 下发 `timeLimit`（`recording.appium_time_limit`，默认 1800 秒，上限 1800，非法值回落默认）；`AppiumDriver.close()` 在 quit 前先停止并保存录像；停止失败时不再登记一个并不存在的视频文件。
- **Appium 录屏分辨率回退**：部分 Android 设备原生分辨率录屏编码器直接失败（`screenrecord` `Encoder failed (err=-38)`，停止时无录像数据，beta 真机荣耀 NTH-AN00 / Android 14 复现）。新增 `recording.appium_video_size`：`auto`（默认）时每个 Android 驱动首次录屏前做约 1 秒的原生分辨率探测，无数据则改用短边 720、长边按屏幕比例取偶数（如 1080x2340 → `720x1560`），结论缓存在驱动实例上；`native` 不探测按原生；`"720x1560"` 等显式指定。iOS 不探测，行为不变。
- **失败步骤写入 steps**：断言失败以外的异常（元素未找到 / 等待超时、重试耗尽、驱动错误等）同样记为 `status=fail` 步骤，带错误信息与出错当时的失败截图（步骤 `screenshot`）；用例级 `screenshot_path` 指向该截图，`failed_step` 可据此正确定位。
- **`screenshot` 关键字输出**：文件写入本用例结果目录 `screenshots/`（此前写在模块目录），并经现有 `step@screenshot` 属性引用；该步骤不再额外自动截图。
- result.xml 结构与字段名不变。

## [11.13.0] - 2026-11-20

### Added：GUI Agent 集成（REQ-018 / SSPEC-001-D，17 个关键字不变）

- **用例描述** `<description format="markdown">`：写在 `<metadata>` 之后、`<pre_process>` 之前。`test_case` 可以为空，但用例必须有步骤或有描述。只有描述时整条用例交 rodski-gui-agent `run_task` 执行，`judged_by="ai"`；既有步骤又有描述时默认按步骤，`rodski run --by-description` 强制按描述。
- **`<gui_step title timeout>`**：与 `<test_step>` 并列的步骤元素（不是关键字），可写在三个阶段与 `if` / `elif` / `else` / `loop` / `scenario` 内，正文支持 `${变量}`。结果 step 为 `action="gui_step" judged_by="ai"`。
- **结论映射**：gui-agent `passed` → PASS、`failed` → FAIL、`error`（含 inconclusive）→ ERROR；ERROR 不受 `expect_fail` 反转，`GuiAgentError` 不重试。
- **`result.xsd`**：`<result>` 与 `<step>` 新增可选属性 `judged_by`（rule / ai）、`ai_cause`、`agent_trace`。旧结果仍合法。
- **轨迹**：`case/<用例文件相对路径>/gui_agent/<case_id>-<阶段>-<序号>/`（描述模式 `<case_id>-description`）；globalvalue `gui_agent.keep_trace` = `failed`（默认，只保留不通过步骤）/ `all` / `none`。
- **globalvalue `gui_agent` 组** 转为 gui-agent policy：`platform`、`serial`、`allowed_apps`、`allowed_hosts`、`allowed_keys`、`max_steps` / `max_seconds` / `max_model_calls` / `max_invalid_actions`、`require_launch_window`、`policy_file`、`keep_trace`、`perception_backend`。未知变量、非法值在启动驱动前报错。
- **截图外发授权**：只有 `GUI_AGENT_ALLOW_SCREENSHOT_EGRESS=1` 时才调用 gui-agent；否则直接判 ERROR（`ai_cause=no_egress`），不截图、不外发。
- **`driver_type="gui_agent"`**：`model.xsd`、`DriverFactory`、`ModelParser`、能力解析均已登记。新驱动 `drivers/gui_agent_driver.py` 经 gui-agent I/O 通道截图、点击、输入、按键、启动应用；定位器支持 `vision` / `vision_bbox`。
- **感知后端 `gui_agent`**：`vision/backends/gui_agent_backend.py`，经 entry point `rodski.perception_backends` 登记；只在显式指定 `perception_backend=gui_agent`（顶层、`DefaultValue` 或 `gui_agent` 组，或 `RODSKI_PERCEPTION_BACKEND`）时使用，不参与自动选择。
- **执行能力**：模型 `driver_type=gui_agent`、用例含 `<gui_step>` 或按描述执行、`perception_backend=gui_agent` 时，用例需要 `gui-<os>` 能力（默认 `gui-linux`）。
- **可选依赖**：`pip install "rodski[gui-agent]"` = `rodski-gui-agent>=0.3,<0.4`（需要 Python ≥ 3.11）。未安装时相关步骤 ERROR（`ai_cause=config`），信息含安装提示。

### Changed：多定位器中 vision 改为兜底（E-7，DEC-20261120-3）

同一元素同时有 `vision` 与其他定位器（`id` / `css` / `xpath` / `text` / `ocr` / `vision_image` / `vision_bbox` …）时，先试其他定位器，超时或驱动都不支持后再用 `vision`，第二层新开一个 AutoWait 预算。**不写 `priority` 且混有 `vision` 与非视觉定位器时，不再做融合裁决**，改为上述两层；全是视觉类定位器时仍为融合裁决；显式 `priority` 把 `vision` 排在所有非 GUI 定位器之前时，仍按作者顺序。

### Changed：ERROR 计入退出码

用例状态为 ERROR 时，`rodski run` 退出码为 1（此前只看 FAIL）；文本汇总显示"异常"数，`--output` JSON 的 `summary` 增加 `errors`。退出码仍只有 0 / 1。

### Changed：未知 `driver_type` 加载即报错

模型的 `driver_type` 不在可选值内时，加载模型报 `ModelParseError` 并列出可选值（此前静默按默认驱动处理）。

### Changed：`perception_backend` 可写在 globalvalue 组内

`perception_backend` 依次取 global_vars 顶层 → `DefaultValue` 组 → `gui_agent` 组（此前只读顶层键，`globalvalue.xml` 无法配置）。

### Security：评审配置不再含明文 Key（R0-1）

`config/reviewer_config.yaml` 的 `api_key` 置空，LLM 评审改为依次读取环境变量 `RODSKI_REVIEWER_API_KEY`、`OPENAI_API_KEY`；配置文件中仍写有非占位值时可用，但会告警。此前提交过的 Key 仍在 git 历史中，需轮换。

### Fixed

- `KeywordEngine._auto_wait_ms` 在未设置 `_global_vars` 的引擎上抛 `AttributeError`（`test_get_selector_mode` 在 11.12.0 即失败），现按未配置处理（默认 AutoWait）。

## [11.12.0] - 2026-11-07

### Added：run 外部脚本可设置超时，失败 / 超时时带出脚本输出

在 rodski-factory 等环境中执行时，`run` 脚本失败只显示"退出码: 1"、超时看不到任何输出，难以排查。本版改进：

- **失败时**：错误信息包含退出码，以及 stderr、stdout 各自的末尾部分（各最多 30 行 / 3000 字符，截断时注明）。此前只取 stderr，stdout 全部丢弃。完整输出（每路末尾最多 20000 字符）写入 `execution.log`。
- **超时时**：错误信息带出脚本超时前已输出的内容。子进程以 `PYTHONUNBUFFERED=1` 运行，脚本里的 `print()` 不需要手动 flush；输出统一按 UTF-8 解码（`PYTHONIOENCODING=utf-8`），避免 Windows 执行器乱码。
- **可设置超时**：`<test_step action="run" ... timeout="600"/>`（秒）> `globalvalue.xml` 中的 `DefaultValue.RunTimeout`（秒）> 默认 300。`timeout` 属性只能用于调用 `fun/` 外部脚本的 `run` 步骤；写在其他关键字上解析报错，写在内置函数调用上或取值非法报 SKI312。`case.xsd`、`business.xsd` 同步增加该属性。
- 成功但有 stderr 输出（警告等）时，stderr 以 INFO 写入日志。

### Fixed：result.xml 中多行错误信息被挤成一行

`result.xml` 经 minidom 排版时，属性值里的换行和制表符没有转义，任何 XML 解析器读回都会变成空格，多行错误信息（如上面的脚本输出）挤成一行。现在写成 `&#10;` / `&#9;` 字符引用，读回保留原有换行。

### Fixed：移动端驱动导入失败时报错掩盖真实原因

`DriverFactory` 创建 iOS / Android 驱动时，导入失败后会回退到裸 `from drivers.xxx import ...` 再试一次，最终只报出误导性的 `No module named 'drivers'`，真实原因（如未安装 Appium 客户端）被掩盖。现在直接报出真实原因与安装提示，例如 `无法导入 IOSDriver（No module named 'appium'），请确保已安装 Appium 客户端: pip install Appium-Python-Client`。

## [11.11.2] - 2026-10-29

### Changed：版本号统一

在 11.11.1 的代码上重新发布，功能无变化。所有版本文件统一为 11.11.2，包括主仓库的 `pyproject.toml`、`rodski/pyproject.toml`、`rodski/__init__.py`、`rodski-skills/VERSION`、`CLAUDE.md`、`rodski-test-guide/SKILL.md`、`rodski-skills/README.md`，以及子项目 `rodski-agent`、`rodski-browser-plugin`。此前 `CLAUDE.md`、技能包和 `rodski-agent` 仍停在 11.11.0。

## [11.11.1] - 2026-10-29

### Fixed：PyPI 发布包缺 `rodski` 包

11.11.0 的 wheel 从 `rodski/` 子目录构建，包内只有顶层 `core/`、`drivers/`、`rodski_cli/`，安装后 `import rodski` 与 `rodski --version` 均失败（Docker 执行镜像准备阶段报 `env_check/rodski_version`）。改为从仓库根构建（`python -m build .`），wheel 内含 `rodski/...` 与 `schemas/*.xsd`。**11.11.0 的 PyPI 包作废，请使用 11.11.1**。

## [11.11.0] - 2026-10-28

### Added：测试计划测试套与分发清单（REQ-016，CORE §7.9）

测试计划自己描述"如何被执行"：套内顺序执行、套与套之间可以并发分配。测试工厂等执行方只读取清单、按能力匹配执行器，不在自身配置里写用例分配。不新增关键字，`case.xsd` 不变。

- `plan.xsd`：新增 `<suite id title execute tags>` 与 `test_plan@max_parallel`。计划顶层要么全是 `<suite>`，要么全是 `<case>` / `<case_dir>`。不写 `<suite>` 的计划等于一个隐式套 `default`，行为不变。
- 用例归属：显式 `<case>` > 长 `case_dir` > 短 `case_dir`，同级冲突报错；同一用例文件拆到多个套给 `[WARN]`；停用套的用例记 `SKIP`（`suite_execute_false`）。
- 能力聚合（`core/capability.py`）：按整条用例的全部步骤（含 `if` / `loop`、`business_call` 引用的业务模型节点、`navigate` 目标）推出 `web` / `android` / `ios` / `desktop`；混合用例不拆分；一个套同时需要 android 与 ios 时报错（`--allow-cross-platform-plan` 放行）。
- 数据驱动实例跟随模板用例所在套，按行顺序执行，不拆分。
- `rodski plan compile @plan_id [--json]`：输出分发清单 `rodski.plan-manifest/1`。digest 覆盖计划、`model.xml`、选中用例、引用的业务模型，不覆盖 `data.sqlite` / `globalvalue.xml`，与模块绝对路径无关。
- `rodski run @plan --suite ID[,ID]`：只执行指定套。`--expect-digest D`：digest 不一致时在副作用前报错。
- 结果：`result.xml` 的 `<result suite_id>`，`<summary plan_id suites digest>`（`result.xsd` 可选属性）。

### Changed

- `rodski run @plan --workers N`：
  - 计划写了 `<suite>` 时一套一 worker、套内顺序，并发数 = min(N, `max_parallel`, 启用套数)，合并结果按计划中套的顺序排列。
  - 隐式计划只调度计划选中的用例文件，能力判断只看选中用例（以前看整个模块）。
- `rodski queue`（CORE §11.5）：
  - 调度单元从计划改为测试套，一个套只用一台设备，子进程执行 `run @plan --suite ID --expect-digest D`。
  - 不需要移动设备的套由本地 worker（`local-N`，`--local-slots`）以 `--no-queue` 执行。
  - 同一计划并发套数受 `max_parallel` 限制。
  - 新增 `--suite`（隐式计划可写 `default`）；`summary.json` 单元带 `suite_id` / `digest`；`--allow-cross-platform-plan` 透传给子进程。
- `rodski run @plan --dry-run`：按测试套归属列出选择结果（每项带 `[套 id]`），`--suite` 只列指定套。
- `--workers` 的能力判断只看本次执行的套；测试套计划同时给 `--model` 时回落顺序执行。
- 选中的套都不需要 android / ios 时，`Mobile` 组的多设备配置不再把 `run` 自动转设备队列。
- 能力聚合不把 `run` 步骤（fun/ 脚本工程名 / 内置函数）计为 web。

### 验收

- `rodski-demo/demosite/plan_suites/`：PS-01~21（Web / 接口 / DB），已接入 `run_regression.py`。
- `rodski-demo/mobile/app/scripts/run_plan_suites_acceptance.py`：PM-01~03，Android 真机 + 模拟器两台设备按套并发，纯 Web 套走本地 worker。
- 单元测试：`tests/unit/test_plan_suites.py`、`tests/unit/test_device_scheduler_suites.py`。

## [11.10.1] - 未单独发布（随 11.11.0 发布）

### Fixed

- `rodski capabilities` 的约束速查（`rodski_cli/pitfalls.py`）仍写"AutoWait 须显式设置如 5000，不设置 = 不自动等待"，与 v11.10.0 行为相反，Agent 据此生成模块会误以为必须写 AutoWait；改为"不设置默认 10000、0 = 关闭、每 1000ms 探测"，并新增单测保证与 `DEFAULT_AUTO_WAIT_MS` 一致。`PlaywrightDriver` 注释同步。

### 文档

- 用户手册与 CORE 约束全面复核（5 份审查报告 → 4 组修订，逐条对照代码 / XSD / CLI 核实）：
  - TEST_CASE_WRITING_GUIDE：`launch` / `assert` 语义、关键字表补 `launch`（18 个枚举值 = 17 + check）、条件语法表、内置函数（删除未实现的 `reset_request_log` / `get_request_log`，`wait_for_response` 语义）、全局变量（`BrowserType` / `Headless` 框架不读取）、调试参数现状、plan 命令路径、压测计划去掉 `<cases>` 包装、`mode="browser"` 未实现、失效路径
  - CORE_DESIGN_CONSTRAINTS：接口返回值结构、`assert` 约束（§1.6）、控制值表按关键字 / 模型拆列、条件评估语义、case / plan 结构约束（§7.2.1、§7.7）、DB 关键字（§24）、错误码表（附录 B）、待 Owner 决定事项（附录 C）；§13 与 SUPPORTED 未改
  - README / AGENT_INTEGRATION / DATA_FILE_ORGANIZATION：data.sqlite 唯一数据文件、删除不存在的命令与 extra、结果路径、DB 写法、命令表
  - SKILL_REFERENCE / API_REFERENCE / ARCHITECTURE / LOAD_TESTING_GUIDE：去掉被 XSD 拒绝的写法、DB 连接键 `username`、压测错误码与当前行为
- rodski-demo：`demosite/load/plan/load_extra_doc_example.xml` 按修订后的文档示例重写，F119-doc-plan-example 由 KNOWN 变为通过

## [11.10.0] - 2026-10-22

### ⚠️ 升级须知：AutoWait 不设置时默认等待 10 秒（REQ-015，CORE §13）

v11.7.1 起"不设置 `DefaultValue.AutoWait` = 不自动等待"，页面稍慢就失败、并诱导用例插 `wait`。本版改为：

| 配置 | v11.7.1 ~ v11.9.0 | v11.10.0 |
|------|-------------------|----------|
| 不设置 / 空值 | 不自动等待（每个定位器只试一次） | **默认最多等待 10000ms** |
| `0` | 不自动等待 | 不自动等待（不变） |
| 正数 `N` | 最多等 N 毫秒，DOM 每 200ms 探测、视觉每 1000ms | 最多等 N 毫秒，**统一每 1000ms 探测**（第一次立即探测） |

对已有用例的影响：

- 已显式配置 `AutoWait` 的模块：等待上限不变；元素晚出现时，命中时间可能比以前晚最多约 1 秒（探测间隔 200ms → 1000ms）
- 未配置 `AutoWait` 的模块：元素晚出现的用例由失败变为通过；元素确实不存在的用例（含 `expect_fail` 负向用例）失败耗时由立即变为约 10 秒。需要"找不到立即失败"的模块请显式写 `<var name="AutoWait" value="0"/>`
- `rodski init` 生成的模板改写 `AutoWait=10000`（原 5000），注释说明"不写本行默认 10000；填 0 关闭自动等待"

### Changed

- `core/auto_wait.py`：`DEFAULT_AUTO_WAIT_MS = 10000`（唯一定义处）、`POLL_INTERVAL_S = 1.0`（DOM / 原生 / 视觉统一）；新增 `AutoWaitMs`（float 子类，`is_default` 标记沿 KeywordEngine → 驱动 → Deadline 传递）
- `BaseDriver` 未收到 `set_auto_wait` 时取公共默认值（不再自带 0）；`KeywordEngine` 下发 AutoWait 时同时比较默认值标记
- SKI326 错误信息写明探测间隔与次数；使用默认值时标注"（未设置，使用默认值）"并附配置提示：
  ```
  元素 Login.submitBtn 在 AutoWait=10000ms（未设置，使用默认值）内未找到；每 1000ms 探测一次，共探测 11 次；尝试定位器: ...；最后错误: ...
  提示: 可在 data/globalvalue.xml 的 DefaultValue 组中设置 <var name="AutoWait" value="毫秒"/>；填 0 关闭自动等待
  ```
- UI `verify` 超时不匹配的 SKI331 信息附"每 1000ms 读取一次，共 K 次"，未配置时注明使用默认值
- `AutoWait` 非法取值 / 旧键 `VerifyTimeout` 的报错文案改为"不设置默认最多等待 10 秒；填 0 关闭自动等待"

### 文档与验收

- CORE §13（取值表、探测间隔、错误信息约束）、§4.6.5、§7.4、版本兼容表、合规清单；GUIDE §5.7.2 / §6.4.2 / 全局变量表；README；AGENT_INTEGRATION；rodski-skills 手写说明
- rodski-demo：
  - 新模块 `local/autowait_default/`（不设置 AutoWait），`local/autowait/run_acceptance.py` 新增 W31~W39（AD-01~09、AD-12）：3s 后出现的按钮 / 输入框 / UI verify 文本 / get 文本通过；20s 元素约 10s 失败、探测 10~12 次、标注默认值；多定位器共享 10s 预算；空值 = 未设置；非法值执行前报错
  - `local/autowait_zero/` 改为显式 `AutoWait=0`（W25~W27，AD-10）；W17 断言显式 5000 也每 1000ms 探测（5~7 次）
  - `mobile/app/scripts/run_autowait_acceptance.py` 新增场景 D（AD-13，Android 模拟器）：临时去掉 AutoWait，接口延迟 3s 全链路通过；订单项不出现时约 10s 失败并标注默认值；场景 N 新增 N5
- 需求：`.pb/requirements/REQ-015-autowait-default.md`

## [11.9.0] - 2026-10-19

### 新功能：计划级数据驱动（REQ-013，CORE §7.8）

同一用例流程用多组数据各执行一次、每组得到独立结果。数据驱动**只在测试计划中声明**，用例 XML 不需要改动。

- `plan.xsd`：`<case>` 新增可选属性 `data_driven="数据驱动表名"`（只用于 `kind="suite"`）
- `data.sqlite`：`table_kind` 新增 `driver`（数据驱动表 = 计划 / 用例 / 步骤对应关系表）
  - `model_name` 记录绑定用例 `case_file::case_id`；表备注必填；行备注作为实例标题
  - 列 = `表名.基础DataID`；单元格只写替换后的 DataID 或 `BLANK`（不写字段值）
  - 驱动表不加载进数据视图，不能被 type / send / verify / DB 当作数据表读取
- 执行：驱动表每行展开为实例 `用例ID[DataID]`；只替换用例中列出的字面 DataID，其余步骤用基础 DataID；实例之间 Return 历史与 `set` 变量隔离，失败互不影响
- 业务模型：只替换调用方用例里 `business_call` 的 `input` / `expect`，`flow` 不变
- 校验先于副作用：驱动表、绑定用例、列、单元格的错误在创建浏览器 / App 驱动之前报出；每张驱动表一次运行只读一次
- CLI
  - `rodski run @plan --data-id a,CASE[b]` / `--exclude-data-id c`：实例过滤，不是 selector，可与 `@plan_id` 同用
  - `rodski data create-driver <module> <表> --case <file::id> --remark <说明> --columns <表.DataID,...>`
  - `rodski data set ... --remark`（修改行备注）；`data show` 显示行备注；`data list` / `schema` / `dump` 显示驱动表；`data validate` 校验驱动表；`add-row` / `add-field` 对驱动表校验单元格、列与实例 DataID
  - `rodski plan validate` 校验计划中的数据驱动配置；`rodski run @plan --dry-run` 列出数据驱动实例与替换内容
  - 多设备自动转 `rodski queue` 时转发 `--data-id` / `--exclude-data-id`，数据驱动校验在转发之前完成
- 结果：`result.xsd` 的 `<result>` 新增可选属性 `instance_id`、`template_case_id`、`driver`、`data_id`、`instance_title`、`replacements`（实例的 `case_id` = `instance_id` = `用例ID[DataID]`）；日志标注 `数据驱动替换 表: 旧 → 新（驱动表[实例]）`
- 被驱动表引用但未写备注的数据行输出 `[WARN]`，不阻断执行

### 兼容性

- 不新增关键字，`case.xsd` / `model.xsd` / `business.xsd` 不变；不挂驱动表的计划与用例行为不变
- 旧版 data.sqlite 读取不受影响；首次 `rodski data create-driver` 时自动迁移 `rs_datatable` 的 CHECK 约束（事务内完成，保留 `data.sqlite.bak`）

### 文档与验收

- CORE §7.8（新增）及 §2.1 / §2.7 / §7.7 / §16 交叉引用；GUIDE §10.10、§5.3.1；DATA_FILE_ORGANIZATION
- rodski-demo：`demosite/data_driven/`（DD-01~07、11~14、17）、`mock_api/business_model/run_data_driven_acceptance.py`（DD-08/09）、`mobile/app/scripts/run_data_driven_acceptance.py`（DD-10，Web + Android 混合用例），已登记到 `run_regression.py`

## [11.8.32] - 2026-10-19

### ⚠️ 升级须知：可能影响已有用例（从 v11.7.1 升级，覆盖 v11.8.0 ~ v11.8.32）

本版修复了 33 个"静默错误 / 与文档不符"的缺陷（iteration-66，BUG-A01 ~ A33）。下列行为按文档改正后，**原来假通过、走错分支或被跳过的用例，结果可能改变**。升级后建议先全量跑一遍，失败用例按下表对照。

| # | 变化 | 以前 | 现在 | 用例需要怎么改 |
|---|------|------|------|----------------|
| 1 | 接口模型 verify 的字段范围（A21/A22） | strict 要求 `_verify` 行写全模型字段（含请求字段、`_method/_url`）；模型没声明 `status` 元素时 `status` 列被静默忽略 | 只比较 `_verify` 行里写出、且模型已声明的字段；`status` 列恒按 HTTP 状态码比较；`_` 前缀控制元素不比较；只剩控制元素的行报"比较字段数为 0" | 删掉为凑 strict 而写的请求字段 / BLANK 列；原来写错的 `status` 期望值现在会失败 |
| 2 | `status` 与响应体同名字段（A20） | 响应体的 `status` 覆盖 HTTP 状态码 | `status` 恒为 HTTP 码；响应体自带 `status` 时完整响应体放在 `body` 下 | 校验响应体字段改写 `body.status` 列 / `${Return[-1].body.status}` |
| 3 | `match_mode="subset"`（A19） | 写了也按 strict 执行 | 生效 | 无 |
| 4 | 接口 / DB verify 的 `NONE`（A15） | 当作期望字符串 `"none"` | 跳过该字段（CORE §4.1） | 原来用 `NONE` 断言字符串 none 的改为字面值 |
| 5 | DB verify 断言操作符（A23） | `{"$gte":5}` 按字符串比较，必失败 | 按操作符求值 | 无 |
| 6 | UI `type` 字段值为空串（A14） | 输入空串，**清空**输入框 | 跳过，不动该输入框（只含空格的值照常输入） | 依赖"空串清空"的改为显式 `clear` 步骤 |
| 7 | 条件分支（A01–A05） | `${var}` 引用 set 变量、`${Return[-1].x} == v`、`element_exists()`、`>=`/`<=`、`<loop>` 内的 if 均失效：恒走 else 或整块跳过 | 按文档求值；引用未定义变量按"条件无法评估"跳过该分支 | 检查分支内步骤，以前从未执行过的分支现在会执行 |
| 8 | `set` 中 `$${...}` 转义（A18） | 被二次解析成函数调用 | 得到字面量 `${...}` | 无 |
| 9 | 定位器（A24/A25） | `class` 多类名 `btn primary` 变成后代选择器找不到；`tag` 报 `Unknown engine`；`id` 转为 `#值` | `class` → `.btn.primary`；`tag` → 标签选择器；`id` → `[id="值"]` | 无（id 含 `.`/`:` 的现在也能定位） |
| 10 | `key_press`（A28，D3） | 发往当前焦点；macOS 上 `Control+A` 是行首 | 先聚焦本字段对应元素再按键；macOS 组合键 `Control` 按 Command 执行 | 依赖"发往当前焦点"的，把 key_press 写到目标元素的字段上 |
| 11 | Web `launch` 非 http(s) 目标（A26） | 静默成功，什么都没打开 | 报参数错误 | 改用 `navigate` 并写完整 URL；桌面应用用 Desktop 模型 |
| 12 | 图片 / 视频 `assert`（A27） | 报 `cv2 is not defined`；不匹配也判 PASS | 相似度不足步骤失败 | 原来"通过"的图片断言需重新确认参考图 |
| 13 | DialogPolicy=accept 的 prompt（A29） | 以空串确认 | 以默认值确认 | 无 |
| 14 | `wait_for_response`（A30） | 必定报错（错误信息伪装成超时） | 可用：等待**调用之后**到达的匹配响应 | 触发请求的动作要晚于该步骤开始 |
| 15 | 选择器 `--tags/--tag/--priority`（A06–A10） | 不含 scenario 的用例全部 SKIP；用例级 `tags` 被忽略；只写在 scenario 上的 tag 选不中；`--priority P0,P1` 只取 P0；不带路径 `rodski run --tag` 报默认计划冲突 | 均按文档选择 | 选中的用例数可能**变多** |
| 16 | plan 生成命令（A11–A13） | `add-scenario` / `--from-tag` / `debug-*` 生成的 `<case>` 缺 `file`（多文件模块 SKI207）；`prepare="none"` 报错 | 自动补 `file`，ID 重名时用新参数 `--file`；`prepare="none"` 可用 | 无 |
| 17 | 压测 `mode="browser"`（A32） | 静默按 api 执行 | 报 SKI605，非 0 退出 | 改为 `mode="api"` |
| 18 | `rodski data import`（A17） | 字段不一致的表照常写入 | 报 `表.行: missing=[...]`，整体不写入 | 先在 XML 中补 BLANK/NULL/NONE |

**写法示例**

```text
# 1. 接口 verify：模型 Login 有 _method/_url/username/password/token，_verify 只写要校验的
Login_verify.V001:  status=200   token=abc123

# 2. 响应 HTTP 200，body={"status":"ok"}
Login_verify.V002:  status=200   body.status=ok

# 5. DB verify 操作符
OrderQuery_verify.V001:  qty={"$gte": 5}   amount={"$lt": 1000}   order_no={"$contains": "ORD"}

# 10. key_press 写在目标元素的字段上
SearchForm.D001:  keyword=手机   searchBtn=key_press【Enter】
```

```xml
<!-- 6. 要清空输入框，显式 clear；数据表里空串 = 不输入 -->
<test_step action="clear" model="" data="#username"/>

<!-- 7. 以下条件现在按文档求值 -->
<test_step action="set" model="" data="flag=on"/>
<if condition="${flag} == on"> ... </if>
<if condition="${Return[-1].status} == 200"> ... </if>
<if condition="element_exists(#saveBtn)"> ... </if>
<loop var="i" range="1-3">
    <if condition="${i} >= 2"> ... </if>
</loop>

<!-- 14. 先安排请求，再等待 -->
<test_step action="evaluate" model="" data="setTimeout(function(){ fetch('/api/orders'); }, 1500)"/>
<test_step action="run" model="" data="wait_for_response(url_pattern='/api/orders', timeout=10)"/>
```

**不影响写法的修复**：`.Password` 明文不再出现在 execution.log（A16）；暂停中下发终止不再卡死（A31）；`python rodski/cli_main.py` 与 `rodski` 命令加载同一套模块（A33）。

**rodski-demo**：按运行环境重组为 `rodski-demo/<local|demosite|mock_api|mobile|desktop_vision|plugins>/<模块>`，旧 `rodski-demo/DEMO/...` 路径失效；全量回归入口 `python3 rodski-demo/run_regression.py`。

### Fixed

- BUG-A13：调试计划 prepare=none 跳过 pre_process 后访问只在 _run_steps 中初始化的 _phase_runtime_seq，AttributeError 导致目标步骤一步不执行；执行器初始化该计数器，调试目标阶段开始时重置（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.31] - 2026-10-15

### Fixed

- BUG-A12：plan debug-scenario / debug-step 生成的调试计划 <case> 缺少 file，多用例文件模块 SKI207、--debug 一步不执行；与 add-scenario 共用节点生成（按 ID 唯一定位补 file，新增 --file 参数），GUIDE §10.7 同步（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.30] - 2026-10-15

### Fixed

- BUG-A11：plan add-scenario（计划中尚无该用例时）与 plan create --from-tag 生成的 <case> 缺少 file，多用例文件模块报 SKI207；新建节点按 ID 在 case/ 中唯一定位补 file（同名 ID 多文件时报错并要求新增的 --file 参数），--from-tag 写入选择项的 case_file，不含 scenario 的用例只生成 <case>；GUIDE §10.3 同步（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.29] - 2026-10-15

### Fixed

- BUG-A32：mode=browser 压测计划未被拒绝，按 api 模式照常压测并退出 0（mode 从未被运行链路读取）；新增 SKI605 LoadBrowserModeNotSupportedError，LocustLoadEngine.run 入口拒绝非 api 模式且不生成结果；LOAD 指南 §4.2 与错误码表同步（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.28] - 2026-10-15

### Fixed

- BUG-A30：wait_for_response 调用同步 API 不存在的 page.wait_for_response，每次抛 AttributeError 又被包装成"等待网络响应超时"（超时负向用例假通过）；改用 page.expect_response 等待调用之后到达的匹配响应，只有 Playwright TimeoutError 报为超时；单测改用 spec=Page 的 mock（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.27] - 2026-10-15

### Fixed

- BUG-A28（含 B06/D3）：macOS 上 key_press【Control+A】未映射为 Command（Chromium 解释为行首，不会全选）；组合键中的 Control 修饰键在 macOS 上映射为 ControlOrMeta，单独 Control 不变。同时按 D3 修 B06：key_press 改为先聚焦字段对应元素再按键（element.press），此前发往当前焦点；iframe 内同样生效，GUIDE §6.4 说明同步（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.26] - 2026-10-15

### Fixed

- BUG-A26：Web 驱动 launch 非 http(s) 目标（不存在的应用名、ftp://、漏写协议）时 PlaywrightDriver.launch 忽略 app_path 返回 None，步骤静默成功；改为报参数错误并提示写完整 URL / 改用 navigate / 使用 Desktop 模型；驱动异常导入回退统一为 rodski.core（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.25] - 2026-10-15

### Fixed

- BUG-A24/A25：Web 定位器两套转换实现不一致：驱动 _convert_locator 把 class 多类名 "btn primary" 拼成后代选择器 .btn primary、tag 定位器原样下发（Unknown engine "tag"），只有元素状态断言的 _web_selector 正确；合并为 drivers/web_selector.py 唯一实现（class → .a.b、tag → 标签名、id → [id="..."]、xpath 显式 xpath= 前缀），GUIDE / CORE 定位器表同步（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.24] - 2026-10-15

### Fixed

- BUG-A18：set 中 $${random(...)} 转义被二次解析：执行器 resolve_case_data 已还原转义，_kw_set 再 resolve_with_return 把字面量 ${random(...)} 当调用求值（同时绕过规则 5）；执行器传 resolved 标记，_kw_set 不再二次解析，Python API 直接调用仍解析（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.23] - 2026-10-15

### Fixed

- BUG-A17：rodski data import 以各行字段并集为 schema、缺字段行少写记录且不报错，产出违反字段集合一致约束的 data.sqlite；写库前逐表校验，不一致时列出 表.行: missing=[...] 并提示 BLANK/NULL/NONE，整体不写入、退出码 1（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.22] - 2026-10-15

### Fixed

- BUG-A16：type 返回值历史的 DEBUG 日志（history[N]=...）原样打印 .Password 字段明文，落入 execution.log；步骤摘要日志中的 history / named / capture 统一脱敏为 ***（Return 本体是否脱敏待 C07 决定）（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.21] - 2026-10-15

### Fixed

- BUG-A14：UI type 字段值为空串时按空串输入、清空预填内容（v6.7.6 起字段不可省略，空串是"空值"唯一写法）；空值（空串 / NULL）改为跳过（CORE §4.1），只含空格的值照常输入；GUIDE 控制值表更正"空值"定义（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.20] - 2026-10-15

### Fixed

- BUG-A33：python rodski/cli_main.py 入口下 rodski_cli 以顶层包导入，相对导入全部进入回退分支，run.py 两处回退分别落到 core.* 与 rodski.core.*，DriverFactory 缓存分裂（移动端第 2 条用例起复用已关闭会话）；cli_main 改为以 rodski.rodski_cli 包名导入，rodski_cli 内 29 处 core./drivers. 顶层回退与 model.py 无条件 from data. 统一为 rodski.*（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.19] - 2026-10-15

### Fixed

- BUG-A31：暂停中下发 terminate / force_terminate 后执行器仍处于暂停态，后处理与后续用例在 wait_unpaused 处卡死；终止命令同时解除暂停（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.18] - 2026-10-15

### Fixed

- BUG-A29：DialogPolicy=accept 时 prompt 以空字符串确认（Playwright accept() 不带参数）；未指定输入时改为按 prompt 默认值 default_value 确认（GUIDE §6.6）（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.17] - 2026-10-15

### Fixed

- BUG-A27：assert type=image 读取截图时 name cv2 is not defined（a8cfe75 移除模块级 import 后使用处未导入）；改为使用处导入并在缺依赖时提示安装 rodski[vision]。修复后暴露同根问题：图片/视频断言不匹配时只返回 False，步骤仍记为 PASS，负向用例永远无法失败；改为抛 AssertionFailedError（附相似度与失败截图）（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.16] - 2026-10-15

### Fixed

- BUG-A23：DB verify 不支持 $gt/$gte/$lt/$lte/$contains 断言操作符（直接按字符串比较，GUIDE §5.7.1 写明适用 DB）；_batch_verify_db 按查询结果原始值求值操作符，失败附原因，元素状态操作符报参数错误（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.15] - 2026-10-15

### Fixed

- BUG-A15：接口 / DB verify 中 NONE 被当作期望字符串 "none" 比较；按 CORE §4.1 改为跳过该字段（DB 模型字段缺失也不报错），GUIDE 控制值表同步更正 NONE 在 send 中"不发送该字段"并补 verify 行为说明（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.14] - 2026-10-15

### Fixed

- BUG-A21/A22：接口模型 verify 的字段范围：strict 要求 _verify 行包含请求字段与 _method/_url 控制元素（GUIDE §8.2 示例照写即失败），且模型未声明 status 元素时 status 列被静默忽略；接口模型改为只比较行内出现且模型已声明的字段，status 列恒按 HTTP 状态码比较，_ 前缀控制元素不参与比较（CORE §4.7.4 第 6 条、GUIDE §5.7.3）（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.13] - 2026-10-15

### Fixed

- BUG-A19：case XML 步骤上的 match_mode="subset" 未传入 verify 参数，恒按 strict 校验；execute_step 将步骤 match_mode（解析器默认 strict、business_call 为 subset）传给关键字（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.12] - 2026-10-15

### Fixed

- BUG-A20：响应体同名 status 字段覆盖 HTTP 状态码；send 与压测驱动统一由 build_http_result 组装，status 恒为 HTTP 状态码，响应体自带 status 时完整响应体放在 body（body.status）（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.11] - 2026-10-15

### Fixed

- BUG-A10：不带用例路径的 rodski run --group/--tag 总是先解析默认计划，报 SKI703 冲突或未找到默认计划；有 selector 时改为在当前模块全部用例上临时选择（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.10] - 2026-10-15

### Fixed

- BUG-A08：--priority P0,P1 多值时 scenario 选择只取第一个值（执行与 --dry-run 均如此）；selector 编译接受优先级列表（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.9] - 2026-10-15

### Fixed

- BUG-A07：用例级 <case tags> 属性（case.xsd 允许）被解析器忽略；与 <cases tags> 合并后参与 --tags / --exclude-tags，GUIDE §3.2 属性表补充 tags（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.8] - 2026-10-15

### Fixed

- BUG-A09：--tag 先被当作 --tags 按文件级 tags 做用例级过滤，只写在 scenario 上的 tag 选不中任何用例；selector 模式下只在 selector 编译阶段统一选择一次（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.7] - 2026-10-15

### Fixed

- BUG-A06：selector 模式下不含 scenario 的用例一律 SKIP（--tags 0 条执行、退出码 0）；元数据为无 scenario 的用例生成用例级记录，命中时整条用例选中（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.6] - 2026-10-15

### Fixed

- BUG-A04：<loop> 内的 <if>/<elif>/<else> 被解析器静默丢弃；循环体改用与阶段容器相同的解析（支持 if/elif/else 链）（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.5] - 2026-10-15

### Fixed

- BUG-A03：element_exists 恒假 / element_not_exists 恒真：以单参调用 locate_element(type, value) 且异常被吞；改为按 CORE 约定拆分 type=value（否则按 CSS），定位异常按条件无法评估处理（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.4] - 2026-10-15

### Fixed

- BUG-A02：Return 条件恒为假：条件求值器持有的 Return 历史在构造时（空列表被替换）和用例间重建 KeywordEngine 时都与真实历史脱钩；改为共享并在重建时改绑，同时支持 GUIDE 写法 ${Return[-1].x} == v 与 CORE 写法 ${Return[-1].x == v}、嵌套字段（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.3] - 2026-10-15

### Fixed

- BUG-A01：条件中的 ${name} 变量引用不解析、set 定义的变量在条件里不可见；条件操作数改为从 loop 变量与 set 模板变量取值，未定义变量按条件无法评估处理（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.2] - 2026-10-15

### Fixed

- BUG-A05：条件运算符 >= / <= 被 > / < 先拆开导致整个条件块被跳过；改为按长度优先匹配运算符（问题单 `.pb/iterations/iteration-66/BUG_REPORT.md`）

## [11.8.1] - 2026-10-15

修复版本：调试参数接线、`--group` 选择、`loop` 变量解析；重写 REQ-012 验收用例为真实执行判定。

### Fixed

- `rodski run` 未把 `DebugSession` 传给执行器，`--break-at` / `--start-from` / `--stop-at` / `--step-mode` 在 11.8.0 中均不生效。
- `--group`（及 `--tag` / `--priority` 等 selector）选中 scenario 时整条用例被判为 `plan_not_selected` 跳过：selector 选择项缺少 `case_file`，与 v11.5.0 起的用例身份 `case_file::case_id` 不匹配。
- `<loop var="i">` 中 `data` 属性的 `${i}` 不被替换：循环变量未写入模板解析源（现与 `set` 关键字一致）。
- 调试钩子改为 `getattr(self, 'debug_session', None)`，修复 11.8.0 引入的 6 个单测失败。

### 文档

- `TEST_CASE_WRITING_GUIDE.md`：`loop range` 示例由 `1,5` 改为 `1-5`，并说明 `1-5` 为闭区间、`1,2,3` 为取值列表（`1,5` 只循环两次）。

### 验收

- 删除 11.8.0 中以 JS 自造数据自证的模拟验收；`rodski-demo/DEMO/debug_partial_execution/` 重写为 37 条真实验收：以子进程执行 `debug_partial_execution_targets/` 中的被测用例，按执行轨迹、结果产物与 `rodski debug` 输出判定。
- 当前通过 1/37（AC-018）；其余为 REQ-012 尚未实现的能力（断点暂停交互、驱动动作日志、对象池、`--rows` 等），待后续版本实现。

### 测试

- 新增 `rodski/tests/integration/test_v1181_regressions.py`（`--start-from`、`--group`、loop 变量）。


## [11.8.0] - 2026-10-14

REQ-012 调试功能正式发布。新增断点管理、部分执行、执行队列、步骤快照等调试能力，提升测试开发和故障排查效率。

### Added

- **断点管理**：通过 `--break-at` 参数在指定位置设置断点，支持 `step:N`（步骤编号）、`scenario:ID`（场景ID）、`node:NAME`（节点名称）、`flow:ID`（流程ID）、`driver:ACTION`（驱动动作）、`batch:row:N`（数据行）等多种断点类型。
- **部分执行**：通过 `--start-from N` 和 `--stop-at N` 参数精确控制执行范围，支持跳过前置步骤或在指定步骤后停止。
- **单步执行**：通过 `--step-mode` 参数启用单步执行模式，每执行一步自动暂停；配合 `--driver-level` 可在每个驱动动作后暂停。
- **执行队列**：自动记录多层级执行历史（Case → Scenario → Flow → Node → Step → Driver），支持查看完整的执行路径和上下文。
- **步骤快照**：在断点暂停时自动保存步骤状态（action, model, data, 场景信息等），支持查询和检索。
- **交互式调试命令**：暂停时支持 `continue` / `next` / `quit` / `list` / `context` / `help` 等命令，方便调试操作。
- **调试会话管理**：通过 `DebugSession` 单例管理调试状态，集成断点管理器、执行队列和对象池。
- **数据驱动调试支持**：断点和部分执行功能与数据驱动场景完全兼容，支持在数据循环中设置断点。

### Changed

- `SkiExecutor` 新增调试钩子：在每个测试步骤执行前检查断点，命中时暂停执行队列并保存步骤快照。
- `DebugSession` 新增 `step_snapshots` 字典和相关方法（`save_step_snapshot` / `get_step_snapshot` / `clear_snapshots`）。
- 执行队列暂停时不再阻塞后续测试，支持继续、下一步或退出执行。

### Fixed

- 修复 `BreakpointManager.should_break()` 方法不存在的问题，改为调用 `check_hit(step=step_index)`。
- 修复 `ObjectPool.save_step_snapshot()` 方法缺失的问题，步骤快照功能移至 `DebugSession`。

### 验收

- `rodski-demo/DEMO/debug_partial_execution/`（3 个验收用例，通过率 100%）：
  - AC-035：数据驱动场景的断点（测试断点在数据驱动循环中的触发）
  - AC-036：多步骤部分执行（测试 `--start-from` 和 `--stop-at` 参数）
  - AC-037：驱动器日志测试（测试驱动动作日志的自动记录）
- 完整的测试模块：7 个数据表、7 个页面模型、完整的元数据结构、详细的文档（README, TEST_REPORT, SUMMARY）

### 文档

- 新增 `rodski-demo/DEMO/debug_partial_execution/README.md` - 调试功能使用指南
- 新增 `rodski-demo/DEMO/debug_partial_execution/TEST_REPORT.md` - 详细测试报告
- 新增 `rodski-demo/DEMO/debug_partial_execution/SUMMARY.md` - 集成总结
- 新增 `REQ-012_COMPLETION_REPORT.md` - 完成报告

### 相关需求

- REQ-012：调试功能（断点、部分执行、执行队列、交互式调试）


## [11.7.1] - 2026-09-30

`AutoWait` 取消隐含默认时长，规则更简单（Owner 决策）。

### Changed

- **不设置 `DefaultValue.AutoWait` 或写 `0` = 不自动等待**：每个定位器只尝试一次，找不到立即失败；UI `verify` 单次比对。要自动等待必须在 `globalvalue.xml` 显式写时长，推荐 `<var name="AutoWait" value="5000"/>`。11.6.0 / 11.7.0 开发期的"不设置 = 5000ms"不再成立。
- 非数字取值（如 `default`）执行前报错并给出 `value="5000"` 示例。
- `rodski init` 生成的 `globalvalue.xml` 默认写 `AutoWait=5000`。
- rodski-demo 全部模块显式配置 `AutoWait=5000`（`demo_autowait_zero` 刻意不设置，验证不自动等待；`demo_authoring_v116_no_retry` 保持 `0`；`demo_autowait_long` 保持 `12000`）；原先没有 `globalvalue.xml` 的 5 个模块补建。
- 文档：CORE §4.6.5 / §7.4 / §13、GUIDE §5.7.2 / §6.4.2、SKILL_REFERENCE、AGENT_INTEGRATION、README、rodski-skills 同步。

### 升级须知

- **升级到 11.7.1 后，globalvalue 没写 `AutoWait` 的模块不再自动等待**（包括 11.6.0 的 UI `verify` 自动重试）。请在每个模块的 `globalvalue.xml` → `DefaultValue` 组加入 `<var name="AutoWait" value="5000"/>`。

## [11.7.0] - 2026-09-30（未单独发布，随 11.7.1 一起发布）

自动等待统一接管元素查找。不新增关键字（仍为 17 个），`case.xsd` / `model.xsd` 不变。设计：`.pb/specs/v11.7.0-autowait-unified-design.md`；迭代：`.pb/iterations/iteration-65/`。

### Changed

- `DefaultValue.AutoWait`（自动等待，毫秒）成为**所有驱动（Web / Android / iOS / 桌面视觉）、所有查找测试对象步骤**的唯一等待上限：`type` 单字段与批量的**每一个字段**（输入、`click` / `double_click` / `right_click` / `hover` / `select【】`、`key_press【】` 目标、`drag【】` 两端）、UI `verify` / `check`（含视觉定位字段）、`get` / `get_text`、`type` 后自动取值、`clear`、`upload_file`、视觉定位（每轮新截图）。
- 实现形态：公共层 `rodski/core/auto_wait.py` 的 `run_element` —— try 查找并执行 → 只捕获"未找到 / 不可操作 / 已失效 / 单次超时"（白名单）→ 等待 200ms（视觉 1000ms）→ 再执行；成功即继续，超过 AutoWait 抛 `ElementWaitTimeoutError`（SKI326），信息含元素名、尝试过的定位器与 `AutoWait=Nms`。其余异常立即抛出，不等待。
- 按元素计时：每个字段独立一份预算；同一元素的多个 `<location>` 共享这一份预算（失败耗时 ≈ 1 × AutoWait，不再是 N × 驱动超时）。
- PlaywrightDriver：删除 `wait_for_selector` 吞异常、硬编码 5000/3000ms、force 点击、JS 点击、JS 赋值降级；select / hover / dblclick / 右键 / drag / clear / upload / get_text 统一定位器转换并使用剩余预算；原生异常转换为 `ElementNotFoundError` / `ElementNotInteractableError`（SKI327）/ `StaleElementError` / `DriverStoppedError`。
- AppiumDriver：删除 `WebDriverWait(driver, 10)`（它还遮蔽了 `BaseDriver.wait()`），启动时 `implicitly_wait(0)`；每次调用一次即时查找 + 一次动作；`hover` / `select` / `long_press` 与 `click` / `type` 使用同一套定位器解析；新增 `clear_locator` / `get_text_locator`；`clear` / `get` / 自动取值改用模型对应的移动端驱动。
- DesktopDriver：视觉定位每轮强制新截图（绕过 0.5s 截图缓存），未匹配抛异常；补 `double_click_locator` / `right_click_locator` / `hover_locator` / `key_press`，`drag【】` 支持定位器；`select【】` 明确报不支持。PywinautoDriver 未实现的定位显式报错。
- 视觉定位截图改用模型对应的目标驱动（之前固定截 Web 页面）。
- 截图统一 10s 超时（修复 full 模式逐步截图偶发阻塞 30s）。
- `RetryExhaustedError` 文案：未配置步骤级重试时不再显示"重试 1 次"。

### Removed

- 从未生效的配置：`smart_wait_enabled` / `smart_wait_max_retries` / `smart_wait_retry_interval` / `smart_wait_log_retry` / `element_wait_timeout` / `element_retry_interval` / `retry` / `retry_delay` / `retry_on_errors`（`config.json` 与 `ConfigManager.DEFAULTS`）。用户配置中仍存在时打印一次废弃警告。CORE §13"智能等待机制"（所述机制在代码中从未接通）重写为"自动等待（AutoWait）机制"。

### Fixed

- `get` 模型模式 / `type` 后自动取值读不到元素时静默返回空值 → 现在 AutoWait 后失败。`demo_full` TC014A 因此暴露，按 `.pb/specs/rodski-demo-issues.md` 标为 `expect_fail`。
- 桌面端 `verify` 调用 4 参数 `get_text(locator)` 导致 TypeError。
- iOS `scroll` 与 `type` 批量 `scroll【x,y】` 调用签名不匹配。

### 兼容性影响

1. 元素查找不再使用驱动内置超时（Web 10s / 30s、移动端 10s），统一由 `AutoWait` 决定（11.7.1 起须显式设置）。
2. force 点击 / JS 点击 / JS 赋值降级已删除：被遮挡且遮挡不消失的元素现在会失败（正确行为）。
3. `get` 读不到元素由"静默空值 + warning"改为失败。
4. UI `verify` 含视觉字段时也会在 AutoWait 内重试。

### 验收

- `rodski-demo/DEMO/demo_autowait`（5000）/ `demo_autowait_zero`（不设置）/ `demo_autowait_long`（12000）：`run_acceptance.py` 30 项（15 个延迟测试页 × 各类动作、逐字段计时、多定位器共享预算、20s 元素 ≈5s 失败、遮罩不消失必须失败、AutoWait=0 立即失败、调大后可等到）。
- `mobile_app/case/autowait.xml` + `scripts/run_autowait_acceptance.py`（Android 模拟器，mock 延迟 `MOCK_DELAY_MS`）；`mobile_app/case/login.xml` 删除全部固定 `wait`。
- 桌面视觉：单元测试（mock 截图序列）覆盖，本机无感知服务未做 demo 实跑。

## [11.6.0] - 2026-09-29

AI 编写效率、断言可靠性与执行性能。不新增关键字（仍为 17 个），`case.xsd` 不变；新能力只通过 `verify` 操作符、`model.xsd`、数据表字段值、`run` 内置函数、`globalvalue` 配置和 CLI 参数提供。设计：`.pb/specs/v11.6.0-ai-authoring-and-performance-design.md`（v0.2）；迭代：`.pb/iterations/iteration-64/`。

### Added

- `verify` 新增元素级操作符 `$count` / `$count_gte` / `$count_lte` / `$exists` / `$visible`（JSON 写法，如 `{"$count": 10}`）。定位器匹配 0 个元素时按实际数量 0 判定，不会跳过；期望值格式错误报契约错误并给出示例，不重试。
- UI 模型 `verify` 默认自动重试：每 200ms 轮询，直到全部字段匹配或超过自动等待 `DefaultValue.AutoWait`（毫秒，默认 5000 即 5 秒，`0` 关闭重试）。超时后按最后一次读到的值报错，并注明"已自动重试"。接口 / DB 模型的 `verify` 仍只比对一次；使用视觉定位器的字段不重试。
- `model.xsd`：新增定位类型 `page`，取值 `url` / `title` / `path` / `dialog`；`<location>` 新增可选属性 `frame`（iframe 的 CSS 选择器，多层用 `>>` 串联）。`page` 定位器不能带 `frame`。
- 原生弹窗：新增 `DefaultValue.DialogPolicy = accept | dismiss | fail`，默认 `fail`，即出现未预期弹窗时步骤立即失败并报告弹窗文本（`UnexpectedDialogError`，SKI325）。`page=dialog` 元素在 `type` 数据中填 `accept` / `dismiss` / `accept:文本`，为下一次弹窗注册一次性处理器；在 `verify` 中读取最近一次弹窗的文本。
- iframe：`type` / `verify` / `get_text` 等可以操作 `location@frame` 指定的 iframe 内元素。
- `evaluate` 的 `data` 支持 `file:<模块内相对路径>`，从模块目录读取脚本；越出模块目录或文件不存在时报错。
- `run` 内置函数 `save_auth_state(name)` / `use_auth_state(name)`：登录态只保存在本次 run 的内存中，不写盘。`use_auth_state` 必须在当前用例 `navigate` 之前调用，否则报错；名称不存在时报错并说明需先执行保存该登录态的用例。
- 会话模式 `DefaultValue.SessionMode` / `--session-mode`：`isolated`（默认，现状）、`shared_browser`（整个 run 复用一个浏览器进程，每个用例新建 BrowserContext，用例的 `close` 只关闭 context）、`shared_session`（用例间共用会话，run 结束时统一关闭）。
- 简洁记录模式 `DefaultValue.EvidenceMode` / `--evidence full|concise`：默认 `full` 不变；`concise` 只在失败时截图，录像不受影响。`result.xml` 的 `<summary>` 新增可选属性 `evidence_mode` / `session_mode`（`result.xsd` 同步），HTML 报告页眉显示这两个模式。
- `rodski run --workers N`：以用例文件为单位分给 N 个 worker 进程并行执行，同一文件内的用例在同一 worker 中顺序执行。结果合并到同一运行目录和同一个 `result.xml`；worker 异常退出时，为它负责的用例补 FAIL 结果。
- `--report junit`：在运行目录生成 `junit.xml`（每个用例文件一个 `<testsuite>`，`classname=case_file`，`name=case_id`，失败信息附截图相对路径）；可写成 `--report html,junit`。`--workers` / `--session-mode` / `--evidence` / `--report` 不是执行范围 selector，可与 `@plan_id` 同时使用。
- `rodski data set` / `data add-row` / `data delete-row`：直接修改 `data.sqlite` 中的数据行。新增行必须提供完整字段集合。
- `rodski case lint` 新增 6 条 AI 编写契约规则：`evaluate` 断言模式（WARNING）、数字字面量 `wait`（WARNING，附估算耗时）、`WaitTime > 0`（WARNING）、strict 模式下 `_verify` 行 BLANK 占比 > 50%（INFO）、`sql` 为 BLANK 且没有有效 `query`（ERROR）、`evaluate` 中的 `window.confirm/alert/prompt` 垫片（WARNING）。
- `rodski capabilities` 输出新增 `pitfalls` 字段（`rodski_cli/pitfalls.py`）；`rodski-skills` 的 case-writer / test-guide 新增"契约速查"一节，与 `pitfalls` 同源。
- 验收模块 `rodski-demo/DEMO/demo_authoring_v116/`（`run_acceptance.py` 共 19 项，其中 V19–V21 为动态等待专项）、夹具 `demo_authoring_v116_pitfalls/` 和 `demo_authoring_v116_no_retry/`（`AutoWait=0`）。

### Changed

- 所有等待类配置统一为毫秒：`DefaultValue.WaitTime`、`<cases step_wait>` 与新增的自动等待 `DefaultValue.AutoWait`。
- GUIDE 新增 §6.0「什么时候用全局变量」（该用 / 不该用 / 换环境只改 globalvalue 的示例），case-writer skill 同步补充对应规则。

- **等待单位统一为毫秒**：`DefaultValue.WaitTime` 与 `<cases step_wait>` 都按毫秒解释。过渡期内 `WaitTime` 在 0 到 30（含 30，不含 0）之间时仍按秒解释，并在每次 run 打印一次弃用告警；大于 30 按毫秒解释。
- `rodski init` 模板写 `WaitTime=0` 并注明单位为毫秒；GUIDE / CORE / skills 的示例同步改为毫秒。
- rodski-demo 存量 `globalvalue.xml` 中的 `WaitTime` 已迁移为毫秒，迁移后每个模块的实际每步等待不变：`demo_load` 1→1000、`mobile_app` 2→2000；`demo_full` / `demo_v7_features` / `rodski_website` / 根 `rodski-demo/data` 保持 500 / 500 / 300 / 500（大于 30，按毫秒解释）；`qq_music` 删除 `Mobile` 组中从未生效的 `WaitTime`。兼容性夹具 `demo_authoring_v116_pitfalls` 保留 `WaitTime=1`。
- `DefaultValue` 中 `WaitTime` / `AutoWait` 不是非负数，或 `DialogPolicy` / `SessionMode` / `EvidenceMode` 取值非法时，在启动驱动前报错，报错列出合法取值和修复写法，不再静默回落默认值。此前 `WaitTime` 写成非数字会被当作 0。
- `verify` 不匹配时，错误信息附上每个字段的操作符失败原因。
- 文档：CORE_DESIGN_CONSTRAINTS / TEST_CASE_WRITING_GUIDE / AGENT_INTEGRATION / SKILL_REFERENCE 覆盖以上能力（GUIDE §5.7 断言操作符与自动重试、§6.4 执行策略配置、§8.7–8.8、§9.9 CI 接入示例）。SKILL_REFERENCE 中与 CORE 矛盾的 `action="click"`、`switch_window` / `switch_frame` 写法已改正。

### Fixed

- 契约类报错附带修复提示（C4）：`action` 写成 `click` / `hover` / `select` 等 UI 原子动作或其他非关键字时，XSD 校验报错和 `UnknownKeywordError` 都会说明这些是 `type` 数据表的字段值，并给出最小示例。
- XML 非良构（例如属性中写了裸 `&&` / `<`）时报 `XmlSyntaxError`（SKI200），附上出错行，并提示改写为 `&amp;&amp;` / `&lt;` 或改用 `evaluate` 的 `file:` 引用。
- 两次 `rodski run` 在同一秒内先后启动时，会落进同一个 `result/rodski_<时间戳>/` 目录，后一次覆盖前一次的 `result.xml` / `execution.log`。现在目录已存在时，新目录名追加 `_2`、`_3` 等后缀；不冲突时目录名不变。


## [11.5.2] - 2026-09-29

修复 AI 写用例对比实验暴露的 DB 契约缺陷，改进报错提示。设计：`.pb/specs/v11.6.0-ai-authoring-and-performance-design.md` §4。

### Fixed

- SQL 命名参数改为按 SQL 词法扫描替换：参数名须以字母或下划线开头，引号内的内容与 `::type` 类型转换原样保留。此前 `'2026-01-01 00:00:00'` 中的 `:00` 会被当成参数，报"未提供参数 `:00`"。
- DB 数据行的 `sql` / `query` 取值为 `BLANK` / `NULL` / `NONE` / 空时视为未提供：先取有效 `sql`，没有再取 `query`。此前只要存在 `sql` 字段就执行，`sql=BLANK` 会报 `near "BLANK": syntax error`，导致同表混用 `sql` 行与 `query` 行时无法满足字段集合一致约束。
- `TEST_CASE_WRITING_GUIDE.md` §5.5 示例的两行字段集合不一致（违反其自身约束），已改为带齐 `query` / `sql` / `operation` 并填 `BLANK`。
- `CORE_DESIGN_CONSTRAINTS.md` §14.2：删除 11.5.1 遗留的"6 个 README 待补"过时说明，demo 清单改为实际的 23 个。

### Changed

- 报错附带修复提示：`verify` 缺字段时提示 `match_mode="subset"` 或填 `BLANK`；SQL 缺参数时给出位置片段并说明引号内冒号不是参数。
- GUIDE §5.5 补充 BLANK 回落规则、占位符规则，以及用 `DB` + `verify` 断言查询结果的写法。
- `rodski-skills` case-writer：补充 `verify` strict/subset、`WaitTime` 对耗时的影响、`evaluate` 断言"静默通过"风险，以及 DB 三条契约。
- 新增验收模块 `rodski-demo/DEMO/demo_authoring_v116/`（DB 契约用例，在 11.5.1 上 0/2、修复后 2/2）。


## [11.5.1] - 2026-09-29

文档修正版本：修复 CORE_DESIGN_CONSTRAINTS.md 中的约束矛盾、与代码实现不一致、结构问题，补齐 6 个 demo README。

### Fixed

- 附录 A.2「自检不使用 pytest」与 §9.1/§9.2 矛盾，已删除该条（单元测试允许 pytest）
- §7.0/§7.1 误将已废弃的 data.xsd 列为运行时校验对象，已删除（data.xml 自 v6.0.0 废弃）
- §7.3 数据表示例字段数不一致（第 1 行 4 字段、第 2 行 3 字段），已统一为 4 字段
- 附录 A.2 plan 省略 file 规则写成「有歧义时报 SKI207」，与决策 C2「多文件模块必报」不符，已修正
- §7.7 缺少边界说明「ID 不存在时记为 stale 引用」，已补充
- Agent 契约摘要：关键字集合漏 close/get_text（实际 17 个），已补齐
- Agent 契约摘要：输出契约写成 `execution_summary.json` 和 `result/execution.log`，已改为实际路径 `result/{run}/result.xml` 等
- §1.4 已注册内置函数只列网络拦截 3 个，漏 start_js_coverage/stop_js_coverage 等，已补齐（实际 7 个）
- §15.1/§15.3/§17.1 示例命令使用 `from rodski_cli import main` 导致 ModuleNotFoundError，已改为 `rodski run ...`
- §14.3 cassmall/thdh/ 示例在仓库中不存在，已删除
- 补写 6 个缺失的 demo README：browser_plugin、browser_plugin_baidu、demo_v11_enhancement、demo_v7_features、qq_music、vscode_plugin

### Changed

- 版本更新记录按时间倒序排列（v11.5.0 → v11.4.0 → v11.3.0）
- 章节编号：2.5/2.6/2.7 改为三级标题 `###`；§22 统一运行时上下文（原「§10」重复）
- §6.3 固定文件夹职责表补 `business/` 行
- §14.2 补全 24 个 demo 项目清单
- 页眉日期统一为 2026-09-29


## [11.5.0] - 2026-09-29

用例目录多级嵌套，面向大型产品的用例组织。设计：`.pb/specs/v11.5.0-nested-case-directory-design.md`；迭代：`.pb/iterations/iteration-63/`。

### Added

- `case/` 支持任意多级子目录，执行、解析、plan、dry-run、queue、explain 统一递归发现用例文件（新增 `core/case_discovery.py`）；按相对路径逐段排序，忽略以 `.` 开头的目录/文件与非 `.xml` 文件，不跟随目录符号链接。
- 用例身份 = 用例文件（相对 `case/` 的 POSIX 路径）+ 用例 ID；用例字典新增 `case_file`、`case_uid`。
- plan：`<case file="..." id="..."/>` 精确选择；新增可选 `<case_dir path="..."/>` 按目录递归选入；`rodski plan add-case <plan> <file> <id>`、`add-dir`、`migrate`（为缺 `file` 的引用自动补全，歧义项列出待人工处理）。
- CLI：`rodski run` 支持执行 `case/` 下任意子目录；新增 `--case-id`（须与单个用例文件路径一起使用，与 `@plan_id` 固定互斥）；在 `case/` 嵌套子目录中执行 `@plan_id` 可定位模块根；`rodski roam --case-file/--case-id`。
- 结果目录镜像 case 目录：用例级截图（含场景子目录、失败截图）与录像写入 `result/{run}/case/<用例文件去 .xml>/screenshots|recordings/`，跨文件同名用例互不覆盖；汇总文件仍在运行目录根。`result.xsd` 新增 `case_file`，HTML 报告新增按目录视图。
- 维护工具：`rodski case lint`、`rodski model lint`、`rodski data dump`（只读，可作 git textconv）、`rodski data validate --orphans`、`rodski data add-field`。
- 错误码：`SKI205` 同一用例文件内 ID 重复、`SKI206` `case/` 子目录使用保留名、`SKI207` 多用例文件模块中 plan 省略 `file`、`SKI208` `--case-id` 用法错误；均在启动驱动前抛出。
- `rodski-demo` 新增验收模块 `demo_nested_case`（3 层嵌套、跨文件同名 ID、18 项自动化验收 `run_acceptance.py`）、`demo_nested_case_single`、`demo_nested_case_dup_id`。

### Changed

- 用例 ID 唯一性范围改为「所属用例文件内」（CORE §7.2）。
- plan 的 `<case>` 必须写 `file`；唯一兼容例外：模块 `case/` 下（递归）只有一个用例文件。引用在任何文件中都不存在的 ID 记为 stale 引用。
- `ModelParser` 检测同名 model 与同一 model 内同名 element 并报错（此前后者静默覆盖前者）。
- 迁移 `rodski-demo` 存量 plan（demo_full、demo_load、mobile_app 补 `file`；demo_perception 的 plan 改为符合 `plan.xsd` 的 `<test_plan>` 格式）。
- 文档：CORE_DESIGN_CONSTRAINTS、TEST_CASE_WRITING_GUIDE（目录与命名规范、plan、CLI、结果目录）、AGENT_INTEGRATION；`rodski-skills` 相关参考同步更新；web 用例解析支持嵌套目录。


## [11.4.1] - 2026-09-28

### Added

- VS Code 扩展新增业务模型流程图面板（`rodski-vscode`）。
- 用例编写指南新增第 17 章「业务模型」：`business/*.xml` 结构、静态校验规则、条件表达式白名单、`B` / `B_verify` 数据表约定、`<business_call>` 用法、结果与 `rodski business` CLI。
- `rodski-skills`：case-writer 新增 `references/business-model.md`；test-guide 新增 `17_business_model.md` 切片；rodski skill 补充 `business` 子命令。

### Changed

- 核心设计约束 §2.7 补充目录与表名约定、不新增关键字、确定性分支、校验先于副作用四条；模块目录规范加入可选 `business/`。
- `rodski-skills` 去除业务相关内容：`$HOME/TestCase` 固定路径、`/opt/homebrew/bin/rodski` 固定入口、具体业务流程示例、内部 Registry 地址和 improve 笔记索引；case-writer 脚本默认改为当前目录 / `RODSKI_BIN` / `PATH`。

### Fixed

- `demo_load/README.md` 中无法执行的 `@plan_id=` 命令改为 `rodski run @api_load_basic`。

### Validation

- 单元测试 2504 passed, 3 xfailed。
- `demo_full` 13 个用例文件 56/56 PASS；`demo_business_model` 3 条正式 Case PASS + 1 条预期失败；`demo_hooks`、`demo_runtime_control`、`demo_pause_takeover`、`demo_roaming_test`、`demo_v11_enhancement`（4/4）、`demo_v7_features`、`demo_load`（466 请求 0 错误）全部通过。

## [11.4.0] - 2026-09-27

### Added

- 新增业务模型（Business Model）场景法能力：节点、条件边、基本流、备选流和异常流。
- 支持 Case 通过 `business_call` 显式引用业务模型、选择业务流并绑定 SQLite Data/Verify 数据表。
- 新增业务模型 XML Schema、静态图校验、JSON/Mermaid 图、coverage 汇总和 debug CLI。
- 新增 `rodski-demo/DEMO/demo_business_model` 验收 Demo，覆盖成功、凭据错误、账号锁定及路径错配负向场景。

### Validation

- 业务模型 Demo：3 条正式 Case 通过，1 条路径错配样例按预期失败；节点/边/flow 覆盖 6/6、5/5、3/3。
- 专项兼容测试：163 passed。
- 可运行的无外部依赖 Demo 已完成验收，`demo_full` 默认回归 19/19 PASS。

All notable changes to RodSki will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [10.0.0] - 2026-08-21

### 🚀 Major Changes

**探索测试架构简化（三层 → 两层）**

- 废弃 `rodski-agent/explore` 中间层
- 新架构：Claude Code + Skill → `rodski explore-step` CLI
- 决策层上移到 AI Agent（Claude Code/Codex/AutoGPT）

### ✨ Added

**核心功能**
- `rodski explore-step` - 单步探索命令 CLI
- 会话管理模块（`rodski/core/explore/session.py`）
  - `ExploreSession`: 会话状态数据结构
  - `ExploreSessionStore`: 会话持久化（原子写入）
  - `BudgetGuard`: 预算控制（步数/时长/token/成本）+ 去重
- `ExploreExecutor` 增强：浏览器错误采集、证据增强

**Skill 文档**
- `rodski-skill--explore`: 完整的探索测试 skill（515 行）
  - 5 个阶段执行纪律
  - 数据唯一性处理指南
  - 框架无关设计（支持任何 Markdown skill Agent）
- 参考文档：charter-design.md、finding-classification.md、budget-tuning.md

**核心特性**
- ✅ 基于已通过用例建立基线
- ✅ 探索合理业务边界线下的异常
- ✅ 数据唯一性处理（避免重复主键误判）
- ✅ 框架无关设计
- ✅ 预算控制和去重机制

### 🔧 Changed

- CLI 注册：新增 `explore-step` 子命令
- 版本号：9.2.3 → 10.0.0 (MAJOR)

### 🗑️ Deprecated

- `rodski-agent/explore` - 标记为废弃
  - 原因：架构简化，决策层上移到 Claude Code
  - 短期保留代码，长期（v11.x）可能移除
  - 替代方案：使用 `rodski-skill--explore` + `rodski explore-step` CLI

### 📝 Documentation

- PRD: `.pb/requirements/v10-explore-testing-prd.md`
- 迭代总结: `.pb/iterations/iteration-v10.0.0/SUMMARY.md`
- Skill 文档: `.claude/skills/rodski-skill--explore/SKILL.md`

### 🧪 Tests

- 单元测试：16/16 passed（会话管理模块完整覆盖）
- 覆盖率：> 80%

### 🐛 Fixed

- CLI 导出问题：`rodski_cli/__init__.py` 添加 `explore` 导出

### 💔 Breaking Changes

**不兼容 v9 的变化**
- 废弃 `rodski-agent/explore` Python API
- 探索测试需要使用新的 `rodski explore-step` CLI
- 需要 Python >= 3.8

### 📦 Migration Guide

**从 v9 迁移到 v10**

```python
# v9 (已废弃)
from rodski_agent.explore.executor import ExploreAgent
agent = ExploreAgent(execute_command_fn=...)
session = agent.explore_loop()

# v10 (推荐)
# 方式 1: 在 Claude Code 中使用 /explore skill
# 方式 2: 直接调用 CLI
import subprocess
result = subprocess.run([
    "rodski", "explore-step",
    "--module", "path/to/module",
    "--session", "session_id",
    "--action", "navigate",
    "--data", "http://..."
], capture_output=True)
```

---

## [9.2.3] - 2026-08-13

### Fixed
- 探索测试集成问题修复
- 证据采集增强

---

## [9.0.0] - 2026-08-10

### Added
- 探索式测试完整实现（三层架构）
- ExploreExecutor: execute_command() API

---

## [8.4.0] - 2026-08-01

### Added
- roam 漫游测试（基于已通过用例的数据漫游）

---

[10.0.0]: https://github.com/your-org/rodski/compare/v9.2.3...v10.0.0
[9.2.3]: https://github.com/your-org/rodski/compare/v9.0.0...v9.2.3
[9.0.0]: https://github.com/your-org/rodski/compare/v8.4.0...v9.0.0
[8.4.0]: https://github.com/your-org/rodski/releases/tag/v8.4.0
