<!-- 自动生成 from rodski/docs/TEST_CASE_WRITING_GUIDE.md  请勿手工编辑 -->

## 14. 移动端自动化（Mobile）

### 14.1 平台标识

移动端模型使用 `driver_type="android"`、`driver_type="ios"` 或 `driver_type="harmony"`（鸿蒙，v11.14.0，见 [§14.7](#147-鸿蒙-harmonyos-nextv11140)）：

```xml
<model name="QQMusicSearch" type="ui" driver_type="android">
  <element name="searchInput" type="android">
    <type>input</type>
    <location type="id" priority="1">com.tencent.qqmusic:id/searchItem</location>
    <location type="vision" priority="2">搜索输入框</location>
  </element>
</model>
```

### 14.2 启动 App（navigate + app:// URI）

移动端通过 `navigate` + `app://` URI 启动应用：

```xml
<!-- Android -->
<test_step action="navigate" model="" data="app://android/com.example.app/com.example.app.MainActivity"/>

<!-- iOS -->
<test_step action="navigate" model="" data="app://ios/com.example.app"/>

<!-- 鸿蒙（v11.14.0） -->
<test_step action="navigate" model="" data="app://harmony/com.example.app/EntryAbility"/>
```

**URI 格式**：
- Android: `app://android/{包名}/{Activity名}`（Activity 可省略）
- iOS: `app://ios/{BundleId}`
- 鸿蒙: `app://harmony/{bundleName}/{abilityName}`（abilityName 可省略，省略时启动应用主 Ability）

也可通过 GlobalValue 引用：

```xml
<test_step action="navigate" model="" data="GlobalValue.Mobile.AppTarget"/>
```

#### 14.2.1 用 launch 启动 / 重启 / 清数据（v11.15.0）

需要**先重启 App** 或**先清空 App 数据**再启动，或者希望包名写在数据表里时，用 `launch` + 移动端模型：

```xml
<!-- model.xml：只用于启动的移动端模型，不需要元素 -->
<model name="SettingsApp" driver_type="android"/>
<model name="PrefsApp" driver_type="ios"/>
<model name="HmApp" driver_type="harmony"/>
```

| 数据表 | DataID | app_package | app_activity | restart | clear_data | 说明 |
|--------|--------|-------------|--------------|---------|------------|------|
| `SettingsApp` | `A001` | `com.android.settings` | `BLANK` | `否` | `否` | 只启动（已在运行则切到前台） |
| `SettingsApp` | `A002` | `com.android.settings` | `BLANK` | `是` | `否` | 先结束进程再启动（冷启动） |
| `SettingsApp` | `A003` | `com.example.app` | `.ui.SplashActivity` | `否` | `是` | 先清除应用数据再启动（回到首次安装状态） |

```xml
<test_step action="launch" model="SettingsApp" data="A002"/>
```

字段说明（同一张表所有行字段必须一致，不用的填 `BLANK`）：

| 平台（模型 `driver_type`） | 必填 | 可选 |
|------|------|------|
| `android` | `app_package` | `app_activity`：`.Name` = 相对包名；`com.x.ui.Name` = 完整类名原样使用；留空 = 按包名启动默认入口 |
| `ios` | `bundle_id` | — |
| `harmony` | `bundle_name` | `ability_name`（留空 = 主 Ability） |
| `mobile` | 按 `Mobile.Platform` 取上面对应平台的字段 | |

- `restart` / `clear_data` 可省略（= 否）。真值：`true` / `是` / `1` / `yes`；假值：`false` / `否` / `0` / `no` / 空 / `BLANK`；写其他值报参数错误。
- `clear_data` 会清掉该 App 的**全部本地数据**（登录态、缓存、设置），只对被测 App 使用；清数据本身会结束进程，同时写 `restart` 也只启动一次。
- **iOS 不支持 `clear_data`**（XCUITest 没有清数据接口），置为真直接报错；需要干净状态请在 GlobalValue 配 `fullReset` 或重装 App。
- 包名不存在、Activity 写错或未导出（`exported=false`）时步骤失败，错误里带 `am start` 的原文。不确定 Activity 时 `app_activity` 填 `BLANK`，只按包名启动。

### 14.3 Mobile GlobalValue 配置

```xml
<globalvalue>
  <group name="Mobile">
    <var name="Platform" value="android"/>
    <var name="AppiumServer" value="http://127.0.0.1:4723"/>
    <var name="DeviceName" value="设备序列号"/>
    <var name="AppPackage" value="com.example.app"/>
    <var name="AppActivity" value="com.example.app.MainActivity"/>
    <var name="AppTarget" value="app://android/com.example.app/com.example.app.MainActivity"/>
    <var name="NoReset" value="true"/>
  </group>
</globalvalue>
```

| Key | 说明 | 默认值 |
|-----|------|--------|
| `Platform` | 平台类型：`android` / `ios` / `harmony`；`driver_type="mobile"` 模型按它选平台，CLI `--platform` 可覆盖。未设置时回退到 `DefaultValue.Platform`；填了其他值直接报「不支持的平台」（v11.14.0 起不再退回 android） | `android` |
| `AppiumServer` | Appium 服务地址 | `http://localhost:4723` |
| `DeviceName` | 设备名称或序列号 | `Android` |
| `UDID` | 目标设备（透传 `appium:udid`）；多设备并发时必填，否则 Appium 会选第一台设备；CLI `--udid` 可覆盖。鸿蒙下是 `hdc list targets` 的设备号 | — |
| `AppPackage` | Android 包名；鸿蒙为 bundleName | — |
| `AppActivity` | Android 启动 Activity；鸿蒙为 abilityName（可空） | — |
| `BundleId` | iOS Bundle ID | — |
| `AppTarget` | app:// URI（供 navigate 引用，框架本身不读取） | — |
| `NoReset` | 是否保留应用状态（`true`/`false`） | `false` |

> 多设备调度（自动转 queue）解析平台时目前只读 `Mobile.Platform`，不回退 `DefaultValue.Platform`（当前行为，可能调整）；使用多设备时请在 `Mobile` 组显式写 `Platform`。

> 步骤固定等待统一由 `DefaultValue.WaitTime`（毫秒）控制，`Mobile` 组中不再写 `WaitTime`，见 [§6.4](#64-waittime-与执行策略配置v1160)。

### 14.4 视觉定位降级策略（v7.0.1）

移动端 `vision` / `ocr` 定位器采用两级降级策略：

1. **Accessibility Tree 匹配**（快速路径）：解析 View Hierarchy，按文本/content-desc 精确匹配
2. **OmniParser 视觉模式**（降级路径）：截图后调用 OmniParser + LLM 语义匹配

```
vision 定位请求
  → 尝试 Accessibility Tree 文本匹配（毫秒级）
  → 匹配失败 → 截图 + OmniParser + LLM（秒级）
  → 均失败 → ElementNotFoundError
```

**推荐实践**：移动端模型优先使用 `id`/`text` 传统定位器（priority=1），`vision` 作为降级兜底（priority=2）。

### 14.5 完整示例

**globalvalue.xml**：
```xml
<globalvalue>
  <group name="Mobile">
    <var name="Platform" value="android"/>
    <var name="AppiumServer" value="http://127.0.0.1:4723"/>
    <var name="DeviceName" value="AKRSUT1618000209"/>
    <var name="AppPackage" value="com.tencent.qqmusic"/>
    <var name="AppActivity" value="com.tencent.qqmusic.activity.AppStarterActivity"/>
    <var name="AppTarget" value="app://android/com.tencent.qqmusic/com.tencent.qqmusic.activity.AppStarterActivity"/>
    <var name="NoReset" value="true"/>
  </group>
</globalvalue>
```

**model.xml**：
```xml
<models>
  <model name="QQMusicSearch" type="ui" driver_type="android">
    <element name="searchInput" type="android">
      <type>input</type>
      <location type="id" priority="1">com.tencent.qqmusic:id/searchItem</location>
      <location type="vision" priority="2">搜索输入框</location>
    </element>
    <element name="searchBtn" type="android">
      <type>button</type>
      <location type="text" priority="1">搜索</location>
      <location type="vision" priority="2">搜索按钮</location>
    </element>
  </model>
</models>
```

**case.xml**：
```xml
<cases tags="mobile,android">
  <case execute="是" id="QQ001" title="QQ音乐搜索" component_type="界面" priority="P0">
    <pre_process>
      <test_step action="navigate" model="" data="GlobalValue.Mobile.AppTarget"/>
      <test_step action="wait" model="" data="5"/>
    </pre_process>
    <test_case>
      <test_step action="type" model="QQMusicSearch" data="S001"/>
      <test_step action="wait" model="" data="3"/>
    </test_case>
    <post_process>
      <test_step action="close" model="" data=""/>
    </post_process>
  </case>
</cases>
```

### 14.6 约束

- ✅ 移动端 UI 操作统一使用 `type` 关键字（与 PC Web 一致）
- ✅ `close` 同时关闭移动端驱动并释放 Appium session
- ✅ 视觉定位器（vision/ocr/vision_bbox）在移动端完全支持
- ❌ 移动端不支持 `evaluate`（无 JavaScript 执行环境）
- ❌ 不新增 `swipe`、`long_press` 等独立关键字，通过数据表动作值或 `run` 脚本实现

### 14.7 鸿蒙 HarmonyOS NEXT（v11.14.0）

rodski 通过 [hmdriver2](https://github.com/codematrixer/hmdriver2)（MIT）驱动鸿蒙 NEXT 手机，写法与 Android 用例一致：同样的 17 个关键字、同样的模型 / 数据 / 用例结构，只是平台名换成 `harmony`。

**环境准备**：

1. `pip install 'rodski[harmony]'`（安装 `hmdriver2==1.4.4`）；没装时只有鸿蒙用例报错并提示安装命令，其他平台不受影响。
2. 安装 DevEco Studio 或 HarmonyOS command-line-tools，把 `hdc` 加入 `PATH`，或设置环境变量 `HM_SDK_HOME` 指向 SDK 根目录（rodski 会在其下的 `toolchains` 目录里找 `hdc`）。
3. 手机打开开发者模式与 USB 调试，`hdc list targets` 能看到设备号。

**平台名**：模型 `driver_type="harmony"`（或 `driver_type="mobile"` + `Mobile.Platform=harmony`）、定位器 `platform="harmony"`、`app://harmony/...`、CLI `--platform harmony`、`gui_agent.platform=harmony` 都用小写 `harmony`。

**设备号**：`hdc list targets` 输出的连接键（真机为序列号，模拟器 / 网络连接为 `ip:port`）。来源优先级：CLI `--udid` > 工厂下发 > `Mobile.UDID`。

- 只有一台在线：不填也会自动用它；
- 多台在线却没指定，或指定的设备不在线：报错并列出在线设备号（不会自动换设备）。

**应用**：`Mobile.AppPackage` 填 bundleName，`Mobile.AppActivity` 填 abilityName（可空）；驱动创建时不自动启动应用，用 `navigate app://harmony/<bundleName>[/<abilityName>]` 启动。应用未安装时报错写明 bundleName 与设备号。

**定位类型**：

| type | 含义 | 示例 |
|------|------|------|
| `id` | 控件 id | `<location type="id" platform="harmony">login_btn</location>` |
| `text` | 文本完全匹配 | `<location type="text" platform="harmony">登录</location>` |
| `desc` / `description` | 控件描述 | `<location type="desc" platform="harmony">提交按钮</location>` |
| `type` / `class` | 控件类型 | `<location type="type" platform="harmony">Button</location>` |
| `xpath` | 控件树 xpath | `<location type="xpath" platform="harmony">//Button[@text='登录']</location>` |
| `vision` / `ocr` / `vision_bbox` | 视觉定位（截图） | 与其他平台相同 |

其他类型（`css`、`resource-id`、`accessibility_id` 等）报「鸿蒙不支持的定位类型」。`desc` / `description` / `type` 目前只有鸿蒙驱动支持，跨平台模型里请给它们加 `platform="harmony"`。

**按键**：`BACK` / `HOME` / `ENTER` / `DELETE` / `TAB` / `ESCAPE` / `MENU` / `SPACE` / `VOLUME_UP` / `VOLUME_DOWN` 映射为鸿蒙键码（没有 `SEARCH`）；也可以直接写数字键码。

**输入**：`type` 输入框时先点击聚焦再清空、输入（中文输入需要焦点）。

**与 gui_step 混用**：`gui_agent.platform=harmony` 时 gui_step 走鸿蒙设备（需 `rodski[gui-agent]`，rodski-gui-agent ≥ 0.4.0.0）；`gui_agent.serial` 未填时继承上面的设备号。gui_step 之后第一次用到鸿蒙驱动时，rodski 会先检查连接，失效则自动重连一次。

**暂不支持**：`select`（下拉选择，请改为点击选项）、驱动级用例录屏（`--record-mode auto` 下鸿蒙用例不录像）。

```xml
<!-- model.xml -->
<model name="LoginScreen" type="ui" driver_type="harmony">
  <element name="username">
    <type>input</type>
    <location type="id" priority="1">username_input</location>
    <location type="text" priority="2">请输入用户名</location>
  </element>
  <element name="loginBtn">
    <type>button</type>
    <location type="text">登录</location>
  </element>
</model>
```

```bash
rodski run case/ --platform harmony --udid 23E0223B0F000000
```

---
