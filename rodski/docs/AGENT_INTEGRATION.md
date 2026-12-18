# Agent 集成指南

**版本**: v11.11.0
**日期**: 2026-10-28
**目标读者**: AI Agent 开发者

---

## 1. 概述

### 1.1 集成模式

RodSki 作为执行引擎，Agent 作为智能层：

```
Agent (探索/决策) → XML (活文档) → RodSki (执行) → 结果 → Agent (分析)
```

**重要**：RodSki 是 Agent 的执行工具和协议层，不是 Agent 框架。RodSki 不编排 Agent，不管理对话，不做规划决策。Agent 调用 RodSki，RodSki 返回确定性结果。

### 1.2 核心职责

| 组件 | 职责 |
|------|------|
| Agent | 页面探索、XML 生成、结果分析、策略调整 |
| RodSki | XML 解析、操作执行、结果返回 |

---

## 2. 集成步骤

### 2.1 环境准备

```bash
# 克隆项目
git clone <repo>
cd rodski

# 安装 rodski（根目录 pyproject.toml）
pip install -e .

# Web 用例需要 Playwright（未包含在基础依赖中）
pip install playwright
playwright install chromium

# 验证安装
rodski --version          # 输出 RodSki 11.10.0
```

### 2.2 基础调用

```python
import subprocess
from pathlib import Path

# 执行测试（在测试模块目录下执行，或传入模块 / case 目录的完整路径）
result = subprocess.run(
    ["rodski", "run", "case/test.xml"],
    capture_output=True,
    text=True
)

# 检查结果
if result.returncode == 0:
    print("执行成功")
else:
    print(f"执行失败: {result.stderr}")
```

### 2.3 结果解析

```python
import glob
import os
import xml.etree.ElementTree as ET

# 读取结果文件：每次运行生成 result/rodski_{ts}/result.xml（同一秒多次运行目录名追加 _2、_3）
result_file = max(glob.glob("result/rodski_*/result.xml"), key=os.path.getmtime)
tree = ET.parse(result_file)
root = tree.getroot()

# 提取摘要
summary = root.find("summary")
total = summary.get("total")
passed = summary.get("passed")
failed = summary.get("failed")

# 分析失败用例（status 取值 PASS / FAIL / SKIP / ERROR）
for result in root.iter("result"):
    if result.get("status") not in ("FAIL", "ERROR"):
        continue
    case_id = result.get("case_id")
    error = result.get("error_message")      # 错误信息是 <result> 的属性，没有 error 子元素
    error_type = result.get("error_type")
    # Agent 分析错误并决策
```

结构见 `rodski/schemas/result.xsd`。也可以直接用 `rodski run <path> --output-format json` 读取标准输出中的 JSON 结果。

---

## Agent 接口契约

### CLI 命令

