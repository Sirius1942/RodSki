# iteration-74：数据表 CSV 格式与 data 命令（REQ-020，v11.16.0）

**分支**: feature/sspec019-csv-datatable（worktree `~/Projects/rodski-wt/sspec019-csv`，基于 origin/main d96d880 v11.15.1）
**需求**: `.pb/requirements/REQ-020-csv-datatable.md`
**上游**: rodski-solution SSPEC-019 C-1 / C-2（Confirmed）；目标版本建议 v11.16.0（MINOR；未打 tag、未发布 PyPI）
**默认决定（待 Owner 复核）**：
- 空单元格警告位置格式 `empty_cell: <表>.<DataID>.<字段>`；`data validate` 打印 `[WARN]`，退出码不变（0）
- `data convert --json` 在失败时输出 `{"module","from","to","tables":[],"diff":[...],"warnings":[...],"error"}`，`diff` 为差异清单；`from`/`to` 与成功同名字段
- `data format --json` 输出 `{"module","format"}`
- `rodski init --no-sqlite` 保留并仍输出废弃警告；新旧格式由 `--data-format` 选择（默认 csv，默认不再是 sqlite）
- ~~CSV 字段名不得以 `_` 开头~~ → **Owner 2026-12-17 已决定**：CSV 系统列只保留 `DataID` 与 `_remark` 两个，其他下划线开头的字段（`_method`、`_url`、`_header_*` 等）照常允许；接口模型 demo 可转 CSV 并往返一致（已补单测）。另：历史 sqlite 的 `row_mode` 旧值（如 `single`）转换时无损保留
- rodski-vscode 对 CSV 模块仅做检测提示（完整 CSV 支持记后续项）
- 版本号采用 11.16.0

## 任务

| # | 任务 | 测试 |
|---|---|---|
| T1 | `core/csv_data_source.py`：CSV 读取 / 结构校验 / 原始记录读写 | test_csv_data_tables.py |
| T2 | `core/data_format.py`：格式识别、混用报错（SKI209 `data_format_mixed`）、数据源工厂、指纹 | 同上 |
| T3 | `DataTableParser` / `data_driven.load_catalog` / `secret_store` / `compliance_check` / `business_model` / `business_debug` / `load.context` / `case lint` / `model lint` / `LoadCompiler` 支持 CSV | 同上 + 既有单测 |
| T4 | `core/data_store.py` + `rodski_cli/data.py`：全部 data 子命令双格式，新增 `format` / `convert`，CSV 写操作 diff 最小 | 同上 |
| T5 | `rodski_cli/init.py` 默认 CSV、`--data-format sqlite`；`rodski_cli/run.py` dry-run / run 前置 `data_format_mixed` | test_init_cli.py、test_plan_and_init.py、test_csv_data_tables.py |
| T6 | 文档：GUIDE、CORE、DATA_FILE_ORGANIZATION、AGENT_INTEGRATION、SKILL_REFERENCE、ARCHITECTURE、API_REFERENCE、skills 切片（sync_test_guide.sh）、skills 脚本、vscode 提示；CHANGELOG / 版本号 11.16.0 | — |

## 结果（开发中）

- 基线（worktree 内，PYTHONPATH 指向 worktree 根）：`cd rodski && PYTHONPATH=<worktree> python3 -m pytest tests -q` → 3390 passed, 2 skipped, 1 xfailed。
- 完成后全量：见第二轮（Owner 放宽下划线字段后）最新记录。
- 提交：e4d71cf（代码）、5dd093d（文档/skills/vscode/版本草稿）、387c480（计划流测试）；Owner 放宽下划线字段后的修改见后续提交；未推送、未打 tag、未发布 PyPI。
