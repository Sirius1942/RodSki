"""data 子命令 — 查询和校验测试数据表

v11.16.0（SSPEC-019 C-1 / C-2）：同时支持 CSV 数据表（`data/_tables.csv` + `data/<表名>.csv`）与
`data/data.sqlite`。格式按模块判断；同一模块两种同时存在时报 `data_format_mixed`，不按优先级猜。
所有子命令（list / schema / show / query / validate / dump / add-field / set / add-row / delete-row /
create-driver）对两种格式行为一致；另提供 `format` 与 `convert` 子命令。
"""
import sys
import json
from pathlib import Path


def setup_parser(subparsers):
    p = subparsers.add_parser("data", help="查询和校验测试数据表")
    sub = p.add_subparsers(dest="data_cmd", help="data 子命令")

    # list
    pl = sub.add_parser("list", help="列出模块中所有逻辑表")
    pl.add_argument("module", help="测试模块目录")

    # schema
    ps = sub.add_parser("schema", help="查看逻辑表字段列表")
    ps.add_argument("module", help="测试模块目录")
    ps.add_argument("table", help="逻辑表名")

    # show
    psh = sub.add_parser("show", help="查看指定数据行")
    psh.add_argument("module", help="测试模块目录")
    psh.add_argument("table", help="逻辑表名")
    psh.add_argument("data_id", help="DataID")

    # query
    pq = sub.add_parser("query", help="列出逻辑表所有行")
    pq.add_argument("module", help="测试模块目录")
    pq.add_argument("table", help="逻辑表名")
    pq.add_argument("--limit", type=int, default=50, help="最多显示行数（默认 50）")

    # validate
    pv = sub.add_parser("validate", help="校验数据层完整性")
    pv.add_argument("module", help="测试模块目录")
    pv.add_argument("--orphans", action="store_true", help="检查孤儿数据（未被引用的逻辑表与 data_id）")

    # import
    pi = sub.add_parser("import", help="将 data.xml / data_verify.xml 迁移至 data.sqlite")
    pi.add_argument("module", help="测试模块目录")
    pi.add_argument("--overwrite", action="store_true", help="已存在的表覆盖写入（默认跳过）")

    # dump: 只读，stdout，稳定排序
    pd = sub.add_parser("dump", help="输出数据表内容（只读，stdout，稳定排序）")
    pd.add_argument("module", help="测试模块目录或 data.sqlite 文件路径")
    pd.add_argument("--format", choices=["yaml", "json"], default="yaml", help="输出格式（默认 yaml）")

    # add-field: 回填字段
    paf = sub.add_parser("add-field", help="为逻辑表添加字段并回填所有行")
    paf.add_argument("module", help="测试模块目录")
    paf.add_argument("table", help="逻辑表名")
    paf.add_argument("field", help="字段名")
    paf.add_argument("--default", default="BLANK", help="默认值（默认 BLANK）")

    # v11.6.0 E2：行级编辑（修改期望值无需「改 XML → 重新 import」）
    pst = sub.add_parser("set", help="修改已有数据行的字段值（field=value ...）")
    pst.add_argument("module", help="测试模块目录")
    pst.add_argument("table", help="逻辑表名")
    pst.add_argument("data_id", help="DataID")
    pst.add_argument("assignments", nargs="*", metavar="field=value", help="要修改的字段，可多个")
    pst.add_argument("--remark", default=None, help="修改行备注（v11.9.0；可单独使用）")

    par = sub.add_parser("add-row", help="新增数据行（必须提供表的完整字段集合）")
    par.add_argument("module", help="测试模块目录")
    par.add_argument("table", help="逻辑表名")
    par.add_argument("data_id", help="新行的 DataID")
    par.add_argument("assignments", nargs="*", metavar="field=value", help="全部字段的值")
    par.add_argument("--remark", default="", help="行备注")

    # v11.9.0 计划级数据驱动（CORE §7.8）
    pcd = sub.add_parser("create-driver", help="新建数据驱动表（table_kind=driver，计划 / 用例 / 步骤对应关系表）")
    pcd.add_argument("module", help="测试模块目录")
    pcd.add_argument("table", help="数据驱动表名（不得与模型同名）")
    pcd.add_argument("--case", required=True, dest="case_uid", metavar="CASE_FILE::CASE_ID",
                     help="绑定的用例，如 login/flow.xml::LOGIN_FLOW")
    pcd.add_argument("--remark", required=True, help="表备注（必填）：目的、所属计划")
    pcd.add_argument("--columns", required=True, help="驱动列，逗号分隔，每列为 表名.基础DataID")

    pdr = sub.add_parser("delete-row", help="删除数据行")
    pdr.add_argument("module", help="测试模块目录")
    pdr.add_argument("table", help="逻辑表名")
    pdr.add_argument("data_id", help="DataID")

    # v11.16.0（SSPEC-019 C-2）：格式识别与格式转换
    pf = sub.add_parser("format", help="输出模块数据表格式（csv / sqlite / none / mixed）")
    pf.add_argument("module", help="测试模块目录")
    pf.add_argument("--json", action="store_true", help="输出 JSON")

    pc = sub.add_parser("convert", help="在 CSV 与 data.sqlite 之间转换（默认校验通过后写入并删除原格式）")
    pc.add_argument("module", help="测试模块目录")
    pc.add_argument("--to", required=True, choices=["csv", "sqlite"], help="目标格式")
    pc.add_argument("--check", action="store_true", help="只做往返校验，不写文件")
    pc.add_argument("--keep-source", action="store_true", help="保留原格式文件（仅供调试；模块将处于混用状态）")
    pc.add_argument("--json", action="store_true", help="输出 JSON")