| 命令 | 用途 | 输出 |
|------|------|------|
| `rodski run <path> [--output-format json]` | 执行测试 | JSON 结构化结果 |
| `rodski run <path> --dry-run` | 干跑验证（不执行） | 验证结果 |
| `xmllint --noout --schema rodski/schemas/case.xsd <case.xml>` | 用 XSD 校验单个 XML（model / plan / business / globalvalue 换成对应的 `*.xsd`）；rodski 没有顶层 `validate` 子命令 | 校验结果 |
| `rodski data validate <module> [--orphans]` | 校验数据层（CSV 或 `data.sqlite`，混用报 `data_format_mixed`；CSV 空单元格给 `empty_cell` 警告）；`--orphans` 额外检查未被引用的逻辑表与 DataID | 文本 |
| `rodski data format <module> [--json]` | 输出模块数据表格式 `csv` / `sqlite` / `none` / `mixed`（v11.16.0） | 文本 / JSON |
| `rodski data convert <module> --to csv\|sqlite [--check] [--keep-source] [--json]` | 两种格式无损互转；`--check` 只做往返校验不写文件；默认成功后删除原格式；退出码 0/1/2（v11.16.0） | 文本 / JSON |
| `rodski plan validate [plan_id]` | 校验 `plan/*.xml`；须在模块目录下执行 | 文本 |
| `rodski business validate <module> [--id REF]` | 校验 `business/*.xml` 业务模型 | 文本 |
| `rodski model lint <module>` | 检查未使用 / 未定义的模型。注意 `rodski model validate <name>` 只校验 `models/*.json` 轻量模型，不校验 `model/model.xml` | 文本 |
| `rodski run <path> --headless` | 无头模式执行 | JSON 结果 |
| `rodski roam --case-file <相对 case/ 的路径> --case-id <case_id> --output-format json [path]` | 定向执行一条合格用例并漫游；资格错误显式返回（v11.5.0 起，原 `--case <case_id>` 拆分为文件 + ID，见 [CORE §6.5/§7.7](../docs/CORE_DESIGN_CONSTRAINTS.md)） | JSON 结构化结果，含 `roam_summary` |
| `rodski run <path> --roam --output-format json` | 批量执行，并对合格且通过的 UI 用例漫游 | JSON 结构化结果；不合格用例静默跳过漫游 |
| `rodski capabilities` | 查询框架能力清单；v11.6.0 起含 `pitfalls` 字段（AI 编写契约速查，与 rodski-skills「契约速查」同源） | JSON |
| `rodski case lint <module>` | 静态检查常见写法问题：固定 `wait`、`WaitTime > 0`、`evaluate` 断言模式、弹窗垫片、`sql`/`query` 均无效等（v11.6.0 规则见 GUIDE §5.7.4 / CORE §1.5） | 文本；有 ERROR 时非 0 退出 |
| `rodski run <path> --report junit` | 额外生成 `result/{run}/junit.xml`，可与 `html` 逗号并列（v11.6.0） | JUnit XML |
| `rodski run <path> --workers N` | 按用例文件并行执行，结果合并到同一运行目录（v11.6.0）；计划写了 `<suite>` 时按测试套并行，受 `max_parallel` 限制（v11.11.0） | 同 `rodski run` |
| `rodski plan compile @plan_id [--json]` | 编译测试计划：测试套、每套 `requires` / `tags` / 用例、`max_parallel`、digest（v11.11.0，CORE §7.9）；须在模块目录下执行 | 文本；`--json` 输出 `rodski.plan-manifest/1` |
| `rodski run @plan_id --suite ID[,ID] [--expect-digest D]` | 只执行指定测试套；digest 与当前编译结果不一致时在副作用前报错（v11.11.0） | 同 `rodski run` |
| `rodski run <path> --session-mode isolated\|shared_browser\|shared_session` | 浏览器会话复用方式（v11.6.0，覆盖 `DefaultValue.SessionMode`） | 同 `rodski run` |
| `rodski run <path> --evidence full\|concise` | 截图证据模式；`concise` 只保留失败截图，录像不变（v11.6.0） | 同 `rodski run` |
| `rodski data set <module> <table> <data_id> field=value ...` | 直接修改当前格式数据表中的数据行（CSV 下改写对应 CSV 文件、保持行顺序；另有 `add-row` / `delete-row`，v11.6.0） | 文本 |
| `rodski data add-row <module> <table> <data_id> field=value ... [--remark 备注]` | 向已存在的逻辑表新增一行，必须给出完整字段集合 | 文本 |
| `rodski run <path> --trace` | 额外导出 `trace.json`（run / case / keyword 三层 span，含耗时、重试指标）；`rodski roam` 同样支持 | 同 `rodski run` + `trace.json` |
| `rodski run <path> --cdp <endpoint>` | 附加到已启动的远程调试浏览器（如 `--cdp :9222` 或 `http://127.0.0.1:9222`），复用其页面与登录态；仅 Web 用例生效，附加时 `--headless` / `--browser` 不生效（暂停接管工作流） | 同 `rodski run` |
| `rodski explore-step --module <dir> --session <id> --action <action> [--model M] [--data D] [--cdp <endpoint>]` | 单步执行一条探索动作并返回结构化结果；另有 `--confidence`、`--reversible` / `--no-reversible`、`--budget-steps`（默认 50）、`--budget-duration`（秒，默认 300）、`--budget-tokens`、`--budget-cost` | JSON（`--output text` 输出文本） |
| `rodski queue [--module M] [--plans @p1,@p2] [--devices D1,D2] [--platform android\|ios]` | 多设备队列：调度单元是测试套（计划不写 `<suite>` 时是整个计划），一个单元只在一台设备上执行，空闲设备领取下一个单元；不需要设备的套由本地 worker 执行（v11.11.0）；另有 `--suite`、`--local-slots`、`--max-parallel`、`--list-devices`、`--retry-failed-plans N`、`--no-requeue-on-device-loss`、`--allow-cross-platform-plan`、`--dry-run` | 文本 |

> `--workers` / `--session-mode` / `--evidence` / `--report` 不是执行范围 selector，可与 `@plan_id` 同用（CORE §7.7）。

### 按测试套分发（v11.11.0，测试工厂等执行方）

测试计划自己描述"如何被执行"：划分测试套、每个套需要的能力、并发上限（CORE §7.9）。执行方只做三件事，**不得**在自身配置中写具体用例的分配：

1. 在模块目录执行 `rodski plan compile @plan_id --json`，读取分发清单（`schema = rodski.plan-manifest/1`）。非 0 退出时清单只有 `errors`，整计划不分发。
2. 对 `suites` 中 `execute=true` 的每个套，找到能**同时**提供 `requires` 全部能力（`web` / `android` / `ios` / `desktop`）并满足 `tags` 的执行器；同一计划同时执行的套数不超过 `max_parallel`（null = 不限）。套不得再拆分。
3. 在执行器上运行 `rodski run @plan_id --suite <套id> --expect-digest <digest>`（移动端再加 `--platform` / `--udid`）。digest 不一致说明计划或用例在编译后被改动，命令在副作用前以非 0 退出，执行方应重新编译。

`implicit_suite=true`（计划不写 `<suite>`）时整个计划是一个单元，直接运行 `rodski run @plan_id --expect-digest <digest>`，不传 `--suite`。

结果：`result.xml` 每条 `<result>` 带 `suite_id`，`<summary>` 带 `plan_id` / `suites` / `digest`。本机多设备可直接用 `rodski queue --plans @plan_id --platform android`（按套分发，`--local-slots` 控制无需设备的套的本地并发）。

注意事项：

- 清单编译时用了 `--allow-cross-platform-plan` 放行同时需要 android 与 ios 的套，执行时也要传同一参数，否则 `run` 的预检会拒绝。
- 执行方自己分配设备时，在执行器上加 `--no-queue`（或 `--udid`），防止模块的多设备配置把 `run` 自动转成本机设备队列。选中的套都不需要 android / ios 时 `run` 不会自动转队列。
- 套内用例全部停用时该套不会出现在 `rodski queue` 的 `summary.json` 中；这些用例在清单的 `skipped` 里。


### 唯一输入格式

