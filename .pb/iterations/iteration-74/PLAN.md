# iteration-74：数据表 CSV 格式与 data 命令（REQ-020，v11.16.0）

**分支**: feature/sspec019-csv-datatable（worktree `~/Projects/rodski-wt/sspec019-csv`，基于 origin/main d96d880 v11.15.1）
**需求**: `.pb/requirements/REQ-020-csv-datatable.md`
**上游**: rodski-solution SSPEC-019 C-1 / C-2（Confirmed）；目标版本建议 v11.16.0（MINOR；未打 tag、未发布 PyPI）
**默认决定（待 Owner 复核）**：
- 空单元格警告位置格式 `empty_cell: <表>.<DataID>.<字段>`；`data validate` 打印 `[WARN]`，退出码不变（0）
- `data convert --json` 在失败时输出 `{"module","from","to","tables":[],"diff":[...],"warnings":[...],"error"}`，`diff` 为差异清单；`from`/`to` 与成功同名字段
- `data format --json` 输出 `{"module","format"}`
- `rodski init --no-sqlite` 保留并仍输出废弃警告；新旧格式由 `--data-format` 选择（默认 csv，默认不再是 sqlite）
- CSV 字段名不得以 `_` 开头（含接口模型历史数据表的 `_method`/`_url` 等；C-1 原文如此，转 CSV 时如遇此类字段会被拒绝，需由数据作者改名或保留 sqlite；已记录为待决项）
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
- 完成后全量：`cd rodski && PYTHONPATH=<worktree> python3 -m pytest tests -q` → 3450 passed, 2 skipped, 1 xfailed（新增 `tests/unit/test_csv_data_tables.py` 56 例 + init 测试更新）；vscode：`node --test test/unit/*.test.js` 7 passed、`tsc --noEmit` 通过（主工作区 node_modules 临时链接）。
- 提交：e4d71cf（代码）、5dd093d（文档/skills/vscode/版本草稿）、387c480（计划流测试）；未推送、未打 tag、未发布 PyPI。