def _load(module: str):
    try:
        from rodski.core.data_table_parser import DataTableParser
    except ImportError:
        from rodski.core.data_table_parser import DataTableParser
    data_dir = Path(module) / "data"
    if not data_dir.exists():
        print(f"错误: 数据目录不存在: {data_dir}", file=sys.stderr)
        sys.exit(1)
    dm = DataTableParser(str(data_dir))
    dm.parse_all_tables()
    return dm


def _open_store(module: str):
    """按模块格式（CSV / SQLite）打开统一读写存储；混用 / 无数据文件时向 stderr 打印并返回 None。"""
    try:
        from rodski.core.data_store import open_module_store
        from rodski.core.exceptions import DataFormatMixedError, DataParseError
    except ImportError:
        from rodski.core.data_store import open_module_store
        from rodski.core.exceptions import DataFormatMixedError, DataParseError
    try:
        return open_module_store(module)
    except DataFormatMixedError as e:
        print(f"错误: {e.message}", file=sys.stderr)
        return None
    except DataParseError as e:
        print(f"错误: {e.message}", file=sys.stderr)
        return None


def _print_mixed_or_parse_error(e) -> int:
    print(f"错误: {getattr(e, 'message', e)}", file=sys.stderr)
    return 1


def handle(args):
    cmd = getattr(args, "data_cmd", None)
    if not cmd:
        print("用法: rodski data <list|schema|show|query|validate|import|dump|add-field|set|add-row|delete-row|"
              "create-driver|format|convert> ...", file=sys.stderr)
        return 1

    try:
        from rodski.core.exceptions import DataFormatMixedError, DataParseError
    except ImportError:
        from rodski.core.exceptions import DataFormatMixedError, DataParseError

    if cmd == "format":
        return _data_format(args.module, getattr(args, "json", False))

    if cmd == "convert":
        return _data_convert(args.module, args.to, check=args.check, keep_source=args.keep_source,
                             json_output=getattr(args, "json", False))

    try:
        if cmd == "list":
            dm = _load(args.module)
            names = sorted(dm.tables.keys())
            drivers = _driver_tables_meta(args.module)
            if not names and not drivers:
                print("(无数据表)")
            else:
                for n in names:
                    print(f"  {n}  ({len(dm.tables[n])} 行)")
                for n, (case_uid, remark, count) in sorted(drivers.items()):
                    print(f"  {n}  ({count} 行)  driver  绑定 {case_uid}  {remark}")

        elif cmd == "schema":
            dm = _load(args.module)
            if args.table in dm.driver_tables:
                meta = _driver_tables_meta(args.module)[args.table]
                print(f"[{args.table}]  driver  绑定 {meta[0]}")
                for column in _driver_columns(args.module, args.table):
                    print(f"  {column}")
                return 0
            rows = dm.tables.get(args.table)
            if rows is None:
                print(f"错误: 逻辑表 '{args.table}' 不存在", file=sys.stderr)
                return 1
            fields = sorted({f for row in rows.values() for f in row})
            print(f"[{args.table}]")
            for f in fields:
                print(f"  {f}")

        elif cmd == "show":
            dm = _load(args.module)
            if args.table in dm.driver_tables:
                row = _driver_row(args.module, args.table, args.data_id)
            else:
                row = dm.get_data(args.table, args.data_id)
            if not row:
                print(f"错误: '{args.table}' 中找不到 DataID='{args.data_id}'", file=sys.stderr)
                return 1
            print(f"[{args.table} / {args.data_id}]")
            remark = _row_remark(args.module, args.table, args.data_id)
            if remark:
                print(f"  备注: {remark}")
            for k, v in sorted(row.items()):
                print(f"  {k}: {v}")

        elif cmd == "query":
            dm = _load(args.module)
            rows = dm.tables.get(args.table)
            if rows is None:
                print(f"错误: 逻辑表 '{args.table}' 不存在", file=sys.stderr)
                return 1
            items = list(rows.items())[: args.limit]
            for data_id, row in items:
                fields = "  ".join(f"{k}={v}" for k, v in sorted(row.items()))
                print(f"  {data_id}  {fields}")
            if len(rows) > args.limit:
                print(f"  ... (共 {len(rows)} 行，已截断至 {args.limit})")

        elif cmd == "validate":
            try:
                dm = _load(args.module)
            except DataParseError as e:
                print(f"[FAIL] {e}", file=sys.stderr)
                return 1

            driver_errors = _validate_driver_tables(args.module)
            if driver_errors:
                for line in driver_errors:
                    print(f"[FAIL] {line}", file=sys.stderr)
                return 1
            warnings = _validate_warnings(args.module)
            for line in warnings:
                print(f"[WARN] {line}")
            if getattr(args, "orphans", False):
                return _validate_orphans(args.module, dm)
            drivers = len(_driver_tables_meta(args.module))
            print(f"[OK] {len(dm.tables)} 张逻辑表校验通过" + (f"，{drivers} 张数据驱动表校验通过" if drivers else ""))

        elif cmd == "import":
            try:
                from .data_import import run_import
            except ImportError:
                from rodski_cli.data_import import run_import
            return run_import(args.module, overwrite=args.overwrite)

        elif cmd == "dump":
            return _dump(args.module, args.format)

        elif cmd == "add-field":
            return _add_field(args.module, args.table, args.field, args.default)

        elif cmd == "set":
            return _set_row(args.module, args.table, args.data_id, args.assignments, args.remark)

        elif cmd == "create-driver":
            return _create_driver(args.module, args.table, args.case_uid, args.remark, args.columns)

        elif cmd == "add-row":
            return _add_row(args.module, args.table, args.data_id, args.assignments, args.remark)

        elif cmd == "delete-row":
            return _delete_row(args.module, args.table, args.data_id)

    except DataFormatMixedError as e:
        print(f"错误: {e.message}", file=sys.stderr)
        return 1
    except DataParseError as e:
        print(f"[FAIL] {e}", file=sys.stderr)
        return 1

    return 0


