# RodSki 用例编写指南

**版本**: v11.16.0
**日期**: 2026-12-17
**适用框架**: RodSki v11.10.0+

---

## 目录

1. [核心概念：关键字 + 模型 + 数据](#1-核心概念关键字--模型--数据)
2. [目录结构](#2-目录结构)
3. [Case XML — 用例编写](#3-case-xml--用例编写)
4. [model.xml — 模型编写](#4-modelxml--模型编写)
5. [数据表 XML — 测试数据编写](#5-数据表-xml--测试数据编写)
6. [GlobalValue XML — 全局变量](#6-globalvalue-xml--全局变量)
7. [数据引用与变量解析](#7-数据引用与变量解析)
8. [关键字手册](#8-关键字手册)
9. [完整示例](#9-完整示例)
10. [测试计划（plan/*.xml）](#10-测试计划planxml)
11. [固定与动态测试步骤（规划）](#11-固定与动态测试步骤规划)
12. [视觉定位器（vision / vision_bbox）](#12-视觉定位器vision--vision_bbox)
13. [桌面端自动化（Desktop）](#13-桌面端自动化desktop)
14. [移动端自动化（Mobile）](#14-移动端自动化mobile)
15. [iOS 自动化（v7.3.0）](#15-ios-自动化v730)
16. [性能压测（v8.0）](#16-性能压测v80)
17. [业务模型（Business Model，v11.4.0）](#17-业务模型business-modelv1140)
18. [GUI Agent 用例（v11.13.0）](#18-gui-agent-用例v11130)
19. [附录：常见问题](#附录常见问题)
20. [附录：关键字速查清单](#附录关键字速查清单)
21. [附录：测试结果 XML（result.xsd）](#附录测试结果-xmlresultxsd)

---

## 1. 核心概念：关键字 + 模型 + 数据

RodSki 的用例由三部分组成：

```
用例 = 关键字（做什么动作） + 模型（对哪些元素） + 数据（用什么值）
```

| 组成部分 | 作用 | 存储位置 |
|---------|------|---------|
| 关键字 | 定义操作类型（type UI输入 / send 接口请求 / verify 批量验证 …） | Case XML 的 `action` 属性 |
| 模型 | 定义页面元素 / 接口字段的定位信息 | model.xml 文件 |
| 数据 | 定义输入值 / 期望值 / 配置参数 | `data/` 目录下的 CSV 数据表（推荐，`_tables.csv` + `<表名>.csv`）或 `data.sqlite`（旧格式，二选一，不能混用） + `globalvalue.xml` |

这三者的协作方式：

- **type（UI 写入）**：关键字 `type` + 模型 `Login` + 数据 `L001` → 框架遍历 Login 模型的每个元素，从逻辑表 `Login` 取对应字段的值（来源为 CSV 或 `data.sqlite`），逐一输入到界面
- **send（接口请求）**：关键字 `send` + 模型 `LoginAPI` + 数据 `D001` → 框架从 LoginAPI 模型获取请求方式和 URL，从逻辑表 `LoginAPI` 取字段值（来源为 CSV 或 `data.sqlite`），发送 HTTP 请求
- **verify（验证）**：关键字 `verify` + 模型 `Login` + 数据 `V001` → 框架遍历 Login 模型的每个元素，从界面/接口读取实际值，与逻辑表 `Login_verify` 中的期望值逐字段比较（来源为 CSV 或 `data.sqlite`）

**关键规则：模型元素 name = 数据表字段 name**。这是整个框架运转的基础。

---

## 2. 目录结构

v3.0+ 版本使用固定目录结构组织测试模块：

- 测试数据的存储格式按模块二选一：**CSV**（`data/_tables.csv` + `data/<表名>.csv`，v11.16.0 起推荐、`rodski init` 默认）或 **data.sqlite**（旧格式）；同一模块不能两种同时存在（会报 `data_format_mixed`）

```
product/                           ← 产品根目录（最顶层）
└── {测试项目名}/                   ← 测试项目
    └── {测试模块名}/               ← 测试模块（业务）
        ├── case/                  ← 测试用例 XML，支持任意多级子目录（v11.5.0 起，递归发现）
        │   ├── smoke_root.xml
        │   └── order/             ← 可继续嵌套，层级不限；子目录名不得使用保留目录名
        │       ├── order_basic.xml
        │       └── refund/
        │           └── refund_apply.xml
        ├── model/                 ← 模型 XML
        │   └── model.xml
        ├── fun/                   ← 代码工程（run 关键字）
        │   └── data_gen/
        │       └── gen_phone.py
        ├── data/                  ← 测试数据 + 全局变量
        │   ├── globalvalue.xml    ← 全局变量（固定文件名）
        │   ├── _tables.csv        ← 表登记（CSV 格式；与下面 <表名>.csv 成对出现）
        │   ├── Login.csv          ← 数据表（文件名 = 表名，首列 DataID）
        │   └── data.sqlite        ← 旧格式：所有测试数据表（与 CSV 二选一，不能同时存在）
        ├── plan/                  ← 测试计划 XML
        │   ├── project_full.xml
        │   └── *_smoke.xml
        ├── business/              ← 业务模型 XML（v11.4，可选；使用 business_call 时需要）
        │   └── business.xml
        ├── perf/                  ← 压测预编译产物（v8.0，kind=load 计划自动生成）
        │   └── api_load_basic.py
        ├── knowledge/             ← 漫游测试地图（v8.3，首次写入时自动生成）
        │   ├── test_map.json
        │   └── test_map.json.lock
        └── result/                ← 测试结果（框架自动生成）
            └── rodski_20260321_100000/
                └── result.xml
```

标准模块布局使用 `case/`、`model/`、`fun/`、`data/`、`plan/`、`result/` 这 6 个固定目录名，但当前目录合规硬检查只要求 `case/`、`model/`、`data/`。`fun/` 在使用 `run` 工程时需要，`plan/` 在按计划执行时需要，`result/` 由框架生成。`perf/`、`knowledge/` 与 `business/` 都按功能需要出现（`business/` 见[第 17 章](#17-业务模型business-modelv1140)）；`knowledge/` 不需要手工创建，也不参与 `REQUIRED_MODULE_DIRS` 检查。

`case/` 支持**任意多级子目录**（v11.5.0 起）：执行、解析、`plan`、`dry-run`、`rodski case lint` 都会**递归**查找 `case/**/*.xml`，不再假设扁平一层。子目录名不得使用保留名（`case/model/fun/data/plan/result/business/perf/knowledge`），命名建议见 [§2.3](#23-推荐命名规范v1150)。

### 2.1 XML 文件与目录映射

> 历史参考（已完成迁移）：早期版本使用单一文件格式，v3.0 起全面改用 XML 目录结构。

| 文件 | 位置 | 说明 |
|------|------|------|
| case/**/*.xml | `case/` 目录（支持任意多级子目录，v11.5.0 起） | 用例定义（三阶段容器 + test_step） |
| globalvalue.xml | `data/` 目录 | 全局变量 |
| CSV 数据表（CSV 格式，v11.16.0 起推荐） | `data/` 目录 | `data/_tables.csv`（表登记）+ 每表一个 `data/<表名>.csv`（首列 `DataID`，可选第二列 `_remark`，其余列为字段） |
| data.sqlite（旧格式） | `data/` 目录 | 所有测试数据表（与 CSV 二选一；可 `rodski data convert <module> --to csv` 转换） |
| plan/*.xml | `plan/` 目录 | 测试计划定义，每个文件一个计划 |
| result.xml | `result/rodski_{ts}/` 目录 | 框架自动生成的测试结果（压测计划例外：`result/result_{ts}.xml`，见 §16.7） |
| model.xml | `model/` 目录 | 元素定位模型 |
| business/*.xml | `business/` 目录 | 业务模型：节点、条件边、业务流（v11.4，可选） |
| test_map.json | `knowledge/` 目录 | 漫游测试自动生成的知识地图；应用层校验 `schema_version=1`，无 XSD |

### 2.2 Schema 约束（与 `rodski/schemas` 对齐）

手工编写的 XML 建议用本仓库 XSD 做校验，约束以 XSD 为准；下面是与**用例编写**直接相关的摘要（完整定义见各文件内 `<xs:annotation>`）。

| XSD 文件 | 根元素 | 编写方 | 核心约束（摘要） |
|----------|--------|--------|------------------|
| `case.xsd` | `<cases>` | 人工 | 每个 `<case>` **必须且仅有 1 个** `<test_case>` 容器，其内 **至少 1 个**执行项；执行项可为裸 `<test_step>`，v6.3.0 起也可为 `<scenario>` 容器。`<pre_process>` / `<post_process>` 各 **0～1 个**容器，内为 **0～n 个**执行项（`<test_step>`、`<if>/<elif>/<else>`、`<loop>`、`<business_call>`）。`execute` 与 `roam` 都只能是 `是` \| `否`，`roam` 默认 `否`。`component_type`（可选）只能是 `界面` \| `接口` \| `数据库`；`roam="是"` 仅允许 `component_type` 为空或为 `界面`。每个 `test_step` 的 `action` 为 `ActionType` 枚举（见 [3.6](#36-action-与-casexsd-枚举一致)）。 |
| `model.xsd` | `<models>` | 人工 | `<model>` 须 `name`；`<element>` 须 `name`。仅支持**完整格式**（子节点 `<type>` / `<location>` / `<desc>`），~~简化格式已移除（v5.4.0）~~。`DriverType` / `LocatorType` 取值见 [4.2](#42-元素属性说明)、[4.3](#43-定位器类型完整)。接口保留元素名：`_method`、`_url`、`_header_*`（与数据字段一一对应）。 |
| `data.xsd` | `<datatable>` / `<datatables>` | 人工 | 已废弃（v6.0.0）。测试数据存储在 CSV（`data/_tables.csv` + `<表名>.csv`）或 `data.sqlite`，验证数据表名为 `{模型名}_verify`，`table_kind='verify'`。 |
| `globalvalue.xsd` | `<globalvalue>` | 人工 | 每个 `<group>` 须 `name`；**所有 group 的 `name` 全局唯一**。每组内至少一个 `<var>`，每个 `var` 须同时具备 `name` 与 `value`；**同一 group 内** `var@name` **唯一**（XSD `xs:unique`）。引用格式：`GlobalValue.组名.变量名`。 |
| `business.xsd` | `<business_models>` | 人工 | v11.4 业务模型。`business_model` 须 `id`/`name`/`version`，内含 `nodes`/`edges`/`flows`；`flow@type` 只能是 `basic` \| `alternative` \| `exception` \| `boundary`。Case 中用 `<business_call ref flow input expect>` 引用（四个属性均必填）。详见 [第 17 章](#17-业务模型business-modelv1140)。 |
| `result.xsd` | `<testresult>` | **框架生成** | 手工一般无需编写；结构见 [附录：测试结果 XML](#附录测试结果-xmlresultxsd)。 |

本地校验示例（需安装 `xmllint`，Mac 可用 Xcode 命令行工具）：

```bash
xmllint --noout --schema rodski/schemas/case.xsd rodski-demo/demosite/full/case/demo_case.xml
```

### 2.3 推荐命名规范（v11.5.0）

`case/` 支持多级嵌套后，目录与文件命名不再强制，但推荐遵循以下规范（不强制，`rodski case lint` 会对违反项给 WARNING）：

**原则**：目录表达"测什么"（业务结构）；`tag` / `priority` / `plan` 表达"怎么跑"。不要建 `smoke/`、`p0/` 这类目录，测试类型用 `tag` 表达。模块 ≠ 目录：共用同一套 `model.xml` / 数据表的用例放同一模块内用子目录组织；页面或接口集合明显独立时应拆模块（`model.xml` 规模过大时，拆模块是唯一的扩容手段，见 §4）。

推荐目录结构：

```
case/
├── {业务域}/                     ← 如 order、payment、user
│   ├── {功能}/                   ← 如 refund、checkout
│   │   ├── {子功能}/             ← 按需继续嵌套，层级不限
│   │   └── {功能}_{关注点}.xml
│   └── README.md                ← 可选：该目录的中文说明
```

| 对象 | 规范 | 示例 |
|------|------|------|
| 目录名 | 小写 ASCII + 下划线，正则 `^[a-z][a-z0-9_]*$`；中文语义写在 `case@title` 和目录 README 中 | `order`、`refund` |
| 用例文件名 | `{功能}_{关注点}.xml`，`snake_case`，正则 `^[a-z][a-z0-9_]*\.xml$`；关注点常用词 `basic / boundary / negative / flow / api / db / ui`；文件名不带测试类型（不写 `_smoke`）；一个文件推荐 1–20 个用例 | `refund_apply.xml`、`refund_boundary.xml` |
| 用例 ID | ID 只需**文件内唯一**（见 [§3.2.1](#321-用例-id-唯一性v11500)），沿用"有规律编号" `TC001`、`TC002`… 文件内递增；需要跨文件检索时可选 `{功能缩写}_{序号}`，如 `REFUND_001`；已发布的 ID 不复用 | `TC001` |
| data_id | 同一逻辑表被多个目录的用例共用时，推荐 `{功能缩写}_{用例ID}[_{序号}]`；共用数据用 `COMMON_{含义}` | `REFUND_TC001`、`COMMON_ADMIN_LOGIN` |

**`rodski case lint <module>`**（v11.5.0 新增）：

| 检查项 | 级别 |
|--------|------|
| 同一文件内用例 ID 重复 | ERROR |
| 子目录使用保留名 | ERROR |
| plan 中的 stale 引用（文件 / ID / 目录不存在） | WARNING |
| 目录 / 文件名不符合 snake_case | WARNING |
| 单文件用例数 > 30 | WARNING |
| 跨文件同 ID | INFO（合法，只提示） |

---

## 3. Case XML — 用例编写

### 3.1 文件格式（三阶段容器 + 多 `test_step`）

每个 `<case>` 下有三个**阶段容器**（见 `case.xsd`）：

1. **`<pre_process>`**（可选）— 预处理，内含 **0～n** 个执行项（`<test_step>`，也可用 `<if>/<elif>/<else>`、`<loop>`、`<business_call>`）
2. **`<test_case>`**（**必选，且每个 case 仅 1 个**）— 用例主体，内含 **至少 1 个**执行项；v6.3.0 起可混合编排裸 `<test_step>` 与 `<scenario>`
3. **`<post_process>`**（可选）— 后处理，内含 **0～n** 个执行项（同 `<pre_process>`）

早期单文件格式中「测试步骤」「预期结果」等多行语义，在 XML 中统一为 **`<test_case>` 内多条 `<test_step>`**（先 `type` 再 `verify` 等，按书写顺序执行）。

```xml
<?xml version="1.0" encoding="UTF-8"?>
<cases tags="smoke,login">
  <case execute="是" id="c001" title="登录测试" description="验证登录"
        component_type="界面" priority="P0" roam="是">
    <pre_process>
      <test_step action="navigate" model="" data="GlobalValue.DefaultValue.URL/login"/>
    </pre_process>
    <test_case>
      <test_step action="type" model="Login" data="L001"/>
      <test_step action="verify" model="Login" data="V001"/>
    </test_case>
    <post_process>
      <test_step action="close" model="" data=""/>
    </post_process>
  </case>
</cases>
```

### 3.2 属性说明

#### `<cases>` 套件属性

| 属性 | 必需 | 说明 | 取值规则 |
|------|------|------|---------|
| `step_wait` | 否 | 步骤间固定等待时间（**毫秒**，与 `DefaultValue.WaitTime` 同单位，见 [§6.4](#64-waittime-与执行策略配置v1160)） | 如 `500`，覆盖 GlobalValue 中的 WaitTime；一般不写（默认不等待） |
| `tags` | 否 | 套件标签 | 逗号分隔，如 `smoke,login`。文件内所有用例共享此标签，CLI 可按标签过滤 |

#### `<case>` 用例属性

| 属性 | 必需 | 说明 | 取值规则 |
|------|------|------|---------|
| `execute` | 是 | 是否执行 | 只有 `是` 才执行，`否` 跳过 |
| `id` | 是 | 用例编号 | 如 `c001`、`c002`，用于日志和结果回填；只要求**在所属用例文件内唯一**（v11.5.0 起，详见 [§3.2.1](#321-用例-id-唯一性v11500)） |
| `title` | 是 | 用例标题 | 用于日志和报告显示 |
| `description` | 否 | 用例描述 | 详细说明（可选） |
| `component_type` | 否 | 测试类别 | `界面` / `接口` / `数据库`（与 `case.xsd` 一致），仅做分类标记 |
| `priority` | 否 | 优先级 | `P0` / `P1` / `P2` / `P3`，CLI 可按优先级过滤 |
| `tags` | 否 | 用例标签 | 逗号分隔；与 `<cases tags>` 合并后参与 `--tag` / `--exclude-tag` 过滤（v11.8.9） |
| `expect_fail` | 否 | 预期失败 | `是` / `否`（默认 `否`），标记为预期失败的用例失败时不计入 FAIL |
| `roam` | 否 | 是否允许显式漫游 | `是` / `否`（默认 `否`）。仅 UI 用例可设为 `是`：`component_type` 可为空或为 `界面`；非空且不是 `界面` 时抛 `SKI803` |

#### `<metadata>` 可选子元素

每个 `<case>` 可包含一个 `<metadata>` 子元素（位于 `<pre_process>` 之前），用于记录用例元信息：

| 属性 | 说明 |
|------|------|
| `created_by` | 创建者 |
| `created_at` | 创建时间 |
| `updated_by` | 最后修改者 |
| `updated_at` | 最后修改时间 |
| `success_rate` | 历史成功率 |
| `last_run` | 最后执行时间 |

```xml
<case execute="是" id="c001" title="登录测试">
  <metadata created_by="agent" created_at="2026-05-20" success_rate="95%"/>
  <test_case>
    <test_step action="type" model="Login" data="L001"/>
  </test_case>
</case>
```

#### 3.2.1 用例 ID 唯一性（v11.5.0）

`case.id` 只要求在**所属用例文件内**唯一（`execute="否"` 的用例也参与检查）；同一文件内出现重复 ID 时，解析阶段报 `SKI205 DuplicateCaseIdInFile`，错误信息会指出文件与重复的 ID。

**跨文件允许出现相同 ID**。用例的完整标识 = `case_file`（相对 `case/` 的 POSIX 路径）+ `case.id`，框架内部以 `{case_file}::{case_id}` 表示。这意味着：

- `plan/*.xml` 中的 `<case>` 引用需要同时给出 `file` 与 `id`（见 [§10.3](#103-创建测试计划)）；
- `result.xml` 中每条 `<result>` 会带上 `case_file`（见[附录：测试结果 XML](#附录测试结果-xmlresultxsd)），跨文件同 ID 的用例据此区分；
- `rodski run <file> --case-id <id>` 按"文件 + ID"定位单个用例（见 [§9.7](#97-运行命令)）；
- 命名建议见 [§2.3](#23-推荐命名规范v1150)。

### 3.3 三阶段执行顺序与失败语义

```
预处理（pre_process）→ 用例（test_case）→ 漫游（满足条件时可选）→ 后处理（post_process）
```

| 规则 | 说明 |
|------|------|
| 顺序 | 先执行完 `pre_process` 中所有步骤，再执行 `test_case`，最后执行 `post_process` |
| 预处理失败 | 跳过 **用例阶段**，**仍执行后处理** |
| **用例阶段失败** | **仍执行后处理**（保证 `close`、DB 清理等能跑） |
| 用例阶段成功且进入漫游 | 漫游同步执行后再进入后处理；后处理始终只执行一次，漫游 finding/失败不改变基础用例 PASS/FAIL |
| 后处理失败 | 整条用例记为失败 |

### 3.4 `scenario` 容器（v6.3.0）

`<scenario>` 是 `<test_case>` 内的步骤分组容器，用于把同一 case 的主链路拆成可命名、可依赖的验收片段。它不替代 `<case>`：一个 case 仍只有一个 `<test_case>`，`<scenario>` 只在该 `<test_case>` 内组织步骤。

```xml
<test_case>
  <!-- 裸 test_step 仍按原有逻辑执行 -->
  <test_step action="type" model="LoginForm" data="L001"/>

  <scenario id="S001" title="进入功能页" group="smoke" tag="nav,ui">
    <test_step action="type" model="NavMenu" data="N001"/>
  </scenario>

  <scenario id="S002" title="提交表单" group="smoke" tag="form" depends="S001">
    <test_step action="type" model="TestForm" data="T001"/>
    <test_step action="verify" model="TestForm" data="V001"/>
  </scenario>
</test_case>
```

| 属性 | 必需 | 说明 |
|------|------|------|
| `id` | 是 | scenario 在当前 case 内的唯一标识，用于日志、结果状态和 `depends` 引用 |
| `title` | 否 | scenario 标题，用于日志/报告展示 |
| `group` | 否 | 分组标签，如 `smoke`、`negative` |
| `tag` | 否 | 逗号分隔的标签列表，如 `smoke,p0` |
| `depends` | 否 | 逗号分隔的依赖 scenario id；第一版仅支持同一 case 内依赖 |

执行语义：

- `<test_case>` 中的裸 `<test_step>` 与 `<scenario>` 按书写顺序混合执行。
- `<scenario>` 内可继续使用 `<test_step>`、`<if>/<elif>/<else>`、`<loop>` 等已有步骤结构。
- `depends` 只判断同一 case 内已经执行过的 scenario：依赖未通过（`FAIL` 或 `SKIP`）时，当前 scenario 不执行并标记为 `SKIP`。
- scenario 失败会导致 case 失败；后处理阶段仍按原有语义执行。

### 3.5 `test_step` 属性（与旧版单行步骤含义相同）

| 属性 | 必需 | 说明 |
|------|------|------|
| `action` | 是 | 关键字名称，**必须为** `case.xsd` 中 `ActionType` 枚举值之一（见 [3.6](#36-action-与-casexsd-枚举一致)） |
| `model` | 否 | 模型名。type/verify/send/DB → 模型名；DB 要求该模型为 `type="database"`；navigate/close/wait 等可留空 |
| `data` | 否 | 数据引用或直接值。DataID / GlobalValue 引用 / URL / CSS 选择器 / 秒数等 |

### 3.6 `action` 与 `case.xsd` 枚举一致

下列取值与 `rodski/schemas/case.xsd` 中 `ActionType` **完全一致**（大小写敏感）；不在表内的字符串无法通过 XSD 校验。

| 取值 | 常见用途（简述） |
|------|------------------|
| `close` | 关闭浏览器 |
| `type` | UI 批量输入 |
| `verify` | 批量验证（UI / 接口 / DB）；默认 `strict`（UI / DB 模型的 `_verify` 行须包含模型全部字段），`match_mode="subset"` 只比较写出的字段；接口模型只比较 `_verify` 行中写出且模型已声明的字段，`status` 恒按 HTTP 状态码比较（[§5.7.3](#573-strict--subset-与-blank)）；任一比较字段不一致即步骤失败 |
| `wait` | 等待 |
| `navigate` | 打开 URL |
| `launch` | 启动桌面应用：`launch <Desktop模型> <DataID>`（模型 `driver_type="windows\|macos"`，数据行写 `app_path` / `app_name`）；移动端模型（`android\|ios\|harmony\|mobile`）数据行写包名等，可选 `restart` / `clear_data`（v11.15.0，[§14.2.1](#1421-用-launch-启动--重启--清数据v11150)）；Web 模型或 `model` 为空时只接受 http(s) URL，等同 `navigate`（[§13.2](#132-launch-关键字)） |
| `assert` | 图片 / 视频视觉断言：`data="assert[type=image\|video,reference=...,threshold=0.8]"`，相似度不足时步骤失败（[§8.1](#81-ui-操作关键字)）；值断言请用 `verify` |
| `upload_file` | 上传文件 |
| `clear` | 清空输入 |
| `get_text` | **已废弃**，请改用 `get` |
| `get` | 三模式取值：`get ModelName D001`（模型模式，推荐）/ `get #selector`（UI 选择器，低级补充）/ `get var_name`（命名访问） |
| `evaluate` | 执行 JS 表达式（**仅 Web**，逃生舱，结构化结果保留原类型）；`data="file:fun/js/x.js"` 引用模块内脚本（v11.6.0，见 [§8.7](#87-evaluate--逃生舱与-file-脚本v1160)） |
| `send` | 发 HTTP 请求 |
| `set` | 写入命名变量：`set \| key=value`，写入 context.named，**不进入 Return 历史**（[§7.5](#75-哪些关键字会产生-return-值)） |
| `DB` | 执行 SQL |
| `run` | 执行 `fun/` 下脚本 |
| `check` | 与 `verify` 等价（兼容） |
| `screenshot` | 截图 |

详细参数约定仍以 [第 8 节](#8-关键字手册) 为准。

> `<gui_step>`（v11.13.0）不是 `action` 取值，而是与 `<test_step>` 并列的步骤元素，见 [§18](#18-gui-agent-用例v11130)。17 个关键字不变。

### 3.7 用例示例

```xml
<cases>
  <!-- UI 登录测试 -->
  <case execute="是" id="c001" title="登录测试" description="验证登录" component_type="界面">
    <pre_process>
      <test_step action="navigate" model="" data="GlobalValue.DefaultValue.URL/login"/>
    </pre_process>
    <test_case>
      <test_step action="type" model="Login" data="L001"/>
      <test_step action="verify" model="Login" data="V001"/>
    </test_case>
    <post_process>
      <test_step action="close" model="" data=""/>
    </post_process>
  </case>

  <!-- DB 验证（仅 test_case 内一步也可） -->
  <case execute="是" id="c002" title="DB验证" description="查询验证" component_type="数据库">
    <test_case>
      <test_step action="DB" model="QuerySQL" data="Q001"/>
    </test_case>
  </case>

  <!-- 接口测试 -->
  <case execute="是" id="c003" title="API登录" description="接口测试" component_type="接口">
    <test_case>
      <test_step action="send" model="LoginAPI" data="D001"/>
      <test_step action="verify" model="LoginAPI" data="V001"/>
    </test_case>
  </case>
</cases>
```

### 3.8 控制流结构（if/elif/else/loop）

`case.xsd` 支持在 `<pre_process>`、`<test_case>`、`<post_process>` 及 `<scenario>` 内使用条件分支和循环容器。v11.4 起这些容器内还可放 `<business_call>`（调用业务模型，见[第 17 章](#17-业务模型business-modelv1140)），它同样不是关键字。这些结构**不是独立关键字**，不在 SUPPORTED 列表中。

#### `<if>` 条件分支

```xml
<test_case>
  <test_step action="send" model="QueryAPI" data="Q001"/>
  <if condition="${Return[-1].status} == 200">
    <test_step action="verify" model="QueryAPI" data="V001"/>
  <else>
    <test_step action="screenshot" data="error.png"/>
  </else>
  </if>
</test_case>
```

| 属性 | 必需 | 说明 |
|------|------|------|
| `condition` | 是 | 条件表达式，语法见下方「条件写法」 |

`<else>` 既可以写在 `<if>` 内部（如上例），也可以和 `<elif>` 一起作为**紧跟在 `</if>` 之后的兄弟元素**；需要多分支时用后一种写法：

```xml
<test_case>
  <test_step action="send" model="QueryAPI" data="Q001"/>
  <if condition="${Return[-1].status} == 200">
    <test_step action="verify" model="QueryAPI" data="V001"/>
  </if>
  <elif condition="${Return[-1].status} == 404">
    <test_step action="verify" model="QueryAPI" data="V404"/>
  </elif>
  <else>
    <test_step action="screenshot" model="" data="error.png"/>
  </else>
</test_case>
```

**条件写法**

| 类别 | 写法 | 说明 |
|------|------|------|
| Return 字段比较 | `${Return[-1].status} == 200`，或 `${Return[-1].status == 200}` | 两种写法等价；字段不存在时取空串；`Return[N]` 下标越界时条件按 False |
| 变量比较 | `${var} == v` | `var` 可以是 `set` 写入的变量或 `<loop var>` 的循环变量；只能作为比较的操作数，单独写 `${var}` 不会按真值判断 |
| 比较运算符 | `==` `!=` `>` `<` `>=` `<=` `contains` | `==` / `!=` / `contains` 按字符串比较；`>` `<` `>=` `<=` 按数值比较，两边无法转成数字时条件无法评估。属性里的 `<` 要写成 `&lt;` |
| 页面状态 | `element_exists(loc)`、`element_not_exists(loc)` | `loc` 写 `类型=值`（类型为 id/class/css/xpath/text/name/tag，如 `xpath=//button`），否则按 CSS 选择器处理 |
| 页面文字 | `text_contains(文字)`、`text_not_contains(文字)` | 读取页面文字时出错按 False |
| 上一步 verify | `verify_fail` | 上一个返回值是失败的 verify 结果时为 True |
| 逻辑组合 | `A AND B`、`A OR B`、`NOT A` | 不区分大小写；引号和括号内的 AND / OR 不拆分 |

**条件无法评估时（当前行为，可能调整）**：

- 引用了未定义的变量、`element_exists` 定位时出错、数值比较两边不是数字等情况，`<if>` 的条件按"无法评估"处理：记录警告并截图，**整个 `if/elif/else` 块都不执行**（包括 `else`），步骤不判失败。
- `<elif>` 的条件无法评估时只跳过这一个 `elif`，继续评估后面的 `elif`，都不成立时会执行 `else`。
- 无法识别的写法（不属于上表任何一类）按 **False** 处理，并记录警告"未知条件类型"。

因此不要依赖"条件写错就跳过"：执行日志中每个条件都有一行 `if (...) -> True` / `-> False` / `-> 评估失败（跳过）`，调试时据此确认分支走向。

**嵌套规则**：`<if>` 最多嵌套 2 层（外层 `<if>` 内可再嵌套一层 `<if>`，但第 2 层内不可再嵌套）。

#### `<loop>` 循环

```xml
<test_case>
  <loop range="1-5" var="i">
    <test_step action="type" model="ItemForm" data="D00${i}"/>
    <test_step action="verify" model="ItemForm" data="V00${i}"/>
  </loop>
</test_case>
```

| 属性 | 必需 | 说明 |
|------|------|------|
| `range` | 是 | 循环范围：`1-5` 为闭区间（1 到 5）；`1,2,3` 为逐个列举的取值列表（注意 `1,5` 只循环 1 和 5 两次） |
| `var` | 否 | 循环变量名，可在内部步骤的 `data` 中通过 `${var}` 引用（如 `D00${i}`） |

`<loop>` 内可以写 `<test_step>`、`<business_call>` 和 `<if>/<elif>/<else>`（v11.8.6），循环变量可直接用在条件里，如 `<if condition="${i} == 3">`。`<loop>` 内不能再嵌套 `<loop>`。

---

## 4. model.xml — 模型编写

### 4.1 文件结构

```xml
<?xml version="1.0" encoding="UTF-8"?>
<models>
  <model name="模型名称" type="ui" driver_type="web" servicename="">
    <element name="元素名称" interfacename="" group="" type="web">
      <type>元素类型</type>
      <location type="定位类型" item="">定位值</location>
      <desc>描述（可选）</desc>
    </element>
  </model>
</models>
```

#### `<model>` 属性

| 属性 | 必需 | 说明 | 取值 |
|------|------|------|------|
| `name` | 是 | 模型名称，必须与数据表名一致 | — |
| `type` | 否 | 模型类别（默认 `ui`） | `ui` / `interface` / `database` |
| `driver_type` | 否 | 驱动类型，决定使用哪个驱动执行 | `web` / `interface` / `windows` / `macos` / `android` / `ios` / `mobile`（平台无关移动端，见 [§15.2](#152-driver_typemobile)）/ `other` |
| `servicename` | 否 | 服务名（保留） | — |
| `connection` | 否 | 数据库连接组名（仅 `type="database"` 时使用） | GlobalValue 中的组名 |

### 4.2 元素属性说明

**与 `model.xsd` 一致**：`<element>` 上 **`name` 为唯一必填属性**；`type`（属性）、`interfacename`、`group` 均为可选。每个 `<element>` **至少有 1 个** `<location>` 子节点（`page` 元素、多定位器都按这个规则写）。

| 属性/子节点 | XSD | 实践建议 | 说明 |
|------------|-----|----------|------|
| `name` | **必填** | **必填** | 元素名称，**必须与数据表字段 name 一致**（区分大小写） |
| `type`（element 属性） | 可选 | Web/接口模型建议填 | 驱动类型：`web` / `interface` / `android` / `ios` / `mobile` / `other` 等，**不是**定位类型 |
| `<type>` 子节点 | 可选 | Web 常用 | UI 控件语义：input / button / select / text / textarea |
| `<location type="...">` | **必填（1..n）** | — | `location@type` 取值见 [4.3](#43-定位器类型完整)（`LocatorType`）；写多个时按 `priority` 依次尝试（[4.5](#45-多定位器格式自动切换)） |
| `<location frame="...">` | 可选 | 元素在 iframe 内时填写 | v11.6.0：定位 `<iframe>` 的 CSS 选择器，多层用 ` >> ` 串联，见 [4.3.5](#435-iframe-内元素locationframev1160) |
| `<desc>` | 可选 | — | 元素描述，便于维护 |

> `<element>` 上没有 `value` 属性；`<element name="x" type="id" value="..."/>` 这类旧的简化格式已移除（v5.4.0），XSD 校验和解析都会报错（见 [4.4](#44-简化格式--已移除v540)）。

### 4.3 定位器类型（完整）

定位器类型以 `rodski/schemas/model.xsd` 的 `LocatorType` 为准，分为传统定位器、页面属性定位器 `page`（v11.6.0）和视觉定位器三类。

#### 4.3.1 传统定位器

| type 值 | 转换规则 | 示例 |
|---------|---------|------|
| `id` | → id 属性选择器 | `<location type="id">username</location>` → `[id="username"]`（等价于 `#username`，id 含 `.`/`:` 或以数字开头也可用） |
| `class` | → CSS `.定位值`；多个类名空格分隔表示同时具备 | `<location type="class">btn-submit</location>` → `.btn-submit`；`btn primary` → `.btn.primary`（可直接照抄元素的 class 属性） |
| `css` | → 原样使用 | `<location type="css">input[name="user"]</location>` |
| `xpath` | → `xpath=值` | `<location type="xpath">//input[@id='user']</location>`；`(//a)[1]` 这类写法同样可用 |
| `text` | → Playwright `text=...` | `<location type="text">登录</location>` → `text=登录` |
| `tag` | → 标签名选择器 | `<location type="tag">button</location>` → `button`（匹配多个时取第一个） |
| `name` | name 属性选择器 | 按框架解析规则使用 |
| `static` | 静态字面量 | 常用于接口 `_method`、固定 URL 等 |
| `field` | 接口字段映射 | 常用于接口 body / query 字段名 |
| `page` | 页面属性（v11.6.0，仅 Web） | 值只能是 `url` / `title` / `path` / `dialog`，见 [4.3.4](#434-页面属性定位器-pagev1160) |

#### 4.3.2 视觉定位器

| type 值 | 格式 | 说明 | 示例 |
|---------|------|------|------|
| `vision` | 语义描述 | 用自然语言描述目标元素，由视觉感知后端（VLM）匹配 | `<location type="vision">登录按钮</location>` |
| `vision_image` | 参考图路径 | 截图与参考图做模板匹配（离线，不调用 AI） | `<location type="vision_image">img/login_btn.png</location>` |
| `ocr` | 文字识别 | 通过 OCR 识别文字定位 | `<location type="ocr">登录</location>` |
| `vision_bbox` | 坐标定位 | 直接使用坐标 `x1,y1,x2,y2` | `<location type="vision_bbox">100,200,150,250</location>` |

**视觉定位器说明**：

- **`vision` 语义定位器**：
  - 值为元素的语义描述（如「登录按钮」），不是图片路径
  - 需要配置视觉感知后端，见 [第 12 章](#12-视觉定位器vision--vision_bbox) 与 `VISION_LOCATION.md`
  - 适用于：动态 ID / class、无明显属性的元素

- **`vision_image` 图片模板定位器**：
  - 值为参考图路径；相对路径按 `model.xml` 所在目录（`model/`）解析，也可写绝对路径
  - 适用于：按钮图标、Logo、固定 UI 元素

- **`ocr` 文字定位器**：
  - 值为要识别的文字内容
  - 通过 OmniParser OCR 能力识别文字位置
  - 适用于：按钮文字、标签、链接文字

- **`vision_bbox` 坐标定位器**：
  - 值为坐标 `x1,y1,x2,y2`（逗号分隔）
  - 无需 AI 调用，性能最高
  - Web 用页面像素坐标，Desktop 用屏幕绝对坐标
  - 适用于：坐标固定的元素

#### 4.3.3 定位器格式约束

**格式规范**：
1. 所有定位器使用 `<location type="类型">值</location>` 格式
2. `type` 属性必须为 LocatorType 枚举值之一
3. 值写在 location 标签内容中
4. `<location>` 可选属性：`priority`、`platform`（android / ios）、`item`、`frame`（v11.6.0，iframe 内定位，见 4.3.5）

> **v6.7.6 起，model.xsd 不再接受旧格式（element@value、element@locator）。ModelParser 遇到旧格式会抛出明确错误。**

**正确示例**：
```xml
<!-- ✅ 正确：完整格式（唯一支持的格式） -->
<element name="loginBtn" type="web">
    <type>button</type>
    <location type="id">loginBtn</location>
</element>
```

**错误示例（已废弃的旧格式）**：

> ❌ 以下格式不再支持：
> - 简化属性格式：`type="定位类型" value="值"`
> - 已废弃的 locator 属性格式
>
> 所有定位器必须使用 `<location type="类型">值</location>` 子节点格式。

**示例对比**：
```xml
<!-- 同一个登录按钮，四种视觉定位方式 -->

<!-- 方式1: 语义描述 - 由视觉感知后端匹配 -->
<element name="loginBtn" type="web">
    <type>button</type>
    <location type="vision">登录按钮</location>
</element>

<!-- 方式2: 图片模板匹配 - 使用按钮截图（相对 model/ 目录） -->
<element name="loginBtn" type="web">
    <type>button</type>
    <location type="vision_image">img/login_btn.png</location>
</element>

<!-- 方式3: OCR文字识别 - 识别"登录"二字 -->
<element name="loginBtn" type="web">
    <type>button</type>
    <location type="ocr">登录</location>
</element>

<!-- 方式4: 坐标定位 - Agent探索后生成 -->
<element name="loginBtn" type="web">
    <type>button</type>
    <location type="vision_bbox">100,200,150,250</location>
</element>
```

#### 4.3.4 页面属性定位器 `page`（v11.6.0）

`page` 不定位 DOM 元素，而是把**页面属性**声明成模型元素，之后用普通 `verify` 断言。用它替代 `evaluate` 里的 `location.pathname` / `document.title` 断言。

| 值 | `verify` 读到的实际值 | 在 `type` 数据表中该字段填什么 |
|----|------------------------|-------------------------------|
| `url` | 当前完整 URL | `BLANK`（只读） |
| `title` | 页面标题 `document.title` | `BLANK`（只读） |
| `path` | URL 的路径部分，如 `/login.html`（不含域名、`?query`、`#hash`） | `BLANK`（只读） |
| `dialog` | 最近一次原生弹窗（alert / confirm / prompt）的文本；本用例还没出现过弹窗时为空字符串 | `accept` / `dismiss` / `accept:输入文本`（为**下一次**弹窗注册一次性处理器）；`BLANK` 不注册 |

**断言重定向后的路径与标题**：

```xml
<!-- model.xml -->
<model name="PageInfo" type="ui">
    <element name="currentPath" type="web">
        <location type="page">path</location>
    </element>
    <element name="pageTitle" type="web">
        <location type="page">title</location>
    </element>
</model>
```

| PageInfo_verify | currentPath | pageTitle |
|-----------------|-------------|-----------|
| V_LOGIN | `/login.html` | `登录` |
| V_ORDER | `{"$contains": "/order/"}` | `BLANK` |

```xml
<test_step action="navigate" model="" data="GlobalValue.Site.URL/protected.html"/>
<test_step action="verify" model="PageInfo" data="V_LOGIN"/>   <!-- 自动重试到跳转完成 -->
```

**原生弹窗（confirm / prompt）**：在模型里声明 `dialog` 元素，**排在触发弹窗的按钮之前**（`type` 按模型元素顺序执行，处理器要先注册）：

```xml
<model name="DialogPage" type="ui">
    <element name="dialog" type="web">
        <location type="page">dialog</location>
    </element>
    <element name="deleteBtn" type="web">
        <location type="id">deleteBtn</location>
    </element>
    <element name="status" type="web">
        <location type="id">status</location>
    </element>
</model>
```

| DialogPage | dialog | deleteBtn | status | 说明 |
|------------|--------|-----------|--------|------|
| D_ACCEPT | `accept` | `click` | `BLANK` | 点删除，确认弹窗 |
| D_DISMISS | `dismiss` | `click` | `BLANK` | 点删除，取消弹窗 |

prompt 弹窗填 `accept:输入文本`，例如 `accept:加急` 表示输入「加急」后确认（完整示例见 `rodski-demo/local/authoring/`）。

| DialogPage_verify | dialog | deleteBtn | status |
|-------------------|--------|-----------|--------|
| V_DELETED | `确认删除订单 ORD1?` | `BLANK` | `已删除` |

- 没注册处理器的弹窗按 `DefaultValue.DialogPolicy` 处理（默认 `fail`：该步骤立即失败，错误信息带弹窗文本，不会卡住），见 [§6.4](#64-waittime-与执行策略配置v1160)。
- 一次性处理器只对下一次弹窗生效；用例结束时自动清除。
- 不要再在 `evaluate` 里写 `window.confirm = () => true` 之类的垫片（`rodski case lint` 会给出 WARNING）。
- `page` 元素不能和其他定位器写在同一个 `<element>` 里，也不能加 `frame`；`$count` / `$exists` / `$visible` 不适用于 `page` 元素。

#### 4.3.5 iframe 内元素：`location@frame`（v11.6.0）

元素位于 `<iframe>` 内时，在 `<location>` 上加 `frame` 属性，值为定位该 iframe 的 **CSS 选择器**；多层嵌套用 ` >> ` 从外到内串联。读、写、计数都会在该 frame 内进行，不需要（也没有）「切换 frame」步骤。

```xml
<model name="PayFrame" type="ui">
    <element name="cardNo" type="web">
        <location type="css" frame="#payFrame">#cardNo</location>
    </element>
    <element name="payBtn" type="web">
        <location type="css" frame="#payFrame">#payBtn</location>
    </element>
    <!-- 两层嵌套 -->
    <element name="agree" type="web">
        <location type="id" frame="#outerFrame >> #termsFrame">agree</location>
    </element>
</model>
```

- `frame` 只对 `id` / `class` / `css` / `xpath` / `text` / `tag` / `name` 有效；视觉定位器和 `page` 不接受 `frame`。
- iframe 内元素在 `type` 数据行中支持 `click` / `double_click` / `right_click` / `hover` / `select【】` / `key_press【】` 和文本输入；写 `scroll` / `scroll【】` / `drag【】` 会直接报参数错误。
- iframe 找不到时按定位失败报错，错误信息指出是哪一层 frame。
- `switch_frame` 不是关键字，不能写在 `action` 中。

### ~~4.4 简化格式~~ — 已移除（v5.4.0）

> **⚠️ 已移除（v5.4.0）**：简化格式已从解析器中移除，不再支持。保留此节仅供历史参考。所有定位器必须使用 `<location>` 子节点格式（见 4.3、4.5）。

~~对于简单场景，也支持单行格式~~：

```xml
<!-- ❌ 已移除（v5.4.0）：此格式不再支持 -->
<!-- <element name="username" type="id" value="userName"/> -->
```

~~此格式下 **属性** `type` 为 **`LocatorType` 定位类型**（不是 `web`），`value` 为定位值；驱动语义由框架按场景处理（一般为 Web）。~~

### 4.5 多定位器格式（自动切换）

每个元素可定义多个定位器，失败时自动切换：

```xml
<element name="loginBtn" type="web">
    <type>button</type>
    <location type="id" priority="1">loginBtn</location>
    <location type="xpath" priority="2">//button[@class='login']</location>
    <location type="ocr" priority="3">登录</location>
</element>
```

**切换规则**：
1. 按 `priority` 从小到大依次尝试
2. 当前定位器定位失败时，自动切换到下一个
3. 所有定位器都失败时，抛出 `ElementNotFoundError`

**使用场景**：
- 传统定位器作为首选，视觉定位作为兜底
- 动态页面优先使用视觉定位
- 提高测试用例的健壮性

**`vision` 兜底顺序（v11.13.0，E-7）**：同一元素同时写了 `vision` 与 `id` / `css` / `xpath` 等定位器时，先试非 `vision` 定位器（用本元素的 AutoWait 预算），超时或驱动都不支持后才用 `vision` 兜底（新开一个 AutoWait 预算）。不写 `priority` 时同样如此（不再做融合裁决）；只有显式把 `vision` 的 `priority` 写得比所有非 GUI 定位器都小，才按作者顺序先试 `vision`。详见 `CORE_DESIGN_CONSTRAINTS.md` §2.5.4。

```xml
<element name="loginBtn" type="web">
    <location type="id">loginBtn</location>        <!-- 第一层 -->
    <location type="vision">蓝色的登录按钮</location> <!-- 第二层兜底 -->
</element>
```

### 4.6 核心约束：元素名 = 数据表字段名

```
model.xml 元素 name  ===  数据表 XML 的 field name
```

这是 `type`（批量输入）和 `verify`（批量验证）的运转基础。框架遍历模型元素时，用 `name` 去数据表中查找对应字段的值。

正确示例：

```xml
<!-- model.xml -->
<element name="username"><location type="id">userName</location></element>
<element name="password"><location type="id">password</location></element>
```

```xml
<!-- 数据表（CSV 的 Login.csv 或 data.sqlite 中的 Login 表） -->
<datatable name="Login">
  <row id="L001" remark="有效">
    <field name="username">admin</field>     ← name 与 model 一致
    <field name="password">admin123</field>  ← name 与 model 一致
  </row>
</datatable>
```

### 4.6 完整示例

```xml
<?xml version="1.0" encoding="UTF-8"?>
<models>
<model name="Login" servicename="">
    <element name="username" interfacename="" group="" type="web">
        <type>input</type>
        <location type="id" item="">username</location>
        <desc>用户名输入框</desc>
    </element>
    <element name="password" interfacename="" group="" type="web">
        <type>input</type>
        <location type="id" item="">password</location>
        <desc>密码输入框</desc>
    </element>
    <element name="loginBtn" interfacename="" group="" type="web">
        <type>button</type>
        <location type="id" item="">login-btn</location>
        <desc>登录按钮</desc>
    </element>
</model>
</models>
```

---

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

## 6. GlobalValue XML — 全局变量

### 6.0 什么时候用全局变量

**判断标准：这个值是否"换一个环境就要改"，或者"整个模块共用、与单条用例无关"。** 是，就放 `globalvalue.xml`；否，就放数据表（CSV 或 `data.sqlite`）或运行时变量。

**该用全局变量**

| 场景 | 例子 | 推荐组名 |
|------|------|----------|
| 随环境变化的地址 | 站点 URL、API 基址、第三方回调地址 | `DefaultValue.URL` 或按系统分组（如 `Site.URL`、`Api.BASE_URL`） |
| 与环境绑定的账号 | 测试环境的登录名、租户号（密码见下方"不该用"） | `Account` |
| 数据库连接 | 连接类型、地址、库名（被数据库模型的 `connection` 引用） | 与模型 `connection` 同名的组，如 `order_db` |
| 移动端设备与应用 | `Platform`、`UDID`、`AppPackage`、`BundleId`、Appium 地址 | `Mobile` |
| 模块内多个用例共享、且随环境变化的常量 | 默认门店编码、默认币种 | 按业务命名的组 |
| 框架执行策略 | `WaitTime`、`AutoWait`、`DialogPolicy`、`SessionMode`、`EvidenceMode`（见 [§6.3](#63-框架内置全局变量)、[§6.4](#64-waittime-与执行策略配置v1160)） | 固定为 `DefaultValue` |

**不该用全局变量**

| 值 | 应该放在 | 原因 |
|----|----------|------|
| 某条用例的输入数据、期望值 | CSV 或 `data.sqlite` 的数据表 / `_verify` 表 | 用例数据要跟用例一起维护、按 DataID 引用（[§5](#5-数据表--测试数据编写)） |
| 运行时产生的值（订单号、token、接口返回字段） | `set` / `get` 命名变量、`${Return[-N]}`、模型 `auto_capture` | 每次运行都不同，写死在全局变量里会过期 |
| 生产环境或个人的真实密码、密钥 | 不要写进任何被提交的文件；使用测试环境专用账号 | 避免把敏感信息提交进仓库（CORE §16.2）。测试账号的密码需要放进 globalvalue 时写 `ENC:v1:` 密文（v11.15.0，见 [§6.6](#66-密码用密文v11150)） |
| 只有一两条用例用到的常量 | 这些用例自己的数据行 | 全局变量越少越好找，不要把它当"公共常量池" |

**换环境只改 globalvalue**：用例、模型、数据表里凡是涉及环境的值都用 `GlobalValue.组名.变量名` 引用，切换 beta / ci / prod 时只替换 `globalvalue.xml`，其余文件不动（`rodski-skill--switch-rodski-env` 就是按这个约定工作的）。

```xml
<!-- beta 环境 -->
<globalvalue>
  <group name="DefaultValue">
    <var name="URL" value="https://beta.example.com"/>
    <var name="WaitTime" value="0"/>          <!-- 毫秒 -->
    <var name="AutoWait" value="5000"/>       <!-- 毫秒：查找测试对象的自动等待上限；不设置默认 10000，0 = 关闭 -->
  </group>
  <group name="Account">
    <var name="Admin" value="qa_admin"/>
  </group>
  <group name="order_db">
    <var name="type" value="mysql"/>
    <var name="host" value="beta-db.example.com"/>
  </group>
</globalvalue>
```

```xml
<!-- 用例与数据表中只引用，不写死地址 -->
<test_step action="navigate" model="" data="GlobalValue.DefaultValue.URL/login"/>
```

数据表字段值同样可以写 `GlobalValue.Account.Admin`；数据库模型写 `connection="order_db"`，连接信息由同名组提供。

### 6.1 文件格式

全局变量文件固定命名为 `globalvalue.xml`，存放在 `data/` 目录下。

**与 `globalvalue.xsd` 一致**：全文件内 **`<group name="...">` 不得重名**；同一 `<group>` 内 **`<var name="...">` 不得重名**；每个 `<var>` 必须同时有 `name` 与 `value` 属性。

```xml
<?xml version="1.0" encoding="UTF-8"?>
<globalvalue>
  <group name="DefaultValue">
    <var name="URL" value="http://127.0.0.1:5555"/>
    <var name="WaitTime" value="0"/>           <!-- 毫秒；0 = 不做固定等待 -->
    <var name="AutoWait" value="5000"/>        <!-- 毫秒；自动等待：所有查找测试对象步骤的等待上限 -->
    <var name="DialogPolicy" value="fail"/>
    <var name="SessionMode" value="shared_browser"/>
    <var name="EvidenceMode" value="full"/>
  </group>
  <group name="sqlite_db">
    <var name="type" value="sqlite"/>
    <var name="database" value="demo.db"/>
  </group>
  <group name="Roam">
    <var name="Enabled" value="否"/>
    <var name="MaxVariantsPerCase" value="5"/>
    <var name="MaxDurationSeconds" value="120"/>
    <var name="MinConfidenceToAct" value="0.6"/>
    <var name="MaxTokenBudget" value="20000"/>
    <var name="MaxCostUsd" value="0.5"/>
  </group>
</globalvalue>
```

### 6.2 引用语法

```
GlobalValue.组名.变量名
```

示例：

```
GlobalValue.DefaultValue.URL          → "http://127.0.0.1:5555"
GlobalValue.DefaultValue.WaitTime     → "0"
```

### 6.3 框架内置全局变量

| 组名 | Key | 说明 | 示例值 |
|------|-----|------|--------|
| DefaultValue | URL | 测试环境地址。仅供 `GlobalValue.DefaultValue.URL` 引用，`navigate` 不会自动拼接它；`kind="load"` 压测计划把它当默认 host（未设置时为 `http://localhost`） | http://127.0.0.1:5555 |
| DefaultValue | WaitTime | 每步执行后的固定等待，单位**毫秒**（v11.6.0 起；旧值 ≤30 暂按秒兼容并告警） | 0 |
| DefaultValue | AutoWait | **自动等待**：所有驱动、所有查找测试对象步骤（`type` 每个字段、`verify`、`get`、`clear`、`upload_file`、视觉定位）的等待上限，单位**毫秒**，每 1000ms 探测一次；`0` = 关闭自动等待 | `10000`（不设置或空值，v11.10.0） |
| DefaultValue | DialogPolicy | 未注册处理器的原生弹窗：`accept` / `dismiss` / `fail`（v11.6.0） | fail |
| DefaultValue | RunTimeout | `run` 外部脚本的超时，单位**秒**；单步可用 `test_step` 的 `timeout` 属性覆盖（v11.12.0，见 [§8.6](#86-run--沙箱代码执行)） | `300`（不设置） |
| DefaultValue | SessionMode | 浏览器会话：`isolated` / `shared_browser` / `shared_session`（v11.6.0） | isolated |
| DefaultValue | EvidenceMode | 截图证据：`full` / `concise`（v11.6.0） | full |
| DefaultValue | Platform | `driver_type="mobile"` 模型的平台回退值：`Mobile.Platform` 未设置时才读取，都没有时为 `android`（见 [§14.3](#143-mobile-globalvalue-配置)） | android / ios / harmony |
| Roam | Enabled | 漫游全局开关；只有 `是` 才允许显式漫游 | 是 / 否 |
| Roam | MaxVariantsPerCase | 单个基础用例最多执行的漫游变体数 | 5 |
| Roam | MaxDurationSeconds | 单个漫游会话时长上限（秒） | 120 |
| Roam | MinConfidenceToAct | 自动执行动作的最低置信度 | 0.6 |
| Roam | MaxTokenBudget | 自定义/后续 LLM 引擎 token 上限；核心默认引擎不使用 LLM | 20000 |
| Roam | MaxCostUsd | 自定义/后续 LLM 引擎成本上限（美元） | 0.5 |

> `DefaultValue.BrowserType`、`DefaultValue.Headless` 框架**不读取**：浏览器由 CLI `--browser chromium|firefox|webkit` 决定（默认 chromium），无头模式由 `--headless` 决定（见 [§9.7](#97-运行命令)）。旧配置里保留这两个变量不会报错，但不会生效。

### 6.4 WaitTime 与执行策略配置（v11.6.0）

#### 6.4.1 WaitTime — 步骤固定等待（单位：毫秒）

设置 `DefaultValue.WaitTime` 后，框架在**每个步骤执行完成后**固定等待指定**毫秒**数。`<cases step_wait="...">` 同样是**毫秒**，写了就覆盖 `WaitTime`。

| 关键字 | 是否应用 WaitTime |
|--------|-----------------|
| navigate / type / verify / send 等 | 是 |
| wait | 否（wait 自身已包含等待） |
| close | 否（浏览器已关闭） |

**推荐 `WaitTime=0`**：交互等待由自动等待 `AutoWait`（元素出现即继续，含 `verify` 自动重试，见 [§6.4.2](#642-autowait--自动等待单位毫秒)）负责，固定等待只用于演示或录屏。固定等待会按步数线性累加：20 步 × 1000ms = 每个用例多 20 秒。`WaitTime > 0` 或用例里出现数字字面量 `wait` 时，`rodski case lint` 会给出 WARNING 并估算耗时。

**单位迁移（v11.6.0 之前 WaitTime 按秒解析）**：

| 写法 | v11.6.0 起的解释 |
|------|------------------|
| `0` | 不等待 |
| `1` ~ `30`（旧写法） | **过渡期按秒**解释（`1` = 1 秒），并打印一次弃用告警：提示 WaitTime 已改为毫秒，请改写（如 `1` → `1000`） |
| `> 30` | 按毫秒解释（`500` = 0.5 秒） |

请尽快把旧值改写为毫秒；过渡兼容会在后续版本移除。

#### 6.4.2 AutoWait — 自动等待（单位：毫秒）

**所有驱动（Web / Android / iOS / 桌面视觉）的所有查找测试对象的步骤**都自动等待，上限就是 `AutoWait`。

| 写法 | 含义 |
|------|------|
| 不设置 / 空值 | **默认最多等待 10000 毫秒**（v11.10.0；`rodski init` 模板显式写 `10000`） |
| `0` | **关闭自动等待**：每个定位器只尝试一次，找不到立即失败 |
| 正整数，如 `5000` | 最多等待 5000 毫秒 |

等待期间**每 1 秒探测一次**目标是否出现（第一次立即探测）。v11.7.1 ~ v11.9.0 中"不设置 = 不自动等待"已取消：需要"找不到立即失败"的模块请显式写 `0`。
单位与 `WaitTime`、`step_wait` 一致，都是毫秒。

| 步骤 | 自动等待什么 |
|------|-------------|
| `type`（单字段 / 批量） | **每一个字段**的目标元素出现并可操作后再输入 / `click` / `select【】` / `hover` / `double_click` / `right_click`；每个字段独立计时 |
| `verify` / `check`（UI） | 反复读取直到全部字段匹配（[§5.7.2](#572-ui-verify-自动重试替代-wait)） |
| `get` / `get_text` | 元素出现即读；读不到则失败 |
| `clear` / `upload_file` | 目标元素出现并可操作 |
| 视觉定位 `vision` / `ocr` / `vision_image` | 每轮重新截图匹配（与其他定位器同为每 1 秒一轮） |

- **命中即走**：元素已经就绪时不会多等；只有找不到时才等待。
- **多个 `<location>` 共享一份预算**：第 1 个定位器找不到会立即试第 2 个，失败耗时 ≈ 1 × `AutoWait`。
- **不掩盖失败**：元素一直被遮挡、disabled 或不出现时，约 `AutoWait` 后失败（SKI326），报错形如
  `元素 Login.submitBtn 在 AutoWait=5000ms 内未找到；每 1000ms 探测一次，共探测 6 次；尝试定位器: id=submit；最后错误: ...`。
  没有配置 `AutoWait` 时写作 `AutoWait=10000ms（未设置，使用默认值）`，并附一行配置提示。
- 不受影响：`navigate` 的页面加载、`wait` 关键字、`WaitTime` / `step_wait`、接口 / DB `verify`。
- 页面确实慢（如报表 8 秒才出来）时调大：`<var name="AutoWait" value="12000"/>`；**不要**在用例里插 `wait`。
- 11.6.0 开发期曾叫 `VerifyTimeout`（单位秒）；配置里如果还写着 `VerifyTimeout`，执行前会报错并提示改为 `AutoWait`。
- `config.json` 中的 `smart_wait_*` / `element_wait_timeout` 从未生效，v11.7.0 已删除（仍存在时打印一次废弃警告）。

#### 6.4.3 DialogPolicy — 未预期的原生弹窗

| 取值 | 行为 |
|------|------|
| `fail`（默认） | 出现未注册处理器的弹窗时，该步骤立即失败，错误信息包含弹窗文本；不会卡住等待，也不会静默吞掉 |
| `accept` | 自动确认（prompt 按其默认值确认） |
| `dismiss` | 自动取消 |

需要对某一次弹窗做特定处理时，用 `page=dialog` 元素注册一次性处理器，见 [4.3.4](#434-页面属性定位器-pagev1160)。

#### 6.4.4 SessionMode — 浏览器会话复用

| 取值 | 行为 | 隔离性 |
|------|------|--------|
| `isolated`（默认） | 每个用例启动一次浏览器 | 完全隔离 |
| `shared_browser`（推荐） | 整个 run 只启动一次浏览器，每个用例新建独立 context；用例里的 `close` 只关闭本用例的 context | cookie / localStorage / 页面按用例隔离 |
| `shared_session` | 所有用例共用同一个页面（相当于以往不写 `close`） | 不隔离 |

CLI `--session-mode` 可临时覆盖。配合登录态复用（[§8.8](#88-登录态复用save_auth_state--use_auth_statev1160)）可以省掉每个用例的 UI 登录。

#### 6.4.5 EvidenceMode — 截图证据模式

| 取值 | 行为 |
|------|------|
| `full`（默认） | 每步截图 + 失败截图 |
| `concise` | 只在步骤失败时截图（与失败截图相同的处理方式），不产生逐步截图 |

- 两种模式下**录像不受影响**：是否录像仍由 `--record` / `recording` 配置决定。
- `result.xml` 与 HTML 报告会标注本次使用的模式，避免误以为截图丢失。
- CLI `--evidence full|concise` 可临时覆盖。步数多、只关心失败现场时用 `concise` 节省时间；排查偶发问题时保持 `full` 并开启录像。

**非法取值**（如 `DialogPolicy=yes`）会在执行开始前报错并列出合法取值。优先级：CLI 参数 > `globalvalue.xml` > 默认值。

### 6.5 数据库连接配置

DB 关键字最终仍通过 `globalvalue.xml` 中的组读取数据库连接参数，但引用路径已调整为：

1. Case 中 `model` 填数据库模型名（如 `QuerySQL`）
2. 数据库模型通过 `connection="sqlite_db"` 指向连接组
3. 框架再到 `globalvalue.xml` 中读取 `sqlite_db` 组参数

| 组名 | Key | 说明 |
|------|-----|------|
| sqlite_db | type | 数据库类型：sqlite / mysql / postgresql / sqlserver（默认 sqlite） |
| sqlite_db | host | 主机地址（sqlite 不需要；默认 localhost） |
| sqlite_db | port | 端口号（sqlite 不需要） |
| sqlite_db | database | 数据库名或文件路径；SQLite 的相对路径按**测试模块目录**解析（如 `demo.db`） |
| sqlite_db | username | 用户名 |
| sqlite_db | password | 密码 |

因此，Case XML 中 DB 关键字的 `model` 属性**不再**填写连接组名，而是填写数据库模型名。

`password` 可以写 `ENC:v1:` 密文（v11.15.0，§6.6），建连时解密。

### 6.6 密码用密文（v11.15.0）

登录密码、数据库密码等不要明文写进 `globalvalue.xml` 或数据表，改写成 `ENC:v1:` 密文（契约见 CORE §4.8）。

**1. 准备密钥**（每个执行环境一次；密钥不要提交进仓库）

```bash
rodski secret gen-key                      # 输出一把 44 位密钥
export RODSKI_SECRET_KEY='<上一步的密钥>'   # 或保存到 ~/.rodski/secret.key（权限 600），或用 RODSKI_SECRET_KEY_FILE 指向密钥文件
```

读取顺序：`RODSKI_SECRET_KEY` → `RODSKI_SECRET_KEY_FILE` → `~/.rodski/secret.key`。轮换密钥时写成 `新密钥,旧密钥`：新密钥加密，新旧都能解密。

**2. 加密并写入 globalvalue**

```bash
rodski secret encrypt                      # 终端下交互输入（不回显、输两次）
printf '%s' "$PW" | rodski secret encrypt  # 或从管道读入
```

```xml
<group name="Account">
  <var name="Admin" value="qa_admin"/>
  <var name="Password" value="ENC:v1:gAAAAABn...（整段密文）"/>
</group>
```

**3. 在数据表里引用**（推荐引用 GlobalValue，也可以直接把密文填进单元格）

| DataID | username | password |
|--------|----------|----------|
| L001 | GlobalValue.Account.Admin | GlobalValue.Account.Password |

**4. 运行前自检**：`rodski secret check <module>` 用当前密钥逐个试解模块里的密文，只输出位置和 OK / 失败，不输出明文。

规则：

- 只有**整个值**以 `ENC:v1:` 开头才算密文。
- 用到该值的步骤才解密：缺密钥或密钥不对时，只有该步骤失败（SKI103，中文说明，不含密文），其他步骤照常执行。
- 解密后的明文在日志、`result.xml`、`execution_summary.json`、HTML 报告、`--output` / `--format json` 结果中一律显示为 `***`（4 个字符以下的短值不做替换）；截图、录屏不做处理。
- `run` 脚本拿到的 `GlobalValue` 仍是密文。
- `rodski case lint` 对名字含 `password` / `passwd` / `pwd` / `密码` 的变量或字段写明文时给出 WARNING：「建议改为密文（rodski secret encrypt）」。

---

## 7. 数据引用与变量解析

### 7.1 解析顺序

框架在执行步骤前，对 Case XML `data` 属性的值按以下顺序解析：

1. **GlobalValue 引用**：`GlobalValue.组名.变量名` → 替换为对应值
2. **数据表字段引用**：`表名.DataID.字段名` → 替换为数据表中的值
3. **Return 引用**：`Return[-1]` / `Return[0]` → 替换为步骤返回值

### 7.2 支持的引用格式

| 格式 | 说明 | 示例 |
|------|------|------|
| `GlobalValue.组名.Key` | 全局变量 | `GlobalValue.DefaultValue.URL` |
| `表名.DataID` | 整行数据（用于 type/verify） | `Login.L001` |
| `表名.DataID.字段名` | 单个字段值 | `Login.L001.username` |
| `${Return[-1]}` | 上一步返回值 | 写在**数据表 field**中 |
| `${Return[-2]}` | 上上步返回值 | 写在**数据表 field**中 |
| `${Return[0]}` | 第一步返回值 | 写在**数据表 field**中 |

### 7.3 Return 引用的正确用法

Return 引用**只应出现在数据表 XML 的 field 值中**，不要写在 Case XML 的 `data` 属性。

原因：Case XML `data` 属性中如果写 `${Return[-1]}`，会在进入关键字前被替换成字符串，导致 verify 无法走批量验证模式。

正确做法：

```xml
<!-- 数据表（CSV 或 data.sqlite）中的 UI 验证表 -->
<datatable name="OrderDetail_verify">
  <row id="V001" remark="验证订单号">
    <field name="orderNo">ORD-20260411-001</field>
  </row>
</datatable>
```

```xml
<!-- Case XML：verify 作为 test_case 内一步 -->
<test_case>
  <test_step action="verify" model="OrderDetail" data="V001"/>
</test_case>
```

> **注意**：如果 verify 的模型是 UI 模型，期望值可以引用 `${Return[-N]}`（跨源比对）；但接口/DB 模型的 `_verify` 表**禁止**使用 `${Return[-1]}`，详见 [7.4 节](#74-verify-数据表中禁止自引用)。

**与动态步骤（规划）**：若未来支持「CLI/运行时插入步骤」，`${Return[-1]}` 仍表示**固定步骤**管线中的「上一步」；**不要**在数据表中用 `${Return}` 引用仅由动态步骤产生的数据。详见 **[§10](#10-固定与动态测试步骤规划)** 与《核心设计约束》第 8 节。

### 7.4 verify 数据表中禁止自引用

接口和数据库模型的 `_verify` 数据表中**禁止**使用 `${Return[-1]}`。

原因：verify 对接口/DB 模型自动从 `Return[-1]` 读取实际值。如果期望值也引用 `Return[-1]`，
等于自己跟自己比较，断言永远通过，无法发现问题。

| 场景 | 期望值 | 结论 |
|------|--------|------|
| 接口/DB verify + `${Return[-1]}` | 自引用 | **禁止** |
| 接口/DB verify + 字面值 `"demo_token"` | 真正断言 | **正确** |
| UI verify + `${Return[-2].token}` | 跨源比对 | **允许** |

### 7.5 哪些关键字会产生 Return 值

| 关键字 | 返回值内容 |
|--------|-----------|
| get / get_text | 元素文本（get_text 已废弃，请使用 get） |
| verify | 批量验证时的实际值字典 |
| assert | 视觉断言结果字典（`matched`、`similarity` 等） |
| type（批量模式） | 本次输入使用的完整数据行 |
| send | HTTP 响应（含 `status` 状态码 + 响应体字段） |
| DB | query → 结果集列表；execute → 受影响行数 |
| run | 脚本 stdout 输出（自动尝试 JSON 解析） |

> **`set` 不在上表** —— `set` 只命名变量，**不产生 Return 值**，也不改变 `${Return[-N]}`
> 的指向。所以下面这种写法是安全的：`set` 之后的 `verify` 读到的实际值仍是 `send` 的响应。
>
> ```xml
> <test_step action="send" model="LoginAPI" data="L001"/>
> <test_step action="set" model="" data="auth_token=${Return[-1].token}"/>
> <test_step action="verify" model="LoginAPI" data="V001"/>
> <!-- verify 比较的实际值来自 send 的响应，不是 auth_token；
>      LoginAPI_verify.V001 只写字面期望值（如 status=200），不写 ${Return[-1]}（见 7.4） -->
> ```
>
> 反过来说：**不要**用 `${Return[-1]}` 去读刚才 `set` 的值 —— 用 `${auth_token}` 或
> `get | | auth_token`。

### 7.6 推荐：使用 set/get 命名变量

推荐使用 `set`/`get` 命名变量作为步骤间数据传递的首选方式：

**推荐写法（set/get 命名变量）：**

```xml
<!-- 保存接口返回的 token -->
<test_step action="send" model="LoginAPI" data="L001"/>
<test_step action="set" model="" data="auth_token=${Return[-1].token}"/>

<!-- 在后续步骤中使用命名变量 -->
<test_step action="send" model="OrderAPI" data="O001"/>
<!-- 数据表中: <field name="_header_Authorization">Bearer ${auth_token}</field> -->
```

**进阶写法（Return 索引）：**

Return 索引适合步骤紧邻且无歧义的场景：

```xml
<test_step action="send" model="LoginAPI" data="L001"/>
<test_step action="send" model="OrderAPI" data="O001"/>
<!-- 数据表中 OrderAPI.O001: <field name="_header_Authorization">Bearer ${Return[-1].token}</field> -->
<!-- 注意：接口 / DB 模型的 _verify 表中不能写 ${Return[-1]}（见 7.4） -->
```

**为什么推荐 set/get？**

- **可读性更好**：`${auth_token}` 比 `${Return[-3].token}` 更清晰
- **更稳定**：插入新步骤不会导致 Return 索引偏移
- **适合 AI Agent 生成**：减少索引计算错误

> **注意**：Return 索引仍然完全支持，不会被废弃。set/get 是推荐的首选方式，Return 索引是合法的进阶用法。

#### 7.6.1 `set` 的三种读法

`set | | key=value` 写入的变量可以从三个地方读到：

| 读法 | 写法 | 适用场景 |
|------|------|---------|
| 模板引用 | 数据表字段值里写 `${key}` | 最常用，推荐 |
| `get` 关键字 | `<test_step action="get" model="" data="key"/>` | 需要把值放进 Return 链时 |
| `get` 的 model 模式 | `<test_step action="get" model="M" data="D001"/>` | 读 UI 模型各元素文本（返回 dict） |

`get` 的返回值**会**进入 Return 历史（见 7.5 节表格）；`set` 不会。

#### 7.6.2 `set` 的表达式能力

`set` 的 `data` 属性支持纯函数类内置函数，可直接做分步表达式：

```xml
<test_step action="set" model="" data="raw=Hello"/>
<test_step action="set" model="" data="up=${toUpperCase(${raw})}"/>
<test_step action="set" model="" data="enc=${encodeURI(${up})}"/>
```

**数据生成类函数（`random` / `date` / `timestamp*`）不能写在 `set` 里** —— 会导致用例
不可复现（重跑、`loop` 迭代都会重新求值）。这类数据请放在数据表（CSV 或 `data.sqlite`）字段值中：

```sql
-- ✅ 数据表字段值中允许
username: user_${random(int, 4)}
```

```xml
<!-- ❌ 会报错：Case XML data 属性中不允许数据生成类函数 -->
<!-- <test_step action="set" model="" data="u=user_${random(int, 4)}"/> -->
```

详见《核心设计约束》§4.4.6 规则 5，以及本文 7.7 节。

### 7.7 内置函数

内置函数语法为 `${函数名(参数...)}`，**能写在哪儿取决于它是否可复现**：

| 类别 | 函数 | 数据表字段值 | Case XML `data` 属性 |
|------|------|:---:|:---:|
| **数据生成** | `random` `date` `timestamp` `timestamp_ms` `timestamp36` | ✅ | ❌ **报错** |
| **纯函数** | `encodeURI` `encodeURIComponent` `urlencode` `decodeURI` `toUpperCase` `toLowerCase` `upper` `lower` `toString36` `concat` | ✅ | ✅ |

本节余下部分讲**数据生成类**（它们占绝大多数用法）；纯函数类的用例层写法见 7.6.2。

#### `${random(type, ...)}` — 随机数据

| 写法 | 结果示例 | 说明 |
|------|----------|------|
| `${random(int, 1000, 9999)}` | `3847` | 指定范围的随机整数 |
| `${random(int, 4)}` | `3847` | 4 位随机整数 |
| `${random(float, 10.00, 999.99)}` | `156.73` | 随机浮点数 |
| `${random(str, 6)}` | `aB3kP9` | 6 位随机字母数字 |
| `${random(digits, 8)}` | `03847291` | 8 位纯数字 |
| `${random(phone)}` | `13812345678` | 随机中国手机号 |
| `${random(email)}` | `a3k9pm@test.com` | 随机邮箱 |
| `${random(choice, A, B, C)}` | `B` | 从候选值中随机选一个 |
| `${random(uuid)}` | `550e8400-e29b-...` | UUID v4 |

#### `${date(type, ...)}` — 时间数据

| 写法 | 结果示例 | 说明 |
|------|----------|------|
| `${date(now)}` | `2026-05-12 14:30:00` | 当前日期时间 |
| `${date(now, %Y%m%d_%H%M%S)}` | `20260512_143000` | 自定义格式 |
| `${date(today)}` | `2026-05-12` | 当前日期 |
| `${date(today, %Y%m%d)}` | `20260512` | 紧凑日期 |
| `${date(time)}` | `14:30:00` | 当前时间 |
| `${date(timestamp)}` | `1778745000` | Unix 时间戳（秒） |
| `${date(timestamp_ms)}` | `1778745000123` | Unix 时间戳（毫秒） |
| `${date(offset, 30)}` | `2026-06-11` | 30 天后 |
| `${date(offset, -7)}` | `2026-05-05` | 7 天前 |
| `${date(offset, -2h)}` | `2026-05-12 12:30:00` | 2 小时前 |
| `${date(offset, -2h, %H:%M)}` | `12:30` | 2 小时前，自定义格式 |

#### 字符串拼接

函数可出现在字段值任意位置，前后拼接静态文本：

```sql
-- 唯一用户名
INSERT INTO rs_field VALUES ('RegisterAPI', 'D001', 'username', 'user_${random(int, 4)}');

-- 测试邮箱
INSERT INTO rs_field VALUES ('RegisterAPI', 'D001', 'email', 'test_${random(str, 6)}@example.com');

-- 订单号 = 前缀 + 日期 + 随机数
INSERT INTO rs_field VALUES ('OrderAPI', 'D001', 'order_no', 'ORD_${date(today, %Y%m%d)}_${random(digits, 4)}');

-- 有效期
INSERT INTO rs_field VALUES ('OrderAPI', 'D001', 'expire_date', '${date(offset, 30)}');

-- 交易流水号
INSERT INTO rs_field VALUES ('PayAPI', 'D001', 'txn_no', 'TXN${date(today, %Y%m%d)}${random(digits, 8)}');
```

#### 注意事项

- 内置函数**只在数据表字段值中生效**，不要写在 Case XML 的 `data` 属性中
- 每次执行时重新计算，不缓存结果
- 不支持嵌套调用（如 `${random(int, ${date(...)})}`）
- 需要字面量 `${` 时使用 `$${` 转义

---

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

## 9. 完整示例

### 9.1 项目结构

```text
rodski-demo/demosite/full/
├── model/
│   └── model.xml
├── case/
│   └── demo_case.xml
├── data/
│   ├── globalvalue.xml
│   ├── _tables.csv + Login.csv  (CSV 格式，推荐)
│   └── data.sqlite  (旧格式，二选一)
├── fun/
└── result/
```

### 9.2 model.xml

```xml
<?xml version="1.0" encoding="UTF-8"?>
<models>
<model name="Login" servicename="">
    <element name="username" type="web">
        <type>input</type>
        <location type="id">username</location>
    </element>
    <element name="password" type="web">
        <type>input</type>
        <location type="id">password</location>
    </element>
    <element name="loginBtn" type="web">
        <type>button</type>
        <location type="id">login-btn</location>
    </element>
</model>
</models>
```

### 9.3 globalvalue.xml

```xml
<?xml version="1.0" encoding="UTF-8"?>
<globalvalue>
  <group name="DefaultValue">
    <var name="URL" value="http://127.0.0.1:5555"/>
    <var name="WaitTime" value="0"/>
  </group>
  <group name="sqlite_db">
    <var name="type" value="sqlite"/>
    <var name="database" value="demo.db"/>
  </group>
</globalvalue>
```

### 9.4 数据表（CSV 或 data.sqlite）

所有测试数据（输入表和验证表）存储在当前模块的数据格式中（推荐 CSV：`data/_tables.csv` + `data/<表名>.csv`；旧格式 `data/data.sqlite`；同一模块二选一）。输入表 `table_kind='data'`，验证表 `table_kind='verify'`。

CSV 示例见 §5.2 方式二；旧格式迁移命令 `rodski data import <module>`，格式互转 `rodski data convert <module> --to csv|sqlite`。

### 9.6 demo_case.xml（用例）

```xml
<?xml version="1.0" encoding="UTF-8"?>
<cases>
  <case execute="是" id="c001" title="登录" description="验证登录" component_type="界面">
    <pre_process>
      <test_step action="navigate" model="" data="GlobalValue.DefaultValue.URL/login"/>
    </pre_process>
    <test_case>
      <test_step action="type" model="Login" data="L001"/>
      <test_step action="verify" model="Login" data="V001"/>
    </test_case>
    <post_process>
      <test_step action="close" model="" data=""/>
    </post_process>
  </case>

  <case execute="是" id="c002" title="数据库查询" description="验证 DB 新语法" component_type="数据库">
    <test_case>
      <test_step action="DB" model="QuerySQL" data="Q001"/>
    </test_case>
  </case>
</cases>
```

### 9.7 运行命令

```bash
# 方式1：指定 case XML 文件
rodski run rodski-demo/demosite/full/case/demo_case.xml

# 方式2：指定 case 目录（递归执行该目录下所有 XML，任意层级，v11.5.0 起）
rodski run rodski-demo/demosite/full/case/

# 方式2b：指定 case 下的任意子目录（同样递归，v11.5.0 起；示意路径）
rodski run product/shop/order/case/refund/

# 方式3：指定测试模块目录
rodski run rodski-demo/demosite/full/

# 方式4：文件 + --case-id，只执行该文件中的指定用例（v11.5.0 起，可逗号分隔多个）
rodski run rodski-demo/demosite/full/case/demo_case.xml --case-id TC002

# 按标签过滤（OR 匹配，命中任一即可；--tags 为兼容写法）
rodski run case/ --tag smoke
rodski run case/ --tag "smoke,regression"

# 按优先级过滤
rodski run case/ --priority P0
rodski run case/ --priority "P0,P1"

# 排除标签（--exclude-tags 为兼容写法）
rodski run case/ --exclude-tag slow

# 组合过滤（标签 AND 优先级）
rodski run case/ --tag smoke --priority P0

# 执行后自动生成 HTML 报告
rodski run case/ --report html

# 生成 JUnit XML（CI 用，v11.6.0）；可与 html 逗号并列
rodski run case/ --report junit
rodski run case/ --report html,junit

# 浏览器会话复用（v11.6.0，覆盖 DefaultValue.SessionMode）
rodski run case/ --session-mode shared_browser

# 按用例文件并行，4 个 worker（v11.6.0）
rodski run case/ --workers 4

# 简洁记录模式：只保留失败截图，录像不受影响（v11.6.0，覆盖 DefaultValue.EvidenceMode）
rodski run case/ --evidence concise

# 以上执行方式参数可与 @plan_id 同用（它们不是执行范围 selector）
rodski run @project_full --workers 4 --session-mode shared_browser --report junit

# 静态检查常见写法问题（固定 wait、evaluate 断言、弹窗垫片、sql/query 均无效等）
rodski case lint <module>

# 无头模式
rodski run case/ --headless

# 指定浏览器（默认 chromium；DefaultValue.BrowserType 不生效）
rodski run case/ --browser firefox

# 只校验、不执行（解析用例 / 计划并预览执行范围）
rodski run case/ --dry-run

# 机器可读输出（Agent / CI 解析用）；--verbose 输出详细日志
rodski run case/ --output-format json
rodski run case/ --verbose

# 导出 trace.json（run / case / keyword 三层 span + 耗时 / 重试指标）；--report html 也会采集
rodski run case/ --trace

# 录像（--record-mode auto|screen|playwright|off 等细项默认读取配置）
rodski run case/ --record

# 移动端：临时切换平台、指定设备（覆盖 Mobile.Platform / Mobile.UDID）
rodski run case/ --platform ios --udid <设备UDID>
rodski run case/ --platform harmony --udid <hdc 设备号>   # 鸿蒙（v11.14.0）

# 附加到已启动的远程调试浏览器，复用其页面与登录态（仅 Web；此时 --headless / --browser 不生效）
rodski run case/ --cdp :9222
```

> `--case-id` 必须与**单个用例文件**路径一起使用；传目录会报 `SKI208 CaseIdRequiresFile`。`--case-id` 与 `@plan_id` 固定互斥（见 §10.6），与 `--tag` / `--priority` 同用时只在指定用例内过滤。
>
> `--data-id` / `--exclude-data-id` **只能**与测试计划一起使用（`@plan_id`，或不带路径时的默认计划），用于过滤数据驱动实例；直接对用例文件 / 目录使用会报错并以退出码 1 结束（见 [§10.10](#1010-计划级数据驱动v1190)）。
>
> `--workers N` 以**用例文件**为单位分给 N 个进程，同一文件内的用例在同一进程中按顺序执行；结果合并到同一个运行目录（`result.xml`、`junit.xml`、截图镜像目录都在一起）。有先后依赖的用例（如先保存登录态、再使用）请放在同一个文件里。

### 9.8 结果目录说明（v11.5.0）

一次运行目录（`result/rodski_{ts}/`；同一秒内先后启动的多次运行，后者目录名追加 `_2`、`_3`，互不覆盖，v11.6.0）下，**用例级产物**（步骤截图、失败截图、场景截图子目录、录像）按用例文件路径镜像存放在运行目录的 `case/` 子目录中，与 `case/` 的目录结构完全一致；用例文件对应的目录名为文件名去掉 `.xml`。**此规则适用于所有用例文件，包括位于 `case/` 根目录的文件**，没有特例：

```
case/                              result/rodski_20260928_100000/
├── smoke_root.xml                 ├── result.xml               ← 汇总产物，位置不变
├── order/                         ├── execution_summary.json   ← 汇总产物，位置不变
│   ├── order_basic.xml            ├── execution.log            ← 汇总产物，位置不变
│   └── refund/                    └── case/                    ← 镜像 case/ 目录结构
│       └── refund_apply.xml           ├── smoke_root/
                                        │   └── screenshots/
                                        └── order/
                                            ├── order_basic/
                                            │   └── screenshots/
                                            └── refund/
                                                └── refund_apply/
                                                    ├── screenshots/
                                                    └── recordings/
```

截图**文件名格式不变**（`{caseid}_{stepindex}_{phase}_{timestamp}.png`、场景截图子目录 `{caseid}_{scenarioid}_{scenariotitle}/`、失败截图 `{caseid}_{timestamp}_failure.png`）。跨文件同 `case_id` 的用例分别写入各自文件的镜像目录，互不覆盖——这是引入镜像目录的主要动机之一。

`result.xml`、`execution_summary.json`、`execution.log`、`trace.json`、HTML 报告等**汇总产物保持在运行目录根**，不随用例文件镜像；其中记录的截图/录像路径同步改为相对运行目录的新路径。消费方（HTML 报告、web、rodski-agent、browser-plugin、VSCode 插件）应优先读取结果中记录的路径，不要自行按旧的扁平规则拼接 `result/screenshots/...`。

`--report junit` 生成的 `junit.xml` 同样在运行目录根（v11.6.0）。`--evidence concise` 时 `screenshots/` 下只有失败截图（文件名含 `failure`）。

### 9.9 CI 接入（JUnit，v11.6.0）

`--report junit` 在运行目录根生成 `junit.xml`：每个用例文件是一个 `<testsuite>`，每个用例是一个 `<testcase>`（`classname` = 用例文件相对 `case/` 的路径，`name` = 用例 ID），失败用例带 `<failure>`（错误信息 + 失败截图相对路径）。运行目录名带时间戳，CI 中用通配符收集。

**GitLab CI**：

```yaml
rodski-test:
  image: mcr.microsoft.com/playwright/python:v1.47.0-jammy
  script:
    - pip install rodski
    - cd product/shop/order
    - rodski run case/ --headless --session-mode shared_browser --workers 4 --report html,junit
  artifacts:
    when: always
    paths:
      - product/shop/order/result/
    reports:
      junit: product/shop/order/result/*/junit.xml
```

**GitHub Actions**：

```yaml
jobs:
  rodski:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
      - run: pip install rodski && python -m playwright install --with-deps chromium
      - run: rodski run case/ --headless --session-mode shared_browser --workers 4 --report html,junit
        working-directory: product/shop/order
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: rodski-result
          path: product/shop/order/result/
      - uses: mikepenz/action-junit-report@v4
        if: always()
        with:
          report_paths: product/shop/order/result/*/junit.xml
```

- 退出码：有失败用例时非 0，CI 据此判定失败；`expect_fail="是"` 且确实失败的用例按通过计。
- CI 里建议 `WaitTime=0`，并用 `--evidence concise` 缩短耗时；需要排查偶发失败时加 `--record` 保留录像。

### 9.10 断点与部分执行参数（REQ-012，能力有限）

`rodski run` 提供以下调试参数（v11.8.0 引入）。**这组能力目前只完成了一小部分**：REQ-012 的 37 条真实验收中只有 1 条通过，交互式断点 / 单步并不可用。下表按当前实际行为列出，行为可能调整；排查失败请优先用 `--trace`、截图 / 录像和 [§10.7](#107-调试计划) 的调试计划。

| 参数 | 设计用途 | 当前实际行为 |
|------|---------|-------------|
| `--start-from N` | 从第 N 个步骤开始执行 | **可用**：每个用例内序号小于 N 的步骤不执行，在步骤记录中标为 `skipped`。序号在每个用例内从 1 开始，`pre_process` / `test_case` / `post_process` 连续计数 |
| `--break-at <断点>` | 在断点处暂停，逗号分隔多个；格式 `step:N`、`scenario:ID`、`node:NAME`、`flow:ID`、`driver:ACTION`、`batch:row:N` | 不生效：断点会被解析，但执行时任何类型都不会命中，也不会暂停 |
| `--stop-at N` | 执行到第 N 步后停止 | 不生效 |
| `--step-mode` | 单步执行（**开关**，不带取值） | 不生效 |
| `--driver-level` | 驱动动作级单步（配合 `--step-mode`） | 不生效 |

```bash
# 跳过每个用例的前 4 步，从第 5 步开始执行（如 pre_process 已手工准备好）
rodski run rodski-demo/demosite/full/case/demo_case.xml --case-id TC001 --start-from 5
```

- 上述任一参数（`--driver-level` 除外）出现时，本次运行开启调试会话。
- `rodski debug {status|queue|objects|context|get-object <id>}` 用于查看调试会话，但调试会话只存在于 `rodski run` 自身进程中：在另一个终端执行 `rodski debug ...` 看不到它，总是提示 "Debug session is not active"。
- 同名参数不要混淆：`rodski run --step-mode` 是上表的开关参数；`rodski plan debug-step --step-mode all|from|only` 是生成单步调试计划时的取值参数（见 [§10.7](#107-调试计划)），后者可用。
- 这组参数与 `@plan_id` 能否同用、是否算执行范围 selector 尚未定义，建议只对单个用例文件使用。

---

## 10. 测试计划（plan/*.xml）

v6.3.0 起，RodSki 支持通过 `plan/*.xml` 定义测试计划，控制"本次执行跑哪些 case/scenario/step"。

### 10.1 核心概念

| 概念 | 说明 |
|------|------|
| 测试计划 | 一个 `plan/*.xml` 文件，定义本次执行的 case/scenario/step 范围 |
| `<scenario>` | case 内一个可独立选择的测试场景，写在 `<test_case>` 内 |
| 显式 plan 模式 | `rodski run @plan_id`，执行范围来自 plan XML |
| 临时 selector 模式 | `rodski run --tag smoke`，执行范围来自 case XML 元数据 |

### 10.2 在 case 中使用 `<scenario>`

```xml
<cases tags="demo" step_wait="500">
  <case execute="是" id="TC040" title="开票税点判定表" component_type="界面">
    <pre_process>
      <test_step action="navigate" data="GlobalValue.DefaultValue.URL"/>
      <test_step action="type" model="LoginForm" data="L001"/>
    </pre_process>

    <test_case>
      <scenario id="INV-001" group="positive" tag="smoke,p0"
                title="仅开票+普通发票+商品税率13，保存成功">
        <test_step action="type" model="InvoiceConfig" data="D001"/>
        <test_step action="verify" model="InvoiceConfig" data="V001"/>
      </scenario>

      <scenario id="INV-N01" group="negative" tag="p1"
                title="未选开票类型，保存提示错误">
        <test_step action="type" model="InvoiceConfig" data="D002"/>
        <test_step action="verify" model="InvoiceConfig" data="V002"/>
      </scenario>
    </test_case>

    <post_process>
      <test_step action="close" data=""/>
    </post_process>
  </case>
</cases>
```

**scenario 属性**：

| 属性 | 必填 | 说明 |
|------|------|------|
| `id` | 是 | 场景标识，同一 case 内唯一 |
| `title` | 否 | 场景描述 |
| `group` | 否 | 单值分组，如 `positive`、`negative` |
| `tag` | 否 | 多值标签，逗号分隔，如 `smoke,p0` |
| `depends` | 否 | 依赖的 scenario id，逗号分隔 |

**兼容规则**：不含 `<scenario>` 的旧 case 继续按原有步骤执行，无需改造。

### 10.3 创建测试计划

测试计划放在 `plan/` 目录，文件名格式为 `{测试目的}_{测试类型}.xml`。

**`rodski plan` 子命令以当前目录作为模块根，须先 `cd` 到测试模块目录再执行**（只有 `plan migrate <module>` 接收模块路径参数）。命令中的用例文件 / 目录路径都**相对 `case/`**，并原样写入计划的 `file` / `path`，不要带 `case/` 前缀。

```bash
cd product/shop/order

# 初始化默认全量计划 plan/project_full.xml（--default-execute 默认 是；已存在时加 --force 覆盖）
rodski plan init

# 创建冒烟计划（plan create 的 --default-execute 默认 否，与 plan init 相反）
rodski plan create invoice_smoke --kind suite --default-execute 否 --title "开票冒烟"

# 向计划添加 case 和 scenario（v11.5.0 起 add-case 为 3 个参数：计划、用例文件、用例 ID）
rodski plan add-case invoice_smoke order/invoice_apply.xml TC040
rodski plan add-scenario invoice_smoke TC040 INV-001
# 计划中还没有该用例时自动新建 <case> 并按 ID 补全 file；同名 ID 出现在多个用例文件时需指定（v11.8.30）
rodski plan add-scenario invoice_smoke TC040 INV-001 --file order/invoice_apply.xml

# 按目录整体添加（v11.5.0 新增，递归选入该目录下 execute="是" 的用例）
rodski plan add-dir invoice_smoke order/invoice

# 从 tag / group 选择结果生成计划（范围与 rodski run --tag smoke 一致；生成的 <case> 带 file；同名计划已存在时加 --force）
rodski plan create invoice_smoke --kind suite --from-tag smoke --title "开票冒烟"
rodski plan create invoice_negative --kind suite --from-group negative

# 迁移存量 plan：为省略 file 的 <case> 自动补全（能唯一定位时），有歧义的列出待人工处理（v11.5.0 新增）
rodski plan migrate invoice_module
```

**plan XML 示例**（`plan/invoice_smoke.xml`）：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<test_plan id="invoice_smoke"
           title="开票冒烟测试"
           kind="suite"
           execute="是"
           default_execute="否">
  <!-- file 为相对 case/ 的 POSIX 路径，v11.5.0 起必填 -->
  <case file="order/invoice_apply.xml" id="TC040" execute="是">
    <scenario id="INV-001" execute="是"/>
  </case>

  <!-- 按目录整体选入（递归），可选 -->
  <case_dir path="order/refund" execute="是"/>
</test_plan>
```

> **`file` 必填的唯一兼容例外**：模块 `case/` 下（递归）只有一个用例文件时可以省略 `file`，框架自动指向该文件。存在多个用例文件却省略 `file` 时，解析 plan 报 `SKI207 PlanCaseFileRequired`，提示为该 `id` 补充 `file`，并列出包含该 ID 的候选文件。`case_dir` 与 `case` 同时命中同一用例时，以显式的 `case` 配置为准。

### 10.4 执行测试计划

```bash
# 以下命令同样在模块目录下执行（@plan_id 与不带路径的 rodski run 都以当前目录为模块根）

# 执行指定计划
rodski run @invoice_smoke

# 执行默认计划（优先 plan/project_full.xml）
rodski run

# 预览计划最终执行范围（不实际执行）
rodski run @invoice_smoke --dry-run

# 查看计划列表 / 单个计划内容
rodski plan list
rodski plan show invoice_smoke

# 校验计划引用是否有效（不带计划 ID 时校验全部）
rodski plan validate
```

### 10.5 临时 tag/group 选择器

不需要创建 plan 文件，直接按 scenario 元数据临时筛选：

```bash
# 按 tag 执行（OR 匹配）
rodski run --tag smoke
rodski run --tag smoke,p0

# 按 group 执行（精确匹配）
rodski run --group negative

# 排除 tag
rodski run --tag smoke --exclude-tag slow

# 预览临时选择结果
rodski run --tag smoke --dry-run
```

临时 selector 不读取、不修改 `plan/*.xml`。

### 10.6 plan 与 selector 不能同时使用

显式 plan 和临时 selector 是两种独立的执行范围来源，**不能在同一次 `rodski run` 中组合**：

```bash
# ✅ 实例过滤（v11.9.0）不是 selector，可与计划同用
rodski run @invoice_smoke --data-id admin

# ❌ 以下命令全部报错
rodski run @invoice_smoke --tag smoke
rodski run @invoice_smoke --group negative
rodski run @invoice_smoke --exclude-tag slow
rodski run @invoice_smoke --priority P0
rodski run @invoice_smoke --case-id TC040   # --case-id 同样属于执行范围 selector，与 @plan_id 固定互斥（v11.5.0 起）
```

如果需要把 tag 选择结果长期保存，先生成 plan 再执行：

```bash
rodski plan create invoice_smoke --from-tag smoke
rodski run @invoice_smoke
```

### 10.7 调试计划

```bash
# 创建 scenario 调试计划
rodski plan debug-scenario inv_debug --case TC040 --scenario INV-001 --prepare auto --cleanup 否

# 创建 step 调试计划
rodski plan debug-step inv_step_debug --case TC040 --scenario INV-001 --step 2 --step-mode only --prepare auto --cleanup 否

# 生成的 <case> 会按用例 ID 自动补 file；同名 ID 出现在多个用例文件时加 --file order/invoice_apply.xml（v11.8.31）

# 执行调试
rodski run @inv_debug --debug
rodski run @inv_step_debug --debug
```

> 这里的 `--step-mode all|from|only` 是 `plan debug-step` 的取值参数，写入计划的 `<debug step_mode>`；它与 `rodski run --step-mode`（单步开关，当前不生效，见 [§9.10](#910-断点与部分执行参数req-012能力有限)）不是同一个参数。

**prepare 选项**（`--prepare`，默认 `auto`；`--cleanup` 默认 `否`）：

| 值 | 行为 |
|----|------|
| `auto` | 执行 `pre_process` + 目标 step 之前的步骤 |
| `case` | 只执行 `pre_process` |
| `none` | 不执行前置，直接执行目标 |

**step_mode 选项**（仅 step_debug，`--step-mode` 默认 `all`）：

| 值 | 行为 |
|----|------|
| `all` | 执行整个 scenario |
| `from` | 从指定 step 执行到 scenario 结束 |
| `only` | 只执行指定 step |

### 10.8 管理计划

```bash
# 禁用 / 启用某个 case
rodski plan disable-case invoice_smoke TC040
rodski plan enable-case invoice_smoke TC040

# 禁用 / 启用某个 scenario
rodski plan disable-scenario invoice_smoke TC040 INV-001
rodski plan enable-scenario invoice_smoke TC040 INV-001

# 预览最终执行范围
rodski plan preview invoice_smoke
```

### 10.9 执行优先级

```text
case XML 中 <case execute="否">（最高，硬关闭）
  > test_plan.execute="否"
  > plan case execute="否"
  > plan scenario execute="否"
  > plan step execute="否"
  > test_plan.default_execute（最低）
```

只要上层关闭，下层即使显式开启也不会执行。

### 10.10 计划级数据驱动（v11.9.0）

同一个用例流程要用多组数据各执行一次、每组得到独立结果时，使用计划级数据驱动（CORE §7.8）。**数据驱动只在计划里声明**，用例 XML 不需要任何改动。

**三个角色**

| 角色 | 写什么 |
|------|-------|
| 用例 XML | 流程 + **基础 DataID**（照常写，单独运行时就用它们） |
| 数据驱动表（CSV `<表名>.csv` 或 `data.sqlite` 中 `table_kind='driver'`） | 每行一个实例（CSV 下行顺序即实例顺序）；每列 `表名.基础DataID`；单元格写替换后的 DataID 或 `BLANK` |
| 计划 XML | `<case file="..." id="..." data_driven="驱动表名"/>`，只写表名 |

**示例**

```xml
<!-- case/login/flow.xml（不改） -->
<case execute="是" id="LOGIN_FLOW" title="登录后提交表单">
  <pre_process>
    <test_step action="navigate" model="" data="GlobalValue.DefaultValue.URL"/>
    <test_step action="type" model="LoginForm" data="L001"/>     <!-- 不在驱动表中：所有实例都用 L001 -->
  </pre_process>
  <test_case>
    <test_step action="type" model="TestForm" data="T001"/>      <!-- 按驱动表替换 -->
    <test_step action="verify" model="TestForm" data="V001"/>    <!-- 读 TestForm_verify，按驱动表替换 -->
  </test_case>
  <post_process>
    <test_step action="close" model="" data=""/>
  </post_process>
</case>

<!-- plan/login_matrix.xml -->
<test_plan id="login_matrix" kind="suite">
  <case file="login/flow.xml" id="LOGIN_FLOW" data_driven="LoginFlow_matrix"/>
</test_plan>
```

```bash
rodski data create-driver <module> LoginFlow_matrix --case login/flow.xml::LOGIN_FLOW \
    --remark "登录角色矩阵；计划 login_matrix；验证不同角色提交表单" \
    --columns "TestForm.T001,TestForm_verify.V001"
rodski data add-row <module> LoginFlow_matrix admin "TestForm.T001=T101" "TestForm_verify.V001=V101" --remark "管理员"
rodski data add-row <module> LoginFlow_matrix user  "TestForm.T001=T102" "TestForm_verify.V001=V102" --remark "普通用户"
rodski data add-row <module> LoginFlow_matrix base  "TestForm.T001=BLANK" "TestForm_verify.V001=BLANK" --remark "沿用基础数据"
rodski data set <module> TestForm T101 --remark "login_matrix / LoginFlow_matrix[admin]：管理员表单"   # 鼓励

rodski run @login_matrix                                   # LOGIN_FLOW[admin] / [user] / [base] 三个实例
rodski run @login_matrix --data-id admin                   # 只跑 admin 实例（也可写 LOGIN_FLOW[admin]）
rodski run @login_matrix --exclude-data-id base
rodski run case/login/flow.xml --case-id LOGIN_FLOW        # 不经计划：只执行一次，全部用基础 DataID
```

**列名 `表名.基础DataID` 怎么写**

| 步骤 | 列名 |
|------|------|
| `type` / `send` / `DB` `Model D001` | `Model.D001` |
| `verify Model V001` | `Model_verify.V001` |
| `business_call ref="biz" input="IN1" expect="EX1"` | `biz.IN1`、`biz_verify.EX1` |

**规则**

- 替换只改变读哪一行，不改变读哪张表（一个模型对应一张数据表不变）。
- 只替换用例中的**字面 DataID**（含 scenario / if / loop 内）；`${...}`、`L00${i}`、GlobalValue、数据字段里的 `表名.DataID.字段`、业务模型节点内的 DataID 不替换。
- 同一用例里同一个 `表名.基础DataID` 出现多次时一起替换；同一张表用了两个不同基础 DataID 时写两列。
- 业务模型：只替换调用方用例里 `business_call` 的 `input` / `expect`，`flow` 不变（某个实例实际走了别的路径就是该实例失败）。
- Web 步骤与移动端步骤可以在同一用例中共存，按各自的表名替换。
- 每个实例都是一次完整的用例执行；实例之间 Return 历史、`set` 变量隔离，失败互不影响。
- 驱动表的表备注必填（目的、所属计划）；行备注作为实例标题；被驱动表引用的数据行建议写备注，缺失时 `[WARN]` 提示但不阻断。
- 以下错误在启动浏览器 / App 之前报出：驱动表不存在或不是 driver 表、绑定的用例与计划不一致、表备注为空、0 行、列名不合法 / 表不存在 / 基础 DataID 未被用例字面引用、单元格 DataID 不存在或不是 DataID、驱动表与模型同名、在调试计划 / 压测计划中使用。
- `--data-id` / `--exclude-data-id` 是实例过滤，不是 selector，可与 `@plan_id` 同用，而且**只能**配合计划使用：不带计划（直接对用例文件 / 目录）使用会报错并以退出码 1 结束；`--case-id` 仍与 `@plan_id` 互斥。
- 结果 XML 中实例的 `case_id` 与 `instance_id` 均为 `用例ID[DataID]`，并带 `template_case_id`、`driver`、`data_id`、`instance_title`、`replacements`；`--data-id` 写错（匹配不到实例）会报错；同一用例在一个计划中只能挂一张驱动表；日志中每个被替换的步骤标注 `数据驱动替换 TestForm: T001 → T101（LoginFlow_matrix[admin]）`。

**不要这样做**

- ❌ 复制 N 个用例只改 DataID；❌ 用 `loop` 拼 DataID 代替（只产生一个结果，第 2 组失败后第 3 组不执行）
- ❌ 在驱动表单元格里写字段值（字段值只写在模型数据表）
- ❌ 在用例 XML 里写 `data_driven` 或 `${row}`

完整示例：`rodski-demo/demosite/data_driven/`（Web + 接口 + DB）、`rodski-demo/mock_api/business_model/plan/`（业务模型）、`rodski-demo/mobile/app/case/web_app_mix.xml`（Web + App 混合）。

### 10.11 测试套：划分可并发执行的范围（v11.11.0）

计划要在多个执行器（多个浏览器 worker、多台设备、测试工厂的多台执行机）上并发执行时，在计划里用 `<suite>` 明确划分测试套（CORE §7.9）：**套内用例顺序执行，套与套之间可以并发分配**。

```xml
<test_plan id="shop_full" kind="suite" title="商城全量" max_parallel="2">
  <suite id="order" title="下单流程">
    <case_dir path="order"/>
    <case file="order/create.xml" id="ORDER_1" data_driven="OrderMatrix"/>
  </suite>
  <suite id="special" title="特殊订单">
    <case file="order/special.xml" id="SPECIAL_1"/>
  </suite>
  <suite id="archive" title="归档（停用）" execute="否">
    <case file="common/extra.xml" id="EXTRA"/>
  </suite>
</test_plan>
```

**怎么划分**

- 有先后依赖的用例（同一登录态、前一条造数后一条用）放在同一个套；互不依赖的放到不同套才能并发。
- 计划顶层要么全是 `<suite>`，要么全是 `<case>` / `<case_dir>`；不写 `<suite>` 等于一个套 `default`，选用例和顺序执行的结果与以前一样（`--workers` 只调度计划选中的用例文件；设备队列里不需要设备的计划改由本地 worker 执行）。
- 一条用例只能属于一个套：显式 `<case>` 优先于 `<case_dir>`，长 `case_dir` 优先于短的；两个套同级认领同一用例会报错。
- `execute="否"` 停用整个套，套内用例记 `SKIP`。`max_parallel` 限制同一计划同时执行的套数。
- `tags` 写对执行环境的附加要求（如 `内网`），rodski 只透传给执行方。

**能力按整条用例算**：rodski 自动从用例步骤用到的模型推出每个套需要的执行能力（`web` / `android` / `ios` / `harmony` / `desktop`；接口、DB 归 `web`）。一条用例同时用了 Web、App、DB，它所在的套就需要能同时提供浏览器和 Android 设备的执行器，用例不会被拆开。`driver_type="mobile"` 的平台依次取 `--platform`、`Mobile.Platform`、`DefaultValue.Platform`；`run` 步骤（fun/ 脚本或内置函数）不计入能力。数据驱动的实例跟着模板用例留在同一个套里，按行顺序执行。

**命令**（模块目录下执行）

```bash
rodski plan compile @shop_full            # 文本摘要：每个套的用例数 / requires / tags / 并发上限
rodski plan compile @shop_full --json     # 分发清单 rodski.plan-manifest/1（含 digest），给测试工厂等执行方用
rodski run @shop_full                     # 按套顺序执行全部启用套
rodski run @shop_full --workers 3         # 一套一 worker 并发（不超过 max_parallel）
rodski run @shop_full --suite order       # 只执行一个套（逗号分隔可多个）
rodski run @shop_full --suite order --expect-digest sha256:...   # 计划 / 用例被改过则拒绝执行
rodski queue --plans @shop_full --platform android   # 设备队列按套分发，不需要设备的套走本地 worker
rodski run @shop_full --dry-run --suite order          # 只看选择结果，每项带 [套 id]
```

模块的 `Mobile` 组配置了多设备时，`rodski run @plan` 会自动转设备队列；本次要执行的套都不需要 Android / iOS 设备时不转，直接本机执行。想强制本机单进程执行时加 `--no-queue`。

**不要这样做**

- ❌ 把有依赖的用例拆到两个套（并发时顺序无法保证；同一用例文件被拆到多个套时 `plan compile` 会给 `[WARN]`）
- ❌ 一个套里同时放 Android 与 iOS 用例（单台设备无法执行，编译报错）
- ❌ 在执行方（测试工厂）配置里写"哪些用例放哪台机器"——划分只写在计划里

完整示例：`rodski-demo/demosite/plan_suites/`（Web，PS-01~21）、`rodski-demo/mobile/app/plan/plan_suites_android.xml`（Android 两台设备 + 本地 worker）。

---

## 11. 固定与动态测试步骤（规划）

本节面向**用例编写者**：说明未来「固定 Case 步骤 + 动态插入步骤」并存时的**使用预期**与**编写约束**。具体架构与实现以《核心设计约束》**第 8 节**为准。

### 11.1 你将看到什么

| 类型 | 说明 |
|------|------|
| **固定步骤** | 写在 `case/*.xml` 里的 `<test_step>`，与今天用法相同 |
| **动态步骤** | 由命令行或运行时策略在**执行过程中**插入的步骤（例如额外一次 `navigate`、临时 `run`），不一定出现在 XML 文件中 |

两者将组成**一条实际执行序列**；日志与截图会使用**运行时序号**（包含动态步），而 Case 文件中的行序仍对应**固定步骤序号**。

### 11.2 编写侧建议

- 仍优先把**可重复、可评审**的步骤写进 Case XML；动态步骤适合「调试、探活、临时补一刀」等场景。
- 需要在固定步与动态步之间传数据时，首版请使用 **GlobalValue** 或 **`set`** 等已有机制，**不要**在数据表字段里写依赖「动态步返回值」的 `${Return[...]}`（过渡期不支持）。

### 11.3 `${Return[-1]}` 与 `-1` 语义（重要）

- **`${Return[-1]}`**（及现有负索引）表示**固定步骤**执行链路上的「上一步」返回值，与当前版本语义一致。
- **动态步骤**：在数据表 XML 中**不要**使用 `${Return}` 去引用动态步骤产生的结果；若框架后续支持，会在《核心设计约束》与本文单独发版说明。

### 11.4 结果报告

- 当前 `result/*.xml` 以**用例级**结果为主；若未来增加步骤级节点，会同步更新 **result.xsd** 与本文附录。

### 11.5 暂停、插入、终止与服务端命令（规划）

在固定步骤**执行过程中**，可通过外部手段（CLI、GUI、**服务端**等）下发**控制类命令**，改变后续执行：

| 命令 | 含义（用户视角） |
|------|------------------|
| **暂停** | 先跑完当前逻辑，再停住，不自动执行后面的固定步骤，直到有人让你继续 |
| **插入** | 在流程里**多执行几步**，这几步的写法和 Case 里一样（仍是 `action` / `model` / `data`）；模型和数据可以是**临时的**（不长期放进仓库），但**步骤格式不变** |
| **终止** | 结束当前用例或会话；若未勾选「强制」，一般会**等当前这一步跑完**再停 |

**服务端下发命令时**：若**正在执行某一步**（例如页面操作、接口请求、`run` 脚本还在跑），**默认会等这一步结束**再处理你的暂停/插入/普通终止；只有**强制终止**才会尽量立刻停下（具体行为以《核心设计约束》第 8.7 节为准）。

### 11.6 漫游测试（v8.3.0）

漫游围绕一条已经成功走通的 UI 用例继续做受预算约束的数据变体探索。核心默认引擎是纯规则、零 LLM 实现，无需安装 rodski-agent。

**三个开关必须同时满足**：

1. `data/globalvalue.xml` 中 `Roam.Enabled` 为 `是`
2. 用例显式声明 `roam="是"`
3. 本次命令显式要求漫游

```bash
# 定向执行一条用例并漫游；找不到或不满足条件会明确报 SKI801/SKI802
# v11.5.0 起 --case-file + --case-id 是推荐定位方式（case/ 支持多级嵌套后，
# 单独的 --case 只在模块只有一个用例文件或 ID 全模块唯一时可用）
rodski roam --case-file roaming_case.xml --case-id RT001 rodski-demo/local/roaming
rodski roam --case RT001 rodski-demo/local/roaming   # 旧模式，见上述限制

# 正常批量执行，并只对合格且 test_case 通过的用例漫游
rodski run rodski-demo/local/roaming/case/ --roam
rodski run rodski-demo/local/roaming/case/ --tag roaming --roam
```

`rodski roam --case-file/--case-id`（或旧模式 `--case`）表达对单条用例的明确意图，因此会报告资格错误；`rodski run --roam` 是批量模式，不合格用例只跳过漫游，正常用例执行不受影响。`roam="是"` 只适用于 `component_type="界面"` 或未填写类型的 UI 用例；接口/数据库用例声明漫游会抛 `SKI803`。

执行顺序是 `pre_process → test_case → 漫游 → post_process`。漫游只在 `test_case` 成功后同步发生，`post_process` 仍恰好执行一次。漫游的失败或 finding 不会把基础用例从 PASS 改成 FAIL；不可逆动作或低置信度动作只记录、不执行。

v8.3.0 的 `roam_summary` 出现在结果字典和 JSON 输出中，包含 `base_case_id`、触发方式、变体数、停止原因、findings 和测试地图增量。XML `result.xsd` 与 HTML 报告暂不展示漫游明细，属于后续 v2。

第一次需要写入测试地图时，框架会自动创建 `knowledge/test_map.json` 和锁文件。用户无需预建 `knowledge/`，合规检查也不会把它当作模块必备目录。地图固定为 `schema_version=1`；更高版本会以只读方式保护，避免旧版覆盖。

---


---

## 12. 视觉定位器（vision / vision_bbox）

### 12.1 概念

视觉定位器通过 **OmniParser 服务** + **多模态 LLM** 实现语义定位，无需编写 xpath/css 选择器。

**RodSki 职责**：执行 XML 定义的操作，支持视觉定位器  
**Agent 职责**：探索页面，生成包含视觉定位器的 XML

### 12.2 定位器格式

在 `model.xml` 中使用 `<location type="...">` 子元素：

```xml
<!-- 语义定位 -->
<element name="loginBtn">
    <location type="vision">登录按钮</location>
</element>

<!-- 坐标定位（Agent 探索后生成） -->
<element name="submitBtn">
    <location type="vision_bbox">100,200,150,250</location>
</element>
```

**格式约束**：
- `<location type="vision">描述</location>` — 语义描述，由 LLM 匹配
- `<location type="vision_bbox">x1,y1,x2,y2</location>` — 像素坐标（Web）或屏幕绝对坐标（Desktop）

### 12.3 Web 平台完整示例

**model.xml**：
```xml
<models>
  <model name="LoginPage">
    <element name="username">
        <location type="vision">用户名输入框</location>
    </element>
    <element name="password">
        <location type="vision">密码输入框</location>
    </element>
    <element name="loginBtn">
        <location type="vision">登录按钮</location>
    </element>
  </model>
</models>
```

**case.xml**：
```xml
<test_step action="navigate" model="" data="https://example.com/login"/>
<test_step action="type" model="LoginPage" data="L001"/>
```

**数据表（CSV 或 `data.sqlite`）中的 LoginPage 表**：
```xml
<row id="L001">
  <field name="username">admin</field>
  <field name="password">admin123</field>
  <field name="loginBtn">click</field>
</row>
```

### 12.4 配置要求

**vision_config.yaml**（`rodski/config/vision_config.yaml`）：
```yaml
omniparser:
  url: http://14.103.175.167:7862/parse/
  timeout: 5

llm:
  provider: claude
  model: claude-opus-4-6
  api_key_env: ANTHROPIC_API_KEY
  timeout: 10
```

**环境变量**：
```bash
export ANTHROPIC_API_KEY=your_api_key
```

### 12.5 适用场景

| 场景 | 推荐定位器 |
|------|-----------|
| 动态 ID/class | `<location type="vision">描述</location>` |
| 无明显属性的元素 | `<location type="vision">描述</location>` |
| 跨语言测试 | `<location type="vision">描述</location>`（描述用目标语言） |
| 已知坐标（Agent探索后） | `<location type="vision_bbox">x1,y1,x2,y2</location>` |
| 传统 Web 元素 | xpath/css（更快） |


---

## 13. 桌面端自动化（Desktop）

### 13.1 平台标识

桌面平台使用操作系统类型作为 `driver_type`：

```xml
<model name="NotepadPage" driver_type="windows">
  <element name="textArea">
      <location type="vision">文本编辑区域</location>
  </element>
</model>

<model name="TextEditPage" driver_type="macos">
  <element name="textArea">
      <location type="vision">文本编辑区域</location>
  </element>
</model>
```

### 13.2 launch 关键字

启动桌面应用要用 **Desktop 模型**（`driver_type="windows"` 或 `"macos"`）：`launch <Desktop模型> <DataID>`，应用路径写在该模型同名数据表的数据行里。

```xml
<!-- model.xml：只用于启动的 Desktop 模型，不需要元素 -->
<model name="NotepadApp" driver_type="windows"/>
<model name="TextEditApp" driver_type="macos"/>
```

| 数据表 | DataID | 字段 | 说明 |
|--------|--------|------|------|
| `NotepadApp` | `A001` | `app_path` = `C:\Windows\System32\notepad.exe` | Windows 只读 `app_path`，且该路径必须存在 |
| `TextEditApp` | `A001` | `app_name` = `TextEdit`（或 `app_path` = `/System/Applications/TextEdit.app`） | macOS 优先 `app_path`（须存在，用 `open` 打开），否则用 `open -a <app_name>` |

```xml
<!-- Windows -->
<test_step action="launch" model="NotepadApp" data="A001"/>

<!-- macOS -->
<test_step action="launch" model="TextEditApp" data="A001"/>
```

- 数据行既没有 `app_path` 也没有 `app_name` 时报参数错误。启动后框架固定等待约 1 秒。
- **Web 模型或 `model` 为空时，`launch` 只接受完整的 `http://` / `https://` URL，等同于 `navigate`**；应用名（如 `notepad.exe`）、漏写协议、`ftp://` 等其他值都报参数错误（v11.8.26）。旧写法 `<test_step action="launch" model="" data="notepad.exe"/>` 已不可用。
- 接口模型不支持 `launch`（报参数错误，请用 `send`）。
- 移动端 `launch`（启动 / 重启 / 清数据）见 [§14.2.1](#1421-用-launch-启动--重启--清数据v11150)。

### 13.3 vision_bbox 坐标约定

桌面场景下 `vision_bbox` 使用**屏幕绝对坐标**：

```xml
<element name="closeBtn">
    <location type="vision_bbox">1850,50,1900,100</location>
</element>
```

**约束**：
- 坐标为屏幕绝对像素坐标（左上角为 0,0）
- 桌面应用执行时**默认全屏**，避免窗口位置变化导致坐标偏移

### 13.4 桌面操作脚本（run 关键字）

桌面特有操作（剪贴板、组合键、窗口管理）通过 `run` 调用脚本：

```xml
<!-- 组合键 -->
<test_step action="run" model="" data="fun/desktop/key_combo.py Ctrl+V"/>

<!-- 剪贴板 -->
<test_step action="run" model="" data="fun/desktop/clipboard_copy.py"/>

<!-- 窗口切换 -->
<test_step action="run" model="" data="fun/desktop/switch_window.py 记事本"/>
```

脚本返回 JSON 格式：
```json
{"status": "success", "result": "..."}
```

### 13.5 完整示例

**case/desktop_demo.xml**：
```xml
<case execute="是" id="d001" title="桌面演示">
  <pre_process>
    <test_step action="launch" model="NotepadApp" data="A001"/>
  </pre_process>
  <test_case>
    <test_step action="type" model="NotepadPage" data="D001"/>
    <test_step action="run" model="" data="fun/desktop/key_combo.py Ctrl+A"/>
  </test_case>
  <post_process>
    <test_step action="run" model="" data="fun/desktop/key_combo.py Alt+F4"/>
  </post_process>
</case>
```

`NotepadApp` 模型与数据行见 [§13.2](#132-launch-关键字)。启动后不需要写 `wait`：后续 `type` 查找窗口元素时按 `AutoWait` 自动等待。

### 13.6 约束

- ❌ 桌面端不支持接口测试（无 `send` 关键字）
- ❌ 不新增 `clipboard`、`key_combination`、`window` 等独立关键字
- ✅ 桌面操作通过 `run` 调用脚本实现
- ✅ 视觉定位为主，辅以命令行工具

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

## 15. iOS 自动化（v7.3.0）

### 15.1 概述

v7.3.0 补全了 iOS 原生自动化支持。核心原则：

- **关键字层平台无关**：`type / verify / navigate / wait / close` 在 iOS 上与 Android 语义完全一致
- **平台差异只在 model.xml 中**：通过 `driver_type="mobile"` + 定位器 `platform` 属性区分
- **数据层完全复用**：数据表（CSV 或 `data.sqlite`）与平台无关，Android/iOS 共用同一份数据

### 15.2 driver_type="mobile"

新增 `driver_type="mobile"` 表示平台无关的移动端模型，运行时由 `--platform` 参数或 `Mobile.Platform` 决定实际平台。

`driver_type` 完整枚举：`web` / `interface` / `windows` / `macos` / `android` / `ios` / **`mobile`**（v7.3.0 新增）/ `other`。数据库模型用 `type="database"` 表示，不写 `driver_type`。

### 15.3 定位器 platform 属性

`<location>` 元素新增可选 `platform` 属性（`android` / `ios`，缺省 = 通用）：

```xml
<element name="username" type="mobile">
  <type>input</type>
  <location type="id" platform="android" priority="1">com.rodski.demo:id/username</location>
  <location type="id" platform="ios"     priority="1">username_field</location>
  <location type="ocr"                   priority="2">用户名</location>
</element>
```

**解析规则**：运行时过滤 `platform` 不匹配的 location，再按 `priority` 排序；同 priority 下平台匹配优先于通用。

### 15.4 定位器跨平台能力

| 定位器 | 跨平台 | 说明 |
|--------|--------|------|
| `ocr` / `text` / `vision` / `vision_image` | ✅ | 无需 platform 标记 |
| `vision_bbox` | ⚠️ | 坐标因分辨率不同，建议标 platform |
| `id` / `xpath` / `class` | ❌ | 平台专属，必须标 platform |

### 15.5 iOS 专属定位器

v7.3.0 新增两个 iOS 高性能定位器（必须标 `platform="ios"`）：

| 定位器 | 说明 |
|--------|------|
| `predicate` | NSPredicate 字符串，如 `label == '登录' AND type == 'XCUIElementTypeButton'` |
| `class_chain` | XCUITest 路径，如 `` **/XCUIElementTypeButton[`label == '登录'`] `` |

```xml
<location type="predicate"   platform="ios" priority="1">label == '登录'</location>
<location type="class_chain" platform="ios" priority="2">**/XCUIElementTypeButton[`label == '登录'`]</location>
```

### 15.6 推荐 model 写法（模式 B：平台标记 + 跨平台兜底）

```xml
<?xml version="1.0" encoding="UTF-8"?>
<models>
  <model name="LoginScreen" type="ui" driver_type="mobile">
    <element name="username" type="mobile">
      <type>input</type>
      <location type="id" platform="android" priority="1">com.rodski.demo:id/username</location>
      <location type="id" platform="ios"     priority="1">username_field</location>
      <location type="ocr"                   priority="2">用户名</location>
    </element>
    <element name="loginBtn" type="mobile">
      <type>button</type>
      <location type="id"          platform="android" priority="1">com.rodski.demo:id/loginBtn</location>
      <location type="predicate"   platform="ios"     priority="1">label == '登录'</location>
      <location type="text"                           priority="2">登录</location>
    </element>
  </model>
</models>
```

### 15.7 iOS GlobalValue 配置

```xml
<globalvalue>
  <group name="Mobile">
    <var name="Platform"          value="ios"/>
    <var name="AppiumServer"      value="http://127.0.0.1:4723"/>
    <var name="DeviceName"        value="iPhone 16"/>
    <var name="UDID"              value="AC199BB6-54B6-424A-9D3C-B8CEA8DF89BC"/>
    <var name="BundleId"          value="com.rodski.demo"/>
    <var name="AppTarget"         value="app://ios/com.rodski.demo"/>
    <var name="NoReset"           value="true"/>
  </group>
</globalvalue>
```

### 15.8 平台切换

```bash
# CLI 参数（临时切换）
rodski run case/login.xml --platform ios
rodski run case/login.xml --platform android

# 通过计划（持久配置）
rodski run @ios_smoke     # plan 指向 globalvalue_ios.xml
```

### 15.9 环境要求

| | Simulator | 真机 |
|--|-----------|------|
| 连接 | 无需 | USB + WebDriverAgent（需 Apple 开发者账号签名） |
| SDK | 随 Xcode | 需对应 iOS 版本 SDK |

**Simulator 快速启动**：

```bash
xcrun simctl boot "iPhone 16"
xcrun simctl install booted RodskiDemo.app
rodski run case/login.xml --platform ios
```

---

## 16. 性能压测（v8.0）

### 16.1 核心概念

v8.0 新增压测能力（`kind="load"` 计划），与功能测试完全独立：

| 维度 | 功能测试（kind=suite） | 性能测试（kind=load） |
|------|---------------------|-------------------|
| 执行路径 | SKIExecutor | LoadExecutor |
| 用例语义 | 每条 case 执行一次，记录 PASS/FAIL | 多 VU 反复执行 `pre_process` + `test_case`（不执行 `post_process`），记录 RPS/延迟 |
| verify | 失败则 case FAIL | `verify` / `check` / `assert` / `get` 步骤**直接跳过**，不计入错误率（当前行为，可能调整） |
| 截图 | 失败时自动截图 | 不截图 |

### 16.2 压测模式

| 模式 | `mode` | 适用场景 | 后端 |
|------|--------|---------|------|
| 接口压测 | `api`（默认） | REST API | Locust FastHttpUser |
| 浏览器压测 | `browser` | — | **未实现**：plan.xsd 允许该取值，但执行时报 `SKI605` 并以非 0 退出（v11.8.29） |

### 16.3 压测计划 XML（plan/xxx_load.xml）

**接口压测示例**（kind=load + mode=api；`<case>` 直接写在 `<test_plan>` 下，`file` 为相对 `case/` 的路径，参照 `rodski-demo/demosite/load/plan/api_load_basic.xml`）：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<test_plan id="api_load_basic" kind="load">

  <load_profile mode="api">
    <concurrency>50</concurrency>           <!-- 并发 VU 数 -->
    <duration_seconds>120</duration_seconds>
    <ramp_up_seconds>30</ramp_up_seconds>
    <think_time_ms min="200" max="800"/>    <!-- 迭代间思考时间 -->
    <max_rps>0</max_rps>                    <!-- 当前未生效，见下表 -->
    <host>http://api.example.com</host>     <!-- 覆盖 GlobalValue URL -->
  </load_profile>

  <!-- weight 控制 VU 任务调度权重 -->
  <case id="login_api"   file="api_login.xml"       execute="是" weight="3"/>
  <case id="order_query" file="api_order_query.xml" execute="是" weight="1"/>

</test_plan>
```

**load_profile 属性说明**：

| 元素 | 必填 | 说明 |
|------|------|------|
| `concurrency` | 是 | 并发 VU 数 |
| `duration_seconds` | 是 | 持续时长（秒） |
| `ramp_up_seconds` | 否 | 爬坡时间（默认 0） |
| `think_time_ms` | 否 | 迭代间思考时间范围（毫秒） |
| `max_rps` | 否 | 设计为最大 RPS 上限（0 = 不限）；当前执行链路不读取该值，写了也不限流（已知问题） |
| `host` | 否 | 覆盖 GlobalValue 中的目标地址（未写时取 `DefaultValue.URL`，再缺省为 `http://localhost`） |

`mode` 属性：`api`（默认）；写 `browser` 报 `SKI605`。

### 16.4 约束

- **必须通过 plan 文件声明**，不支持 `--load --concurrency N` 临时压测
- `mode="api"` 计划只能引用 `component_type="接口"` 的 case
- load 计划不支持 scenario 级别选择（只能整个 case 粒度）
- `@plan_id` 与 selector 互斥约束照常成立

### 16.5 perf/ 目录

`kind="load"` 计划首次执行时，LoadCompiler 自动在 `perf/` 目录生成预编译产物：

```
{测试模块}/
├── plan/
│   └── api_load_basic.xml     ← kind="load"
└── perf/                      ← 自动生成（可纳入版本管理）
    ├── api_load_basic.py       ← 预编译 Locust 脚本
    └── api_load_basic.py.meta ← 哈希元数据（用于检测变更）
```

`perf/` 产物可脱离 RodSki 独立运行（直接 `locust -f perf/api_load_basic.py`）。

> **当前行为（可能调整）**：`rodski run @plan` 执行压测时并不加载 `perf/*.py`，而是每次直接解释执行 case；预编译只负责生成 / 更新 `perf/` 产物。`--no-compile` 只是跳过这一步生成，执行方式不变。

### 16.6 CLI 命令

```bash
# 执行压测计划
rodski run @api_load_basic

# 启动 Locust Web UI 实时监控（默认端口 8089）
rodski run @api_load_basic --load-ui
rodski run @api_load_basic --load-ui-port 9090

# 跳过预编译（不生成 / 更新 perf/*.py；执行方式不变，见 16.5）
rodski run @api_load_basic --no-compile

# 预览执行范围（不发真实请求）
rodski run @api_load_basic --dry-run
```

### 16.7 结果输出

压测结果写入 `result/result_*.xml`，扩展 `<load_summary>` 节点，包含：

- RPS（每秒请求数）
- P50 / P95 / P99 延迟
- 错误率
- 总请求数 / 失败数

`--report html` 报告含"性能概览"区块。

### 16.8 安装依赖

```bash
# 压测依赖（Locust）为可选 extras
pip install rodski[load]
```

---

### Q1: 用例没有执行？

1. 检查 Case XML 的 `execute` 属性是否为 `是`（不是 `Y`、`true`；XSD 仅允许 `是` / `否`）
2. 检查 XML 文件编码是否为 UTF-8
3. 检查 XML 格式是否合法（可用浏览器打开验证）
4. 可选：用 `xmllint` 对照 `rodski/schemas/case.xsd` 校验（见上文 **§2.2 Schema 约束**）

### Q2: type 批量输入失败？

1. 检查 model.xml 元素 `name` 是否与数据表 field `name` **完全一致**（区分大小写）
2. 检查定位方式是否正确（用浏览器 F12 验证）
3. 数据表中未定义的字段会被跳过

### Q3: verify 报错"缺少验证目标"？

verify 必须同时填写 **model 和 data** 属性，走批量验证模式。不支持只传 locator 的简单模式。

### Q4: DB 连接失败？

1. 检查 globalvalue.xml 中是否有对应组名的连接配置
2. SQLite：确认 `database` 路径正确且文件存在
3. MySQL/PostgreSQL：确认已安装对应驱动（pymysql / psycopg2）

### Q5: Return 引用没有生效？

Return 引用只应写在**数据表 XML 的 field 值中**，不要直接写在 Case XML。如果 Return 引用的索引不存在，原文保持不变。

### Q6: 数据引用不生效？

1. 检查 `datatable@name` 是否与模型名一致
2. 检查 DataID（row id）是否存在
3. 引用格式：`表名.DataID`（整行）或 `表名.DataID.字段名`（单字段）

### Q7: XSD 校验报错「元素 test_case 缺失」？

`case.xsd` 要求每个 `<case>` **必须**包含恰好一个 `<test_case>`，且其中至少有一个执行项（`<test_step>`、`<scenario>` 等）。只写 `<pre_process>` / `<post_process>` 而没有 `<test_case>` 不会通过校验。

### Q8: verify 报「字段缺失」？

默认 `strict` 模式要求 `_verify` 行包含模型的全部字段。只校验部分字段时在步骤上加 `match_mode="subset"`，或在不校验的字段填 `BLANK`（见 [§5.7.3](#573-strict--subset-与-blank)）。

### Q9: XML 报错，位置在 `evaluate` 的 data 属性里？

属性中的 `&&` 要写成 `&amp;&amp;`，`<` 写成 `&lt;`；更好的做法是把脚本放到 `fun/js/*.js`，用 `data="file:fun/js/xxx.js"` 引用（见 [§8.7](#87-evaluate--逃生舱与-file-脚本v1160)）。

### Q10: `action="click"` 报不支持的关键字？

`click` / `hover` / `select` 等不是关键字，而是 `type` 数据表里的字段值：在模型中声明按钮元素，数据表该字段填 `click`，用 `<test_step action="type" model="模型名" data="DataID"/>` 执行（见 [§5.4](#54-批量输入时的特殊值)）。

### Q11: 异步加载的数据 verify 偶尔失败，要加 wait 吗？

不要加。v11.6.0 起 UI `verify` 会自动重试到期望值（最多 `AutoWait` 毫秒，不设置默认 10000）；数据确实更慢时调大 `DefaultValue.AutoWait`（单位毫秒，见 [§5.7.2](#572-ui-verify-自动重试替代-wait)）。

### Q12: SQL 报「未提供参数 :00」？

`:name` 参数名必须以字母或下划线开头，引号内的冒号（如 `'2026-01-01 00:00:00'`）和 `::int` 不算参数（v11.5.2 起）。仍报错时检查是否真的漏了某个 `:参数` 对应的数据列（见 [§5.5](#55-sql-数据表)）。

---

## 17. 业务模型（Business Model，v11.4.0）

业务模型是基于**黑盒测试场景法**的业务流程图：用节点、条件边描述一个业务的完整分支，用有稳定 ID 的业务流（基本流 / 备选流 / 异常流 / 边界流）固化合法路径。Case 通过 `<business_call>` 选择一条业务流并绑定输入/期望数据，框架按真实业务结果走图，再断言实际路径与期望一致。

> 业务模型不是工作流执行器，也不是用例集合。它只能**嵌套在 Case 中**正式执行；`rodski business` CLI 仅用于列表、校验、看图、覆盖率和调试。

### 17.1 四层职责

| 资产 | 位置 | 负责 |
|------|------|------|
| 业务模型 | `business/*.xml` | 节点、条件边、合法业务流（路径） |
| 执行模型 | `model/model.xml` | 节点步骤引用的 UI / 接口 / DB 模型（与普通 Case 相同） |
| 数据 | `data/` 下的 CSV 或 `data/data.sqlite` | 业务输入表 `<业务模型id>`、期望表 `<业务模型id>_verify` |
| Case | `case/*.xml` | 测试意图：选哪条 flow、用哪行输入、对照哪行期望 |

### 17.2 目录

```
product/{项目}/{模块}/
├── business/          ← 可选；使用业务模型时才需要
│   └── business.xml   ← 可含多个 business_model；也可拆成多个 *.xml
├── case/  model/  data/  fun/  plan/  result/
```

解析器扫描 `business/` 下全部 `*.xml`，`business_model@id` 在模块内必须全局唯一。

### 17.3 业务模型 XML（`business.xsd`）

```xml
<business_models version="0.1">
  <business_model id="login_flow" name="用户登录流程" version="1">
    <description>登录后按真实响应进入首页、错误提示或锁定提示</description>
    <nodes>
      <node id="open_login" title="开始登录"/>
      <node id="submit_login" title="提交登录">
        <steps>
          <test_step action="send" model="LoginAPI" data="${Business.InputDataID}"/>
        </steps>
      </node>
      <node id="validate_login" title="读取结果"/>
      <node id="home"   title="登录成功"/>
      <node id="error"  title="凭据无效"/>
      <node id="locked" title="账号锁定"/>
    </nodes>
    <edges>
      <edge from="open_login"   to="submit_login"/>
      <edge from="submit_login" to="validate_login"/>
      <edge from="validate_login" to="home"   condition="${Business.Actual.login_status} == 'success'"/>
      <edge from="validate_login" to="error"  condition="${Business.Actual.login_status} == 'invalid_credentials'"/>
      <edge from="validate_login" to="locked" condition="${Business.Actual.login_status} == 'locked'"/>
    </edges>
    <flows>
      <flow id="F_LOGIN_SUCCESS" type="basic"       path="open_login&gt;submit_login&gt;validate_login&gt;home"/>
      <flow id="F_LOGIN_INVALID" type="alternative" path="open_login&gt;submit_login&gt;validate_login&gt;error"/>
      <flow id="F_LOGIN_LOCKED"  type="exception"   path="open_login&gt;submit_login&gt;validate_login&gt;locked"/>
    </flows>
  </business_model>
</business_models>
```

| 元素 / 属性 | 必填 | 说明 |
|-------------|:---:|------|
| `business_models@version` | 是 | 格式版本，当前 `0.1` |
| `business_model@id / name / version` | 是 | `id` 为 NCName，模块内唯一；决定数据表名 |
| `business_model@lifecycle / idempotent` | 否 | 描述性元数据 |
| `node@id` | 是 | 模型内唯一；`title`、`<description>` 可选 |
| `node/steps/test_step` | 否 | 与 Case 的 `test_step` 同一套关键字契约（`action` / `model` / `data`）；无步骤的节点仅作为判定点或终点 |
| `edge@from / to` | 是 | 必须引用本模型已声明的节点；`condition`、`label` 可选 |
| `flow@id / type / path` | 是 | `type` ∈ `basic` \| `alternative` \| `exception` \| `boundary`；`path` 用 `>` 连接节点 ID（XML 中写作 `&gt;`） |

### 17.4 静态校验规则（`rodski business validate`）

- 图必须有且只有 **1 个入口节点**（无入边），且为**无环图（DAG）**，不得有不可达节点或悬空边引用
- 一个节点有多条出边时，**每条出边都必须写 `condition`**；不允许多条无条件出边
- 每个模型**至少 1 条 `basic` 流**
- 每条 flow 的 `path` 至少 2 个节点、不重复，从入口开始，相邻两节点之间必须有边，最后一个节点必须是**终点**（无出边）

### 17.5 条件表达式与变量

边条件是**白名单表达式**，不是 Python，不支持函数调用、下标、算术或任意代码：

- 比较：`==` `!=` `<` `<=` `>` `>=` `in` `not in`
- 逻辑：`and` `or` `not`
- 取值：字符串 / 数字常量，以及下列变量

| 变量 | 可用位置 | 含义 |
|------|---------|------|
| `${Business.InputDataID}` | 节点步骤 `data` | 本次 `business_call@input` |
| `${Business.ExpectDataID}` | 节点步骤 `data` | 本次 `business_call@expect` |
| `${Business.Actual.<字段>}` | 边 `condition` | 已执行步骤产生的实际输出（接口响应字段、`auto_capture` 捕获值等） |

运行时在每个节点后评估出边条件：**必须恰好命中 1 条**，0 条或多条命中都会直接失败，不会默认走第一条边。

节点步骤中 `send` / `type` 的 `data` 为 `${Business.InputDataID}` 时，框架把输入表该行中**与目标模型元素同名的字段**投影给该模型使用，不需要为执行模型再复制一份数据行。

### 17.6 数据表约定

业务模型 `id="B"` 固定对应两张**普通** SQLite 逻辑表，不需要专用元表，也不在业务 XML 中声明字段：

| 逻辑表 | `table_kind` | 内容 |
|--------|--------------|------|
| `B` | `data` | 业务输入字段（如 `username`、`password`） |
| `B_verify` | `verify` | 期望输出字段；可含保留列 `expected_path` |

- Verify 行中每个字段都会与 `${Business.Actual.<字段>}` 逐一比较
- `expected_path` 是保留字段，与实际路径（`a>b>c` 格式）比较
- 字段集合一致性等规则与普通数据表相同（见第 5 章）；仍用 `rodski data` 命令维护

### 17.7 在 Case 中调用：`<business_call>`

```xml
<case execute="是" id="TC-BM-LOGIN-OK" title="登录成功基本流">
  <test_case>
    <business_call id="login_success" ref="login_flow" flow="F_LOGIN_SUCCESS"
                   input="LOGIN_OK_01" expect="LOGIN_OK_01"/>
  </test_case>
</case>
```

| 属性 | 必填 | 说明 |
|------|:---:|------|
| `ref` | 是 | 业务模型 `id` |
| `flow` | 是 | 本 Case 要验证的业务流 `id` |
| `input` | 是 | 输入表 `B` 中的 DataID |
| `expect` | 是 | 期望表 `B_verify` 中的 DataID |
| `id` | 否 | 本次调用 ID，用于结果与日志关联 |

规则：

- `<business_call>` 是 Case 元素，**不是关键字**，不进入 SUPPORTED；可出现在 `pre_process` / `test_case` / `post_process`、`scenario`、`if/elif/else`、`loop` 中
- `flow` 只是**测试目标和断言**，不会强制选边或跳过节点；实际路径由输入数据和真实业务结果决定
- 以下任一情况 `business_call` 失败，Case 随之失败：实际路径 ≠ flow 路径；Verify 字段不一致；边条件未唯一命中；节点步骤执行失败
- 一个 Case 通常只验证一条 flow；覆盖多条路径请写多个 Case（如成功 / 凭据错误 / 账号锁定各一个）
- 只有 `<business_call>`、没有直接浏览器 `<test_step>` 的用例，按所引用业务模型节点里的步骤决定是否启用浏览器（v11.16.0 修复）：业务模型含 UI 步骤（`navigate` 到网页 / `type` / `verify` 等）启用浏览器；只含接口 `send` / 数据库 `DB` 或移动端 / 桌面端 / gui_agent 步骤时不启用。`navigate` 到 `app://android|ios|harmony` 的移动端 App URI 不启用浏览器

### 17.8 结果与覆盖率

`result.xml` 中 `business_call` 步骤带 `<business_result>` 子元素，记录 `ref`、`flow`、`input`、`expect`、`passed`、实际路径、期望路径、实际/期望字段、各节点步骤输出和断言错误。`rodski business coverage` 只从这些正式结果汇总节点 / 边 / flow 覆盖率。

### 17.9 CLI

```bash
rodski business list      <module>                     # 列出业务模型
rodski business flow-list <module> --id login_flow     # 列出业务流
rodski business validate  <module> [--id login_flow]   # XSD + 图静态校验
rodski business graph     <module> --id login_flow [--format mermaid|json] [--flow F_LOGIN_SUCCESS]
rodski business coverage  <module> [--id login_flow] [--result <result.xml|目录>] [--format text|json]
rodski business debug     <module> --id login_flow --flow F_LOGIN_SUCCESS \
                          --input LOGIN_OK_01 --expect LOGIN_OK_01   # 仅调试，不产生正式结果
```

正式执行仍用 `rodski run <module>/case/...`。完整可运行示例见 `rodski-demo/mock_api/business_model/`。

### 17.10 编写顺序建议

1. 先画业务图：入口 → 动作节点 → 判定点 → 各终点，确认每个分支的判定字段来自真实响应
2. 写 `business/business.xml`，为每条合法路径定义 flow（至少一条 `basic`）
3. 运行 `rodski business validate`，再用 `graph --format mermaid` 目视检查
4. 在数据表（CSV 或 `data.sqlite`）建 `B` / `B_verify` 表，按 flow 准备成对的 DataID
5. 每条 flow 写一个 Case 的 `<business_call>`，运行后用 `business coverage` 检查覆盖

---

## 18. GUI Agent 用例（v11.13.0）

需要安装 `pip install "rodski[gui-agent]"`（Python ≥ 3.11），并在执行环境设置 `GUI_AGENT_ALLOW_SCREENSHOT_EGRESS=1`（授权把截图发给模型服务）。未授权时相关步骤直接判 **ERROR**（`ai_cause=no_egress`），不会截图外发。模型服务地址与 Key 由 gui-agent 自己读取（`GUI_AGENT_MODEL_*`），不要写进用例或 globalvalue。

### 18.1 纯描述用例

```xml
<case execute="是" id="login_desc" title="登录后看到首页">
  <description format="markdown">
打开登录页，用账号 admin / 密码 admin123 登录，确认看到"首页"标题。
  </description>
  <test_case/>
</case>
```

- `<description>` 写在 `<metadata>` 之后、`<pre_process>` 之前；`test_case` 可以为空，但用例必须有步骤或有描述。
- 只有描述时整条用例交 gui-agent 执行并判定（`judged_by="ai"`）；`pre_process` / `post_process` 照常执行。
- 既有步骤又有描述时默认按步骤执行；`rodski run <模块> --by-description` 改为按描述执行。

### 18.2 混合用例：`<gui_step>`

```xml
<case execute="是" id="order_mix" title="规则步骤 + AI 步骤">
  <test_case>
    <test_step action="set" model="" data="user=admin"/>
    <gui_step title="登录" timeout="90">用 ${user} 登录，看到首页后停止</gui_step>
    <test_step action="verify" model="Home" data="V001"/>
  </test_case>
</case>
```

- `<gui_step>` 可写在三个阶段及 `if` / `elif` / `else` / `loop` / `scenario` 内；正文不能为空，支持 `${变量}`。
- `title` 可选（写入结果 step 的 `model`）；`timeout` 为本步骤预算（正整数秒）。
- gui-agent 结论：`passed` → PASS，`failed` → FAIL，`error` / 无法判断 → ERROR。`gui_step` 不通过时中止所在阶段。

### 18.3 globalvalue 的 `gui_agent` 组

```xml
<group name="gui_agent">
  <var name="platform" value="linux"/>                 <!-- linux / macos / windows / android -->
  <var name="allowed_apps" value="calc=gnome-calculator"/>
  <var name="allowed_keys" value="Enter,Tab"/>
  <var name="max_steps" value="20"/>
  <var name="keep_trace" value="failed"/>              <!-- failed（默认）/ all / none -->
</group>
```

完整变量表见 `CORE_DESIGN_CONSTRAINTS.md` §25.6；未知变量或非法值在执行前报错。

### 18.4 `vision` 走 gui-agent 后端

```xml
<!-- globalvalue.xml -->
<group name="DefaultValue"><var name="perception_backend" value="gui_agent"/></group>
<!-- model.xml -->
<element name="submit"><location type="vision">页面右下角的"提交"按钮</location></element>
```

`gui_agent` 后端只在显式指定时使用，不参与自动选择。

### 18.5 `driver_type="gui_agent"` 模型

```xml
<model name="Calc" driver_type="gui_agent">
  <element name="seven"><location type="vision">数字键 7</location></element>
  <element name="equals"><location type="vision_bbox">400,600,460,650</location></element>
</model>
```

- 截图与点击、输入、按键经 gui-agent 的 I/O 通道，可驱动任意平台 GUI；定位器只支持 `vision` 与 `vision_bbox`（截图物理像素）。
- 用 `launch` 启动应用；不支持 `navigate`、`hover`、`get` 读文本、`select`。未知 `driver_type` 在加载模型时即报错。

### 18.6 结果与轨迹

- `result.xml` 的 `<result>` / `<step>` 增加 `judged_by`（`rule` / `ai`）、`ai_cause`、`agent_trace`。
- 轨迹目录 `case/<用例文件相对路径>/gui_agent/<case_id>-<阶段>-<序号>/`（描述模式为 `<case_id>-description`）；默认只保留不通过步骤的轨迹。
- 退出码仍只有 0 / 1：有 FAIL 或 ERROR 即为 1。
- 执行能力：用到 gui-agent 的用例需要执行器具备 `gui-<os>` 能力（默认 `gui-linux`）。含 `<gui_step>` / `<description>` 或 `gui_agent` 驱动的用例不参与 `--workers` 并行，按顺序执行。

---

## 附录：关键字速查清单

下列 **`action` 取值**与 `rodski/schemas/case.xsd` 中 **`ActionType` 枚举**一致：共 18 个枚举值 = 17 个关键字 + 兼容项 `check`（语义上等同 `verify`）。

### A. UI 与通用

| 关键字 | 用途 |
|--------|------|
| `navigate` | 导航到 URL（无浏览器时自动创建） |
| `launch` | 启动桌面应用：`launch <Desktop模型> <DataID>`（数据行写 `app_path` / `app_name`）；移动端模型数据行写 `app_package` / `bundle_id` / `bundle_name`，可选 `restart` / `clear_data`（v11.15.0）；Web 模型或 model 为空时只接受 http(s) URL，等同 `navigate` |
| `close` | 关闭浏览器 |
| `type` | UI 批量输入（PC/移动端统一） |
| `verify` | 批量验证（UI + 接口 + DB）；UI 模型自动重试到期望值，支持 `$count` / `$exists` / `$visible` 等原生断言（v11.6.0） |
| `check` | 与 `verify` 等价（XSD 枚举中的兼容项） |
| `assert` | 图片 / 视频视觉断言（`type=image\|video`、`reference`、`threshold` 默认 0.8）；值断言请用 `verify` |
| `wait` | 等待指定秒数（固定等待；等异步结果请直接 `verify`） |
| `evaluate` | 执行 JS（仅 Web，逃生舱；`file:` 引用 `fun/js/*.js`） |
| `upload_file` | 上传文件 |
| `clear` | 清空输入框 |
| `get_text` | 已废弃，请改用 `get` |
| `get` | 三模式取值：model+DataID → 模型元素文本（推荐）；CSS 选择器 → UI 元素文本（低级补充）；变量名 → 命名变量读取 |
| `screenshot` | 手动截图 |

### B. 接口关键字

| 关键字 | 用途 |
|--------|------|
| `send` | 发送接口请求（模型 + 数据），响应含 status + body |

### C. 数据与高级关键字

| 关键字 | 用途 |
|--------|------|
| `set` | 设置变量 |
| `DB` | 执行数据库操作（query/execute） |
| `run` | 沙箱执行 Python 代码，stdout → Return |

> UI 原子动作（click、select 等）**不是**独立 `action`，而是写在数据表 `field` 值中，由 `type` 批量模式识别（见 [5.4](#54-批量输入时的特殊值)）。  
> 接口测试通过 `send` + `verify`（或 `check`）完成，与 UI 的 `type` + `verify` 对称。

---

## 附录：测试结果 XML（result.xsd）

`rodski/schemas/result.xsd` 描述框架写入的 **`result/rodski_{ts}/result.xml`**，手工一般**不需要**编写，了解结构即可排查报告问题。

| 约束 | 说明 |
|------|------|
| 根元素 | `<testresult>` |
| 子元素顺序 | 先 `<summary>`（1 个），再 `<results>`（1 个） |
| `<summary>` | `total` / `passed` / `failed` 必填；`skipped`、`errors` 等有默认值 |
| `<summary>` 运行标注 | v11.6.0 新增可选属性 `evidence_mode`（`full` \| `concise`）与 `session_mode`（`isolated` \| `shared_browser` \| `shared_session`），记录本次运行实际生效的记录模式与会话模式；HTML 报告页眉同步显示 |
| `<results>` 下 `<result>` | `case_id`、`status` 必填；`status` 只能是 `PASS` \| `FAIL` \| `SKIP` \| `ERROR`；`case_file`（v11.5.0 新增，可选）记录该用例所属文件相对 `case/` 的 POSIX 路径，跨文件同 `case_id` 时用于消歧，见 [§3.2.1](#321-用例-id-唯一性v11500)、[§9.8](#98-结果目录说明v11500) |
| `<result>` / `<step>` GUI Agent 属性 | v11.13.0 新增可选属性 `judged_by`（`rule` \| `ai`）、`ai_cause`、`agent_trace`，见 [§18.6](#186-结果与轨迹) |
| `<result>` 数据驱动属性 | v11.9.0 新增可选属性 `instance_id`、`template_case_id`、`driver`、`data_id`、`instance_title`、`replacements`；数据驱动实例的 `case_id` 与 `instance_id` 均为 `用例ID[DataID]`，见 [§10.10](#1010-计划级数据驱动v1190) |

---

**文档版本**: v11.10.0
**最后更新**: 2026-10-22
