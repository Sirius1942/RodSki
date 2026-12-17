<!-- 自动生成 from rodski/docs/TEST_CASE_WRITING_GUIDE.md  请勿手工编辑 -->

## 5. 数据表 — 测试数据编写

### 5.1 数据存储

v11.16.0（SSPEC-019 C-1）起同时支持两种存储格式，**按模块二选一，推荐 CSV**；同一模块里 `data/_tables.csv` 与 `data/data.sqlite` 同时存在会报 `data_format_mixed`（`rodski run` / `dry-run` / `data validate` 都在执行前拒绝），同一项目的不同模块可以用不同格式。

**CSV 格式（推荐）**：

```
<模块>/data/
  _tables.csv            # 表登记：table_name,table_kind,model_name,row_mode,remark
  Login.csv              # 数据表：文件名 = 表名 = 模型名
  Login_verify.csv       # 验证表：模型名 + _verify
  LoginFlow_matrix.csv   # 驱动表（table_kind=driver）
```

- `_tables.csv` 表头固定 `table_name,table_kind,model_name,row_mode,remark`（与 `rs_datatable` 同义，不含 `updated_at`，由 Git 记录）；登记的每张表都要有同名 `<表名>.csv`，多出或缺少文件都是校验错误
- 表文件首列固定为 `DataID`（对应 `rs_row.data_id`）；第二列**可选** `_remark`（行备注）；其余列是字段，表头顺序就是字段顺序。系统列只有 `DataID` 与 `_remark` 两个；其他以下划线开头的字段名照常允许（如接口模型的 `_method`、`_url`、`_header_*`，Owner 2026-12-17 决定）
- `table_kind` 取值：`data`（输入数据表）/ `verify`（验证数据表，`_verify` 后缀）/ `driver`（v11.9.0 数据驱动表，`model_name` 写绑定用例 `文件::用例ID`，见 [§10.10](#1010-计划级数据驱动v1190)）
- **行顺序 = 文件里的顺序**（驱动表的实例顺序就是行顺序）；值全部是文本，`BLANK` / `NULL` / `NONE`、Return 引用、UI 动作关键字、JSON 操作符照常写在值里
- 编码 UTF-8、换行 LF；写入不带 BOM，读取兼容 BOM（Excel 另存的文件可读）；RFC 4180 转义（含逗号、双引号、换行的值加双引号，内部双引号写两个）
- **空单元格**等同空字符串（与 sqlite 一致，保证无损互转）；`rodski data validate` 会给出 `empty_cell` 警告，建议改成 `BLANK` / `NULL` / `NONE`
- 含逗号、引号、换行的值在 Excel 中可编辑，但 Excel 另存可能改动长数字、日期和引号，提交前请跑 `rodski data validate`

**data.sqlite 格式（旧格式，继续支持）**：使用 EAV 元表结构（`rs_datatable` / `rs_datatable_field` / `rs_row` / `rs_field`）。两种格式加载后运行时行为完全一致，可无损互转：

```bash
rodski data format <module>                          # csv / sqlite / none / mixed
rodski data convert <module> --to csv [--check]      # sqlite → CSV（--check 只做往返校验、不写文件）
rodski data convert <module> --to sqlite             # CSV → sqlite（默认成功后删除原格式文件）
```

- 转换命令输出 `--json`：`{"module","from","to","tables":[{"name","kind","rows","fields"}],"diff":[...],"warnings":[...]}`；退出码 `0` 成功、`1` 校验失败或往返不一致（不写文件）、`2` 参数 / 状态错误（模块不存在、已是目标格式、处于混用状态）
- `--keep-source` 仅供调试：保留原格式文件会使模块处于混用状态，不能执行

**约束：**
- 逻辑表名必须与模型名一致
- 同一逻辑表所有行的字段集合必须完全一致（与 schema 一致）
- `table_kind` 取值：`data`（输入数据表）/ `verify`（验证数据表，`_verify` 后缀）/ `driver`（v11.9.0 数据驱动表，见 [§10.10](#1010-计划级数据驱动v1190)）
- v6.7.6 起，数据表严格校验字段一致性（CSV 与 SQLite 相同）：同一逻辑表的每一行必须包含 schema 声明的全部字段。缺字段必须显式填写 BLANK、NULL 或 NONE。

### 5.2 写入数据的方式

#### 方式一：从 XML 迁移（推荐用于历史数据）

```bash
rodski data import <module>            # 默认跳过已存在的表
rodski data import <module> --overwrite  # 覆盖已存在的表
```

`import` 读取模块 `data/` 下的 `data.xml` / `data_verify.xml`，写入 `data/data.sqlite`（旧格式；要 CSV 请接着 `rodski data convert <module> --to csv`）。写库前逐表校验字段集合：同一张表中有行缺字段时，逐行列出 `表.行: missing=[...]`，**整体不写入**、退出码 1（v11.8.23）。先在 XML 中为缺的字段补 `BLANK` / `NULL` / `NONE` 再导入。

XML 格式（仅用于迁移，不再作为运行时数据源）：
```xml
<?xml version="1.0" encoding="UTF-8"?>
<datatables>
  <datatable name="Login">
    <row id="L001" remark="管理员">
      <field name="username">admin</field>
      <field name="password">admin123</field>
    </row>
    <row id="L002">
      <field name="username">testuser</field>
      <field name="password">test123</field>
    </row>
  </datatable>
</datatables>
```

#### 方式二：直接写入 CSV（推荐）

编辑 `data/_tables.csv` 与 `data/<表名>.csv`（或用 `rodski data add-row` / `set` / `add-field` / `create-driver`）：

```csv
# _tables.csv
table_name,table_kind,model_name,row_mode,remark
Login,data,Login,standard,
Login_verify,verify,Login_verify,standard,

# Login.csv
DataID,_remark,username,password
L001,管理员,admin,admin123
L002,普通用户,testuser,test123

# Login_verify.csv
DataID,_remark,welcomeMsg
V001,,欢迎, admin
```

#### 方式三：直接写入 SQLite（旧格式）

```sql
-- 1. 注册逻辑表
INSERT INTO rs_datatable VALUES ('Login', 'Login', 'data', 'standard', '', CURRENT_TIMESTAMP);

-- 2. 声明字段 schema
INSERT INTO rs_datatable_field VALUES ('Login', 'username', 0);
INSERT INTO rs_datatable_field VALUES ('Login', 'password', 1);

-- 3. 插入数据行
INSERT INTO rs_row VALUES ('Login', 'L001', '管理员');
INSERT INTO rs_row VALUES ('Login', 'L002', '普通用户');

-- 4. 插入字段值
INSERT INTO rs_field VALUES ('Login', 'L001', 'username', 'admin');
INSERT INTO rs_field VALUES ('Login', 'L001', 'password', 'admin123');
INSERT INTO rs_field VALUES ('Login', 'L002', 'username', 'testuser');
INSERT INTO rs_field VALUES ('Login', 'L002', 'password', 'test123');
```

验证数据表（`_verify` 后缀）：
```sql
INSERT INTO rs_datatable VALUES ('Login_verify', 'Login_verify', 'verify', 'standard', '', CURRENT_TIMESTAMP);
INSERT INTO rs_datatable_field VALUES ('Login_verify', 'welcomeMsg', 0);
INSERT INTO rs_row VALUES ('Login_verify', 'V001', '');
INSERT INTO rs_field VALUES ('Login_verify', 'V001', 'welcomeMsg', '欢迎, admin');
```

### 5.3 数据表命名与引用规则

> **核心规则**：模型名 = 逻辑表名，强制一致。Case 的 `data` 只写 DataID，不写表名前缀。

| 关键字 | Case 写法 | 逻辑表（自动推导） |
|--------|-----------|---------------------|
| `type` | `type Login L001` | `Login` |
| `verify` | `verify Login V001` | `Login_verify` |
| `send` | `send LoginAPI D001` | `LoginAPI` |
| `DB` | `DB QuerySQL Q001` | `QuerySQL` |

**正确示例：**
```xml
<test_step action="send" model="RegisterAPI" data="L001"/>
```

**错误示例：**
```xml
<!-- 错误：data 不能写表名前缀 -->
<test_step action="send" model="RegisterAPI" data="RegisterAPI.L001"/>
```

### 5.3.1 rodski data 命令

```bash
# 列出模块中的所有逻辑表
rodski data list <module>

# 查看逻辑表字段列表
rodski data schema <module> <table>

# 查看指定数据行
rodski data show <module> <table> <data_id>

# 列出逻辑表中的前 N 行
rodski data query <module> <table> --limit 20

# 校验模块数据层；--orphans 额外检查未被用例引用的逻辑表与 DataID
rodski data validate <module> [--orphans]

# 只读导出全部数据（stdout，稳定排序，便于 diff / 评审；默认 yaml）
rodski data dump <module> [--format yaml|json]

# 模块数据表格式（csv / sqlite / none / mixed）与格式转换（v11.16.0）
rodski data format <module> [--json]
rodski data convert <module> --to csv|sqlite [--check] [--keep-source] [--json]

# 从 XML 迁移数据到 data.sqlite
rodski data import <module> [--overwrite]

# 为逻辑表新增字段，并给所有已有行回填默认值（默认 BLANK）
rodski data add-field <module> <table> <field> [--default BLANK]

# 行级编辑（v11.6.0）：直接改当前格式的数据表（CSV 则改写对应 csv 文件，保持行顺序、diff 最小），改完即可重跑，无需 import
rodski data set <module> <table> <data_id> field=value [field=value ...]   # 修改已有行
rodski data add-row <module> <table> <data_id> field=value [...] [--remark 备注]   # 新增行：必须给出完整字段集合
rodski data delete-row <module> <table> <data_id>                          # 删除行
rodski data set <module> <table> <data_id> --remark "所属计划 / 用途"       # 只改行备注（v11.9.0，可与 field=value 同用）

# 数据驱动表（v11.9.0，见 §10.10）
rodski data create-driver <module> <表名> --case <case_file::case_id> --remark "<目的；所属计划>" --columns "<表名.基础DataID>,..."
```

例如接口返回的订单数由 1 变为 2，只改期望值：

```bash
rodski data set product/shop/order OrderDB_verify V_OK n=2
```

- `data set` 只能修改 schema 中已声明的字段；写错字段名会报错并列出合法字段。
- `data add-row` 缺字段时报错，提示为缺少的字段填 `BLANK` / `NULL` / `NONE`（字段集合一致约束，见 5.1）。
- 值中含空格时整体加引号：`rodski data set <module> Login_verify V001 "welcomeMsg=欢迎, admin"`。


### 5.4 批量输入时的特殊值

在数据表的字段值中，以下值有特殊含义：

#### 控制值

| 特殊值 | Web 行为 | 接口行为 |
|--------|---------|---------|
| `.Password` 后缀 | 输入时去掉后缀，日志中显示 `***` | — |
| 空值（字段值为空串；v6.7.6 起字段不可省略） | 跳过该元素（不输入；只含空格的值照常输入） | — |
| `BLANK` | 跳过（UI）/ 空字符串（接口） | 传空字符串 |
| `NULL` / `NONE` | 跳过（UI） | `NULL` 传 null；`NONE` 不发送该字段 |

verify 中：`BLANK` 在 UI / DB 模型跳过、接口模型期望空字符串；`NULL` 期望 null（UI 跳过）；`NONE` 一律跳过该字段（CORE §4.1）。

#### UI 动作关键字

数据表 field 中可以写入以下 **UI 动作关键字**，`type` 批量模式会自动识别并执行对应操作：

| 动作值 | 说明 | 示例 |
|--------|------|------|
| `click` | 点击该元素 | `<field name="loginBtn">click</field>` |
| `double_click` | 双击该元素 | `<field name="item">double_click</field>` |
| `right_click` | 右键点击该元素 | `<field name="menu">right_click</field>` |
| `hover` | 鼠标悬停到该元素 | `<field name="tooltip">hover</field>` |
| `select【选项值】` | 下拉选择指定值 | `<field name="role">select【管理员】</field>` |
| `key_press【按键】` | 按下键盘按键 | `<field name="password">key_press【Tab】</field>` |
| `key_press【组合键】` | 按下组合键 | `<field name="input">key_press【Control+C】</field>` |
| `drag【目标定位器】` | 拖拽元素到目标位置 | `<field name="card">drag【#drop-zone】</field>` |
| `scroll` | 默认滚动（向下 300px） | `<field name="page">scroll</field>` |
| `scroll【x,y】` | 自定义滚动距离 | `<field name="page">scroll【0,500】</field>` |
| `accept` / `dismiss` / `accept:文本` | 仅用于 `page=dialog` 元素（v11.6.0）：为下一次原生弹窗注册一次性处理器 | `<field name="dialog">accept:加急</field>`，见 [4.3.4](#434-页面属性定位器-pagev1160) |

> **注意**：动作关键字使用中文方括号 **【】** 包裹参数。

#### 不同定位方式支持的动作

| 元素定位方式 | 支持的动作值 | 其他值 |
|-------------|-------------|--------|
| 传统定位器（id / css / xpath 等） | 上表全部 | — |
| iframe 内元素（`location@frame`） | `click` / `double_click` / `right_click` / `hover` / `select【】` / `key_press【】` / 文本输入 | `scroll` / `drag【】` 报参数错误 |
| 截图匹配命中（`vision` / `vision_image`） | `click` / `double_click` / `right_click` / `hover` / 文本输入（先点击聚焦、全选清空，再输入） | `select【】` / `key_press【】` / `drag【】` 等会被当作普通文本输入 |

**scroll 的注意事项**：

- `scroll` / `scroll【x,y】` 是页面级滚动（`scroll【x,y】` 省略 y 时为 300），不会把该字段对应的元素滚动到可视区；但该字段的元素仍要先定位成功（受 `AutoWait` 约束）。
- 当前实现按"以 `scroll` 开头"识别滚动动作，因此 `scrolling`、`scroll test` 这类普通文本也会被当成滚动、不会输入（已知问题，可能调整）。需要输入这类文本时暂时避免让值以 `scroll` 开头。

#### key_press 按键参考

`key_press` 支持 Playwright 的所有按键名称：

| 分类 | 按键名 | 示例写法 |
|------|--------|---------|
| 功能键 | `Tab` `Enter` `Escape` `Backspace` `Delete` | `key_press【Tab】` |
| 方向键 | `ArrowUp` `ArrowDown` `ArrowLeft` `ArrowRight` | `key_press【ArrowDown】` |
| 修饰键组合 | `Control+A` `Control+C` `Control+V` `Control+Z` | `key_press【Control+A】` |
| Shift 组合 | `Shift+Tab` `Shift+Enter` | `key_press【Shift+Tab】` |
| Alt 组合 | `Alt+F4` | `key_press【Alt+F4】` |
| 多键组合 | `Control+Shift+I` | `key_press【Control+Shift+I】` |
| F 功能键 | `F1` `F5` `F12` | `key_press【F5】` |

> 组合键使用 `+` 连接，修饰键在前、普通键在后。
>
> 按键作用于该字段对应的元素：Web 驱动先聚焦该元素再按键（v11.8.27 起；此前发往当前焦点元素）。macOS 上组合键中的 `Control` 修饰键按 `Command` 执行（`Control+A` 全选），单独按 `Control` 不转换。

#### 示例：含动作关键字的数据表

```xml
<!-- 数据表（CSV 的 Login.csv 或 data.sqlite 中的 Login 表） -->
<datatable name="Login">
  <row id="L001" remark="管理员登录">
    <field name="username">admin</field>
    <field name="password">admin123</field>
    <field name="loginBtn">click</field>
    <field name="roleSelect">select【管理员】</field>
  </row>
  <row id="L002" remark="Tab切换">
    <field name="username">admin</field>
    <field name="password">key_press【Tab】</field>
    <field name="loginBtn">click</field>
  </row>
</datatable>
```

Case XML 写 `type Login L001` 时，框架遍历 Login 模型：
1. `username` → 输入 "admin"
2. `password` → 输入 "admin123"
3. `loginBtn` → 执行点击
4. `roleSelect` → 下拉选择 "管理员"

### 5.5 SQL 数据表

DB 关键字使用的数据行也属于普通逻辑表，默认表名与数据库模型名一致，例如 `QuerySQL`。

```xml
<!-- 数据表（CSV 或 data.sqlite）中的 QuerySQL 表：同表混用 query 行和 sql 行时，所有行都带齐 query/sql/operation，不用的填 BLANK -->
<datatable name="QuerySQL">
  <row id="Q001" remark="查询总数">
    <field name="query">count</field>
    <field name="sql">BLANK</field>
    <field name="operation">BLANK</field>
  </row>
  <row id="Q002" remark="插入数据">
    <field name="query">BLANK</field>
    <field name="sql">INSERT INTO items (name) VALUES ('test')</field>
    <field name="operation">execute</field>
  </row>
</datatable>
```

| 字段名 | 说明 |
|--------|------|
| query | 引用数据库模型中定义的 query 名称 |
| sql | 直接执行的 SQL 语句 |
| operation | 可选；直接写 SQL 时可显式指定 `query` / `execute` |
| 其他字段 | SQL 参数列，对应 `:param` 占位符 |

**约束：**
- Case 写法使用新语法：`<test_step action="DB" model="数据库模型名" data="Q001"/>`
- `model` 必须是 `type="database"` 的模型名，不再填写 GlobalValue 连接组名
- 连接信息来自数据库模型的 `connection` 属性，再映射到 `globalvalue.xml` 中对应组
- SQLite 方案下，数据库逻辑表同样必须固定字段集合；同表混用 `query` 行和 `sql` 行时，每行都要带齐这些字段，不用的填 `BLANK`
- `sql` / `query` 的取值为 `BLANK` / `NULL` / `NONE` / 空时视为**未提供**（v11.5.2 起）：先看 `sql`，没有有效 `sql` 再看 `query`；两者都没有则报错
- **参数占位符**为 `:name`，`name` 必须以字母或下划线开头（v11.5.2 起）。写在单引号 / 双引号字符串里的冒号不是参数，例如 `created_at >= '2026-01-01 00:00:00'` 中的 `:00`；PostgreSQL 的 `::type` 类型转换也不是参数

**校验查询结果**：数据库模型中用 `type="database"`、`<location type="field">列名</location>` 声明要校验的列，执行 `DB` 后用 `verify 模型名 行ID` 比对（读取 `模型名_verify` 表，与第一行结果比较），不要用 `<if>` 或 `evaluate` 判断：

```xml
<test_step action="DB" model="OrderDB" data="Q_TIME"/>
<test_step action="verify" model="OrderDB" data="V_TIME"/>
```

### 5.6 数据表中使用 Return 引用

Return 引用**应写在数据表的字段值中**，不应直接写在 Case XML。

示例：验证上一步创建的物品

```xml
<!-- 数据表（CSV 或 data.sqlite）中的 UI 验证表 -->
<datatable name="ItemDetail_verify">
  <row id="V001" remark="验证新物品名称">
    <field name="itemName">${Return[-1]}</field>
  </row>
</datatable>
```

Case XML 写法（验证写在 `<test_case>` 内，作为一条 `test_step`）：

```xml
<test_case>
  <test_step action="verify" model="ItemDetail" data="V001"/>
</test_case>
```

### 5.7 verify 期望值：操作符、原生断言与自动重试（v11.6.0）

`_verify` 表的字段值除了写字面期望值，还可以写**单键 JSON 操作符**。

#### 5.7.1 操作符一览

| 操作符 | 适用 | 含义 | 字段值示例 |
|--------|------|------|-----------|
| `$gt` / `$gte` / `$lt` / `$lte` | UI / 接口 / DB | 数值比较 | `{"$gte": 100}` |
| `$contains` | UI / 接口 / DB | 字符串包含 / 数组包含 | `{"$contains": "/order/"}` |
| `$count` | UI 元素 | 定位器匹配的元素数量 = N | `{"$count": 10}` |
| `$count_gte` / `$count_lte` | UI 元素 | 匹配数量 ≥ N / ≤ N | `{"$count_gte": 1}` |
| `$exists` | UI 元素 | 元素存在 / 不存在 | `{"$exists": true}` / `{"$exists": false}` |
| `$visible` | UI 元素 | 元素可见 / 不可见 | `{"$visible": true}` |

- 每个字段值只能有一个操作符；操作符右侧只能是字面量（不能写 `${Return[-1]}`）。
- `$count*` / `$exists` / `$visible` 作用于该字段对应模型元素的定位器（支持 `frame`），**只用于 UI 模型的 DOM 元素**；接口返回数组的长度用 `字段.length` + `$gt` 等数值操作符。
- **0 匹配不会被跳过**：选择器失效、元素一个都没找到时，按「实际 0 / 不存在」判定。`{"$count": 10}` 会失败并报「期望 10，实际 0」。这正是原生断言比 `evaluate` 断言可靠的地方。

**示例：异步表格有 10 行**（`AsyncTable` 模型的 `rows` 元素定位 `#orderBody tr.order-row`）：

| AsyncTable_verify | rows | total |
|-------------------|------|-------|
| V_ROWS | `{"$count": 10}` | `共 10 条` |
| V_EXISTS | `{"$exists": true}` | `BLANK` |

```xml
<test_step action="navigate" model="" data="GlobalValue.Site.URL/async_table.html"/>
<test_step action="verify" model="AsyncTable" data="V_ROWS"/>   <!-- 不需要 wait -->
```

#### 5.7.2 UI verify 自动重试（替代 `wait`）

UI 模型的 `verify` 会在自动等待 `DefaultValue.AutoWait` 毫秒内（例如 `5000` 即 5 秒；不设置默认 10 秒；`0` = 单次比对；每 1000ms 一轮）反复读取**全部**字段并比对，全部匹配立即通过；超时后按最后一次读到的值报失败，逐字段列出期望 / 实际。它与 `type` 等步骤查找元素用的是同一个自动等待（[§6.4.2](#642-autowait--自动等待单位毫秒)）。

- 因此异步加载、跳转后的页面**直接写 `verify`**，不要在前面插 `wait 1`/`wait 2`。等元素消失写 `{"$exists": false}` 或 `{"$visible": false}`。
- 接口 / DB 模型的 `verify` 不重试（结果是一次性的）。
- `DefaultValue.AutoWait=0` 关闭重试，恢复单次比对；页面特别慢时可调大（如 `10000` = 10 秒），见 [§6.4](#64-waittime-与执行策略配置v1160)。
- 预期失败（`expect_fail="是"`）的 UI 用例要等到超时才判定失败，耗时约等于 `AutoWait`。

#### 5.7.3 strict / subset 与 BLANK

- 默认 `strict`：`_verify` 行必须包含模型的全部字段。只关心部分字段时，在步骤上写 `match_mode="subset"`，或在不校验的字段填 `BLANK`（UI / DB 模型中 `BLANK` 表示跳过该字段；接口模型中 `BLANK` 表示期望空字符串）。

```xml
<test_step action="verify" model="Login" data="V001" match_mode="subset"/>
```

- strict 模式下某行一半以上字段都是 `BLANK` 时，`rodski case lint` 会提示改用 `match_mode="subset"`（INFO）。
- 缺字段的报错会直接给出这两种修法。
- 接口模型（v11.8.14 起）不受"全部字段"约束：只比较 `_verify` 行中写出、且模型中已声明的字段（`status` 例外），请求字段与 `_method` / `_url` 等 `_` 前缀控制元素不用写进 `_verify`，写了也不比较；`status` 列即使模型没有声明 `status` 元素也按 HTTP 状态码校验。
- 一行中可比较的字段数为 0 时（例如接口 `_verify` 行只写了 `_` 前缀控制元素或模型未声明的列），步骤报"比较字段数为 0，不允许空校验通过"并失败。

#### 5.7.4 什么时候还用 evaluate

`evaluate` 是逃生舱：只有原生断言表达不了的检查才用它。脚本里有 `&&`、`<`、引号时，不要写在 XML 属性里，放到模块内的 `fun/js/*.js`，用 `file:` 引用（见 [§8.7](#87-evaluate--逃生舱与-file-脚本v1160)）。

| 想断言的内容 | 推荐写法 | 不推荐（lint 会提示） |
|--------------|----------|----------------------|
| 列表行数 | `{"$count": 10}` | `evaluate` 中 `querySelectorAll(...).length` |
| 元素出现 / 消失 | `{"$exists": true/false}` | `evaluate` 中 `querySelector(...)` 判空 |
| 当前路径 / URL / 标题 | `page` 元素 + `verify`（4.3.4） | `evaluate` 中 `location.pathname` |
| 弹窗 | `DialogPolicy` + `page=dialog` 元素 | `evaluate` 中 `window.confirm = ...` |
| 查询结果 | `DB` + `verify`（5.5） | `evaluate` / `<if>` 判断 |

---