所有输入均为 XML 文件或 SQLite 数据库：
- `case/**/*.xml` — 用例定义（支持任意多级子目录，递归发现，v11.5.0 起）
- `model/model.xml` — 元素模型（唯一定位器格式：`<location type="...">值</location>`）
- `data/_tables.csv` + `data/<表名>.csv`（CSV，推荐）或 `data/data.sqlite`（旧格式）— 测试数据（按模块二选一，不得混用）
- `data/globalvalue.xml` — 全局变量

### 唯一输出格式

执行结果为 `execution_summary.json`，结构见 §8。

### 错误契约

| 错误类型 | exit_code | Agent 处理策略 |
|---------|-----------|---------------|
| 元素未找到 | 1 | 重新探索页面，更新 model XML |
| 超时 / 断言在异步页面上失败 | 1 | **不要添加 `wait` 步骤**：所有查找测试对象的步骤（`type` 每个字段、`verify`、`get` 等）都自动等待（v11.7.0，上限 `DefaultValue.AutoWait` 毫秒；v11.10.0 起不设置默认 10000、每 1 秒探测一次，`0` = 关闭），数据确实更慢时调大；SKI326 信息中的"共探测 N 次"可用来判断是否等满；元素数量 / 存在 / URL 断言改用原生操作符（CORE §4.6） |
| 断言失败 | 1 | 检查预期值或页面状态；错误信息逐字段给出期望 / 实际，元素级断言 0 匹配时报「实际 0」，通常意味着选择器已失效 |
| 契约类错误（verify 缺字段、SQL 参数、XML 属性非法字符、非法 action、字段集合不一致） | 1 / 2 | 按错误信息中的修复提示（hint）修改；常见坑见 `rodski capabilities` 的 `pitfalls` |
| XML 格式错误 | 2 | 校验并修复 XML |
| 配置缺失 | 2 | 检查 config 文件 |
| `SKI701` Hook 拒绝执行（`before_keyword` deny 或外部命令 hook exit code 2） | 1 | 检查 `hooks.json`/进程内回调的拒绝原因（`reason` 字段），确认是否为预期的高危操作拦截 |
| `SKI702` Hook 执行超时 | 1 | 检查外部命令 hook 脚本本身是否卡死；必要时调大 `hooks.json` 中的 `timeout` |
| `SKI703` `on_run_start` 合规检查未通过 | 1 | 查看 `checks_failed` 列表定位具体检查项；目录结构缺失必须先修复，其余检查项可用 `--force-compliance` 显式跳过（会留痕） |
| `SKI801` 漫游用例未找到 | 1 | 检查 `--case-file`/`--case-id` 和用例文件路径；该错误只用于定向 `rodski roam --case-file --case-id` |
| `SKI802` 定向漫游资格不满足 | 1 | 确认 `Roam.Enabled=是`、`case.roam="是"` 且本次为显式漫游；批量 `run --roam` 对同类不合格用例静默跳过 |
| `SKI803` 不支持的漫游用例类型 | 1 | 仅允许 `component_type` 为空或为 `界面` 的用例声明 `roam="是"`；接口/数据库用例应移除该声明 |

### 两级防御：Codex/Claude Code Hooks 与 RodSki 内部 Hooks（v8.2.0）

Agent 上游若使用 Codex/Claude Code 驱动 `rodski` CLI，会存在两层独立的 hook 防御：

1. **上游 Agent 层（Codex/Claude Code Hooks）**：拦截的是"Agent 要不要执行 `rodski run ...` 这条命令"，关注点是命令注入、破坏性操作、密钥泄露等通用编码 agent 风险。
2. **RodSki 内部层（本节描述的 Hooks 机制）**：拦截的是"这条命令内部，某个关键字/某次运行是否合规"，关注点是 RodSki 特有的风险（测试用例误跑生产环境、`DB` 写操作、目录结构/数据一致性缺陷）。

两层职责不重叠、不需要互相感知：上游 Agent 放行了 `rodski run` 调用，不代表 RodSki 内部的 `before_keyword`/`on_run_start` 就会放行具体的关键字执行；反之，RodSki 内部合规检查全部通过，也不代表这次调用本身对上游 Agent 是安全的。Agent 集成时应把两层都视为需要遵守的约束，而不是"通过其中一层就够了"。

详见 `.pb/specs/rodski-hooks-design.md` §2、§7，事件清单与配置示例见 `rodski/docs/HOOKS_REFERENCE.md`。

### 漫游决策引擎注入（v8.4.0）

v8.4.0 完成架构解耦：`rodski/core/` 不再包含任何具体决策引擎实现，漫游需要 Agent（或 `--roam-engine` 模块）主动注入引擎。

**进程内注入**（API 调用场景）：

```python
class AgentRoamEngine:
    def next_action(self, context):
        return {
            "next_action": {"action": "type", "model": "Search", "data": "D002"},
            "confidence": 0.85,
            "reversible": True,
            "usage": {"tokens": 320, "cost_usd": 0.002},
            "stop": False,
        }

executor = SKIExecutor(
    case_path="case/",
    driver=driver,
    hooks={"on_case_pass_roam_ready": [lambda context: AgentRoamEngine()]},
)
```

**CLI 模块注入**（subprocess 场景，v8.4.0 新增）：

```python
# my_engine.py — 须导出 create_engine()
def create_engine():
    return AgentRoamEngine()
```

```bash
rodski roam --case-file login.xml --case-id tc001 --roam-engine my_engine.py <module>
rodski run case/ --roam --roam-engine my_engine.py
```

