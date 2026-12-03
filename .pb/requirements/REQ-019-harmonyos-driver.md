# REQ-019: 鸿蒙 HarmonyOS NEXT 手机适配（HarmonyDriver、平台名 harmony、gui-agent 设备号透传）

**状态**: 开发中（iteration-71）
**创建日期**: 2026-12-03
**优先级**: High
**目标版本**: v11.14.0（MINOR：新增平台；未使用 harmony 时行为与 11.13.0 一致，唯一的行为变化是「不认识的平台名报错」）
**分支**: feature/sreq010-harmony
**上游**: rodski-solution SREQ-010（Owner 2026-12-03 确认）/ SSPEC-010（C-1～C-7）；rodski-gui-agent 0.4.0.0（`open_io("harmony", serial=...)`、`run_task(..., serial=...)`）

## 1. 背景

rodski 已支持 Android / iOS（Appium）。鸿蒙 NEXT 不再兼容 Android 应用，Appium 也不支持，需要新驱动。底层选 hmdriver2==1.4.4（MIT，依赖 lxml），经 hdc 与设备上的 uitest 通信。关键字驱动用例与 gui_step（gui-agent）两条路径都要能跑在鸿蒙手机上。

## 2. 范围

| 编号 | 内容 | 契约 |
|---|---|---|
| F1 | 平台名 `harmony`：`model.xsd` DriverType 与 `location@platform`、`Mobile.Platform`、`app://harmony/`、CLI `--platform`（run / queue / plan compile / roam）、`gui_agent.platform`、执行能力；不认识的平台报「不支持的平台」，不再退回 android | C-1 |
| F2 | 设备号 = hdc 连接键；来源 `--udid` > 工厂下发 > `Mobile.UDID`；一台在线自动用；多台未指定 / 指定不在线报错并列出在线设备号；`rodski queue` 用 `hdc list targets` 发现设备 | C-2 |
| F3 | 定位类型 id / text / desc\|description / type\|class / xpath + 视觉定位；其他类型报「鸿蒙不支持的定位类型」；`model.xsd` 新增 desc / description / type | C-3 |
| F4 | `navigate app://harmony/<bundleName>[/<abilityName>]`；AppPackage = bundleName，AppActivity = abilityName（可空）；未安装报错写明 bundleName 与设备号 | C-4 |
| F5 | gui_agent_bridge / GuiAgentDriver 支持 `harmony`，`gui_agent.serial` 未填时继承设备号，透传给 SDK | C-2、C-5 |
| F6 | gui_step 之后第一次取鸿蒙驱动时探活，失效自动重连一次 | C-7 |
| F7 | 可选依赖 `rodski[harmony]` = `hmdriver2==1.4.4`，懒导入；缺依赖 / 缺 hdc 时只有鸿蒙用例报错并给安装提示 | SSPEC §2.2 |
| F8 | BACK / HOME 等键名映射为鸿蒙键码 | — |
| F9 | 文档：GUIDE §14.7、CORE、SKILL_REFERENCE、case-writer 平台说明；CHANGELOG；版本 11.14.0 | — |

## 3. 不做

- 17 个关键字、`result.xsd`、Android / iOS 驱动行为不改。
- 工厂侧能力登记（C-6）由 rodski-factory 负责。
- 鸿蒙驱动级录屏（hmdriver2 录屏依赖 opencv）、`select` 下拉。

## 4. 验收

- 单测全部用 mock（本机无鸿蒙设备、无 hdc）：`tests/unit/test_harmony_driver.py`；全量 pytest 不退化。
- 真机验收在 rodski-system-test 执行，清单见 `.pb/iterations/iteration-71/acceptance_tests.md`。**本次开发未经真机验证。**