# ---------------------------------------------------------------- v11.16.0 格式识别 / 转换（C-2）
def _data_format(module: str, json_output: bool = False) -> int:
    try:
        from rodski.core.data_format import detect_data_format
    except ImportError:
        from rodski.core.data_format import detect_data_format
    module_path = Path(module).expanduser().resolve()
    if not module_path.is_dir():
        print(f"错误: 模块目录不存在: {module_path}", file=sys.stderr)
        return 1
    fmt = detect_data_format(module_path)
    if json_output:
        print(json.dumps({"module": str(module_path), "format": fmt}, ensure_ascii=False))
    else:
        print(fmt)
    return 0


def _data_convert(module: str, to: str, check: bool = False, keep_source: bool = False,
                  json_output: bool = False) -> int:
    try:
        from rodski.core.data_convert import ConvertError, ConvertValidationError, convert_module
    except ImportError:
        from rodski.core.data_convert import ConvertError, ConvertValidationError, convert_module  # type: ignore
    try:
        result = convert_module(module, to, check=check, keep_source=keep_source)
    except ConvertError as e:
        if json_output:
            print(json.dumps({"error": "convert_failed", "code": e.code or "convert_error",
                              "message": e.message, "module": str(Path(module).expanduser().resolve())},
                             ensure_ascii=False))
        else:
            print(f"错误: {e.message}", file=sys.stderr)
        return 2
    except ConvertValidationError as e:
        if json_output:
            print(json.dumps({
                "module": str(Path(module).expanduser().resolve()),
                "from": None, "to": to, "tables": [], "diff": e.diff, "warnings": e.warnings,
                "error": "roundtrip_mismatch" if e.diff and not any("源格式校验失败" in d for d in e.diff)
                         else "source_invalid",
            }, ensure_ascii=False))
        else:
            print("错误: 往返校验失败，未写文件:", file=sys.stderr)
            for line in e.diff:
                print(f"  - {line}", file=sys.stderr)
        return 1

    if json_output:
        print(json.dumps(result, ensure_ascii=False))
    else:
        action = "校验通过（未写文件）" if check else "转换完成"
        src_fmt, dst_fmt = result["from"], result["to"]
        print(f"[OK] {action}: {result['module']}  {src_fmt} → {dst_fmt}  "
              f"（{len(result['tables'])} 张表）")
        if not check and keep_source:
            print("[WARN] --keep-source：原格式文件已保留，模块处于混用状态（data_format_mixed），不能执行")
        for w in result["warnings"]:
            print(f"[WARN] {w}")
    return 0


