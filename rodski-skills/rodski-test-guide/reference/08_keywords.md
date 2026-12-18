<!-- 自动生成 from rodski/docs/TEST_CASE_WRITING_GUIDE.md  请勿手工编辑 -->

## 8. 关键字手册

### 8.1 UI 操作关键字

| 关键字 | 说明 | model 属性 | data 属性 |
|--------|------|-----------|-----------|
| **navigate** | 导航到 URL（无浏览器时自动创建）；移动端支持 `app://android/包名/Activity`、`app://ios/BundleId` 和 `app://harmony/bundleName/abilityName` 格式启动 App | — | URL / GlobalValue 引用 / app:// URI |
| **close** | 关闭浏览器及移动端驱动（同时释放 android/ios 驱动缓存） | — | — |
| **type** | UI 批量输入（PC 端 / 移动端统一） | 模型名 | DataID |
| **verify** | 批量验证（UI / 接口通用）；UI 模型自动重试到期望值（v11.6.0，[§5.7](#57-verify-期望值操作符原生断言与自动重试v1160)） | 模型名 | DataID（自动查 `模型名_verify` 表） |
| **wait** | 等待指定秒数（固定等待，仅用于演示 / 确需固定时长；等异步结果请直接 `verify`） | — | 秒数（如 `3`） |
| **clear** | 清空输入框 | — | CSS 选择器 |
| **get** | 三模式取值：model+DataID → 模型元素文本（推荐）；CSS 选择器 → UI 元素文本（低级补充）；变量名 → 命名变量读取 | 模型名（可选） | DataID 或 CSS 选择器 或 变量名 |
| **screenshot** | 手动截图 | — | 文件路径 |
| **upload_file** | 上传文件 | — | 文件路径 |
| **launch** | 启动桌面应用（Desktop 模型）或移动端 App（可先重启 / 清数据，v11.15.0，见 [§14.2.1](#1421-用-launch-启动--重启--清数据v11150)）；Web 模型或 model 为空时只接受 http(s) URL，等同 navigate，见 [§13.2](#132-launch-关键字) | Desktop / 移动端模型名或空 | DataID（桌面数据行含 `app_path` / `app_name`；移动端含 `app_package` / `bundle_id` / `bundle_name`，可选 `restart` / `clear_data`）或 http(s) URL |
| **assert** | 图片 / 视频视觉断言，相似度低于阈值时步骤失败（v11.8.17 起） | — | `assert[type=image,reference=...,threshold=0.8]` |

> **UI 元素取值推荐方式**：优先使用 `get ModelName DataID`（模型模式）或 `verify` + model + 数据表。`get #selector` 直接获取 UI 元素文本属于低级补充手段，不推荐在常规业务用例主链路中使用。

**assert 视觉断言参数**（写在 `data` 中，`assert[...]` 包装可省略，逗号分隔 `key=value`）：

| 参数 | 适用 | 说明 |
|------|------|------|
| `type` | 全部 | `image`（默认）/ `video` |
| `reference` | 全部 | 预期图片路径，**必填**；相对路径按 `<模块>/images/assert/` 解析 |
| `threshold` | 全部 | 相似度阈值，默认 `0.8` |
| `scope` | 全部 | `full`（全屏，默认）/ `element`（配合 `element_bbox=x,y,w,h`） |
| `wait` | 全部 | 轮询等待**秒数**，默认 `0`（立即断言） |
| `video_source` | video | `recording`（本用例录像，默认）或视频文件路径 |
| `position` | video | 关键帧位置 `start` / `middle` / `end` / `any`（默认） |
| `time_range` | video | 设计为时间范围 `start,end`（秒）；当前参数解析会在逗号处截断，写了也不生效（已知问题） |

```xml
<test_step action="assert" model="" data="assert[type=image,reference=login_ok.png,threshold=0.85]"/>
```

- 图片断言失败时，当前截图保存到 `<模块>/images/assert/failures/`；返回值含 `matched`、`similarity`。
- 需要 OpenCV 与 numpy（`pip install opencv-python numpy`），rodski 默认依赖不包含它们。
- `assert` 不做值比较：文本、字段、接口响应、DB 结果的断言一律用 `verify`。

> `click`、`select`、`hover`、`scroll`、`double_click`、`right_click`、`key_press`、`drag` 等 UI 原子动作不作为独立关键字使用，而是写在**数据表的 field 值**中，由 `type` 批量模式自动识别执行。详见 [5.4 批量输入时的特殊值](#54-批量输入时的特殊值)。

> **type 统一 UI 测试**：无论 PC Web、移动端（Android/iOS），所有 UI 输入操作都使用 `type`，不区分平台。

### 8.2 type / send / verify — 核心关键字详解

框架有三个核心批量关键字，分工明确：

| | type（UI） | send（接口） | verify（通用验证） |
|--|-----------|-------------|-------------------|
| 作用 | 数据 → 写入 UI 界面 | 数据 → 发送 HTTP 请求 | 界面/响应 → 读取并比较 |
| 适用场景 | PC Web / 移动端 | REST API 接口 | UI 验证 + 接口验证 |
| model 属性 | UI 模型名（必填） | 接口模型名（必填） | 模型名（必填） |
| data 属性 | DataID | DataID | DataID |
| 逻辑表 | `{模型名}` | `{模型名}` | `{模型名}_verify` |
| 匹配规则 | 元素 name = field name | 元素 name = field name | 元素 name = field name |

> **数据表命名规则**：模型名 = 逻辑表名（强制一致）。Case 的 `data` 属性只写 `DataID`，不写表名前缀。逻辑表来自 CSV 或 `data.sqlite`。

#### 接口测试：send + verify

接口测试不再使用独立 HTTP 关键字，而是通过 **send / verify** 批量模式完成：

1. **接口模型**：在 model.xml 中定义接口元素，包含 `_method`（请求方式）、`_url`（请求地址）、`_header_*`（请求头）以及接口字段
2. **send 发送请求**：`send LoginAPI D001` → 从 `LoginAPI` 模型获取请求方式和 URL，从逻辑表 `LoginAPI` 取值（来源为 CSV 或 `data.sqlite`），发送 HTTP 请求
3. **verify 验证响应**：`verify LoginAPI V001` → 从逻辑表 `LoginAPI_verify` 取期望值（来源为 CSV 或 `data.sqlite`），与 send 的响应比较

**接口模型元素命名约定**：

| 元素名 | 作用 | 说明 |
|--------|------|------|
| `_method` | HTTP 请求方式 | 值为 GET / POST / PUT / DELETE，在模型中定义默认值 |
| `_url` | 请求地址 | 绝对 URL 或相对路径 |
| `_header_*` | 请求头 | 如 `_header_Authorization`、`_header_Content-Type` |
| 其他 | 请求体字段 | POST/PUT → JSON body；GET/DELETE → 查询参数 |

**接口模型示例**：

```xml
<model name="LoginAPI" servicename="">
    <element name="_method" type="interface">
        <location type="static">POST</location>
    </element>
    <element name="_url" type="interface">
        <location type="static">http://api.example.com/login</location>
    </element>
    <element name="username" type="interface">
        <location type="field">username</location>
    </element>
    <element name="password" type="interface">
        <location type="field">password</location>
    </element>
</model>
```

**数据表（CSV 或 `data.sqlite` 中的 `LoginAPI` 表）**：

```xml
<datatable name="LoginAPI">
  <row id="D001" remark="管理员登录">
    <field name="username">admin</field>
    <field name="password">admin123</field>
  </row>
</datatable>
```

**验证数据表（CSV 或 `data.sqlite` 中的 `LoginAPI_verify` 表）**：

```xml
<datatable name="LoginAPI_verify">
  <row id="V001" remark="验证管理员登录">
    <field name="status">200</field>
    <field name="username">admin</field>
  </row>
</datatable>
```

> `status` 字段：期望的 HTTP 状态码。其他字段：期望的响应字段值（JSON 对象响应的字段平铺到顶层）。
> 响应体自带同名 `status` 字段时，`status` 仍是 HTTP 状态码，响应体字段用 `${Return[-1].body.status}` 读取（v11.8.12）。

**Case XML 写法**：

```xml
<test_case>
  <test_step action="send" model="LoginAPI" data="D001"/>
  <test_step action="verify" model="LoginAPI" data="V001"/>
</test_case>
```

### 8.3 接口测试关键字

| 关键字 | 说明 | model 属性 | data 属性 |
|--------|------|-----------|-----------|
| **send** | 发送接口请求（模型 + 数据） | 接口模型名 | DataID |

> send 是接口测试的核心关键字，与 UI 的 type 对称。响应自动保存为步骤返回值（含 `status` 和响应体字段），可通过 `verify` 验证。

### 8.4 数据库关键字

| 关键字 | 说明 | model 属性 | data 属性 |
|--------|------|-----------|-----------|
| **DB** | 执行 SQL | 数据库模型名 | DataID |

DB 用例格式：

```xml
<test_case>
  <test_step action="DB" model="QuerySQL" data="Q001"/>
</test_case>
```

- **model 属性**：填写 `type="database"` 的模型名（如 `QuerySQL`）
- **data 属性**：填写该模型对应逻辑表中的 DataID（如 `Q001`）
- 数据行可通过 `query` 字段引用模型内定义的 query，也可以通过 `sql` 字段直接提供 SQL
- 数据源为 CSV 或 `data.sqlite`

### 8.5 高级关键字

| 关键字 | 说明 | model 属性 | data 属性 |
|--------|------|-----------|-----------|
| **set** | 设置变量 | — | — |
| **run** | 沙箱执行 Python 代码 | 工程名（fun/ 下的子目录） | 代码文件路径 |

### 8.6 run — 沙箱代码执行

`run` 在独立子进程中执行 Python 脚本，脚本的 **stdout 输出**自动保存为步骤返回值。

#### 目录结构

代码文件以"工程"形式组织，存放在与 `case/` 同级的 `fun/` 目录下：

```
{测试模块}/
├── case/
├── model/
├── data/
├── result/
└── fun/                   ← 代码工程根目录
    ├── data_gen/          ← 工程名（model 属性填写）
    │   ├── gen_phone.py   ← data 属性填写
    │   └── utils.py
    └── crypto/
        └── encrypt.py
```

#### Case XML 写法

```xml
<test_step action="run" model="data_gen" data="gen_phone.py"/>
```

> **v6.7.6 起，`run` 支持带或不带 `fun/` 前缀的路径写法，两者等价：**
> - `data="fun/desktop/key_combo.py Ctrl+A"`
> - `data="desktop/key_combo.py Ctrl+A"`

#### 脚本编写规范

脚本通过 `print()` 输出返回值。框架会自动尝试 JSON 解析。

#### 超时与失败输出（v11.12.0）

```xml
<!-- 单步超时 600 秒 -->
<test_step action="run" model="sync" data="wait_job.py" timeout="600"/>
```

- 超时单位为**秒**，优先级：`timeout` 属性 > `globalvalue.xml` 中的 `DefaultValue.RunTimeout` > 300。必须是大于 0 的数字，否则报 SKI312。
- `timeout` 属性只能写在调用 `fun/` 外部脚本的 `run` 步骤上；写在其他关键字上用例解析报错，写在内置函数调用上报 SKI312（内置函数用自己的参数，如 `wait_for_response(timeout=...)`）。
- 脚本退出码非 0 时，步骤错误信息包含退出码、stderr 末尾和 stdout 末尾（各最多 30 行），完整输出写入执行日志。所以脚本里用 `print()` 打出的排查信息不会丢。
- 超时时，错误信息同样带出脚本超时前已输出的内容（框架以不缓冲模式运行子进程，`print()` 的内容不需要手动 flush）。

#### 内置函数（进程内执行，`model` 必须为空）

`data` 是已注册的内置函数调用时，`run` 在当前进程内直接执行（不走子进程）。**`model` 必须写空字符串**，否则会被当作 `fun/` 下的工程名：

```xml
<test_step action="run" model="" data="mock_route(url_pattern='/api/users', status=200, body='[]')"/>
```

| 函数 | 作用 |
|------|------|
| `mock_route(url_pattern, status=200, body='', content_type='application/json')` | Mock 接口响应（仅 Playwright）。`url_pattern` 默认按 Playwright glob 匹配（如 `**/api/users`），加 `re:` 前缀表示正则 |
| `clear_routes()` | 清除全部 mock（需要 Playwright ≥ 1.29，低版本返回 False 并告警） |
| `wait_for_response(url_pattern, timeout=30)` | 等待**本步骤开始之后**到达、URL **包含** `url_pattern`（子串匹配，不是 glob）的响应；`timeout` 单位秒。返回 `{url, status, body}`，body 能解析为 JSON 时另有 `json`。超时步骤失败，报"等待网络响应超时" |
| `start_js_coverage()` / `stop_js_coverage(output='coverage.json')` | JS 覆盖率，仅 Chromium（其他浏览器 `start_js_coverage` 返回 `success=False`）；`output` 相对路径按当前工作目录解析 |
| `save_auth_state(name)` / `use_auth_state(name)` | 登录态复用（v11.6.0），见 [§8.8](#88-登录态复用save_auth_state--use_auth_statev1160) |

只注册了上表这些函数；其他名字会被当作 `fun/` 下的脚本，找不到时报 SKI312。

**`wait_for_response` 的用法**：调用之前已经返回的响应不会被匹配，所以它只适合等待"之后才到达"的异步响应（轮询、延迟请求）。触发请求的动作必须晚于本步骤开始，例如页面在延迟后自动发请求，或用 `evaluate` 发一个延迟的 fetch：

```xml
<test_step action="evaluate" model="" data="setTimeout(function(){ fetch('/api/orders'); }, 1500)"/>
<test_step action="run" model="" data="wait_for_response(url_pattern='/api/orders', timeout=10)"/>
```

先点击按钮、再写 `wait_for_response` 时，如果响应在点击步骤内已经返回，`wait_for_response` 会一直等到超时。

### 8.7 evaluate — 逃生舱与 file: 脚本（v11.6.0）

`evaluate` 在页面中执行 JavaScript（仅 Web），返回值写入 Return。它是**逃生舱**：数量、存在、可见、URL、标题、弹窗、查询结果都有原生写法（见 [§5.7.4](#574-什么时候还用-evaluate) 对照表），`evaluate` 只留给原生能力覆盖不到的检查。

**XML 属性转义**：XML 属性里不能直接写 `&&`、`<`，要写成 `&amp;&amp;`、`&lt;`。脚本稍长时，推荐放到模块内的 `fun/js/` 目录，用 `file:` 引用，脚本里可以原样写 `&&`、`<` 和引号：

```xml
<test_step action="evaluate" model="" data="file:fun/js/check_rows.js"/>
```

```javascript
// fun/js/check_rows.js
(() => {
  const rows = document.querySelectorAll('#orderBody tr.order-row');
  if (rows.length === 10 && rows[0].innerText.trim() === 'ORD1') return rows.length;
  throw new Error('期望 10 行且首行为 ORD1，实际 ' + rows.length + ' 行');
})()
```

- `file:` 后的路径相对**模块目录**（`case/`、`fun/` 的上级）；只允许模块内的文件，绝对路径或 `..` 越界会被拒绝。
- 脚本抛出异常时步骤失败。
- XML 解析失败且问题出在属性里的 `&` / `<` 时，报错会提示上面两种改法。

### 8.8 登录态复用：save_auth_state / use_auth_state（v11.6.0）

一个用例做一次 UI 登录并保存登录态，后续用例直接加载，省掉重复登录：

```xml
<!-- TC001：UI 登录后保存 -->
<test_case>
  <test_step action="type" model="Login" data="L_ADMIN"/>
  <test_step action="verify" model="PageInfo" data="V_HOME"/>
  <test_step action="run" model="" data="save_auth_state(name='admin')"/>
</test_case>

<!-- TC002：先加载登录态，再 navigate 到登录后的页面 -->
<pre_process>
  <test_step action="run" model="" data="use_auth_state(name='admin')"/>
  <test_step action="navigate" model="" data="GlobalValue.Site.URL/home.html"/>
</pre_process>
```

- 保存的是浏览器 context 的 cookie + localStorage，只存在**本次 run 的内存**中，不写入结果目录或仓库；run 结束即失效。
- `use_auth_state` 必须写在该用例的 `navigate` **之前**（它作用于本用例新建的 context）。
- 找不到名字时报错：先确认保存该登录态的用例已经在前面执行（同一用例文件内按书写顺序执行；用 plan 时注意顺序）。
- 推荐与 `SessionMode=shared_browser` 搭配（[§6.4.4](#644-sessionmode--浏览器会话复用)）：浏览器只启动一次、用例之间仍然隔离，只有显式 `use_auth_state` 的用例才带登录态。
- `--workers` 并行时，保存和使用登录态的用例要放在**同一个用例文件**里（同一文件在同一 worker 中顺序执行）。

---