Handler 可以直接返回带 `next_action(context)` 的引擎、返回该引擎的 factory，或作为 callable 返回首个 decision 字典。自定义 decision 可附带 token/cost usage，由核心预算守卫统计。Handler 缺失、抛错或返回不可用对象时记录 warning 并跳过；所有 Handler 均无效时会话以 `stopped_reason="no_handler"` 正常结束。

漫游在 `test_case` 成功后、`post_process` 前同步运行。动作复用普通 `_run_steps` 步骤入口，不通过运行时控制命令队列。不可逆或低置信度动作只记录；漫游 finding、动作失败和预算耗尽不改变基础用例 PASS/FAIL。

Agent 消费 `--output-format json` 时，应读取每条结果的 `roam_summary`。摘要及其 findings 保留 `base_case_id`（关联回基础用例）和 `triggered_by`（`single_case` 或 `batch_just_passed`）。v8.4.0 起 `CaseReport.roam`（`RoamReport` dataclass）同步写入，可通过报告 API 读取。

---

## 3. XML 生成策略

### 3.1 模型 XML

所有模型写在同一个 `model/model.xml` 中（唯一模型文件名），按模型名增量替换：

```python
import xml.etree.ElementTree as ET
from pathlib import Path

def generate_model_xml(module_dir, page_name, elements):
    """
    elements: [{"name": "loginBtn", "loc_type": "vision", "loc_value": "登录按钮"}]
    """
    path = Path(module_dir) / "model" / "model.xml"
    root = ET.parse(path).getroot() if path.exists() else ET.Element("models")
    for old in root.findall(f"model[@name='{page_name}']"):
        root.remove(old)
    model = ET.SubElement(root, "model", name=page_name)
    for elem in elements:
        el = ET.SubElement(model, "element", name=elem["name"], type="web")
        loc = ET.SubElement(el, "location", type=elem["loc_type"])
        loc.text = elem["loc_value"]
    ET.indent(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
    return path
```

### 3.2 用例 XML

```python
def generate_case_xml(case_id, title, steps):
    """
    steps: [{"action": "type", "model": "LoginPage", "data": "L001"}]
    """
    xml = f'<cases>\n  <case execute="是" id="{case_id}" title="{title}">\n'
    xml += '    <test_case>\n'
    for step in steps:
        xml += f'      <test_step action="{step["action"]}" model="{step["model"]}" data="{step["data"]}"/>\n'
    xml += '    </test_case>\n  </case>\n</cases>'

    Path(f"case/{case_id}.xml").write_text(xml)
    return xml
```

### 3.3 测试数据（CSV 或 data.sqlite）

测试数据写入当前模块的数据格式文件（推荐 CSV：`data/_tables.csv` + `data/<表名>.csv`；旧格式 `data/data.sqlite`；同一模块二选一，不能混用；`data.xml` / `data_verify.xml` 已废弃，存在即运行报错）。`rodski init` 默认创建 `data/_tables.csv`；`rodski data add-row` 只能向已存在的逻辑表加行，所以新表先在 `_tables.csv` 与 `<表名>.csv` 注册表与字段（或 `rodski data convert --to sqlite` 后按下面 Python 示例写 SQLite），再用 CLI 写行：

```python
import sqlite3
import subprocess
from pathlib import Path

def write_data_rows(module_dir, table, fields, rows, kind="data"):
    """
    table: 逻辑表名 = 模型名；验证表为 {模型名}_verify，kind="verify"
    fields: 完整字段列表；每行都必须给全，不用的字段填 BLANK / NULL / NONE
    rows: [{"id": "L001", "fields": {"username": "admin", "password": "123", "loginBtn": "click"}}]
    """
    db = Path(module_dir) / "data" / "data.sqlite"
    conn = sqlite3.connect(db)
    if not conn.execute("SELECT 1 FROM rs_datatable WHERE table_name=?", (table,)).fetchone():
        conn.execute(
            "INSERT INTO rs_datatable VALUES (?, ?, ?, 'standard', '', CURRENT_TIMESTAMP)",
            (table, table, kind),
        )
        conn.executemany(
            "INSERT INTO rs_datatable_field VALUES (?, ?, ?)",
            [(table, f, i) for i, f in enumerate(fields)],
        )
        conn.commit()
    conn.close()
    for row in rows:
        subprocess.run(
            ["rodski", "data", "add-row", str(module_dir), table, row["id"],
             *[f"{k}={v}" for k, v in row["fields"].items()]],
            check=True,
        )
```

已有行改值用 `rodski data set <module> <table> <data_id> field=value ...`；写完后用 `rodski data validate <module>` 校验。

---

## 4. 关键字与数据规则（Agent 必读）

> Agent 生成 XML 时必须遵循以下规则。完整细节见 `TEST_CASE_WRITING_GUIDE.md`。

### 4.1 数据引用格式

Case XML `data` 属性支持三种引用：

| 格式 | 说明 | 示例 |
|------|------|------|
| `GlobalValue.组名.变量名` | 全局变量 | `GlobalValue.DefaultValue.URL` |
| `表名.DataID` | 整行数据（用于 type/verify） | `Login.L001` |
| `表名.DataID.字段名` | 单个字段值 | `Login.L001.username` |

**解析顺序**：GlobalValue → 数据表字段 → Return。

### 4.2 Return 引用机制

Return 引用用于在步骤间传递数据。

| 格式 | 说明 |
|------|------|
| `${Return[-1]}` | 上一步返回值 |
| `${Return[-2]}` | 上上步返回值 |
| `${Return[0]}` | 第一步返回值 |