def _validate_warnings(module: str):
    """CSV 额外校验警告（SSPEC-019 C-1）：空单元格 empty_cell。SQLite 无此警告。"""
    try:
        from rodski.core.csv_data_source import CsvDataSource
        from rodski.core.data_format import detect_data_format
    except ImportError:
        from rodski.core.csv_data_source import CsvDataSource
        from rodski.core.data_format import detect_data_format
    module_path = Path(module).expanduser().resolve()
    if detect_data_format(module_path) != "csv":
        return []
    parsed = CsvDataSource(str(module_path / "data")).load_all()
    return [f"empty_cell: {where} 是空单元格（等同空字符串）；建议改为 BLANK / NULL / NONE"
            for where in parsed.get("warnings", [])]


def _validate_orphans(module: str, dm) -> int:
    """检查孤儿数据：未被引用的逻辑表与 data_id。

    只提示不删除；动态拼接的 data_id 无法静态分析，会在输出中说明。
    """
    from pathlib import Path
    from rodski.core.case_discovery import discover_case_files
    import xml.etree.ElementTree as ET

    module_path = Path(module).resolve()
    case_dir = module_path / "case"
    business_dir = module_path / "business"

    referenced_tables = set()
    referenced_data_ids = {}  # {table: {id1, id2, ...}}

    # 扫描用例
    if case_dir.is_dir():
        for case_file in discover_case_files(case_dir):
            try:
                tree = ET.parse(case_file)
                for step in tree.findall('.//test_step'):
                    data = step.get('data', '').strip()
                    if data and not data.startswith('${') and not data.startswith('GlobalValue'):
                        # 简单启发式：Model.DataID 或 DataID
                        parts = data.split('.')
                        if len(parts) == 2:
                            table, data_id = parts
                            referenced_tables.add(table)
                            referenced_data_ids.setdefault(table, set()).add(data_id)
                        elif len(parts) == 1:
                            # 可能是 data_id，但无法确定属于哪个表
                            pass
            except:
                pass

    # 扫描 business
    if business_dir.is_dir():
        for biz_file in business_dir.glob('*.xml'):
            try:
                tree = ET.parse(biz_file)
                for step in tree.findall('.//step'):
                    data = step.get('data', '').strip()
                    if data and not data.startswith('${') and not data.startswith('GlobalValue'):
                        parts = data.split('.')
                        if len(parts) == 2:
                            table, data_id = parts
                            referenced_tables.add(table)
                            referenced_data_ids.setdefault(table, set()).add(data_id)
            except:
                pass

    # 输出未被引用的逻辑表
    orphan_tables = set(dm.tables.keys()) - referenced_tables
    if orphan_tables:
        print("[未被引用的逻辑表]")
        for table in sorted(orphan_tables):
            print(f"  {table}  ({len(dm.tables[table])} 行)")

    # 输出未被引用的 data_id
    orphan_ids = {}
    for table in referenced_tables:
        if table not in dm.tables:
            continue
        defined_ids = set(dm.tables[table].keys())
        used_ids = referenced_data_ids.get(table, set())
        orphan = defined_ids - used_ids
        if orphan:
            orphan_ids[table] = orphan

    if orphan_ids:
        print("\n[未被引用的 data_id]")
        for table in sorted(orphan_ids.keys()):
            print(f"  {table}:")
            for data_id in sorted(orphan_ids[table]):
                print(f"    {data_id}")

    # 提示
    if not orphan_tables and not orphan_ids:
        print("[OK] 未发现孤儿数据")
    else:
        print(f"\n注意：动态拼接的 data_id 无法静态分析，以上结果仅供参考")

    return 0


