# iteration-71：鸿蒙 HarmonyOS NEXT 适配（REQ-019，v11.14.0）

**分支**: feature/sreq010-harmony（worktree `~/Projects/rodski-wt/sreq010`，基于 origin/main ccd07b2）
**需求**: `.pb/requirements/REQ-019-harmonyos-driver.md`
**设计**: `.pb/specs/v11.14.0-harmony-design.md`
**上游**: rodski-solution SREQ-010 / SSPEC-010（C-1～C-7）

## 核心约束对照

- 17 个关键字、`result.xsd`、Android / iOS 驱动行为不变；`model.xsd` 只加枚举值。
- hmdriver2 懒导入，其他平台不受影响。
- 验收用例写在 rodski-system-test；本仓库只有单元 / 集成测试（mock）。

## 任务

| # | 任务 | 测试 |
|---|---|---|
| T1 | `core/harmony_device.py`（hdc 查找、设备枚举、C-2 选择） | test_harmony_driver.py（device 部分） |
| T2 | `drivers/harmony_driver.py`（定位映射、动作、按键、应用、截图、C-7） | test_harmony_driver.py |
| T3 | driver_factory / keyword_engine / model_parser / model.xsd / ski_run 登记 harmony；未知平台报错；navigate app://harmony/ | 同上 |
| T4 | capability / device_scheduler（hdc 发现）/ CLI `--platform` | 同上 |
| T5 | gui_agent_bridge / GuiAgentDriver 设备号透传；ski_executor gui_step 后标记重连、录像跳过 | 同上 |
| T6 | pyproject extra `harmony`；gui-agent extra 放宽到 `<0.5` | test_gui_agent_backend.py |
| T7 | 文档：GUIDE §14.7、CORE、SKILL_REFERENCE、API_REFERENCE 版本、case-writer `references/mobile-platforms.md`、test-guide 切片同步；CHANGELOG；版本 11.14.0 | — |
| T8 | 全量 pytest | — |

## 结果

- 测试：`cd rodski && PYTHONPATH=<worktree> python3 -m pytest tests -q -p no:cacheprovider -n 8` → 3293 passed, 2 skipped, 1 xfailed, 0 failed（11.13.0 基线 3252 passed；新增 41 个）。
- hmdriver2 API 名称与签名已对照 1.4.4 源码核对；**未在鸿蒙真机或模拟器上运行**（本机无设备、无 hdc）。
- 开发中发现并修复：裸 xpath 含 `=`（如 `//Button[@text='OK']`）被当成 `类型=值` 切分。
- 本地提交，未推送、未打 tag、未合 main。
