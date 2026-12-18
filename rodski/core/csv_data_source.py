"""CSV 数据源 — 与 data.sqlite 一一对应的 CSV 数据表（SSPEC-019 C-1）

目录 `<模块>/data/`：
- `_tables.csv`：表登记，表头固定 `table_name,table_kind,model_name,row_mode,remark`（对应 rs_datatable，
  不含 updated_at，由 Git 记录）
- `<表名>.csv`：每表一个文件。首列固定 `DataID`（对应 rs_row.data_id）；第二列可以是 `_remark`（行备注，可省略）；
  其余列为字段，表头顺序即字段顺序（field_order）
- 空单元格 = 空字符串（与 sqlite 一致，保证无损互转）；`data validate` 额外给出 `empty_cell` 警告
- 驱动表（table_kind='driver'）的 model_name 为绑定的用例 `文件::用例ID`，行顺序即实例顺序
- 系统列只有两个：首列 `DataID` 与第二列可选的 `_remark`；其余字段名以下划线开头照常允许（如接口模型的 `_method`、`_url`、`_header_*`），`_remark` 不再作为普通字段（Owner 2026-12-17 决定）
- UTF-8、换行 LF；写入不带 BOM，读取兼容 BOM；RFC 4180 转义（含逗号 / 双引号 / 换行的值加双引号，内部双引号写两个）
"""
from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from .exceptions import DataParseError
except ImportError:  # pragma: no cover
    from core.exceptions import DataParseError  # type: ignore

TABLES_FILE = "_tables.csv"
TABLES_HEADER = ["table_name", "table_kind", "model_name", "row_mode", "remark"]
DATA_ID_COLUMN = "DataID"
REMARK_COLUMN = "_remark"
VALID_KINDS = ("data", "verify", "driver")
VALID_ROW_MODES = ("standard", "db_query", "db_sql")


class CsvFormatError(DataParseError):
    """CSV 数据表格式错误（含定位信息）。"""


