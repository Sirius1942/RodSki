"""数据表格式转换（v11.16.0 / SSPEC-019 C-2）

`rodski data convert <module> --to csv|sqlite [--check] [--keep-source] [--json]`

只在 CSV 与 data.sqlite 两种存储格式之间无损互转（四张元表 / `_tables.csv` 一一对应）。
转换实现只有这一份：用例中心的转换工具、rodski-vscode 插件、skills 都调用 `rodski data convert`。

流程：
1. 识别源格式（mixed / none / 已是目标格式 → 退出码 2）
2. 用源格式完整读取（含校验：CSV 结构、字段集合一致等）→ 校验失败退出码 1，不写文件
3. 在临时目录生成目标格式文件
4. 用目标格式读回，与源数据比对（表、字段顺序、行、值、行备注、表登记、驱动表行顺序）→ 不一致退出码 1，不写文件
5. `--check`：只做到第 4 步，不写文件，成功返回 0
6. 把目标格式文件写入 `<module>/data/`；默认删除原格式文件（`--keep-source` 保留，仅调试用）
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from .csv_data_source import (CsvDataSource, TABLES_FILE, TABLES_HEADER, write_csv_rows)
    from .data_format import detect_data_format, make_data_source
    from .data_schema_validator import DataSchemaValidator
    from .exceptions import DataFormatMixedError, DataParseError
    from .sqlite_data_source import SQLiteDataSource
    from .sqlite_schema import SQLITE_DDL
except ImportError:  # pragma: no cover
    from core.csv_data_source import (CsvDataSource, TABLES_FILE, TABLES_HEADER, write_csv_rows)  # type: ignore
    from core.data_format import detect_data_format, make_data_source  # type: ignore
    from core.data_schema_validator import DataSchemaValidator  # type: ignore
    from core.exceptions import DataFormatMixedError, DataParseError  # type: ignore
    from core.sqlite_data_source import SQLiteDataSource  # type: ignore
    from core.sqlite_schema import SQLITE_DDL  # type: ignore

CONVERT_FORMATS = ("csv", "sqlite")


class ConvertError(Exception):
    """转换参数 / 状态错误（退出码 2）。"""

    def __init__(self, message: str, code: Optional[str] = None):
        self.message = message
        self.code = code
        super().__init__(message)


class ConvertValidationError(Exception):
    """源数据校验失败或往返结果不一致（退出码 1）。"""

    def __init__(self, diff: List[str], warnings: Optional[List[str]] = None):
        self.diff = list(diff)
        self.warnings = list(warnings or [])
        super().__init__("\n".join(self.diff))


def _empty_snapshot() -> Dict[str, Any]:
    return {"meta": [], "tables": {}, "warnings": []}


def _read_csv_snapshot(data_dir: Path, check_schema: bool = True) -> Dict[str, Any]:
    source = CsvDataSource(str(data_dir))
    parsed = source.load_all()
    if check_schema:
        DataSchemaValidator.check_sqlite_schema(
            {m["table_name"]: parsed["tables"][m["table_name"]]["rows"] for m in parsed["meta"]},
            {m["table_name"]: parsed["tables"][m["table_name"]]["fields"] for m in parsed["meta"]},
            label="CSV 数据表",
        )
    tables: Dict[str, Dict[str, Any]] = {}
    for m in parsed["meta"]:
        name = m["table_name"]
        info = parsed["tables"][name]
        tables[name] = {
            "fields": list(info["fields"]),
            "order": list(info["order"]),
            "rows": {data_id: dict(info["rows"][data_id]) for data_id in info["order"]},
            "remarks": dict(info["remarks"]),
        }
    return {"meta": parsed["meta"], "tables": tables, "warnings": list(parsed["warnings"])}


def _read_sqlite_snapshot(db_path: Path) -> Dict[str, Any]:
    if not db_path.is_file():
        raise DataParseError(f"SQLite 数据文件不存在: {db_path}")
    conn = sqlite3.connect(str(db_path))
    try:
        try:
            meta_rows = conn.execute(
                "SELECT table_name, table_kind, model_name, row_mode, COALESCE(remark, '') "
                "FROM rs_datatable ORDER BY rowid").fetchall()
        except sqlite3.Error as e:
            raise DataParseError(f"读取 data.sqlite 元表失败: {e}") from e
        meta = [
            {"table_name": r[0], "table_kind": r[1], "model_name": r[2], "row_mode": r[3], "remark": r[4] or ""}
            for r in meta_rows
        ]
        tables: Dict[str, Dict[str, Any]] = {}
        for m in meta:
            name = m["table_name"]
            fields = [r[0] for r in conn.execute(
                "SELECT field_name FROM rs_datatable_field WHERE table_name = ? ORDER BY field_order, field_name",
                (name,))]
            order = [r[0] for r in conn.execute(
                "SELECT data_id FROM rs_row WHERE table_name = ? ORDER BY rowid", (name,))]
            remarks = {r[0]: (r[1] or "") for r in conn.execute(
                "SELECT data_id, COALESCE(remark, '') FROM rs_row WHERE table_name = ?", (name,))}
            rows: Dict[str, Dict[str, str]] = {data_id: {f: "" for f in fields} for data_id in order}
            for data_id, field_name, field_value in conn.execute(
                    "SELECT data_id, field_name, field_value FROM rs_field WHERE table_name = ?", (name,)):
                if data_id in rows:
                    rows[data_id][field_name] = field_value if field_value is not None else ""
            tables[name] = {"fields": fields, "order": order, "rows": rows, "remarks": remarks}
    finally:
        conn.close()
    # schema 校验与运行时一致（字段集合、显式 schema）
    DataSchemaValidator.check_sqlite_schema(
        {name: tables[name]["rows"] for name in tables},
        {name: tables[name]["fields"] for name in tables},
    )
    return {"meta": meta, "tables": tables, "warnings": []}


def read_source_snapshot(module_dir: Path) -> Tuple[str, Dict[str, Any]]:
    """读取源格式完整快照；返回 (格式, 快照)。校验失败抛 DataParseError。"""
    module_dir = Path(module_dir)
    fmt = detect_data_format(module_dir)
    if fmt == "mixed":
        raise DataFormatMixedError(module_dir)
    if fmt == "csv":
        return "csv", _read_csv_snapshot(module_dir / "data")
    if fmt == "sqlite":
        return "sqlite", _read_sqlite_snapshot(module_dir / "data" / "data.sqlite")
    raise ConvertError(f"模块 {module_dir} 没有数据表文件（既无 data/_tables.csv 也无 data/data.sqlite）")


# ---------------------------------------------------------------------- 写出
def _write_csv_snapshot(data_dir: Path, snapshot: Dict[str, Any]) -> None:
    """把快照写成 CSV 文件（UTF-8 无 BOM、LF、RFC 4180）。"""
    data_dir.mkdir(parents=True, exist_ok=True)
    rows_meta: List[List[str]] = [list(TABLES_HEADER)]
    for m in snapshot["meta"]:
        name = m["table_name"]
        rows_meta.append([m.get(k, "") for k in TABLES_HEADER])
        tbl = snapshot["tables"][name]
        # 只有该表存在非空行备注时才写 _remark 列（C-1：可选），无备注时省略保持文件干净
        has_remark = any(str(tbl["remarks"].get(data_id, "")) != "" for data_id in tbl["order"])
        header = ["DataID"] + (["_remark"] if has_remark else []) + list(tbl["fields"])
        rows: List[List[str]] = [header]
        for data_id in tbl["order"]:
            row_data = tbl["rows"][data_id]
            values = [data_id]
            if "_remark" in header:
                values.append(str(tbl["remarks"].get(data_id, "")))
            values.extend(str(row_data.get(f, "")) for f in tbl["fields"])
            rows.append(values)
        write_csv_rows(data_dir / f"{name}.csv", rows)
    write_csv_rows(data_dir / TABLES_FILE, rows_meta)


def _ddl_for_snapshot(snapshot: Dict[str, Any]) -> str:
    """新库用标准 SQLITE_DDL；仅当快照含旧库历史 row_mode（如 single）时放宽 row_mode 的 CHECK，
    保证转换往返不丢信息（table_kind 的 CHECK 保持）。"""
    try:
        from .csv_data_source import VALID_ROW_MODES
    except ImportError:  # pragma: no cover
        from core.csv_data_source import VALID_ROW_MODES  # type: ignore
    legacy = any(m.get("row_mode", "") not in VALID_ROW_MODES for m in snapshot["meta"])
    if not legacy:
        return SQLITE_DDL
    return SQLITE_DDL.replace("row_mode TEXT NOT NULL CHECK (row_mode IN ('standard', 'db_query', 'db_sql')),",
                              "row_mode TEXT NOT NULL,")


def _write_sqlite_snapshot(db_path: Path, snapshot: Dict[str, Any]) -> None:
    """把快照写成 data.sqlite。"""
    if db_path.exists():
        db_path.unlink()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(_ddl_for_snapshot(snapshot))
        for m in snapshot["meta"]:
            name = m["table_name"]
            tbl = snapshot["tables"][name]
            conn.execute(
                "INSERT INTO rs_datatable (table_name, model_name, table_kind, row_mode, remark) VALUES (?, ?, ?, ?, ?)",
                (name, m["model_name"], m["table_kind"], m["row_mode"], m.get("remark", "")),
            )
            for order, field in enumerate(tbl["fields"]):
                conn.execute("INSERT INTO rs_datatable_field (table_name, field_name, field_order) VALUES (?, ?, ?)",
                             (name, field, order))
            for data_id in tbl["order"]:
                row_data = tbl["rows"][data_id]
                conn.execute("INSERT INTO rs_row (table_name, data_id, remark) VALUES (?, ?, ?)",
                             (name, data_id, tbl["remarks"].get(data_id, "")))
                for field in tbl["fields"]:
                    conn.execute(
                        "INSERT INTO rs_field (table_name, data_id, field_name, field_value) VALUES (?, ?, ?, ?)",
                        (name, data_id, field, str(row_data.get(field, ""))),
                    )
        conn.commit()
    finally:
        conn.close()


def write_snapshot(fmt: str, data_dir: Path, snapshot: Dict[str, Any]) -> None:
    if fmt == "csv":
        _write_csv_snapshot(data_dir, snapshot)
    elif fmt == "sqlite":
        _write_sqlite_snapshot(data_dir / "data.sqlite", snapshot)
    else:  # pragma: no cover
        raise ValueError(fmt)


# ---------------------------------------------------------------------- 比对
def compare_snapshots(left: Dict[str, Any], right: Dict[str, Any], left_label: str, right_label: str) -> List[str]:
    """比较两个格式快照；返回差异描述列表（空 = 完全一致）。

    比对项：表登记（表名、kind、model_name、row_mode、remark）、字段顺序、行顺序、
    每行字段值与行备注（含空串）、驱动表行顺序。
    """
    diff: List[str] = []
    left_meta = {m["table_name"]: m for m in left["meta"]}
    right_meta = {m["table_name"]: m for m in right["meta"]}
    only_left = sorted(set(left_meta) - set(right_meta))
    only_right = sorted(set(right_meta) - set(left_meta))
    if only_left:
        diff.append(f"表登记不一致：{left_label} 有而 {right_label} 缺少: {', '.join(only_left)}")
    if only_right:
        diff.append(f"表登记不一致：{right_label} 有而 {left_label} 缺少: {', '.join(only_right)}")
    left_order = [m["table_name"] for m in left["meta"]]
    right_order = [m["table_name"] for m in right["meta"]]
    if [n for n in left_order if n in right_meta] != [n for n in right_order if n in left_meta]:
        diff.append(f"表登记顺序不一致：{left_label}={left_order}，{right_label}={right_order}")
    for name in sorted(set(left_meta) & set(right_meta)):
        lm, rm = left_meta[name], right_meta[name]
        for key in ("table_kind", "model_name", "row_mode", "remark"):
            if str(lm.get(key, "")) != str(rm.get(key, "")):
                diff.append(f"表 {name} 的 {key} 不一致：{left_label}={lm.get(key, '')!r}，"
                            f"{right_label}={rm.get(key, '')!r}")
        lt, rt = left["tables"][name], right["tables"][name]
        if list(lt["fields"]) != list(rt["fields"]):
            diff.append(f"表 {name} 字段顺序/集合不一致：{left_label}={lt['fields']}，{right_label}={rt['fields']}")
        if list(lt["order"]) != list(rt["order"]):
            diff.append(f"表 {name} 行顺序/DataID 不一致：{left_label}={lt['order']}，{right_label}={rt['order']}")
        for data_id in lt["order"]:
            if data_id not in rt["rows"]:
                continue
            lrow, rrow = lt["rows"][data_id], rt["rows"][data_id]
            for field in lt["fields"]:
                lv = str(lrow.get(field, ""))
                rv = str(rrow.get(field, ""))
                if lv != rv:
                    diff.append(f"表 {name} 行 {data_id} 字段 {field} 值不一致：{left_label}={lv!r}，{right_label}={rv!r}")
            lremark = str(lt["remarks"].get(data_id, ""))
            rremark = str(rt["remarks"].get(data_id, ""))
            if lremark != rremark:
                diff.append(f"表 {name} 行 {data_id} 行备注不一致：{left_label}={lremark!r}，{right_label}={rremark!r}")
    return diff


def _table_summary(snapshot: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for m in snapshot["meta"]:
        tbl = snapshot["tables"][m["table_name"]]
        out.append({
            "name": m["table_name"],
            "kind": m["table_kind"],
            "rows": len(tbl["order"]),
            "fields": list(tbl["fields"]),
        })
    return out


def _empty_cell_locations(snapshot: Dict[str, Any]) -> List[str]:
    """快照中所有空字符串单元格的位置（表.DataID.字段）。"""
    out: List[str] = []
    for m in snapshot["meta"]:
        tbl = snapshot["tables"][m["table_name"]]
        for data_id in tbl["order"]:
            row_data = tbl["rows"][data_id]
            for field in tbl["fields"]:
                if str(row_data.get(field, "")) == "":
                    out.append(f"{m['table_name']}.{data_id}.{field}")
    return out


def _normalize_warnings(snapshot: Dict[str, Any]) -> List[str]:
    """把空单元格警告整理为可读列表（保留 empty_cell 标记）。"""
    return [f"empty_cell: {where} 是空单元格（等同空字符串），建议改成 BLANK / NULL / NONE"
            for where in snapshot.get("warnings", [])]


# ---------------------------------------------------------------------- 主入口
def convert_module(module: str | Path, to: str, check: bool = False, keep_source: bool = False) -> Dict[str, Any]:
    """执行转换 / 往返校验，返回结果结构：

    ``{"module","from","to","tables":[{"name","kind","rows","fields"}],"diff":[...],"warnings":[...],"written":bool}``

    状态 / 参数错误抛 ConvertError（退出码 2）；校验失败或往返不一致抛 ConvertValidationError（退出码 1）。
    """
    module_path = Path(module).expanduser().resolve()
    if not module_path.exists():
        raise ConvertError(f"模块不存在: {module_path}")
    if to not in CONVERT_FORMATS:
        raise ConvertError(f"--to 只能是 {' / '.join(CONVERT_FORMATS)}，收到 {to!r}")
    fmt = detect_data_format(module_path)
    if fmt == "mixed":
        raise ConvertError(str(DataFormatMixedError(module_path).message), code="data_format_mixed")
    if fmt == "none":
        raise ConvertError(f"模块 {module_path} 没有数据表文件（既无 data/_tables.csv 也无 data/data.sqlite），无需转换")
    if fmt == to:
        raise ConvertError(f"模块已是 {to} 格式，无需转换（rodski data format {module_path} 查看格式）")

    # 1) 读源（校验失败 → 退出码 1）
    try:
        _, snapshot = read_source_snapshot(module_path)
    except DataParseError as e:
        raise ConvertValidationError([f"源格式校验失败: {e.message}"])
    # 空单元格提示：任何空字符串单元格都给出 empty_cell 警告（C-1：建议改成 BLANK / NULL / NONE）
    warnings = _normalize_warnings({"warnings": _empty_cell_locations(snapshot)})

    # 2) 在临时目录生成目标格式并读回比对
    tmp_dir = Path(tempfile.mkdtemp(prefix="rodski_convert_"))
    try:
        write_snapshot(to, tmp_dir, snapshot)
        try:
            if to == "csv":
                read_back = _read_csv_snapshot(tmp_dir)
                read_back["warnings"] = read_back.get("warnings", [])
            else:
                read_back = _read_sqlite_snapshot(tmp_dir / "data.sqlite")
        except DataParseError as e:
            raise ConvertValidationError([f"转换后的 {to} 读回失败: {e.message}"], warnings)
        diff = compare_snapshots(snapshot, read_back, fmt, to)
        if diff:
            raise ConvertValidationError(diff, warnings)

        result: Dict[str, Any] = {
            "module": str(module_path),
            "from": fmt,
            "to": to,
            "tables": _table_summary(snapshot),
            "diff": [],
            "warnings": warnings,
            "written": False,
        }
        if check:
            return result

        # 3) 写入模块 data/ 并删除原格式
        data_dir = module_path / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        if to == "csv":
            _write_csv_snapshot(data_dir, snapshot)
        else:
            _write_sqlite_snapshot(data_dir / "data.sqlite", snapshot)
        if not keep_source:
            _remove_source(fmt, data_dir, snapshot)
        result["written"] = True
        return result
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _remove_source(fmt: str, data_dir: Path, snapshot: Dict[str, Any]) -> None:
    """转换成功后删除原格式文件（保证模块只剩一种格式）。"""
    if fmt == "sqlite":
        db_file = data_dir / "data.sqlite"
        if db_file.is_file():
            db_file.unlink()
        return
    if fmt == "csv":
        names = [m["table_name"] for m in snapshot["meta"]]
        for name in names:
            path = data_dir / f"{name}.csv"
            if path.is_file():
                path.unlink()
        tables_file = data_dir / TABLES_FILE
        if tables_file.is_file():
            tables_file.unlink()