def _dump(module_or_file: str, format: str) -> int:
    """输出数据表内容，按"表 → 行 → 字段"稳定排序。

    只读，不落盘。支持被 git textconv 调用（接受 sqlite 文件路径作为参数）。
    模块目录按格式自动识别 CSV / SQLite；混用时报 data_format_mixed。
    """
    from pathlib import Path
    try:
        from rodski.core.data_format import detect_data_format
    except ImportError:
        from rodski.core.data_format import detect_data_format

    path = Path(module_or_file)
    if path.is_file() and path.suffix == '.sqlite':
        tables, drivers = _load_source_dump(path, "sqlite")
    elif path.is_dir():
        fmt = detect_data_format(path)
        if fmt == "mixed":
            from rodski.core.exceptions import DataFormatMixedError
            print(f"错误: {DataFormatMixedError(path).message}", file=sys.stderr)
            return 1
        if fmt == "none":
            print(f"错误: SQLite 文件不存在: {path / 'data' / 'data.sqlite'}（也没有 data/_tables.csv）",
                  file=sys.stderr)
            return 1
        if fmt == "csv":
            tables, drivers = _load_source_dump(path / "data", "csv")
        else:
            tables, drivers = _load_source_dump(path / "data" / "data.sqlite", "sqlite")
    else:
        # 兼容旧用法的模块内 data/ 目录路径
        sqlite_file = path / "data.sqlite"
        if not sqlite_file.is_file():
            print(f"错误: SQLite 文件不存在: {sqlite_file}", file=sys.stderr)
            return 1
        tables, drivers = _load_source_dump(sqlite_file, "sqlite")

    # 稳定排序：表名 → data_id → 字段名
    sorted_tables = {}
    for table_name in sorted(tables.keys()):
        sorted_rows = {}
        for data_id in sorted(tables[table_name].keys()):
            sorted_fields = dict(sorted(tables[table_name][data_id].items()))
            sorted_rows[data_id] = sorted_fields
        sorted_tables[table_name] = sorted_rows
    # v11.9.0 数据驱动表：键名带 driver: 前缀，与模型数据表区分（git textconv 也能看到驱动表的改动）
    for name in sorted(drivers):
        meta = drivers[name]
        sorted_tables[f"driver:{name}"] = {
            "_meta": {"bound_case": meta["model_name"], "remark": meta["remark"]},
            **{data_id: {"_remark": row["remark"], **dict(sorted(row["cells"].items()))}
               for data_id, row in sorted(meta["rows"].items())},
        }

    # 输出
    if format == "json":
        print(json.dumps(sorted_tables, ensure_ascii=False, indent=2))
    else:  # yaml
        _print_yaml(sorted_tables)

    return 0


def _load_source_dump(source_path: Path, fmt: str):
    """读取 dump 所需的普通表与驱动表（CSV 或 SQLite）。"""
    try:
        from rodski.core.csv_data_source import CsvDataSource
        from rodski.core.sqlite_data_source import SQLiteDataSource
    except ImportError:
        from core.csv_data_source import CsvDataSource
        from core.sqlite_data_source import SQLiteDataSource

    if fmt == "csv":
        ds = CsvDataSource(str(source_path))
        tables = ds.load_tables()
        try:
            drivers = ds.load_driver_tables()
        except Exception:  # 非 RodSki 结构：只输出普通逻辑表
            drivers = {}
        ds.close()
        return tables, drivers

    ds = SQLiteDataSource(str(source_path))
    try:
        tables = ds.load_tables()
        try:
            drivers = ds.load_driver_tables()
        except Exception:  # 非 RodSki 结构或缺字段的 sqlite：只输出普通逻辑表
            drivers = {}
    finally:
        ds.close()
    return tables, drivers


def _print_yaml(data: dict) -> None:
    """简单的 YAML 输出（不依赖 PyYAML）。"""
    for table_name, rows in data.items():
        print(f"{table_name}:")
        for data_id, fields in rows.items():
            print(f"  {data_id}:")
            for field_name, field_value in fields.items():
                print(f"    {field_name}: {field_value}")