class CsvDataSource:
    """从 `<module>/data/` 读取 CSV 数据表，接口与 SQLiteDataSource 对齐。"""

    def __init__(self, data_dir: str):
        self.data_dir = Path(data_dir)
        self.tables_file = self.data_dir / TABLES_FILE

    # ------------------------------------------------------------------ 读取与校验
    def load_meta(self) -> List[Dict[str, str]]:
        """读取 `_tables.csv`，返回登记项列表（保持文件顺序）。"""
        if not self.tables_file.is_file():
            return []
        rows = _read_csv_rows(self.tables_file, what="表登记 _tables.csv")
        if not rows:
            return []
        header = rows[0]
        if header != TABLES_HEADER:
            raise CsvFormatError(
                f"data/_tables.csv 表头必须为 {','.join(TABLES_HEADER)}，实际为 {','.join(header) or '(空)'}"
            )
        meta: List[Dict[str, str]] = []
        seen: Dict[str, int] = {}
        for line_no, row in enumerate(rows[1:], start=2):
            if len(row) != len(TABLES_HEADER):
                raise CsvFormatError(
                    f"data/_tables.csv 第 {line_no} 行有 {len(row)} 列，应为 {len(TABLES_HEADER)} 列（缺字段请写 BLANK）"
                )
            rec = dict(zip(TABLES_HEADER, row))
            name = rec["table_name"]
            if not name:
                raise CsvFormatError(f"data/_tables.csv 第 {line_no} 行 table_name 为空")
            if _bad_table_name(name):
                raise CsvFormatError(
                    f"data/_tables.csv 第 {line_no} 行 table_name {name!r} 不合法（不能含路径分隔符 / .. / 空白）"
                )
            if name in seen:
                raise CsvFormatError(f"data/_tables.csv 第 {line_no} 行与第 {seen[name]} 行重复登记逻辑表 {name}")
            seen[name] = line_no
            kind = rec["table_kind"]
            if kind not in VALID_KINDS:
                raise CsvFormatError(
                    f"data/_tables.csv 第 {line_no} 行 {name} 的 table_kind={kind!r} 不合法，应为 data / verify / driver"
                )
            if not rec["row_mode"]:
                raise CsvFormatError(f"data/_tables.csv 第 {line_no} 行 {name} 的 row_mode 为空")
            # row_mode 语义与 rs_datatable 相同；旧库（如 demo）存在 CHECK 约束之外的历史值（如 single），
            # 转换需无损保留，这里只拒绝空值，新写入仍用 standard / db_query / db_sql
            if not rec["model_name"]:
                raise CsvFormatError(f"data/_tables.csv 第 {line_no} 行的 {name} model_name 为空")
            meta.append(rec)
        return meta

    def _table_file(self, table_name: str) -> Path:
        return self.data_dir / f"{table_name}.csv"

    def load_table_file(self, table_name: str) -> Dict[str, Any]:
        """读单个 `<表名>.csv`，返回
        ``{"fields": [...], "rows": {id: {field: value}}, "remarks": {id: str}, "order": [id],
           "has_remark": bool, "warnings": [位置...]}``。
        """
        path = self._table_file(table_name)
        rows = _read_csv_rows(path, what=f"表文件 {table_name}.csv")
        if not rows:
            return {"fields": [], "rows": {}, "remarks": {}, "order": [], "has_remark": False,
                    "warnings": []}
        header = rows[0]
        if header[0] != DATA_ID_COLUMN:
            raise CsvFormatError(
                f"data/{table_name}.csv 首列必须为 {DATA_ID_COLUMN}，实际为 {header[0] or '(空)'}；"
                f"空单元格请写 BLANK / NULL / NONE"
            )
        # 系统列只有两个：首列 DataID 与第二列可选的 _remark（Owner 2026-12-17 决定）；
        # 其他以下划线开头的列（_method / _url / _header_* 等）是普通字段，照常允许。
        fields = list(header[1:])
        if fields and fields[0] == REMARK_COLUMN:
            has_remark = True
            fields = fields[1:]
        else:
            has_remark = False
        if REMARK_COLUMN in fields:
            raise CsvFormatError(
                f"data/{table_name}.csv 表头中 {REMARK_COLUMN} 只能作为第二列（行备注系统列）出现，不能同时作为普通字段"
            )
        if DATA_ID_COLUMN in fields:
            raise CsvFormatError(
                f"data/{table_name}.csv 表头中 {DATA_ID_COLUMN} 只能作为首列（系统列）出现，不能同时作为普通字段"
            )
        if not fields:
            raise CsvFormatError(f"data/{table_name}.csv 除 {DATA_ID_COLUMN} / {REMARK_COLUMN} 外没有任何字段")
        dup = sorted({f for f in fields if fields.count(f) > 1})
        if dup:
            raise CsvFormatError(f"data/{table_name}.csv 表头有重复列: {', '.join(dup)}")
        data: Dict[str, Dict[str, str]] = {}
        remarks: Dict[str, str] = {}
        order: List[str] = []
        warnings: List[str] = []
        expected_cols = len(header)
        for line_no, row in enumerate(rows[1:], start=2):
            if len(row) != expected_cols:
                raise CsvFormatError(
                    f"data/{table_name}.csv 第 {line_no} 行有 {len(row)} 列，表头有 {expected_cols} 列；"
                    f"缺字段必须显式写 BLANK / NULL / NONE，不能省略"
                )
            data_id = row[0]
            if not data_id.strip():
                raise CsvFormatError(f"data/{table_name}.csv 第 {line_no} 行 {DATA_ID_COLUMN} 为空")
            if data_id in data:
                raise CsvFormatError(f"data/{table_name}.csv 第 {line_no} 行 DataID {data_id!r} 重复")
            if has_remark:
                remarks[data_id] = row[1]
                values = row[2:]
            else:
                remarks[data_id] = ""
                values = row[1:]
            row_data: Dict[str, str] = {}
            for field, value in zip(fields, values):
                row_data[field] = value
                if value == "":
                    warnings.append(f"{table_name}.{data_id}.{field}")
            data[data_id] = row_data
            order.append(data_id)
        return {"fields": fields, "rows": data, "remarks": remarks, "order": order,
                "has_remark": has_remark, "warnings": warnings}

    def load_all(self) -> Dict[str, Any]:
        """解析整个 CSV 数据目录，返回与 convert 校验共用的完整结构。"""
        meta = self.load_meta()
        tables: Dict[str, Dict[str, Any]] = {}
        warnings: List[str] = []
        registered = {m["table_name"] for m in meta}
        for m in meta:
            name = m["table_name"]
            path = self._table_file(name)
            if not path.is_file():
                raise CsvFormatError(f"data/_tables.csv 登记了逻辑表 {name}，但缺少 data/{name}.csv 文件")
            info = self.load_table_file(name)
            warnings.extend(info["warnings"])
            tables[name] = info
        extra = sorted(
            p.name for p in self.data_dir.glob("*.csv")
            if p.name != TABLES_FILE and p.stem not in registered
        )
        if extra:
            raise CsvFormatError(
                f"data/ 下存在未在 _tables.csv 中登记的表文件: {', '.join(extra)}；"
                f"请在 _tables.csv 补登记，或删除这些文件"
            )
        return {"format": "csv", "meta": meta, "tables": tables, "warnings": warnings}

    # ------------------------------------------------------------------ SQLiteDataSource 兼容接口
    def load_tables(self) -> Dict[str, Dict[str, Dict[str, Any]]]:
        """返回 {table_name: {data_id: {field_name: field_value}}}（不含 driver 表）。"""
        parsed = self.load_all()
        out: Dict[str, Dict[str, Dict[str, Any]]] = {}
        for m in parsed["meta"]:
            if m["table_kind"] == "driver":
                continue
            name = m["table_name"]
            out[name] = parsed["tables"][name]["rows"]
        return out

    def load_driver_tables(self) -> Dict[str, Dict[str, Any]]:
        """数据驱动表（只读展示用，如 rodski data dump）：{表名: {model_name, remark, columns, rows}}"""
        parsed = self.load_all()
        out: Dict[str, Dict[str, Any]] = {}
        for m in parsed["meta"]:
            if m["table_kind"] != "driver":
                continue
            name = m["table_name"]
            tbl = parsed["tables"][name]
            rows = {
                data_id: {"remark": tbl["remarks"].get(data_id, ""), "cells": dict(tbl["rows"][data_id])}
                for data_id in tbl["order"]
            }
            out[name] = {"model_name": m["model_name"], "remark": m["remark"], "columns": tbl["fields"], "rows": rows}
        return out

    def get_driver_table_names(self) -> List[str]:
        return [m["table_name"] for m in self.load_meta() if m["table_kind"] == "driver"]

    def get_schema(self) -> Dict[str, List[str]]:
        """{table_name: [field_name, ...]}，按表头顺序（不含 driver 表）"""
        parsed = self.load_all()
        return {
            m["table_name"]: parsed["tables"][m["table_name"]]["fields"]
            for m in parsed["meta"]
            if m["table_kind"] != "driver"
        }

    def get_table_names(self) -> List[str]:
        return [m["table_name"] for m in self.load_meta()]

    def get_table_kind(self, table_name: str) -> Optional[str]:
        for m in self.load_meta():
            if m["table_name"] == table_name:
                return m["table_kind"]
        return None

    def close(self) -> None:
        # CSV 是即时读取，无连接需要关闭
        return None


