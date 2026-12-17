# REQ-020: 数据表 CSV 格式与 data 命令（SSPEC-019 C-1 / C-2）

**状态**: 开发中（iteration-74，分支 `feature/sspec019-csv-datatable`；Owner 12-17 在本会话授权按 SSPEC-019 开发）
**创建日期**: 2026-12-17
**优先级**: High
**目标版本**: v11.16.0（MINOR：新增数据表格式与 CLI 子命令；旧 `data.sqlite` 模块行为不变，17 个关键字 / XSD 不变）
**上游**: rodski-solution SSPEC-019《Git 作为用例真源》（Confirmed，Owner 12-17 逐条确认）；本文引用契约 C-1、C-2 原文
**关联**: CORE §2.1 / §2.4.1 / §7.3 / §7.8.3 / §11.1；GUIDE §5；`rodski-skills/rodski-test-guide/reference/05_data_tables.md`、`10_test_plan.md` §10.10、`02_directory.md`

## 1. 背景

用例真源迁到 Git 后，数据表需要以文本形式进仓库、可 diff / 可评审，同时保留现有 `data.sqlite` 模块继续执行。SSPEC-019 C-1 规定 CSV 数据表格式与“按模块不混用”，C-2 规定 `rodski data` 命令（转换、格式识别、所有数据子命令支持 CSV、`init` 默认 CSV）。

## 2. 范围（摘要，原文以 SSPEC-019 C-1 / C-2 为准）

| 编号 | 内容 | 契约 |
|---|---|---|
| F1 | 读取 CSV 数据表：`data/_tables.csv`（表头 `table_name,table_kind,model_name,row_mode,remark`，与 `rs_datatable` 同义）+ 每表 `data/<表名>.csv`（首列 `DataID`，可选第二列 `_remark`，其余列字段，表头顺序即字段顺序）；UTF-8、LF、RFC 4180，读兼容 BOM、写不带 BOM；空单元格=空字符串（validate 警告 `empty_cell`）；驱动表行顺序=文件顺序，`model_name` 写 `文件::用例ID`；命名规则 / BLANK·NULL·NONE / Return 引用 / JSON 操作符 / 加密值语义不变；两种格式加载后运行时行为完全一致 | C-1 |
| F2 | 不混用：同一模块 `_tables.csv` 与 `data.sqlite` 同时存在 → 错误码 `data_format_mixed`，提示删除其中一份；同一项目不同模块可各用各的格式 | C-1 |
| F3 | `rodski data convert <module> --to csv\|sqlite [--check] [--keep-source] [--json]`：往返无损；默认成功后删除原格式；`--check` 只往返校验不写文件；退出码 0/1/2；`--json` 输出 `{"module","from","to","tables":[{"name","kind","rows","fields"}],"diff":[...],"warnings":[...]}` | C-2 |
| F4 | `rodski data format <module> [--json]`：输出 `csv` / `sqlite` / `none` / `mixed` | C-2 |
| F5 | 现有 `data` 子命令全部支持 CSV：`list` / `schema` / `show` / `query` / `dump` / `validate` / `add-field` / `set` / `add-row` / `create-driver` / `delete-row`；CSV 写操作改写对应文件、保持行顺序、未改行原文不变（diff 最小） | C-2 |
| F6 | `rodski init` 默认生成 CSV（`data/_tables.csv`）；`--data-format sqlite` 可选旧格式 | C-2 |
| F7 | 其他直接读 `data.sqlite` 的位置（`data_driven`、`secret_store`、`compliance_check`、`case lint`、`model lint`、`load/context`、`business_debug`、`business_model`、`ski_executor`、`LoadCompiler`）经统一数据源抽象支持 CSV | C-1 |
| F8 | CSV 额外校验（validate）：`_tables.csv` 与文件一一对应、DataID 不重复、每行列数与表头一致、表头无重复列、编码合法；系统列只有 `DataID` 和 `_remark`（Owner 2026-12-17 决定：其他下划线开头字段照常允许） | C-1 |
| F9 | skills / 文档：`rodski-skills/rodski-test-guide/reference/05_data_tables.md`（由 GUIDE 切片生成）、`10_test_plan.md` §10.10、`02_directory.md`、`rodski/docs/CORE_DESIGN_CONSTRAINTS.md` 等同步；rodski-vscode 插件对 CSV 模块给出明确提示；CHANGELOG | C-1 / C-2 |

## 3. 不做

- 任何 Git 操作（执行器侧不做 Git）；用例中心 / 工厂 / vscode 的完整 CSV 编辑（后续项）
- 修改 17 个关键字、`case.xsd` / `model.xsd` / `result.xsd`；改变命名规则、`BLANK/NULL/NONE`、Return 引用语义
- 旧 `data.xml` / `data_verify.xml` 继续视为废弃并报错

## 4. 验收

- 单元测试：`rodski/tests/unit/test_csv_data_tables.py`（读取、校验、不混用、convert、format、data 子命令、其他读取点），更新 `test_init_cli.py` / `test_plan_and_init.py` 为新默认；全量 pytest 不退化。
- 真实验收用例由 `rodski-system-test` 负责（本仓库只做单元 / 集成测试）。