def _add_field(module: str, table: str, field: str, default: str) -> int:
    """为逻辑表添加字段并回填所有行（CSV / SQLite 均支持）。"""
    store = _open_store(module)
    if store is None:
        return 1
    try:
        meta = store.table_meta(table)
        if meta is None:
            print(f"错误: 逻辑表 '{table}' 不存在", file=sys.stderr)
            return 1

        if field in ("DataID", "_remark"):
            print(f"错误: {field} 是系统列，不能作为字段添加（行备注请用 --remark）", file=sys.stderr)
            return 1

        # v11.9.0：数据驱动表新增的是驱动列（表名.基础DataID），须通过列校验
        err = _check_driver_column(module, store, table, field, default)
        if err:
            print(f"错误: {err}", file=sys.stderr)
            return 1

        fields = store.fields(table) or []
        if field in fields:
            print(f"错误: 字段 '{field}' 已存在于表 '{table}'", file=sys.stderr)
            return 1

        count = store.add_field(table, field, default)
        print(f"[OK] 已为表 '{table}' 添加字段 '{field}'（默认值 '{default}'），回填 {count} 行")
        return 0
    except Exception as e:
        print(f"错误: 操作失败: {e}", file=sys.stderr)
        return 1
    finally:
        store.close()


# ---------------------------------------------------------------- v11.6.0 E2 行级编辑
_EMPTY_HINT = "不校验/不使用的字段请显式填 BLANK/NULL/NONE（v6.7.6 字段集合一致约束）"


def _parse_assignments(assignments):
    """解析 field=value 列表；返回 (dict, 错误信息或 None)。按第一个 '=' 切分，值里可以再含 '='。"""
    values = {}
    for item in assignments:
        if "=" not in item:
            return None, f"参数 '{item}' 不是 field=value 格式"
        field, value = item.split("=", 1)
        field = field.strip()
        if not field:
            return None, f"参数 '{item}' 缺少字段名"
        if field in values:
            return None, f"字段 '{field}' 重复赋值"
        if value == "":
            return None, f"字段 '{field}' 的值为空；{_EMPTY_HINT}"
        values[field] = value
    return values, None


def _missing_table_msg(store, table: str) -> str:
    names = store.list_tables()
    return f"错误: 逻辑表 '{table}' 不存在；现有逻辑表: {', '.join(sorted(names)) or '(无)'}"


def _check_return_self_ref(module: str, table: str, values) -> str:
    """接口/DB 模型的 _verify 表禁止 ${Return[-1]}（v6.7.6）；UI 模型允许。返回错误信息或空串。"""
    if not table.endswith("_verify"):
        return ""
    try:
        from .case import _load_model_types
    except ImportError:
        from rodski_cli.case import _load_model_types
    model = table[: -len("_verify")]
    mtype = _load_model_types(Path(module).resolve()).get(model, "ui")
    if mtype == "ui":
        return ""
    for field, value in values.items():
        if "${Return[-1]" in value:
            return (f"字段 '{field}': 接口/DB 模型的 _verify 期望值不能使用 ${{Return[-1]}}"
                    f"（实际值已自动取自 Return[-1]），请写字面值或 GlobalValue")
    return ""


def _set_row(module: str, table: str, data_id: str, assignments, remark=None) -> int:
    """修改已有行的字段值 / 行备注：先校验（表/行/字段均存在、值非空）再写入。"""
    if not assignments and remark is None:
        print("错误: 至少提供一个 field=value 或 --remark", file=sys.stderr)
        return 1
    values, err = _parse_assignments(assignments)
    if err:
        print(f"错误: {err}", file=sys.stderr)
        return 1
    store = _open_store(module)
    if store is None:
        return 1
    try:
        fields = store.fields(table)
        if fields is None:
            print(_missing_table_msg(store, table), file=sys.stderr)
            return 1
        if not store.row_exists(table, data_id):
            print(f"错误: '{table}' 中找不到 DataID='{data_id}'；新增行请用 rodski data add-row", file=sys.stderr)
            return 1
        unknown = [f for f in values if f not in fields]
        if unknown:
            print(f"错误: 表 '{table}' 没有字段 {', '.join(unknown)}；现有字段: {', '.join(fields)}"
                  f"（新增字段请用 rodski data add-field）", file=sys.stderr)
            return 1
        err = _check_return_self_ref(module, table, values) or _check_driver_cells(module, store, table, data_id, values)
        if err:
            print(f"错误: {err}", file=sys.stderr)
            return 1

        store.set_values(table, data_id, values, remark)
        changes = ", ".join([f"{k}={v}" for k, v in values.items()] + ([f"备注={remark}"] if remark is not None else []))
        print(f"[OK] 已更新 {table}.{data_id}: {changes}")
        return 0
    except Exception as e:
        print(f"错误: 操作失败: {e}", file=sys.stderr)
        return 1
    finally:
        store.close()