**关键规则**：Return 引用 **只能写在数据表（CSV 或 `data.sqlite`）的字段值中**，不能写在 Case XML 的 `data` 属性。下例用 XML 形式示意数据表字段。

```xml
<!-- ✅ 正确：Return 在数据表 field 中 -->
<field name="orderNo">${Return[-1]}</field>

<!-- ❌ 错误：Return 在 Case XML data 属性中 -->
<test_step action="verify" model="Order" data="${Return[-1]}"/>
```

### 4.3 哪些关键字产生 Return 值

| 关键字 | 返回值内容 |
|--------|-----------|
| `get` / `get_text` | 元素文本 |
| `verify` | 批量验证时的实际值字典 |
| `assert` | 断言结果 |
| `type`（批量模式） | 本次输入使用的完整数据行 |
| `send` | HTTP 响应（`status` 状态码 + 响应体字段） |
| `DB` | query → 结果集列表；execute → 受影响行数 |
| `run` | 脚本 stdout 输出（自动尝试 JSON 解析） |

### 4.3.1 推荐：Agent 生成 XML 时优先使用 set/get

Agent 生成用例 XML 时，**步骤间数据传递优先使用 `set`/`get` 命名变量**，而非 Return 索引。

**生成规则：**

1. 当一个步骤的返回值需要被后续步骤引用时，紧跟一条 `set` 步骤将其存入命名变量
2. 后续步骤在数据表 `<field>` 中通过 `${变量名}` 引用
3. 仅当步骤紧邻且无歧义时，才使用 `${Return[-1]}`

**Agent 生成示例：**

```xml
<!-- Agent 生成的接口测试用例 -->
<test_case>
  <!-- 1. 登录获取 token -->
  <test_step action="send" model="LoginAPI" data="D001"/>
  <test_step action="set" model="" data="auth_token=${Return[-1].token}"/>

  <!-- 2. 使用 token 创建订单（${auth_token} 在数据表中引用） -->
  <test_step action="send" model="OrderAPI" data="D001"/>
  <test_step action="set" model="" data="order_id=${Return[-1].orderId}"/>

  <!-- 3. 查询并验证订单（${order_id} 在数据表中引用） -->
  <test_step action="send" model="QueryOrderAPI" data="D001"/>
  <test_step action="verify" model="QueryOrderAPI" data="V001"/>
</test_case>
```

**为什么 Agent 应优先 set/get：**

- **避免索引计算错误**：Agent 生成多步用例时，Return 索引容易因步骤增删而错位
- **提升可维护性**：`${auth_token}` 自描述，无需回溯步骤编号
- **适合迭代修复**：修复失败用例时插入新步骤不影响已有变量引用

> Return 索引仍然支持，适合步骤紧邻的简单场景。

### 4.4 数据表 field 特殊值

`type` 批量输入时，数据表 `<field>` 值中的以下内容有特殊含义：

#### UI 动作关键字

| 动作值 | 说明 |
|--------|------|
| `click` | 点击该元素 |
| `double_click` | 双击 |
| `right_click` | 右键点击 |
| `hover` | 鼠标悬停 |
| `select【选项值】` | 下拉选择（中文方括号） |
| `key_press【按键】` | 键盘按键（如 `Tab`、`Enter`、`Control+A`） |
| `drag【目标定位器】` | 拖拽到目标位置 |
| `scroll` | 默认向下滚动 300px |
| `scroll【x,y】` | 自定义滚动距离 |

```xml
<!-- 示例：含动作关键字的数据行 -->
<row id="L001">
  <field name="username">admin</field>
  <field name="password">admin123</field>
  <field name="loginBtn">click</field>
  <field name="roleSelect">select【管理员】</field>
</row>
```

#### 控制值

| 值 | 说明 |
|----|------|
| `.Password` 后缀 | 输入时去掉后缀，日志中显示 `***` |
| 空值（字段值为空串；v6.7.6 起字段不可省略） | UI 跳过该元素（不输入，也不清空输入框；只含空格的值照常输入）。要清空请用 `clear` |
| `BLANK` | UI 跳过 / 接口传空字符串 |
| `NULL` | UI 跳过 / 接口传 null |
| `NONE` | UI 跳过 / 接口不发送该字段 |

verify 中：`BLANK` 在 UI / DB 模型跳过、接口模型期望空字符串；`NULL` 期望 null（UI 跳过）；`NONE` 一律跳过该字段（与 GUIDE §5.4 一致）。

### 4.5 send — 接口模型约定

接口模型在 model.xml 中定义，使用以下保留元素名：

| 元素名 | 作用 | 说明 |
|--------|------|------|
| `_method` | HTTP 请求方式 | GET / POST / PUT / DELETE |
| `_url` | 请求地址 | 绝对 URL 或相对路径 |
| `_header_*` | 请求头 | 如 `_header_Authorization`、`_header_Content-Type` |
| 其他 | 请求体/查询参数字段 | POST/PUT → JSON body；GET/DELETE → query 参数 |

```xml
<!-- 接口模型示例 -->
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
</model>
```

Case XML 写法：

```xml
<test_step action="send" model="LoginAPI" data="D001"/>
<test_step action="verify" model="LoginAPI" data="V001"/>
```

验证数据写在数据表（CSV 的 `LoginAPI_verify.csv` 或 `data.sqlite`）的逻辑表 `LoginAPI_verify` 中（下例用 XML 形式示意表内容）：

```xml
<datatable name="LoginAPI_verify">
  <row id="V001">
    <field name="status">200</field>
    <field name="username">admin</field>
  </row>
</datatable>
```

