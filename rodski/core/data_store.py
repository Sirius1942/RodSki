"""模块数据表存储抽象（v11.16.0 / SSPEC-019 C-1、C-2）

为 `rodski data` 子命令提供按模块格式（CSV / SQLite）统一的读写接口：
- `SqliteModuleStore`：沿用原有 SQL 直接读写 `data/data.sqlite`
- `CsvModuleStore`：读写 `data/_tables.csv` 与 `data/<表名>.csv`；写操作只重写被改动的行，
  其余行保留原始文本，行顺序不变（diff 最小）
混用（`data/_tables.csv` 与 `data/data.sqlite` 同时存在）在打开时抛 `DataFormatMixedError`。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from .exceptions import DataFormatMixedError, DataParseError
    from .data_format import detect_data_format
except ImportError:  # pragma: no cover
    from core.exceptions import DataFormatMixedError, DataParseError  # type: ignore
    from core.data_format import detect_data_format  # type: ignore


class ModuleDataStore:
    """统一读写接口（子类实现）。"""

    data_format = ""

    def __init__(self, module_dir: Path):
        self.module_dir = Path(module_dir)
        self.data_dir = self.module_dir / "data"

    # ---- 读取
    def list_tables(self) -> List[str]:
        raise NotImplementedError

    def table_meta(self, table: str) -> Optional[Dict[str, str]]:
        raise NotImplementedError

    def table_kind(self, table: str) -> Optional[str]:
        meta = self.table_meta(table)
        return meta["table_kind"] if meta else None

    def fields(self, table: str) -> Optional[List[str]]:
        """字段列表（按 field_order / 表头顺序）；表不存在返回 None。"""
        raise NotImplementedError

    def rows(self, table: str) -> Dict[str, Dict[str, str]]:
        """{data_id: {field: value}}（按行顺序插入）。"""
        raise NotImplementedError

    def row_remark(self, table: str, data_id: str) -> str:
        raise NotImplementedError

    def row_exists(self, table: str, data_id: str) -> bool:
        raise NotImplementedError

    def driver_tables(self) -> Dict[str, Tuple[str, str, int]]:
        """{驱动表名: (绑定用例, 表备注, 行数)}"""
        raise NotImplementedError

    def driver_columns(self, table: str) -> List[str]:
        raise NotImplementedError

    # ---- 写入
    def add_field(self, table: str, field: str, default: str) -> int:
        """为表添加字段并给所有行回填默认值，返回回填行数。"""
        raise NotImplementedError

    def set_values(self, table: str, data_id: str, values: Dict[str, str], remark: Optional[str]) -> None:
        raise NotImplementedError

    def add_row(self, table: str, data_id: str, values: Dict[str, str], remark: str) -> None:
        raise NotImplementedError

    def delete_row(self, table: str, data_id: str) -> None:
        raise NotImplementedError

    def create_driver(self, table: str, case_uid: str, remark: str, columns: List[str]) -> None:
        raise NotImplementedError

    def close(self) -> None:
        return None


class SqliteModuleStore(ModuleDataStore):
    data_format = "sqlite"

    def __init__(self, module_dir: Path):
        super().__init__(module_dir)
        self.db_path = self.data_dir / "data.sqlite"
        self._conn: Optional[sqlite3.Connection] = None

    def _connect(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(str(self.db_path))
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def list_tables(self) -> List[str]:
        return [r[0] for r in self._connect().execute(
            "SELECT table_name FROM rs_datatable ORDER BY rowid")]

    def table_meta(self, table: str) -> Optional[Dict[str, str]]:
        row = self._connect().execute(
            "SELECT table_name, model_name, table_kind, row_mode, COALESCE(remark, '') "
            "FROM rs_datatable WHERE table_name = ?", (table,)).fetchone()
        if row is None:
            return None
        return {"table_name": row[0], "model_name": row[1], "table_kind": row[2],
                "row_mode": row[3], "remark": row[4]}

    def fields(self, table: str) -> Optional[List[str]]:
        if self.table_meta(table) is None:
            return None
        return [r[0] for r in self._connect().execute(
            "SELECT field_name FROM rs_datatable_field WHERE table_name = ? ORDER BY field_order, field_name",
            (table,))]

    def rows(self, table: str) -> Dict[str, Dict[str, str]]:
        conn = self._connect()
        fields = self.fields(table) or []
        out: Dict[str, Dict[str, str]] = {}
        for data_id in [r[0] for r in conn.execute(
                "SELECT data_id FROM rs_row WHERE table_name = ? ORDER BY rowid", (table,))]:
            out[data_id] = {f: "" for f in fields}
        for data_id, field_name, value in conn.execute(
                "SELECT data_id, field_name, field_value FROM rs_field WHERE table_name = ?", (table,)):
            if data_id in out:
                out[data_id][field_name] = value
        return out

    def row_remark(self, table: str, data_id: str) -> str:
        row = self._connect().execute(
            "SELECT COALESCE(remark, '') FROM rs_row WHERE table_name = ? AND data_id = ?",
            (table, data_id)).fetchone()
        return row[0] if row else ""

    def row_exists(self, table: str, data_id: str) -> bool:
        row = self._connect().execute(
            "SELECT 1 FROM rs_row WHERE table_name = ? AND data_id = ?", (table, data_id)).fetchone()
        return row is not None

    def driver_tables(self) -> Dict[str, Tuple[str, str, int]]:
        conn = self._connect()
        rows = conn.execute(
            "SELECT t.table_name, t.model_name, COALESCE(t.remark, ''), "
            "(SELECT COUNT(*) FROM rs_row r WHERE r.table_name = t.table_name) "
            "FROM rs_datatable t WHERE t.table_kind = 'driver'").fetchall()
        return {name: (uid, remark, count) for name, uid, remark, count in rows}

    def driver_columns(self, table: str) -> List[str]:
        return [r[0] for r in self._connect().execute(
            "SELECT field_name FROM rs_datatable_field WHERE table_name = ? ORDER BY field_order, field_name",
            (table,))]

    def add_field(self, table: str, field: str, default: str) -> int:
        conn = self._connect()
        cur = conn.cursor()
        max_order = cur.execute(
            "SELECT MAX(field_order) FROM rs_datatable_field WHERE table_name = ?",
            (table,)).fetchone()[0]
        new_order = (max_order or 0) + 1
        cur.execute("INSERT INTO rs_datatable_field (table_name, field_name, field_order) VALUES (?, ?, ?)",
                    (table, field, new_order))
        data_ids = [r[0] for r in cur.execute("SELECT data_id FROM rs_row WHERE table_name = ? ORDER BY rowid",
                                              (table,)).fetchall()]
        for data_id in data_ids:
            cur.execute(
                "INSERT INTO rs_field (table_name, data_id, field_name, field_value) VALUES (?, ?, ?, ?)",
                (table, data_id, field, default))
        conn.commit()
        return len(data_ids)

    def set_values(self, table: str, data_id: str, values: Dict[str, str], remark: Optional[str]) -> None:
        conn = self._connect()
        cur = conn.cursor()
        try:
            if remark is not None:
                cur.execute("UPDATE rs_row SET remark = ? WHERE table_name = ? AND data_id = ?",
                            (remark, table, data_id))
            for field, value in values.items():
                cur.execute(
                    "UPDATE rs_field SET field_value = ? WHERE table_name = ? AND data_id = ? AND field_name = ?",
                    (value, table, data_id, field))
                if cur.rowcount == 0:
                    cur.execute(
                        "INSERT INTO rs_field (table_name, data_id, field_name, field_value) VALUES (?, ?, ?, ?)",
                        (table, data_id, field, value))
            cur.execute("UPDATE rs_datatable SET updated_at = CURRENT_TIMESTAMP WHERE table_name = ?", (table,))
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def add_row(self, table: str, data_id: str, values: Dict[str, str], remark: str) -> None:
        conn = self._connect()
        cur = conn.cursor()
        fields = self.fields(table) or []
        try:
            cur.execute("INSERT INTO rs_row (table_name, data_id, remark) VALUES (?, ?, ?)",
                        (table, data_id, remark))
            for field in fields:
                cur.execute(
                    "INSERT INTO rs_field (table_name, data_id, field_name, field_value) VALUES (?, ?, ?, ?)",
                    (table, data_id, field, values[field]))
            cur.execute("UPDATE rs_datatable SET updated_at = CURRENT_TIMESTAMP WHERE table_name = ?", (table,))
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def delete_row(self, table: str, data_id: str) -> None:
        conn = self._connect()
        cur = conn.cursor()
        try:
            cur.execute("DELETE FROM rs_field WHERE table_name = ? AND data_id = ?", (table, data_id))
            cur.execute("DELETE FROM rs_row WHERE table_name = ? AND data_id = ?", (table, data_id))
            cur.execute("UPDATE rs_datatable SET updated_at = CURRENT_TIMESTAMP WHERE table_name = ?", (table,))
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def create_driver(self, table: str, case_uid: str, remark: str, columns: List[str]) -> None:
        conn = self._connect()
        cur = conn.cursor()
        try:
            cur.execute("INSERT INTO rs_datatable (table_name, model_name, table_kind, row_mode, remark) "
                        "VALUES (?, ?, 'driver', 'standard', ?)", (table, case_uid, remark))
            cur.executemany(
                "INSERT INTO rs_datatable_field (table_name, field_name, field_order) VALUES (?, ?, ?)",
                [(table, c, i) for i, c in enumerate(columns)])
            conn.commit()
        except Exception:
            conn.rollback()
            raise


class CsvModuleStore(ModuleDataStore):
    data_format = "csv"

    def __init__(self, module_dir: Path):
        super().__init__(module_dir)
        try:
            from .csv_data_source import (CsvDataSource, REMARK_COLUMN, TABLES_FILE, TABLES_HEADER,
                                          read_raw_records, write_csv_rows, write_raw_records, csv_line)
        except ImportError:  # pragma: no cover
            from core.csv_data_source import (CsvDataSource, REMARK_COLUMN, TABLES_FILE, TABLES_HEADER,
                                              read_raw_records, write_csv_rows, write_raw_records, csv_line)  # type: ignore
        self._source = CsvDataSource(str(self.data_dir))
        self._REMARK_COLUMN = REMARK_COLUMN
        self._TABLES_FILE = TABLES_FILE
        self._TABLES_HEADER = TABLES_HEADER
        self._read_raw_records = read_raw_records
        self._write_csv_rows = write_csv_rows
        self._write_raw_records = write_raw_records
        self._csv_line = csv_line

    def _meta_map(self) -> Dict[str, Dict[str, str]]:
        return {m["table_name"]: m for m in self._source.load_meta()}

    def list_tables(self) -> List[str]:
        return [m["table_name"] for m in self._source.load_meta()]

    def table_meta(self, table: str) -> Optional[Dict[str, str]]:
        return self._meta_map().get(table)

    def fields(self, table: str) -> Optional[List[str]]:
        if self.table_meta(table) is None:
            return None
        return self._source.load_table_file(table)["fields"]

    def rows(self, table: str) -> Dict[str, Dict[str, str]]:
        return self._source.load_table_file(table)["rows"]

    def row_remark(self, table: str, data_id: str) -> str:
        return self._source.load_table_file(table)["remarks"].get(data_id, "")

    def row_exists(self, table: str, data_id: str) -> bool:
        return data_id in self._source.load_table_file(table)["rows"]

    def driver_tables(self) -> Dict[str, Tuple[str, str, int]]:
        out: Dict[str, Tuple[str, str, int]] = {}
        for m in self._source.load_meta():
            if m["table_kind"] == "driver":
                tbl = self._source.load_table_file(m["table_name"])
                out[m["table_name"]] = (m["model_name"], m["remark"], len(tbl["rows"]))
        return out

    def driver_columns(self, table: str) -> List[str]:
        return self._source.load_table_file(table)["fields"]

    def _table_path(self, table: str) -> Path:
        return self.data_dir / f"{table}.csv"

    def _write_meta(self, meta: List[Dict[str, str]]) -> None:
        rows = [list(self._TABLES_HEADER)]
        for m in meta:
            rows.append([m.get(k, "") for k in self._TABLES_HEADER])
        self._write_csv_rows(self.data_dir / self._TABLES_FILE, rows)

    def _records(self, table: str) -> Tuple[List[str], List[Tuple[str, List[str]]]]:
        """返回 (表头, [(raw, values)])（不含表头行）。"""
        recs = self._read_raw_records(self._table_path(table), what=f"表文件 {table}.csv")
        if not recs:
            return [], []
        return recs[0][1], recs[1:]

    def _remark_col_index(self, header: List[str]) -> int:
        return 1 if len(header) > 1 and header[1] == self._REMARK_COLUMN else -1

    def _ensure_remark_column(self, table: str) -> List[str]:
        """确保表头含 `_remark` 列（没有时插到第二列，所有行补空值）；返回新表头。"""
        header, records = self._records(table)
        if self._remark_col_index(header) == 1:
            return header
        new_header = [header[0], self._REMARK_COLUMN] + header[1:]
        new_raws: List[str] = []
        for raw, values in records:
            new_values = [values[0], ""] + values[1:]
            new_raws.append(self._csv_line(new_values))
        self._write_raw_records(self._table_path(table), [self._csv_line(new_header)] + new_raws)
        return new_header

    def _rewrite_rows(self, table: str, header: List[str], records: List[Tuple[str, List[str]]]) -> None:
        raws = [self._csv_line(header)] + [raw if raw.endswith("\n") else raw + "\n" for raw, _ in records]
        self._write_raw_records(self._table_path(table), raws)

    def add_field(self, table: str, field: str, default: str) -> int:
        header, records = self._records(table)
        new_header = header + [field]
        new_records: List[Tuple[str, List[str]]] = []
        for raw, values in records:
            new_values = values + [default]
            new_records.append((self._csv_line(new_values), new_values))
        self._rewrite_rows(table, new_header, new_records)
        return len(records)

    def set_values(self, table: str, data_id: str, values: Dict[str, str], remark: Optional[str]) -> None:
        if remark is not None:
            header = self._ensure_remark_column(table)
        else:
            header, _ = self._records(table)
        header, records = self._records(table)
        field_index = {name: i for i, name in enumerate(header)}
        remark_idx = self._remark_col_index(header)
        new_records: List[Tuple[str, List[str]]] = []
        for raw, row_values in records:
            if row_values and row_values[0] == data_id:
                row_values = list(row_values)
                if remark is not None and remark_idx >= 0:
                    row_values[remark_idx] = remark
                for field, value in values.items():
                    row_values[field_index[field]] = value
                new_records.append((self._csv_line(row_values), row_values))
            else:
                new_records.append((raw, row_values))
        self._rewrite_rows(table, header, new_records)

    def add_row(self, table: str, data_id: str, values: Dict[str, str], remark: str) -> None:
        header = self._ensure_remark_column(table) if remark else self._records(table)[0]
        header, records = self._records(table)
        remark_idx = self._remark_col_index(header)
        fields = [h for i, h in enumerate(header) if i > 0 and i != remark_idx]
        row_values = [data_id]
        if remark_idx == 1:
            row_values.append(remark)
        row_values.extend(values.get(f, "") for f in fields)
        new_raw = self._csv_line(row_values)
        raws = [self._csv_line(header)] + [raw if raw.endswith("\n") else raw + "\n" for raw, _ in records]
        raws.append(new_raw)
        self._write_raw_records(self._table_path(table), raws)

    def delete_row(self, table: str, data_id: str) -> None:
        header, records = self._records(table)
        new_records = [(raw, vals) for raw, vals in records if not (vals and vals[0] == data_id)]
        self._rewrite_rows(table, header, new_records)

    def create_driver(self, table: str, case_uid: str, remark: str, columns: List[str]) -> None:
        rows = [["DataID", self._REMARK_COLUMN] + list(columns)]
        self._write_csv_rows(self.data_dir / f"{table}.csv", rows)
        meta = self._source.load_meta()
        meta.append({"table_name": table, "table_kind": "driver", "model_name": case_uid,
                     "row_mode": "standard", "remark": remark})
        self._write_meta(meta)


def open_module_store(module: str | Path) -> ModuleDataStore:
    """按模块格式打开数据存储；混用时抛 `DataFormatMixedError`；没有数据文件时抛 DataParseError。"""
    module_path = Path(module).resolve()
    fmt = detect_data_format(module_path)
    if fmt == "mixed":
        raise DataFormatMixedError(module_path)
    if fmt == "none":
        raise DataParseError(f"SQLite 文件不存在: {module_path / 'data' / 'data.sqlite'}（也没有 data/_tables.csv）")
    if fmt == "csv":
        return CsvModuleStore(module_path)
    return SqliteModuleStore(module_path)


def format_hint(module: str | Path) -> str:
    return detect_data_format(Path(module).resolve())