def _add_row(module: str, table: str, data_id: str, assignments, remark: str = "") -> int:
    """新增行：必须提供表的完整字段集合（v6.7.6），不允许未知字段。"""
    values, err = _parse_assignments(assignments)
    if err:
        print(f"错误: {err}", file=sys.stderr)
        return 1
    if not data_id.strip():
        print("错误: DataID 不能为空", file=sys.stderr)
        return 1
    store = _open_store(module)
    if store is None:
        return 1
    try:
        fields = store.fields(table)
        if fields is None:
            print(_missing_table_msg(store, table), file=sys.stderr)
            return 1
        if store.row_exists(table, data_id):
            print(f"错误: '{table}' 中已存在 DataID='{data_id}'；修改请用 rodski data set", file=sys.stderr)
            return 1
        if store.table_kind(table) == "driver" and not _dd().is_literal_data_id(data_id):
            print(f"错误: 数据驱动表的实例 DataID {data_id!r} 不合法（不能含空格、逗号、方括号、点等字符），"
                  f"实例 ID 为 用例ID[DataID]，需能被 --data-id 选中", file=sys.stderr)
            return 1
        unknown = [f for f in values if f not in fields]
        if unknown:
            print(f"错误: 表 '{table}' 没有字段 {', '.join(unknown)}；现有字段: {', '.join(fields)}", file=sys.stderr)
            return 1
        missing = [f for f in fields if f not in values]
        if missing:
            print(f"错误: 新增行缺少字段 {', '.join(missing)}；{_EMPTY_HINT}", file=sys.stderr)
            return 1
        err = _check_return_self_ref(module, table, values) or _check_driver_cells(module, store, table, data_id, values)
        if err:
            print(f"错误: {err}", file=sys.stderr)
            return 1

        store.add_row(table, data_id, values, remark)
        print(f"[OK] 已新增 {table}.{data_id}（{len(fields)} 个字段）")
        return 0
    except Exception as e:
        print(f"错误: 操作失败: {e}", file=sys.stderr)
        return 1
    finally:
        store.close()


def _delete_row(module: str, table: str, data_id: str) -> int:
    """删除行（字段值与行记录一并删除）。"""
    store = _open_store(module)
    if store is None:
        return 1
    try:
        if store.fields(table) is None:
            print(_missing_table_msg(store, table), file=sys.stderr)
            return 1
        if not store.row_exists(table, data_id):
            print(f"错误: '{table}' 中找不到 DataID='{data_id}'", file=sys.stderr)
            return 1
        store.delete_row(table, data_id)
        print(f"[OK] 已删除 {table}.{data_id}")
        return 0
    except Exception as e:
        print(f"错误: 操作失败: {e}", file=sys.stderr)
        return 1
    finally:
        store.close()


# ---------------------------------------------------------------- v11.9.0 数据驱动表（CORE §7.8）
def _dd():
    try:
        from ..core import data_driven
    except ImportError:
        from rodski.core import data_driven
    return data_driven


def _module_data_path(module: str) -> Path:
    return Path(module).resolve()


def _driver_tables_meta(module: str):
    """{驱动表名: (绑定用例, 表备注, 行数)}"""
    store = _open_store(module)
    if store is None:
        return {}
    try:
        return store.driver_tables()
    finally:
        store.close()


def _driver_row(module: str, table: str, data_id: str):
    store = _open_store(module)
    if store is None:
        return {}
    try:
        return dict(store.rows(table).get(data_id, {}))
    finally:
        store.close()


def _row_remark(module: str, table: str, data_id: str) -> str:
    store = _open_store(module)
    if store is None:
        return ""
    try:
        return store.row_remark(table, data_id)
    finally:
        store.close()


def _check_driver_cells(module: str, store, table: str, data_id: str, values) -> str:
    """数据驱动表单元格只能是该列所指表中存在的 DataID 或 BLANK。"""
    if store.table_kind(table) != "driver":
        return ""
    dd = _dd()
    catalog = dd.load_catalog(_module_data_path(module))
    for column, value in values.items():
        value = value.strip()
        if value == dd.BLANK:
            continue
        if not dd.is_literal_data_id(value):
            return f"数据驱动表 {table} 实例 {data_id} 列 {column}：单元格 {value!r} 只能是 DataID 或 BLANK"
        target = column.split(".", 1)[0]
        if value not in catalog.row_ids.get(target, set()):
            return f"数据驱动表 {table} 实例 {data_id} 列 {column}：DataID {value} 在表 {target} 中不存在"
    return ""