### 4.6 DB — 数据库关键字

```xml
<test_step action="DB" model="QuerySQL" data="Q001"/>
<test_step action="verify" model="QuerySQL" data="V001"/>
```

| 属性 | 说明 |
|------|------|
| `model` | `type="database"` 的模型名（不是 GlobalValue 连接组名）；连接信息来自模型的 `connection` 属性，映射到 `globalvalue.xml` 中同名组 |
| `data` | 只写 DataID；数据行从与模型同名的逻辑表（`QuerySQL`）读取 |

数据库模型（`model/model.xml`）：

```xml
<model name="QuerySQL" type="database" connection="demo_db">
    <query name="count" remark="查询总数">
        <sql>SELECT COUNT(*) AS cnt FROM items</sql>
    </query>
    <element name="cnt" type="database">
        <location type="field">cnt</location>
    </element>
</model>
```

SQL 数据表 `QuerySQL`（CSV 的 `QuerySQL.csv` 或 `data.sqlite`，下例用 XML 形式示意；同表所有行字段集合一致，不用的填 `BLANK`）：

```xml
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

- `query`：引用数据库模型中的 `<query name>`；`sql`：直接执行的 SQL；先看 `sql`，没有有效 `sql` 再看 `query`
- `operation` 取值：`query`（查询，返回结果集）/ `execute`（增删改，返回受影响行数）
- 校验查询结果用 `verify`（读取 `QuerySQL_verify`，与结果第一行比较），详见 GUIDE §5.5

### 4.7 verify 与 _verify 表名推导

`verify` 关键字的 data 属性 **只写 DataID**，框架自动从数据表（CSV 或 `data.sqlite`）的逻辑表 `{模型名}_verify` 查找验证数据。

```xml
<!-- Case XML -->
<test_step action="verify" model="Login" data="V001"/>
<!-- 框架自动读取数据表中逻辑表 Login_verify 的 V001 行 -->
```

**Agent 生成断言时的优先级（v11.6.0）**：

1. 元素数量 / 存在 / 可见：`_verify` 字段填 `{"$count": N}` / `{"$count_gte": N}` / `{"$exists": true}` / `{"$visible": true}`；0 匹配按实际 0 判定，不会静默通过。
2. URL / 路径 / 标题 / 弹窗文本：模型中声明 `<location type="page">url|path|title|dialog</location>` 元素，用普通 `verify` 断言。
3. iframe 内元素：`<location type="css" frame="#payFrame">#cardNo</location>`，不存在切换 frame 的步骤。
4. 异步结果：直接 `verify`（UI 模型自动重试到期望值），**不要**生成 `wait` + `verify`。
5. 只校验部分字段：步骤上加 `match_mode="subset"`，或在不校验的字段填 `BLANK`。
6. 以上都表达不了时才用 `evaluate`；脚本含 `&&` / `<` 时放到 `fun/js/*.js`，`data="file:fun/js/x.js"` 引用。

### 4.8 三阶段容器与失败语义

```xml
<case execute="是" id="c001" title="示例">
  <pre_process>     <!-- 可选：预处理 -->
    <test_step action="navigate" ... />
  </pre_process>
  <test_case>        <!-- 必选：用例主体，至少 1 个 test_step -->
    <test_step action="type" ... />
    <test_step action="verify" ... />
  </test_case>
  <post_process>     <!-- 可选：后处理 -->
    <test_step action="close" ... />
  </post_process>
</case>
```

| 规则 | 说明 |
|------|------|
| 预处理失败 | 跳过用例阶段，**仍执行后处理** |
| 用例阶段失败 | **仍执行后处理**（保证 close/清理能跑） |
| 后处理失败 | 整条用例记为失败 |

> Agent 应将 `close` 等清理操作放在 `post_process` 中。

### 4.9 run — 沙箱代码执行

```xml
<test_step action="run" model="data_gen" data="gen_phone.py"/>
```

- `model`：`fun/` 目录下的工程子目录名
- `data`：脚本文件路径
- 脚本通过 `print()` 输出返回值，框架自动尝试 JSON 解析
- stdout 内容保存为步骤 Return 值

目录结构：

```
{测试模块}/
└── fun/
    └── data_gen/          ← model="data_gen"
        └── gen_phone.py   ← data="gen_phone.py"
```

### 4.10 关键字速查表

| 关键字 | model 属性 | data 属性 | 说明 |
|--------|-----------|-----------|------|
| `navigate` | — | URL 或 GlobalValue | 导航到 URL |
| `close` | — | — | 关闭浏览器 |
| `type` | UI 模型名 | DataID | UI 批量输入 |
| `verify` | 模型名 | DataID | 批量验证（自动查 _verify 表） |
| `send` | 接口模型名 | DataID | 发送 HTTP 请求 |
| `DB` | 数据库模型名（`type="database"`） | DataID | 执行数据库操作 |
| `run` | fun/ 工程名；调用内置函数时必须为空 | 脚本路径 / 内置函数调用 | 沙箱执行 Python；内置函数如 `save_auth_state(name='admin')` / `use_auth_state(name='admin')`（v11.6.0） |
| `set` | — | — | 设置变量 |
| `wait` | — | 秒数 | 固定等待（仅演示 / 确需固定时长；lint 会提示） |
| `evaluate` | — | JS 表达式或 `file:fun/js/x.js` | 执行 JS（仅 Web，逃生舱） |
| `get` / `get_text` | — | CSS 选择器 | 获取元素文本 |
| `assert` | — | — | 断言 |
| `clear` | — | CSS 选择器 | 清空输入框 |
| `upload_file` | — | 文件路径 | 上传文件 |
| `screenshot` | — | 文件路径 | 手动截图 |
| `check` | 同 verify | 同 verify | verify 的兼容别名 |

