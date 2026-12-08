# iteration-72：移动端 launch、报错可读性、密文与脱敏（v11.15.0）

**分支**: fix/case-center-issues-1-3（worktree `~/Projects/rodski-wt/cc-issues`，基于 v11.14.0 edf75c4）
**来源**: GitLab a02267/rodski issue #1 #2 #3；rodski-solution SREQ-012 / SSPEC-012（C-1～C-3、CLI、lint R-4）
**状态**: 已发布 v11.15.0（2026-12-08，Owner 授权）：`--no-ff` 合入 main、tag v11.15.0、PyPI 发布

## 核心约束对照

- 17 个关键字、`result.xsd` 不变；`launch` 只补移动端实现，Web / 桌面行为不变。
- 密文只认整值 `ENC:v1:` 前缀；解密只发生在使用处；错误信息不含密文与明文（CORE §4.8）。
- 新增错误码 SKI103 已同时登记 CORE 附录 B 与 `ERROR_CODE_MAP`。

## 任务

| # | 任务 | 测试 |
|---|---|---|
| T1 | 移动端 launch（Appium Android / iOS、鸿蒙）：restart / clear_data，失败报错 | test_mobile_launch.py；真机 AKRSUT1618000209 |
| T2 | XSD 报错首行定位 + 中文原因（#2） | test_error_messages_v1115.py |
| T3 | data.sqlite 表列不一致、type 缺列报错带模型 / 元素 / 列名与建议（#3） | test_error_messages_v1115.py |
| T4 | `core/secret_store.py`：ENC:v1: / 密钥来源 / MultiFernet / 使用时解密 / 按值脱敏 | test_secret_store.py |
| T5 | 输出脱敏：日志、result.xml、execution_summary.json、HTML 报告、run JSON / --output、并行 worker | test_secret_store.py；本机端到端 |
| T6 | `rodski secret gen-key / encrypt / check`；lint R-4；pitfalls `plaintext_password` | test_secret_store.py |
| T7 | 文档：CORE §1.3 / §4.8 / §7.4 / 附录 B，指南 §6.6 / §14.2.1，skills 同步；依赖 cryptography>=41 | test_v116_authoring_tools（pitfalls 同步） |

## 验收

- 全量单测：3379 passed、3 skipped、1 xfailed。
- 合入 main 后 `python3 rodski/selftest.py`：3380 passed、2 skipped、1 xfailed（2026-12-08）。
- 工厂 beta：测试工厂 1.0.11.1 用本机 11.15.0 wheel 验证通过（流水线 27236）。
- 发布门禁 `rodski-agent/tests/release/`：5 passed、2 failed（`test_no_internal_urls_in_tracked_files`、`test_gitignore_completeness`），均为历史遗留、非本版本引入，Owner 2026-12-08 接受，照常发布。
- 真机与本机端到端结论见 CHANGELOG [11.15.0]「验证」。
- rodski-system-test 验收用例未补（待 Owner 决定是否随发布补充）。
