# RodSki 数据文件组织规则

## 数据目录结构

```
project/
├── case/           # 测试用例 XML
├── model/          # 页面模型 XML
├── data/           # 测试数据（CSV 或 data.sqlite，按模块二选一）
│   ├── _tables.csv        # CSV 格式：表登记（推荐）
│   ├── <表名>.csv         # CSV 格式：每表一个文件（首列 DataID，可选 _remark）
│   ├── data.sqlite        # 旧格式：测试数据文件（与 CSV 二选一，不能同时存在）
│   └── globalvalue.xml    # 全局变量（独立）
├── plan/           # 测试计划 XML（执行配置，不是测试数据）
├── fun/            # 自定义函数
└── result/         # 测试结果
```

## 加载规则

框架固定识别以下数据文件：

1. 测试数据 → `data/_tables.csv` + `data/<表名>.csv`（CSV，v11.16.0 起推荐）或 `data/data.sqlite`（旧格式）；两者按模块二选一，同一模块同时存在报 `data_format_mixed`
2. 全局变量 → `globalvalue.xml`
3. `data/` 目录下的其他文件不会被框架读取

`plan/` 是与 `data/` 同级的执行配置目录。测试计划 XML 只描述 case/scenario/step 的执行选择，不属于测试数据，不会写入或读取数据表。

**v6.0.0 破坏性变更**：`data.xml` 和 `data_verify.xml` 已废弃。若这两个文件存在，运行时将报错并提示执行迁移命令。

## 数据迁移

如果项目中存在 `data.xml` / `data_verify.xml`，执行以下命令一次性迁移：

```bash
rodski data import <module>          # 默认跳过已存在的表
rodski data import <module> --overwrite  # 覆盖已存在的表
```

写库前逐表校验字段集合（以同表各行字段并集为准）：任一行缺字段时逐条列出 `[SKI203] 表.行: missing=[...]`，**整体不写入** `data.sqlite`，退出码 1（v11.8.23）。请先在 XML 中为缺失字段显式填 `BLANK` / `NULL` / `NONE`，再重新导入。

迁移成功后需手动删除 `data.xml` 和 `data_verify.xml`（`import` 不会删除它们，文件仍在时运行会报错）。

## CSV 测试数据（v11.16.0 起推荐）

**规则：**
- `data/_tables.csv` 表头固定 `table_name,table_kind,model_name,row_mode,remark`（与 `rs_datatable` 同义，不含 `updated_at`）
- 每张登记的表有一个 `data/<表名>.csv`：首列 `DataID`，第二列可选 `_remark`（行备注），其余列为字段（表头顺序即字段顺序）
- 行顺序 = 文件顺序（驱动表实例顺序按行顺序）；空单元格 = 空字符串（`data validate` 给出 `empty_cell` 警告）
- UTF-8、LF；读兼容 BOM，写不带 BOM；RFC 4180 转义
- 校验（`rodski data validate`）：`_tables.csv` 与文件一一对应、表头无重复列、每行列数与表头相同、DataID 不重复、编码合法、字段集合一致
- 两种格式互转：`rodski data convert <module> --to csv|sqlite [--check] [--keep-source] [--json]`；格式识别：`rodski data format <module>`

## SQLite 测试数据文件：data.sqlite（旧格式，继续支持）

**规则：**
- `data.sqlite` 是旧格式测试数据文件，与 CSV 按模块二选一；同一模块同时存在两者报 `data_format_mixed`，不按优先级猜
- 其他 SQLite 文件（如 `other.sqlite`）不会被框架读取

**约束：**
- SQLite 中的同一逻辑表必须有显式 schema，且所有数据行字段集合完全一致
- `globalvalue.xml` 不进入 SQLite，仍独立维护

**逻辑表类型（`rs_datatable.table_kind`）：**

| 类型 | 表名 | 内容 |
|------|------|------|
| `data` | 模型名 | 模型输入数据（type / send / DB 读取） |
| `verify` | 模型名_verify | 模型期望数据（verify 读取） |
| `driver`（v11.9.0） | 自定义，不得与模型同名 | 数据驱动表：计划 / 用例 / 步骤的对应关系，`model_name` 记录绑定用例 `case_file::case_id`，列 `表名.基础DataID`，单元格只写 DataID 或 `BLANK`；由计划 `<case data_driven="表名">` 引用，不能被关键字当作数据表读取（CORE §7.8、GUIDE §10.10） |

旧版 data.sqlite 的 `table_kind` 约束只允许 `data` / `verify`；首次执行 `rodski data create-driver` 时自动迁移，并保留 `data.sqlite.bak`。

**初始化：**

```bash
rodski init <target>                    # 默认创建 CSV：data/_tables.csv（v11.16.0 起）
rodski init <target> --data-format sqlite  # 旧格式：创建 data/data.sqlite
rodski init <target> --no-sqlite        # 已废弃：仍可用但会输出警告，不创建数据表文件
```

## 全局变量文件：globalvalue.xml（独立）

**格式：**
```xml
<?xml version="1.0" encoding="UTF-8"?>
<globalvalue>
    <group name="DefaultValue">
        <var name="WaitTime" value="0"/>  <!-- 毫秒（v11.6.0）；交互等待交给自动等待 AutoWait -->
    </group>
    <group name="demo_db">
        <var name="type" value="sqlite"/>
        <var name="database" value="demo.db"/>
    </group>
</globalvalue>
```