> `click`、`select`、`hover` 等不是独立关键字，而是写在数据表 `<field>` 值中（见 §4.4）。

---

## 5. 视觉定位集成

### 5.1 探索与定位

```python
# Agent 探索页面（使用自己的视觉能力）
screenshot = capture_screen()
elements = agent.analyze_screenshot(screenshot)

# 生成 vision 定位器
for elem in elements:
    if elem["has_bbox"]:
        loc_type = "vision_bbox"
        loc_value = f"{elem['x']},{elem['y']},{elem['w']},{elem['h']}"
    else:
        loc_type = "vision"
        loc_value = elem['description']

    # 写入模型 XML
    generate_model_xml(page_name, [{"name": elem["name"], "loc_type": loc_type, "loc_value": loc_value}])
```

### 5.2 定位器选择

```python
def choose_locator(element_info):
    """根据元素特征选择定位器类型，返回 (loc_type, loc_value) 元组"""
    if element_info.get("has_stable_id"):
        return ("xpath", f"//*[@id='{element_info['id']}']")
    elif element_info.get("has_bbox"):
        return ("vision_bbox", element_info['bbox'])
    else:
        return ("vision", element_info['description'])
```

---

## 6. 错误处理

### 6.1 常见错误

| 错误类型 | 原因 | Agent 处理策略 |
|---------|------|---------------|
| 元素未找到 | vision 描述不准确 | 重新探索，更新描述 |
| 超时 / SKI326 | 元素出现慢 | 调大 `DefaultValue.AutoWait`（自动等待，所有查找测试对象步骤的等待上限，毫秒），不要添加 wait 步骤 |
| 坐标偏移 | 窗口大小变化 | 使用 vision 替代 vision_bbox |
| XML 格式错误 | 生成逻辑错误 | 验证 XML 格式 |

### 6.2 重试机制

```python
def execute_with_retry(case_xml, max_retries=3):
    for attempt in range(max_retries):
        result = subprocess.run(
            ["rodski", "run", case_xml],
            capture_output=True
        )

        if result.returncode == 0:
            return result

        # 分析失败原因
        error = parse_error(result.stderr)

        if error["type"] == "element_not_found":
            # 重新探索并更新 XML
            update_model_xml(error["element"])
        elif error["type"] == "timeout":
            # 调大 globalvalue 中 DefaultValue.AutoWait（毫秒），而不是插入 wait 步骤
            raise_verify_timeout(case_xml)

    return result
```

---

## 7. 最佳实践

### 7.1 活文档维护

- 每次探索后更新 XML
- 保持 XML 与实际页面同步
- 使用版本控制跟踪变化

### 7.2 性能优化

- 优先使用传统定位器（xpath/css）
- vision_bbox 比 vision 快
- 批量执行减少启动开销
- `DefaultValue.WaitTime=0`（单位毫秒），不生成固定 `wait` 步骤，等待交给自动等待 AutoWait（所有查找测试对象的步骤）
- `SessionMode=shared_browser` + `save_auth_state` / `use_auth_state` 省去每个用例启动浏览器与重复登录
- `--workers N` 按用例文件并行；`--evidence concise` 去掉逐步截图（录像不变）

### 7.3 调试技巧

```python
# 启用详细日志
result = subprocess.run(
    ["rodski", "run", "case/test.xml", "--verbose"],
    capture_output=True
)

# 保存截图用于分析
# RodSki 会在失败时自动保存截图到 result/{run}/case/{case_file 去 .xml}/screenshots/（v11.5.0 起按 case/ 目录结构镜像，不再是扁平的 result/screenshots/；详见 CORE「Agent 契约摘要 · 截图目录规则」）
```

---

## 8. 示例：完整工作流

```python
# 1. Agent 探索页面
page_elements = agent.explore("https://example.com/login")

# 2. 生成模型（写入 model/model.xml）
generate_model_xml(".", "LoginPage", page_elements)

# 3. 写入测试数据（CSV 或 data/data.sqlite，按模块二选一）
write_data_rows(".", "LoginPage", ["username", "password", "loginBtn", "welcomeMsg"], [
    {"id": "L001", "fields": {"username": "admin", "password": "123", "loginBtn": "click", "welcomeMsg": "BLANK"}}
])
write_data_rows(".", "LoginPage_verify", ["welcomeMsg"], [
    {"id": "V001", "fields": {"welcomeMsg": "欢迎, admin"}}
], kind="verify")

# 4. 生成用例 XML
generate_case_xml("c001", "登录测试", [
    {"action": "navigate", "model": "", "data": "https://example.com/login"},
    {"action": "type", "model": "LoginPage", "data": "L001"},
    {"action": "verify", "model": "LoginPage", "data": "V001"}
])

# 5. 执行测试
result = execute_with_retry("case/c001.xml")

# 6. 分析结果
if result.returncode == 0:
    print("测试通过")
else:
    # Agent 分析失败原因并调整策略
    analyze_and_adjust(result)
```

---

**文档版本**: v11.10.0
**最后更新**: 2026-10-22
**框架版本**: v11.10.0

---

## 9. rodski-agent CLI 使用指南

`rodski-agent` 是 RodSki 的 AI Agent 层，提供 CLI 命令直接调用即可使用全部能力。