def _module_case(module: str, case_uid: str):
    dd = _dd()
    try:
        from ..core.case_parser import CaseParser
    except ImportError:
        from rodski.core.case_parser import CaseParser
    case_dir = Path(module).resolve() / "case"
    if "::" not in case_uid:
        return None, f"--case 必须写成 case_file::case_id（如 login/flow.xml::LOGIN_FLOW），实际: {case_uid!r}"
    case_file, case_id = case_uid.split("::", 1)
    cases = CaseParser(str(case_dir)).parse_cases() if case_dir.is_dir() else []
    _, case = dd.find_plan_case(cases, {"id": case_id, "file": case_file})
    if case is None:
        return None, f"用例 {case_uid} 不存在或未启用（execute=\"否\"）"
    return case, ""


def _check_driver_column(module: str, store, table: str, column: str, default: str) -> str:
    if store.table_kind(table) != "driver":
        return ""
    dd = _dd()
    case_uid = store.table_meta(table)["model_name"]
    case, err = _module_case(module, case_uid)
    if err:
        return f"数据驱动表 {table} 绑定的{err}"
    catalog = dd.load_catalog(_module_data_path(module))
    errors = dd.validate_columns(table, [column], case, case_uid, catalog)
    if errors:
        return errors[0]
    if default.strip() != dd.BLANK:
        return _check_driver_cells(module, store, table, "*", {column: default})
    return ""


def _create_driver(module: str, table: str, case_uid: str, remark: str, columns_raw: str) -> int:
    """新建数据驱动表：校验全部通过后才写入（CSV / SQLite 均支持）。"""
    dd = _dd()
    store = _open_store(module)
    if store is None:
        return 1
    try:
        errors = []
        if not remark.strip():
            errors.append(f"数据驱动表 {table} 的表备注为空（--remark 必填：目的、所属计划）")
        if not dd.is_literal_data_id(table):
            errors.append(f"数据驱动表名 {table!r} 不合法")
        model_names = dd.module_model_names(Path(module).resolve())
        if table in model_names or table in {f"{m}_verify" for m in model_names}:
            errors.append(f"数据驱动表 {table} 与模型 / 业务模型（或其 _verify 表）同名，驱动表不能与模型数据表同名")
        catalog = dd.load_catalog(_module_data_path(module))
        if table in catalog.kinds:
            errors.append(f"逻辑表 {table} 已存在（table_kind={catalog.kinds[table]}）")
        columns = [c.strip() for c in columns_raw.split(",") if c.strip()]
        if not columns:
            errors.append("--columns 至少需要 1 列（表名.基础DataID）")
        if len(set(columns)) != len(columns):
            errors.append("--columns 中有重复列")
        case, err = _module_case(module, case_uid)
        if err:
            errors.append(err)
        elif columns:
            errors.extend(dd.validate_columns(table, columns, case, case_uid, catalog))
        if errors:
            for line in errors:
                print(f"错误: {line}", file=sys.stderr)
            return 1

        # SQLite 旧库先迁移 table_kind CHECK（CSV 无需迁移）
        if store.data_format == "sqlite" and dd.migrate_driver_kind(store.db_path):
            print(f"[INFO] 已迁移 {store.db_path.name} 结构（table_kind 增加 driver），"
                  f"原文件备份为 {store.db_path.name}.bak")
        store.create_driver(table, case_uid, remark, columns)
    except Exception as e:
        print(f"错误: 操作失败: {e}", file=sys.stderr)
        return 1
    finally:
        store.close()
    print(f"[OK] 已新建数据驱动表 {table}（绑定 {case_uid}，{len(columns)} 列）；"
          f"用 rodski data add-row 添加实例，在计划中写 <case ... data_driven=\"{table}\"/>")
    return 0


def _validate_driver_tables(module: str):
    """数据驱动表结构校验：绑定用例存在、表备注、列、单元格（不含计划相关检查）。"""
    dd = _dd()
    meta = _driver_tables_meta(module)
    if not meta:
        return []
    try:
        catalog = dd.load_catalog(_module_data_path(module))
    except dd.DataDrivenError as e:
        return e.errors
    model_names = dd.module_model_names(Path(module).resolve())
    errors = []
    for name, (case_uid, _, _) in sorted(meta.items()):
        case, err = _module_case(module, case_uid)
        if err:
            errors.append(f"数据驱动表 {name} 绑定的{err}")
            continue
        errors.extend(dd.validate_driver(catalog.driver(name), case, case_uid, catalog, model_names))
    return errors


def _driver_columns(module: str, table: str):
    store = _open_store(module)
    if store is None:
        return []
    try:
        return store.driver_columns(table)
    finally:
        store.close()
