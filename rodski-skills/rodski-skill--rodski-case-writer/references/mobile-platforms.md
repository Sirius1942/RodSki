# 移动端平台说明（Android / iOS / 鸿蒙）

仅当任务涉及手机 App 用例（`driver_type` 为 `android` / `ios` / `harmony` / `mobile`，或 `navigate app://...`）时读本文。
平台细节以目标 RodSki 版本的 guide §14 / §15 与 `rodski capabilities` 为准；本文只给写法速查和常见坑。

## 平台名与写法

| 平台 | driver_type / Mobile.Platform / location@platform / `--platform` | 启动应用 | 设备号（`Mobile.UDID` / `--udid`） |
|------|------|------|------|
| Android | `android` | `app://android/{包名}[/{Activity}]` | `adb devices` 序列号 |
| iOS | `ios` | `app://ios/{BundleId}` | 设备 / 模拟器 UDID |
| 鸿蒙 NEXT（RodSki ≥ 11.14.0） | `harmony` | `app://harmony/{bundleName}[/{abilityName}]` | `hdc list targets` 设备号（真机序列号或 `ip:port`） |

- **重启 / 清数据再启动**（RodSki ≥ 11.15.0）：用 `launch <移动端模型> <DataID>`，数据行写 `app_package`（iOS `bundle_id`、鸿蒙 `bundle_name`），可选 `app_activity` / `ability_name`、`restart`、`clear_data`（是/否，不用的填 `BLANK`）。`clear_data` 会清掉 App 全部本地数据（登录态等），只对被测 App 用；iOS 不支持 `clear_data`。11.15.0 之前移动端 `launch` 是空操作（步骤显示成功但什么都没做），旧版本只能用 `navigate app://...`。
- Android `app_activity` / `app://android/包名/Activity`：Activity 必须是**已导出**的入口（如启动页 `.ui.SplashActivity`），未导出的 `MainActivity` 会启动失败；不确定时只写包名。
- 平台名一律小写。`Mobile.Platform` 填了上表以外的值会直接报「不支持的平台」（11.14.0 起，不再退回 android）。
- 一套模型跨平台共用时写 `driver_type="mobile"`，运行期按 `Mobile.Platform` / `--platform` 解析；平台专用定位器加 `platform="android|ios|harmony"`。
- 用例里不要写死设备号，放 `globalvalue.xml` 的 `Mobile.UDID` 或由 `--udid` / 工厂下发。

## 鸿蒙（harmony）要点

- 环境：`pip install 'rodski[harmony]'`（hmdriver2）+ 本机 hdc（`PATH` 或 `HM_SDK_HOME`）。缺任一项时鸿蒙用例报错并给出安装提示，不是用例写错了。
- `Mobile.AppPackage` = bundleName，`Mobile.AppActivity` = abilityName（可空，空时启动主 Ability）。驱动不自动启动应用，用例第一步写 `navigate app://harmony/...`。
- 设备：只有一台在线时可不填设备号；多台在线必须指定，否则报错并列出在线设备号。
- 定位类型只用：`id`、`text`（完全匹配）、`desc` / `description`、`type` / `class`（控件类型，如 `Button`）、`xpath`，以及 `vision` / `ocr` / `vision_bbox`。`css`、`resource-id`、`accessibility_id`、`predicate`、`class_chain` 在鸿蒙下报「鸿蒙不支持的定位类型」。
- `desc` / `description` / `type` 只有鸿蒙驱动认识；跨平台模型里给它们加 `platform="harmony"`，避免 Android / iOS 误用。
- 按键（数据表 `key_press` 值）：`BACK` / `HOME` / `ENTER` / `DELETE` / `TAB` / `ESCAPE` / `MENU` / `SPACE` / `VOLUME_UP` / `VOLUME_DOWN`，或数字键码；没有 `SEARCH`。
- 不支持 `select`（下拉选择），改为点击展开再点击选项；鸿蒙用例不录像。
- 与 `gui_step` 混用：`gui_agent.platform=harmony`，`gui_agent.serial` 不填时继承 `Mobile.UDID`。

```xml
<model name="LoginScreen" type="ui" driver_type="mobile">
  <element name="loginBtn">
    <type>button</type>
    <location type="id" platform="android" priority="1">com.demo:id/login</location>
    <location type="text" platform="harmony" priority="2">登录</location>
    <location type="id" platform="ios" priority="3">login_button</location>
  </element>
</model>
```

```bash
rodski run case/ --platform harmony --udid <hdc 设备号>
```