### 9.1 安装

```bash
pip install -e "rodski-agent/[dev]"
```

### 9.2 API Key 配置

```bash
# 设置环境变量（二选一）
export ANTHROPIC_API_KEY=sk-ant-...
# 或
export ANTHROPIC_AUTH_TOKEN=sk-...
```

首次使用需创建本地配置：

```bash
cp rodski-agent/config/agent_config.yaml.example rodski-agent/config/agent_config.yaml
```

如需使用内部代理 endpoint，编辑 `agent_config.yaml` 中的 `base_url` 字段。

### 9.3 命令一览

| 命令 | 用途 | 是否需要 LLM |
|------|------|:---:|
| `rodski-agent run --case <path>` | 执行测试用例（含智能重试） | 失败诊断时需要 |
| `rodski-agent design --requirement <text> --output <dir>` | 从需求生成测试用例 | 是 |
| `rodski-agent narrate --case <path>` | 生成人类可读的用例文档 | 是 |
| `rodski-agent diagnose --result <path>` | 诊断失败原因 | 是 |
| `rodski-agent pipeline --requirement <text> --output <dir>` | 设计+执行全流程 | 是 |
| `rodski-agent config show` | 查看当前配置 | 否 |

### 9.4 narrate — 用例解读

将结构化的 XML 测试用例转换为人类可读的 Markdown 文档，方便测试评审和非技术人员阅读。

```bash
# 解读整个 case 文件（批量）
rodski-agent narrate --case rodski-demo/demosite/core_keywords/case/tc_database.xml

# 只解读单条用例
rodski-agent narrate --case rodski-demo/demosite/core_keywords/case/tc_keywords.xml --id TC032

# 附加执行日志（展示实际 SQL、返回值、耗时）；rodski_<ts> 换成实际运行目录
rodski-agent narrate \
  --case rodski-demo/demosite/core_keywords/case/tc_database.xml \
  --log rodski-demo/demosite/core_keywords/result/rodski_<ts>/execution.log
```

输出文件写入 `{项目根}/narrative/{用例ID}_{标题}.md`。

**工作原理**：
1. 解析 case XML + model.xml + 数据表（CSV 或 data.sqlite；无数据表时回退读取旧的 data.xml），将引用替换为实际值
2. 可选：从执行日志提取运行时数据（SQL 语句、返回值）
3. 调用 LLM 理解业务意图，生成自然语言 Markdown

### 9.5 run — 执行测试

```bash
# 基础执行
rodski-agent run --case path/to/case/tc_login.xml

# 指定浏览器和有头模式
rodski-agent run --case path/to/case/ --browser firefox --no-headless

# 设置最大重试次数
rodski-agent run --case path/to/case/ --max-retry 5

# JSON 输出（适合 CI/CD 集成）；--format 是顶层选项，须写在子命令之前
rodski-agent --format json run --case path/to/case/
```

执行失败时自动诊断并尝试修复（等待/定位器/数据三种策略）。

### 9.6 design — 从需求生成用例

```bash
rodski-agent design \
  --requirement "测试用户登录功能，包括正常登录和错误密码" \
  --url "http://localhost:8000" \
  --output output/login/
```

生成 case、`model/model.xml` 与测试数据，并用 rodski 内置的 XSD 校验器（`core.xml_schema_validator`）校验（rodski 没有 `validate` 子命令）。注意：当前非移动端模式下数据仍写成 `data/data.xml` / `data/data_verify.xml`，用 `rodski run` 执行前须先 `rodski data import <输出目录>` 并删除这两个 XML（该行为可能调整）。

### 9.7 pipeline — 设计+执行全流程

```bash
rodski-agent pipeline \
  --requirement "测试订单创建流程" \
  --url "http://localhost:8000" \
  --output output/order/ \
  --parallel --max-workers 4
```

### 9.8 diagnose — 诊断失败

```bash
# 从结果目录诊断
rodski-agent diagnose --result output/login/result/

# 从具体结果文件诊断
rodski-agent diagnose --result output/login/execution_summary.json
```

### 9.9 输出格式

所有命令支持顶层选项 `--format json`（默认 `human`，写在子命令之前，如 `rodski-agent --format json run ...`），JSON 输出遵循统一契约：

```json
{
  "status": "success | failure | error",
  "command": "run | design | narrate | pipeline | diagnose",
  "output": { ... },
  "error": null
}
```

## execution_summary.json 消费说明

每次 case 执行完成后，结果目录下生成 `execution_summary.json`，结构如下：

```json
{
  "case": "TC001",
  "steps": [
    {
      "index": 1,
      "action": "type",
      "model": "InquiryCreate",
      "status": "ok",
      "return_source": "auto_capture",
      "return_value": {"inquiryNo": "XJ001"},
      "named_writes": {}
    }
  ],
  "context_snapshot": {
    "named": {"inquiryNo": "XJ001"}
  }
}
```

### return_source 字段含义

| 值 | 含义 |
|----|------|
| `keyword_result` | 关键字直接返回值（True/list/dict） |
| `auto_capture` | 模型 auto_capture 规则自动提取 |
| `get_named` | get 命名访问模式读取 context.named |
| `evaluate` | evaluate JS 表达式返回值 |

### AI Agent 判断用例质量的参考指标

- `return_source=auto_capture` 比例越高，用例越符合框架推荐范式
- `return_source=evaluate` 出现说明用了低优先级逃生舱，可建议改用 auto_capture
- `context_snapshot.named` 为空说明用例未使用命名变量，可能存在步骤间数据传递问题