# ---------------------------------------------------------------------- 辅助
def _bad_table_name(name: str) -> bool:
    if name in (".", "..") or "/" in name or "\\" in name:
        return True
    return any(ch.isspace() for ch in name)


# ---------------------------------------------------------------------- 底层读写
def split_csv_records(text: str) -> List[str]:
    """把 CSV 文本切成原始记录（每条记录保留原样内容与换行符；引号内换行不切）。"""
    records: List[str] = []
    start = 0
    i = 0
    n = len(text)
    in_quotes = False
    while i < n:
        ch = text[i]
        if in_quotes:
            if ch == '"':
                if i + 1 < n and text[i + 1] == '"':
                    i += 2
                    continue
                in_quotes = False
            i += 1
            continue
        if ch == '"':
            in_quotes = True
            i += 1
            continue
        if ch == '\r':
            if i + 1 < n and text[i + 1] == '\n':
                records.append(text[start:i + 2])
                i += 2
                start = i
                continue
            records.append(text[start:i + 1])
            i += 1
            start = i
            continue
        if ch == '\n':
            records.append(text[start:i + 1])
            i += 1
            start = i
            continue
        i += 1
    if start < n:
        records.append(text[start:])
    return records


def _parse_record(raw: str, what: str) -> List[str]:
    try:
        rows = list(csv.reader(io.StringIO(raw, newline="")))
    except csv.Error as e:
        raise CsvFormatError(f"{what} CSV 解析失败: {e}") from e
    if len(rows) != 1:
        # 空行（raw 只有换行符）
        return []
    return rows[0]


def read_raw_records(path: Path, what: str) -> List[Tuple[str, List[str]]]:
    """读取 CSV 文件为 ``[(原始记录文本, 解析后的字段列表)]``；忽略末尾空行，中间空行报错。"""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as e:
        raise CsvFormatError(f"{what} 不是合法的 UTF-8 编码: {e}") from e
    except OSError as e:
        raise CsvFormatError(f"读取 {what} 失败: {e}") from e
    raw_records = split_csv_records(text)
    parsed: List[Tuple[str, List[str]]] = []
    for idx, raw in enumerate(raw_records, start=1):
        values = _parse_record(raw, what)
        if not values:
            # 空行：只允许出现在末尾
            rest = raw_records[idx:]
            if any(_parse_record(r, what) for r in rest):
                raise CsvFormatError(f"{what} 第 {idx} 行为空行（表中间不能有空行）")
            break
        parsed.append((raw, values))
    return parsed


def _read_csv_rows(path: Path, what: str) -> List[List[str]]:
    return [values for _, values in read_raw_records(path, what)]


def csv_line(values: List[str]) -> str:
    """把一行序列化成 RFC 4180 文本（LF 结尾，最小引号）。"""
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(values)
    return buf.getvalue()


def write_csv_rows(path: Path, rows: List[List[str]]) -> None:
    """以 RFC 4180 写 CSV：UTF-8 无 BOM、换行 LF、带引号列转义。"""
    content = "".join(csv_line(row) for row in rows)
    atomic_write_text(path, content)


def write_raw_records(path: Path, records: List[str]) -> None:
    """按原始记录写出（每条记录保证以换行结尾）；不改动未修改记录的内容。"""
    parts = []
    for raw in records:
        if raw.endswith("\n") or raw.endswith("\r"):
            parts.append(raw)
        else:
            parts.append(raw + "\n")
    atomic_write_text(path, "".join(parts))


def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(content)
    tmp.replace(path)
