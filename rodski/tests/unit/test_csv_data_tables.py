"""CSV 数据表与格式转换（v11.16.0，SSPEC-019 C-1 / C-2）单元测试。

覆盖：
- CSV 读取：RFC 4180（逗号 / 双引号 / 换行）、BOM 兼容、CRLF 兼容、空单元格=空串（empty_cell 警告）
- 命名与结构校验：_tables.csv 表头与登记校验、表文件一一对应、首列 DataID、_remark 可选、字段不得以 _ 开头、列数一致、DataID 重复
- 不混用：data_format_mixed（DataTableParser / 合规检查 / 数据驱动目录 / data validate / run dry-run）
- 运行时行为一致：同数据 SQLite 与 CSV 加载结果完全一致（含驱动表顺序、行备注）
- convert：sqlite→csv、csv→sqlite 往返无损（含驱动表、行备注、空单元格、含逗号和换行的值），--check 不写文件，默认删除源，--keep-source 保留（混用），退出码 0/1/2，--json 结构
- format：csv / sqlite / none / mixed（含 --json）
- data 子命令在 CSV 上：list/schema/show/query/validate/dump/add-field/set/add-row/delete-row/create-driver，写操作保持行顺序与未改行原文
"""
import json
import sqlite3
import sys
from pathlib import Path

import pytest

from core.csv_data_source import CsvDataSource, CsvFormatError, TABLES_HEADER, write_csv_rows
from core.data_convert import ConvertError, ConvertValidationError, convert_module
from core.data_format import detect_data_format
from core.data_table_parser import DataTableParser
from core.exceptions import DataFormatMixedError, DataParseError
from core.sqlite_schema import SQLITE_DDL

ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- 夹具
def _write_csv_module(module: Path, tables: dict = None, meta_rows=None, tables_header=None) -> Path:
    """tables: {表名: {"kind":..., "model":..., "remark":..., "fields":[...], "has_remark": bool,
    "rows": [(data_id, remark, {field: value}), ...]}}
    """
    data_dir = module / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    tables = tables or {}
    meta = [list(tables_header or TABLES_HEADER)]
    for name, spec in tables.items():
        meta.append([name, spec.get("kind", "data"), spec.get("model", name), spec.get("row_mode", "standard"),
                     spec.get("remark", "")])
        fields = list(spec["fields"])
        has_remark = spec.get("has_remark", True)
        header = ["DataID"] + (["_remark"] if has_remark else []) + fields
        rows = [header]
        for data_id, remark, values in spec.get("rows", []):
            row = [data_id]
            if has_remark:
                row.append(remark)
            row.extend(values.get(f, "") for f in fields)
            rows.append(row)
        write_csv_rows(data_dir / f"{name}.csv", rows)
    if meta_rows is not None:
        write_csv_rows(data_dir / "_tables.csv", meta_rows)
    elif tables or tables_header is not None:
        write_csv_rows(data_dir / "_tables.csv", meta)
    return module


def _write_sqlite_module(module: Path, tables: dict) -> Path:
    data_dir = module / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(data_dir / "data.sqlite"))
    conn.executescript(SQLITE_DDL)
    for name, spec in tables.items():
        conn.execute("INSERT INTO rs_datatable (table_name, model_name, table_kind, row_mode, remark) VALUES (?,?,?,?,?)",
                     (name, spec.get("model", name), spec.get("kind", "data"), spec.get("row_mode", "standard"),
                      spec.get("remark", "")))
        for i, f in enumerate(spec["fields"]):
            conn.execute("INSERT INTO rs_datatable_field VALUES (?,?,?)", (name, f, i))
        for data_id, remark, values in spec.get("rows", []):
            conn.execute("INSERT INTO rs_row VALUES (?,?,?)", (name, data_id, remark))
            for f in spec["fields"]:
                conn.execute("INSERT INTO rs_field VALUES (?,?,?,?)", (name, data_id, f, values.get(f, "")))
    conn.commit()
    conn.close()
    return module


def _sample_tables():
    return {
        "Login": {"kind": "data", "fields": ["username", "password"], "rows": [
            ("L001", "正常登录", {"username": "alice", "password": "p@ss,word"}),
            ("L002", "", {"username": "bob", "password": "BLANK"}),
        ]},
        "Login_verify": {"kind": "verify", "fields": ["msg"], "rows": [
            ("V001", "欢迎", {"msg": 'hello\n"quoted"'}),
        ]},
        "LoginMatrix": {"kind": "driver", "model": "login/flow.xml::LOGIN", "remark": "登录矩阵", "fields": ["Login.L001"],
                        "rows": [("admin", "管理员", {"Login.L001": "L001"}), ("base", "", {"Login.L001": "BLANK"})]},
    }


def _run_data(args_list, capsys):
    """用与 CLI 相同的解析器调用 data.handle。"""
    import argparse
    from rodski.rodski_cli import data as data_cli
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command")
    data_cli.setup_parser(sub)
    args = parser.parse_args(["data", *args_list])
    rc = data_cli.handle(args)
    out = capsys.readouterr()
    return rc, out.out + out.err


# ---------------------------------------------------------------- CSV 读取
class TestCsvRead:
    def test_reads_rfc4180_and_remark_optional(self, tmp_path):
        mod = _write_csv_module(tmp_path, {
            "Login": {"fields": ["username", "password"], "rows": [
                ("L001", "含,逗号", {"username": "alice", "password": 'p"w'}),
                ("L002", "", {"username": "bob", "password": "BLANK"}),
            ]},
            "NoRemark": {"fields": ["a"], "has_remark": False, "rows": [("N1", "", {"a": "x"})]},
        })
        src = CsvDataSource(str(mod / "data"))
        tables = src.load_tables()
        assert tables["Login"]["L001"] == {"username": "alice", "password": 'p"w'}
        assert tables["Login"]["L002"]["password"] == "BLANK"
        assert tables["NoRemark"]["N1"] == {"a": "x"}
        assert src.get_schema() == {"Login": ["username", "password"], "NoRemark": ["a"]}

    def test_bom_and_crlf_accepted(self, tmp_path):
        mod = tmp_path / "m"
        data = mod / "data"
        data.mkdir(parents=True)
        (data / "_tables.csv").write_bytes(
            "﻿table_name,table_kind,model_name,row_mode,remark\r\n"
            "Login,data,Login,standard,\r\n".encode("utf-8"))
        (data / "Login.csv").write_bytes(
            "﻿DataID,_remark,user\r\nL001,备注,alice\r\n".encode("utf-8"))
        src = CsvDataSource(str(data))
        assert src.load_tables() == {"Login": {"L001": {"user": "alice"}}}
        assert src.load_all()["tables"]["Login"]["remarks"]["L001"] == "备注"

    def test_empty_cell_is_empty_string_with_warning(self, tmp_path):
        mod = _write_csv_module(tmp_path, {
            "Login": {"fields": ["username", "password"], "rows": [
                ("L001", "", {"username": "alice", "password": ""}),
            ]},
        })
        parsed = CsvDataSource(str(mod / "data")).load_all()
        assert parsed["tables"]["Login"]["rows"]["L001"] == {"username": "alice", "password": ""}
        assert parsed["warnings"] == ["Login.L001.password"]

    def test_validate_reports_empty_cell_warning(self, tmp_path, capsys):
        mod = _write_csv_module(tmp_path, {
            "Login": {"fields": ["username", "password"], "rows": [
                ("L001", "", {"username": "alice", "password": ""}),
            ]},
        })
        rc, out = _run_data(["validate", str(mod)], capsys)
        assert rc == 0
        assert "[WARN]" in out and "empty_cell" in out and "Login.L001.password" in out
        assert "BLANK" in out

    def test_sqlite_has_no_empty_cell_warning(self, tmp_path, capsys):
        mod = _write_sqlite_module(tmp_path, {
            "Login": {"fields": ["username"], "rows": [("L001", "", {"username": ""})]},
        })
        rc, out = _run_data(["validate", str(mod)], capsys)
        assert rc == 0 and "[WARN]" not in out

    def test_quoted_newline_and_escape_roundtrip_sqlite_parity(self, tmp_path):
        tables = _sample_tables()
        csv_mod = _write_csv_module(tmp_path / "csv", tables)
        sqlite_mod = _write_sqlite_module(tmp_path / "sq", tables)
        csv_tables = DataTableParser(str(csv_mod / "data")).parse_all_tables()
        sqlite_tables = DataTableParser(str(sqlite_mod / "data")).parse_all_tables()
        assert csv_tables == sqlite_tables
        assert csv_tables["Login_verify"]["V001"]["msg"] == 'hello\n"quoted"'

    def test_driver_order_follows_file_order(self, tmp_path):
        mod = _write_csv_module(tmp_path, {
            "M": {"kind": "driver", "model": "a.xml::C1", "remark": "r", "fields": ["T.T1"], "rows": [
                ("z", "", {"T.T1": "BLANK"}), ("a", "", {"T.T1": "BLANK"}), ("m", "", {"T.T1": "BLANK"}),
            ]},
        })
        from core import data_driven as dd
        catalog = dd.load_catalog(mod)
        assert [r.data_id for r in catalog.driver("M").rows] == ["z", "a", "m"]

    def test_only_tables_csv_is_csv_no_tables_is_none(self, tmp_path):
        mod = tmp_path / "m"
        (mod / "data").mkdir(parents=True)
        assert detect_data_format(mod) == "none"
        write_csv_rows(mod / "data" / "_tables.csv", [list(TABLES_HEADER)])
        assert detect_data_format(mod) == "csv"
        assert data_dir_is_tables_only(mod)


def data_dir_is_tables_only(mod: Path) -> bool:
    return (mod / "data" / "_tables.csv").is_file() and not (mod / "data" / "data.sqlite").exists()


class TestCsvValidationErrors:
    def _expect_error(self, tmp_path, tables=None, meta_rows=None, tables_header=None, pattern=""):
        mod = _write_csv_module(tmp_path, tables, meta_rows=meta_rows, tables_header=tables_header)
        with pytest.raises(CsvFormatError, match=pattern):
            CsvDataSource(str(mod / "data")).load_all()

    def test_bad_tables_header(self, tmp_path):
        self._expect_error(tmp_path, tables={}, tables_header=["table_name", "table_kind"], pattern="表头必须为")

    def test_missing_table_file(self, tmp_path):
        mod = tmp_path / "m"
        (mod / "data").mkdir(parents=True)
        write_csv_rows(mod / "data" / "_tables.csv", [list(TABLES_HEADER), ["Ghost", "data", "Ghost", "standard", ""]])
        with pytest.raises(CsvFormatError, match="缺少 data/Ghost.csv"):
            CsvDataSource(str(mod / "data")).load_all()

    def test_extra_table_file(self, tmp_path):
        mod = _write_csv_module(tmp_path, {"Login": {"fields": ["a"], "rows": []}})
        write_csv_rows(mod / "data" / "Orphan.csv", [["DataID", "a"], ["A1", "1"]])
        with pytest.raises(CsvFormatError, match="未在 _tables.csv 中登记"):
            CsvDataSource(str(mod / "data")).load_all()

    def test_first_col_must_be_dataid(self, tmp_path):
        mod = tmp_path / "m"
        (mod / "data").mkdir(parents=True)
        write_csv_rows(mod / "data" / "_tables.csv", [list(TABLES_HEADER), ["Login", "data", "Login", "standard", ""]])
        write_csv_rows(mod / "data" / "Login.csv", [["id", "user"], ["L1", "a"]])
        with pytest.raises(CsvFormatError, match="首列必须为 DataID"):
            CsvDataSource(str(mod / "data")).load_all()

    def test_underscore_fields_allowed_except_system_columns(self, tmp_path):
        """Owner 2026-12-17：只保留 DataID 和 _remark 两个系统列；其他下划线开头字段（_method/_url/_header_*）照常允许。"""
        mod = _write_csv_module(tmp_path, {
            "LoginAPI": {"fields": ["_method", "_url", "_header_Authorization", "username"], "rows": [
                ("D001", "", {"_method": "POST", "_url": "/api/login",
                              "_header_Authorization": "Bearer ${token}", "username": "alice"}),
            ]},
        })
        src = CsvDataSource(str(mod / "data"))
        assert src.get_schema()["LoginAPI"] == ["_method", "_url", "_header_Authorization", "username"]
        assert src.load_tables()["LoginAPI"]["D001"]["_method"] == "POST"
        assert src.load_tables()["LoginAPI"]["D001"]["_header_Authorization"] == "Bearer ${token}"

    def test_system_columns_only_dataid_and_remark(self, tmp_path):
        mod = tmp_path / "m"
        (mod / "data").mkdir(parents=True)
        write_csv_rows(mod / "data" / "_tables.csv", [list(TABLES_HEADER), ["Login", "data", "Login", "standard", ""]])
        # _remark 作为普通字段（不在第二列）不允许
        write_csv_rows(mod / "data" / "Login.csv", [["DataID", "user", "_remark"], ["L1", "a", "x"]])
        with pytest.raises(CsvFormatError, match="_remark"):
            CsvDataSource(str(mod / "data")).load_all()
        # DataID 作为普通字段重复出现不允许
        write_csv_rows(mod / "data" / "Login.csv", [["DataID", "user", "DataID"], ["L1", "a", "x"]])
        with pytest.raises(CsvFormatError, match="DataID"):
            CsvDataSource(str(mod / "data")).load_all()

    def test_duplicate_column_header(self, tmp_path):
        mod = tmp_path / "m"
        (mod / "data").mkdir(parents=True)
        write_csv_rows(mod / "data" / "_tables.csv", [list(TABLES_HEADER), ["Login", "data", "Login", "standard", ""]])
        write_csv_rows(mod / "data" / "Login.csv", [["DataID", "user", "user"], ["L1", "a", "b"]])
        with pytest.raises(CsvFormatError, match="重复列"):
            CsvDataSource(str(mod / "data")).load_all()

    def test_duplicate_data_id(self, tmp_path):
        mod = tmp_path / "m"
        (mod / "data").mkdir(parents=True)
        write_csv_rows(mod / "data" / "_tables.csv", [list(TABLES_HEADER), ["Login", "data", "Login", "standard", ""]])
        write_csv_rows(mod / "data" / "Login.csv", [["DataID", "user"], ["L1", "a"], ["L1", "b"]])
        with pytest.raises(CsvFormatError, match="DataID 'L1' 重复"):
            CsvDataSource(str(mod / "data")).load_all()

    def test_row_column_count_mismatch(self, tmp_path):
        mod = tmp_path / "m"
        (mod / "data").mkdir(parents=True)
        write_csv_rows(mod / "data" / "_tables.csv", [list(TABLES_HEADER), ["Login", "data", "Login", "standard", ""]])
        write_csv_rows(mod / "data" / "Login.csv", [["DataID", "user", "pw"], ["L1", "a"]])
        with pytest.raises(CsvFormatError, match="有 2 列，表头有 3 列"):
            CsvDataSource(str(mod / "data")).load_all()

    def test_bad_encoding(self, tmp_path):
        mod = tmp_path / "m"
        (mod / "data").mkdir(parents=True)
        (mod / "data" / "_tables.csv").write_bytes(b"table_name,table_kind,model_name,row_mode,remark\n\xff\xfe,data,x,standard,\n")
        with pytest.raises(CsvFormatError, match="UTF-8"):
            CsvDataSource(str(mod / "data")).load_all()

    def test_bad_kind_and_duplicate_registration(self, tmp_path):
        self._expect_error(tmp_path, meta_rows=[list(TABLES_HEADER), ["A", "weird", "A", "standard", ""]], pattern="table_kind")
        self._expect_error(tmp_path, meta_rows=[list(TABLES_HEADER), ["A", "data", "A", "standard", ""],
                                                  ["A", "verify", "A", "standard", ""]], pattern="重复登记")

    def test_mid_empty_line_rejected(self, tmp_path):
        mod = tmp_path / "m"
        (mod / "data").mkdir(parents=True)
        write_csv_rows(mod / "data" / "_tables.csv", [list(TABLES_HEADER), ["Login", "data", "Login", "standard", ""]])
        (mod / "data" / "Login.csv").write_text("DataID,user\nL1,a\n\nL2,b\n", encoding="utf-8")
        with pytest.raises(CsvFormatError, match="空行"):
            CsvDataSource(str(mod / "data")).load_all()


# ---------------------------------------------------------------- 不混用
class TestNotMixed:
    def _mixed(self, tmp_path):
        tables = {"Login": {"fields": ["username"], "rows": [("L001", "", {"username": "alice"})]}}
        mod = _write_csv_module(tmp_path / "m", tables)
        _write_sqlite_module(tmp_path / "m", tables)
        return mod

    def test_detect_mixed(self, tmp_path):
        assert detect_data_format(self._mixed(tmp_path)) == "mixed"

    def test_parser_raises_data_format_mixed(self, tmp_path):
        mod = self._mixed(tmp_path)
        with pytest.raises(DataFormatMixedError) as ei:
            DataTableParser(str(mod / "data")).parse_all_tables()
        msg = str(ei.value)
        assert "data_format_mixed" in msg and "同时存在" in msg and "删除其中一份" in msg
        assert ei.value.details["code"] == "data_format_mixed"
        assert ei.value.details["module"] == str(mod.resolve())

    def test_error_code_registered(self):
        from core.exceptions import ERROR_CODE_MAP
        assert ERROR_CODE_MAP["SKI209"] is DataFormatMixedError

    def test_data_validate_fails_mixed(self, tmp_path, capsys):
        mod = self._mixed(tmp_path)
        rc, out = _run_data(["validate", str(mod)], capsys)
        assert rc == 1 and "data_format_mixed" in out

    def test_data_list_fails_mixed(self, tmp_path, capsys):
        mod = self._mixed(tmp_path)
        rc, out = _run_data(["list", str(mod)], capsys)
        assert rc == 1 and "data_format_mixed" in out

    def test_data_format_command(self, tmp_path, capsys):
        mod = self._mixed(tmp_path)
        rc, out = _run_data(["format", str(mod)], capsys)
        assert rc == 0 and out.strip() == "mixed"
        rc, out = _run_data(["format", str(mod), "--json"], capsys)
        assert rc == 0
        payload = json.loads(out)
        assert payload["format"] == "mixed" and payload["module"] == str(mod.resolve())

    def test_run_dry_run_fails_mixed(self, tmp_path):
        mod = self._mixed(tmp_path)
        (mod / "case").mkdir()
        (mod / "model").mkdir()
        (mod / "case" / "t.xml").write_text(
            '<?xml version="1.0"?><cases><case id="C1" title="t" execute="是"><test_case>'
            '<test_step action="wait" model="" data="0"/></test_case></case></cases>', encoding="utf-8")
        (mod / "model" / "model.xml").write_text('<models></models>', encoding="utf-8")
        from rodski.rodski_cli.run import _precheck_data_format
        err = _precheck_data_format(mod)
        assert err and "data_format_mixed" in err
        # 直接走 handle 的主流程（dry-run）也必须在执行前报 data_format_mixed
        import argparse
        from rodski.rodski_cli import run as run_cli
        parser = argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="command")
        run_cli.setup_parser(sub)
        args = parser.parse_args(["run", str(mod / "case"), "--dry-run"])
        rc = run_cli.handle(args)
        assert rc == 1

    def test_different_modules_can_use_different_formats(self, tmp_path):
        a = _write_csv_module(tmp_path / "a", {"Login": {"fields": ["u"], "rows": [("L1", "", {"u": "x"})]}})
        b = _write_sqlite_module(tmp_path / "b", {"Login": {"fields": ["u"], "rows": [("L1", "", {"u": "y"})]}})
        assert detect_data_format(a) == "csv" and detect_data_format(b) == "sqlite"
        assert DataTableParser(str(a / "data")).parse_all_tables()["Login"]["L1"]["u"] == "x"
        assert DataTableParser(str(b / "data")).parse_all_tables()["Login"]["L1"]["u"] == "y"

    def test_compliance_check_reports_mixed(self, tmp_path):
        from core.compliance_check import run_compliance_checks
        mod = self._mixed(tmp_path)
        (mod / "case").mkdir()
        (mod / "model").mkdir()
        report = run_compliance_checks(module_dir=str(mod))
        assert not report.passed
        failures = {c["check_name"]: c["reason"] for c in report.failed_checks}
        assert "data_schema_consistency" in failures
        assert "data_format_mixed" in failures["data_schema_consistency"]


# ---------------------------------------------------------------- 转换
class TestConvert:
    def test_convert_sqlite_to_csv_and_back_roundtrip(self, tmp_path):
        tables = _sample_tables()
        mod = _write_sqlite_module(tmp_path / "m", tables)
        result = convert_module(mod, "csv")
        assert result["from"] == "sqlite" and result["to"] == "csv"
        assert result["diff"] == [] and result["written"] is True
        data_dir = mod / "data"
        assert (data_dir / "_tables.csv").is_file() and not (data_dir / "data.sqlite").exists()
        assert sorted(p.name for p in data_dir.glob("*.csv")) == ["Login.csv", "LoginMatrix.csv", "Login_verify.csv", "_tables.csv"]
        # 值保留逗号与换行
        text = (data_dir / "Login.csv").read_text(encoding="utf-8")
        assert '"p@ss,word"' in text
        assert "\r" not in text and not text.startswith("﻿")
        assert '"hello\n""quoted"""' in (data_dir / "Login_verify.csv").read_text(encoding="utf-8")

        result2 = convert_module(mod, "sqlite")
        assert result2["from"] == "csv" and result2["to"] == "sqlite"
        assert result2["diff"] == []
        data_dir = mod / "data"
        assert (data_dir / "data.sqlite").is_file()
        assert not list(data_dir.glob("*.csv"))
        # 值、行顺序、行备注、驱动表顺序完整还原
        assert convert_module(mod, "csv")["diff"] == []

    def test_check_does_not_write(self, tmp_path):
        mod = _write_sqlite_module(tmp_path / "m", _sample_tables())
        result = convert_module(mod, "csv", check=True)
        assert result["written"] is False and result["diff"] == []
        assert (mod / "data" / "data.sqlite").is_file()
        assert not list((mod / "data").glob("*.csv"))

    def test_keep_source_leaves_mixed(self, tmp_path):
        mod = _write_sqlite_module(tmp_path / "m", _sample_tables())
        result = convert_module(mod, "csv", keep_source=True)
        assert result["written"] is True
        assert (mod / "data" / "data.sqlite").is_file() and (mod / "data" / "_tables.csv").is_file()
        assert detect_data_format(mod) == "mixed"

    def test_convert_errors_raise_convert_error(self, tmp_path):
        mod = _write_sqlite_module(tmp_path / "m", _sample_tables())
        with pytest.raises(ConvertError, match="已是 sqlite"):
            convert_module(mod, "sqlite")
        with pytest.raises(ConvertError, match="--to 只能是"):
            convert_module(mod, "yaml")
        with pytest.raises(ConvertError, match="模块不存在"):
            convert_module(tmp_path / "nope", "csv")
        empty = tmp_path / "empty"
        (empty / "data").mkdir(parents=True)
        with pytest.raises(ConvertError, match="没有数据表文件"):
            convert_module(empty, "csv")

    def test_convert_mixed_is_exit_2_error(self, tmp_path):
        tables = _sample_tables()
        mod = _write_sqlite_module(tmp_path / "m", tables)
        convert_module(mod, "csv", keep_source=True)
        with pytest.raises(ConvertError) as ei:
            convert_module(mod, "sqlite")
        assert ei.value.code == "data_format_mixed"

    def test_source_validation_failure_does_not_write(self, tmp_path):
        mod = _write_csv_module(tmp_path, {
            "Login": {"fields": ["u"], "rows": [("L1", "", {"u": "a"})]},
        })
        # 制造一个结构错误：行少一列（缺字段没写 BLANK）
        (mod / "data" / "Login.csv").write_text("DataID,u,v\nL1,a\n", encoding="utf-8")
        with pytest.raises(ConvertValidationError) as ei:
            convert_module(mod, "sqlite")
        assert not (mod / "data" / "data.sqlite").exists()
        assert ei.value.diff

    def test_empty_cell_and_driver_remarks_roundtrip_lossless(self, tmp_path):
        tables = {
            "Login": {"fields": ["username", "password"], "rows": [
                ("L001", "备注一", {"username": "alice", "password": ""}),
                ("L002", "", {"username": "", "password": "BLANK"}),
            ]},
            "Flow": {"kind": "driver", "model": "a.xml::C1", "remark": "矩阵；计划 p", "fields": ["Login.L001"],
                     "rows": [("a", "实例a", {"Login.L001": "L001"}), ("b", "", {"Login.L001": "BLANK"})]},
        }
        mod = _write_sqlite_module(tmp_path / "m", tables)
        r1 = convert_module(mod, "csv")
        assert r1["warnings"] and all("empty_cell" in w for w in r1["warnings"])
        # 空单元格等价空字符串；驱动表行顺序、行备注保留
        csv_src = CsvDataSource(str(mod / "data"))
        assert csv_src.load_tables()["Login"]["L001"]["password"] == ""
        assert csv_src.load_table_file("Flow")["remarks"] == {"a": "实例a", "b": ""}
        assert csv_src.load_all()["tables"]["Flow"]["order"] == ["a", "b"]
        r2 = convert_module(mod, "sqlite")
        assert r2["diff"] == []
        assert not list((mod / "data").glob("*.csv"))


class TestConvertCli:
    def test_exit_codes_and_json(self, tmp_path, capsys):
        mod = _write_sqlite_module(tmp_path / "m", _sample_tables())
        rc, out = _run_data(["convert", str(mod), "--to", "csv", "--check", "--json"], capsys)
        assert rc == 0
        payload = json.loads(out)
        assert set(payload) >= {"module", "from", "to", "tables", "diff", "warnings"}
        assert payload["from"] == "sqlite" and payload["to"] == "csv"
        assert payload["tables"][0]["name"] == "Login" and payload["tables"][0]["kind"] == "data"
        assert payload["tables"][0]["rows"] == 2 and payload["tables"][0]["fields"] == ["username", "password"]
        assert payload["diff"] == [] and payload["warnings"] == [] and payload["written"] is False
        assert (mod / "data" / "data.sqlite").is_file()

        rc, out = _run_data(["convert", str(mod), "--to", "csv", "--json"], capsys)
        assert rc == 0
        payload = json.loads(out)
        assert payload["written"] is True
        assert (mod / "data" / "_tables.csv").is_file() and not (mod / "data" / "data.sqlite").exists()

        # 已是目标格式 → 退出码 2
        rc, out = _run_data(["convert", str(mod), "--to", "csv"], capsys)
        assert rc == 2 and "已是 csv" in out

    def test_convert_invalid_source_exit_1(self, tmp_path, capsys):
        mod = _write_csv_module(tmp_path, {"Login": {"fields": ["a"], "rows": [("L1", "", {"a": "1"})]}})
        (mod / "data" / "Login.csv").write_text("DataID,a,b\nL1,2\n", encoding="utf-8")
        rc, out = _run_data(["convert", str(mod), "--to", "sqlite", "--json"], capsys)
        assert rc == 1
        payload = json.loads(out)
        assert payload["error"] == "source_invalid" and payload["diff"]
        assert not (mod / "data" / "data.sqlite").exists()

    def test_convert_missing_module_exit_2(self, tmp_path, capsys):
        rc, out = _run_data(["convert", str(tmp_path / "nope"), "--to", "csv"], capsys)
        assert rc == 2 and "模块不存在" in out

    def test_format_none_and_cli_path(self, tmp_path, capsys):
        mod = tmp_path / "m"
        (mod / "data").mkdir(parents=True)
        rc, out = _run_data(["format", str(mod)], capsys)
        assert rc == 0 and out.strip() == "none"


# ---------------------------------------------------------------- data 子命令（CSV 写入保持 diff 最小）
class TestCsvDataCommands:
    def _mod(self, tmp_path):
        return _write_csv_module(tmp_path, {
            "Login": {"fields": ["username", "password"], "rows": [
                ("L001", "原备注", {"username": "alice", "password": "BLANK"}),
                ("L002", "", {"username": "bob", "password": "BLANK"}),
            ]},
            "Login_verify": {"kind": "verify", "fields": ["msg"], "rows": [
                ("V001", "期望", {"msg": "ok"}),
            ]},
        })

    def test_set_preserves_order_and_untouched_lines(self, tmp_path, capsys):
        mod = self._mod(tmp_path)
        path = mod / "data" / "Login.csv"
        before = path.read_text(encoding="utf-8").splitlines()
        rc, out = _run_data(["set", str(mod), "Login", "L002", "username=carol"], capsys)
        assert rc == 0, out
        assert path.read_text(encoding="utf-8").splitlines() == [before[0], before[1], "L002,,carol,BLANK"]
        rc, out = _run_data(["set", str(mod), "Login", "L001", "--remark", "新备注"], capsys)
        assert rc == 0, out
        assert path.read_text(encoding="utf-8").splitlines()[1] == "L001,新备注,alice,BLANK"

    def test_set_validations(self, tmp_path, capsys):
        mod = self._mod(tmp_path)
        assert _run_data(["set", str(mod), "Login", "L001", "nope=1"], capsys)[0] == 1
        assert _run_data(["set", str(mod), "Login", "L999", "username=x"], capsys)[0] == 1
        assert _run_data(["set", str(mod), "NoTable", "L001", "username=x"], capsys)[0] == 1
        assert _run_data(["set", str(mod), "Login", "L001", "username="], capsys)[0] == 1
        assert _run_data(["set", str(mod), "Login", "L001"], capsys)[0] == 1

    def test_add_row_and_delete_row_preserve_order(self, tmp_path, capsys):
        mod = self._mod(tmp_path)
        path = mod / "data" / "Login.csv"
        rc, out = _run_data(["add-row", str(mod), "Login", "L003", "username=dave", "password=BLANK",
                             "--remark", "含,逗号"], capsys)
        assert rc == 0, out
        lines = path.read_text(encoding="utf-8").splitlines()
        assert lines[-1] == 'L003,"含,逗号",dave,BLANK'
        assert _run_data(["add-row", str(mod), "Login", "L003", "username=x", "password=BLANK"], capsys)[0] == 1
        assert _run_data(["add-row", str(mod), "Login", "L004", "username=x"], capsys)[0] == 1
        rc, out = _run_data(["delete-row", str(mod), "Login", "L002"], capsys)
        assert rc == 0, out
        assert [l.split(",")[0] for l in path.read_text(encoding="utf-8").splitlines()[1:]] == ["L001", "L003"]

    def test_add_field_and_list_schema_show_query_dump(self, tmp_path, capsys):
        mod = self._mod(tmp_path)
        rc, out = _run_data(["add-field", str(mod), "Login", "email", "--default", "NONE"], capsys)
        assert rc == 0 and "回填 2 行" in out
        lines = (mod / "data" / "Login.csv").read_text(encoding="utf-8").splitlines()
        assert lines[0] == "DataID,_remark,username,password,email" and lines[1].endswith(",NONE")

        rc, out = _run_data(["list", str(mod)], capsys)
        assert rc == 0 and "Login  (2 行)" in out
        rc, out = _run_data(["schema", str(mod), "Login"], capsys)
        assert rc == 0 and "email" in out and "username" in out
        rc, out = _run_data(["show", str(mod), "Login", "L001"], capsys)
        assert rc == 0 and "alice" in out and "原备注" in out
        rc, out = _run_data(["query", str(mod), "Login"], capsys)
        assert rc == 0 and "L002" in out
        rc, out = _run_data(["dump", str(mod), "--format", "json"], capsys)
        assert rc == 0
        dumped = json.loads(out)
        assert dumped["Login"]["L001"]["username"] == "alice"

    def test_create_driver_and_validate_csv(self, tmp_path, capsys):
        mod = self._mod(tmp_path)
        (mod / "case").mkdir()
        (mod / "case" / "flow.xml").write_text(
            '<?xml version="1.0"?><cases><case id="C1" title="t" execute="是"><test_case>'
            '<test_step action="type" model="Login" data="L001"/></test_case></case></cases>', encoding="utf-8")
        (mod / "model").mkdir()
        (mod / "model" / "model.xml").write_text(
            '<?xml version="1.0"?><models><model name="Login" type="ui">'
            '<element name="username" type="web"><location type="id">u</location></element>'
            '<element name="password" type="web"><location type="id">p</location></element></model></models>',
            encoding="utf-8")
        rc, out = _run_data(["create-driver", str(mod), "M", "--case", "flow.xml::C1", "--remark", "矩阵；计划 p",
                             "--columns", "Login.L001"], capsys)
        assert rc == 0, out
        assert (mod / "data" / "M.csv").read_text(encoding="utf-8") == "DataID,_remark,Login.L001\n"
        assert "M,driver,flow.xml::C1,standard,矩阵；计划 p" in (mod / "data" / "_tables.csv").read_text(encoding="utf-8")
        rc, out = _run_data(["create-driver", str(mod), "M", "--case", "flow.xml::C1", "--remark", "r",
                             "--columns", "Login.L001"], capsys)
        assert rc == 1 and "已存在" in out
        # 空驱动表 0 行不符合"至少需要 1 个实例"→ validate 应报错
        rc, out = _run_data(["validate", str(mod)], capsys)
        assert rc == 1 and "没有任何行" in out
        rc, out = _run_data(["show", str(mod), "M", "a"], capsys)
        assert rc == 1  # 空驱动表没有行
        rc, out = _run_data(["add-row", str(mod), "M", "a", "Login.L001=L002", "--remark", "普通"], capsys)
        assert rc == 0, out
        rc, out = _run_data(["validate", str(mod)], capsys)
        assert rc == 0, out
        rc, out = _run_data(["show", str(mod), "M", "a"], capsys)
        assert rc == 0 and "Login.L001: L002" in out and "普通" in out
        rc, out = _run_data(["schema", str(mod), "M"], capsys)
        assert rc == 0 and "Login.L001" in out and "driver" in out

    def test_sqlite_and_csv_same_command_results(self, tmp_path, capsys):
        tables = self._mod(tmp_path / "csv")
        _write_sqlite_module(tmp_path / "sq", {
            "Login": {"fields": ["username", "password"], "rows": [
                ("L001", "原备注", {"username": "alice", "password": "BLANK"}),
                ("L002", "", {"username": "bob", "password": "BLANK"}),
            ]},
        })
        outs = []
        for m in (tables, tmp_path / "sq"):
            rc, out = _run_data(["show", str(m), "Login", "L002"], capsys)
            outs.append((rc, out.replace(str(m.resolve()), "MOD")))
        assert outs[0] == outs[1]


# ---------------------------------------------------------------- 其他读取点支持 CSV
class TestOtherReadersUseCsv:
    def test_compliance_checks_csv_missing_field(self, tmp_path):
        from core.compliance_check import run_compliance_checks
        mod = _write_csv_module(tmp_path, {
            "LoginAPI_verify": {"kind": "verify", "fields": ["token", "extra"], "rows": [
                ("V001", "", {"token": "${Return[-1].token}", "extra": "x"}),
            ]},
        })
        (mod / "data" / "LoginAPI_verify.csv").write_text("DataID,token\nV001,${Return[-1].token}\n",
                                                          encoding="utf-8")
        (mod / "model").mkdir(exist_ok=True)
        (mod / "model" / "model.xml").write_text(
            '<?xml version="1.0"?><models><model name="LoginAPI" type="interface"/></models>', encoding="utf-8")
        report = run_compliance_checks(module_dir=str(mod))
        failures = {c["check_name"]: c["reason"] for c in report.failed_checks}
        # CSV 表头缺 extra 列，fields 由表头决定，故行与 schema 一致；仅检查 return 自引用
        assert "data_schema_consistency" not in failures
        assert "return_ref_self_check" in failures

    def test_compliance_csv_schema_inconsistent(self, tmp_path):
        from core.compliance_check import run_compliance_checks
        mod = _write_csv_module(tmp_path, {
            "Login": {"fields": ["username", "password"], "rows": [("L1", "", {"username": "a", "password": "b"})]},
        })
        # _tables.csv 登记有 Login，而 Login.csv 的字段是另外一套；schema 由表头定义所以一致
        (mod / "data" / "Login.csv").write_text("DataID,username\nL1,a\n", encoding="utf-8")
        report = run_compliance_checks(module_dir=str(mod))
        failures = {c["check_name"]: c["reason"] for c in report.failed_checks}
        assert "data_schema_consistency" not in failures

    def test_secret_store_iter_csv(self, tmp_path, monkeypatch):
        from core import secret_store as ss
        from core.csv_data_source import write_csv_rows
        mod = _write_csv_module(tmp_path, {
            "Login": {"fields": ["user", "password"], "rows": [
                ("L1", "", {"user": "a", "password": "ENC:v1:abc"}),
            ]},
        })
        items = dict(ss.iter_module_secrets(mod))
        assert "ENC:v1:abc" in items.values()
        assert any("Login" in where and "password" in where for where in items)

    def test_business_debug_session_with_csv(self, tmp_path):
        from business_debug import BusinessDebugSession
        from core.business_model import BusinessModelParser
        mod = _write_csv_module(tmp_path / "m", {
            "demo_flow": {"fields": ["value"], "rows": [("D1", "", {"value": "v"})]},
            "demo_flow_verify": {"kind": "verify", "fields": ["expected_path"], "rows": [("V1", "", {"expected_path": "a>b"})]},
        })
        model = BusinessModelParser().parse_file(_business_xml(mod))["demo_flow"]
        session = BusinessDebugSession(mod, model)
        try:
            assert session.data_manager.tables["demo_flow"]["D1"]["value"] == "v"
            assert session.data_source is session.data_manager.data_source
        finally:
            session.close()

    def test_business_debug_session_mixed_raises(self, tmp_path):
        from business_debug import BusinessDebugError, BusinessDebugSession
        from core.business_model import BusinessModelParser
        mod = _write_csv_module(tmp_path / "m", {
            "demo_flow": {"fields": ["value"], "rows": [("D1", "", {"value": "v"})]},
        })
        (mod / "data" / "data.sqlite").write_bytes(b"")
        model = BusinessModelParser().parse_file(_business_xml(mod))["demo_flow"]
        with pytest.raises(BusinessDebugError, match="data_format_mixed"):
            BusinessDebugSession(mod, model)

    def test_data_driven_load_catalog_csv(self, tmp_path):
        from core import data_driven as dd
        mod = _write_csv_module(tmp_path, {
            "Login": {"fields": ["u"], "rows": [("L1", "备注一", {"u": "a"}), ("L2", "", {"u": "b"})]},
            "M": {"kind": "driver", "model": "flow.xml::C1", "remark": "r", "fields": ["Login.L1"], "rows": [
                ("x", "实例x", {"Login.L1": "L2"})]},
        })
        catalog = dd.load_catalog(mod)
        assert catalog.kinds == {"Login": "data", "M": "driver"}
        assert catalog.row_remarks[("Login", "L1")] == "备注一"
        assert [r.data_id for r in catalog.driver("M").rows] == ["x"]
        assert catalog.driver("M").rows[0].cells == {"Login.L1": "L2"}
        assert catalog.driver("M").rows[0].remark == "实例x"

    def test_load_context_csv(self, tmp_path):
        from rodski.load.context import SharedLoadContext
        mod = _write_csv_module(tmp_path / "m", {
            "Login": {"fields": ["u"], "rows": [("L1", "", {"u": "a"})]},
        })
        ctx = SharedLoadContext.build(mod)
        assert ctx.data_store.tables["Login"]["L1"]["u"] == "a"

    def test_model_lint_reads_csv_tables(self, tmp_path, capsys):
        from rodski.rodski_cli.model import _lint
        mod = _write_csv_module(tmp_path / "m", {
            "Login": {"fields": ["u"], "rows": [("L1", "", {"u": "a"})]},
        })
        (mod / "model").mkdir(exist_ok=True)
        (mod / "model" / "model.xml").write_text(
            '<?xml version="1.0"?><models><model name="Login" type="ui"/></models>', encoding="utf-8")
        assert _lint(str(mod)) == 0

    def test_compiler_hash_tracks_csv_changes(self, tmp_path):
        from rodski.load.context import SharedLoadContext
        from rodski.load.compiler import LoadCompiler
        mod = _write_csv_module(tmp_path / "m", {"Login": {"fields": ["u"], "rows": [("L1", "", {"u": "a"})]}})
        ctx = SharedLoadContext.build(mod)
        compiler = LoadCompiler(ctx, {"plan_id": "p", "cases": [], "load_profile": {}}, tmp_path / "perf")
        h1 = compiler._compute_hash(None, None, None, mod / "data")
        h2 = compiler._compute_hash(None, None, None, mod / "data")
        assert h1 == h2
        (mod / "data" / "Login.csv").write_text("DataID,u\nL1,b\n", encoding="utf-8")
        h3 = compiler._compute_hash(None, None, None, mod / "data")
        assert h3 != h1


class TestInterfaceDemoConvert:
    """含 _method / _url 字段的接口数据表能转 CSV 并往返一致（Owner 2026-12-17 决定）。"""

    def test_interface_tables_with_underscore_fields_roundtrip(self, tmp_path):
        tables = {
            "LoginAPI": {"kind": "data", "fields": ["_method", "_url", "_header_Authorization", "username"],
                         "rows": [("D001", "", {"_method": "POST", "_url": "/api/login",
                                                "_header_Authorization": "Bearer ${token}", "username": "alice"})]},
            "LoginAPI_verify": {"kind": "verify", "fields": ["status", "token"], "rows": [
                ("V001", "正常", {"status": "200", "token": "abc"})]},
        }
        mod = _write_sqlite_module(tmp_path / "m", tables)
        r1 = convert_module(mod, "csv")
        assert r1["diff"] == [] and r1["written"]
        text = (mod / "data" / "LoginAPI.csv").read_text(encoding="utf-8")
        # 该表没有行备注时省略 _remark 列（C-1：可选）
        assert text.splitlines()[0] == "DataID,_method,_url,_header_Authorization,username"
        text_verify = (mod / "data" / "LoginAPI_verify.csv").read_text(encoding="utf-8")
        assert text_verify.splitlines()[0] == "DataID,_remark,status,token"
        # validate 通过且无 empty_cell 警告
        import argparse
        from rodski.rodski_cli import data as data_cli
        parser = argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="command")
        data_cli.setup_parser(sub)
        args = parser.parse_args(["data", "validate", str(mod)])
        assert data_cli.handle(args) == 0
        r2 = convert_module(mod, "sqlite")
        assert r2["diff"] == [] and not list((mod / "data").glob("*.csv"))
        # 再转回 csv 验证不丢值
        r3 = convert_module(mod, "csv")
        assert r3["diff"] == []
        src = CsvDataSource(str(mod / "data"))
        assert src.load_tables()["LoginAPI"]["D001"]["_header_Authorization"] == "Bearer ${token}"
        assert src.load_tables()["LoginAPI_verify"]["V001"]["status"] == "200"

    def test_interface_csv_module_set_and_add_row(self, tmp_path, capsys):
        mod = _write_csv_module(tmp_path, {
            "LoginAPI": {"fields": ["_method", "_url", "username"], "rows": [
                ("D001", "", {"_method": "POST", "_url": "/api/login", "username": "alice"})]},
        })
        rc, out = _run_data(["set", str(mod), "LoginAPI", "D001", "_url=/api/v2/login"], capsys)
        assert rc == 0, out
        rc, out = _run_data(["add-row", str(mod), "LoginAPI", "D002",
                             "_method=GET", "_url=/api/me", "username=bob", "--remark", "查询"], capsys)
        assert rc == 0, out
        lines = (mod / "data" / "LoginAPI.csv").read_text(encoding="utf-8").splitlines()
        assert lines[0] == "DataID,_remark,_method,_url,username"
        assert lines[1] == "D001,,POST,/api/v2/login,alice"
        assert lines[2] == "D002,查询,GET,/api/me,bob"
        rc, out = _run_data(["add-field", str(mod), "LoginAPI", "_header_X"], capsys)
        assert rc == 0, out
        lines = (mod / "data" / "LoginAPI.csv").read_text(encoding="utf-8").splitlines()
        assert lines[0].endswith(",_header_X") and lines[1].endswith(",BLANK")


def _business_xml(mod: Path) -> Path:
    (mod / "business").mkdir(exist_ok=True)
    path = mod / "business" / "business.xml"
    path.write_text('''<?xml version="1.0" encoding="UTF-8"?>
<business_models version="0.1">
  <business_model id="demo_flow" name="Demo" version="1">
    <nodes><node id="a"/><node id="b"/></nodes>
    <edges><edge from="a" to="b"/></edges>
    <flows><flow id="F1" type="basic" path="a&gt;b"/></flows>
  </business_model>
</business_models>
''', encoding="utf-8")
    return path


class TestCsvPlanFlow:
    def _module(self, tmp_path):
        mod = _write_csv_module(tmp_path / "m", {
            "Login": {"fields": ["username", "password"], "rows": [
                ("L001", "", {"username": "alice", "password": "pw"}),
                ("L002", "", {"username": "bob", "password": "BLANK"}),
                ("L003", "", {"username": "carol", "password": "BLANK"}),
            ]},
            "Login_verify": {"kind": "verify", "fields": ["msg"], "rows": [("V001", "", {"msg": "ok"})]},
            "LoginMatrix": {"kind": "driver", "model": "flow.xml::LOGIN", "remark": "登录矩阵；计划 p",
                            "fields": ["Login.L001"], "rows": [("admin", "管理员", {"Login.L001": "L002"}),
                                                                 ("base", "", {"Login.L001": "BLANK"})]},
        })
        (mod / "case").mkdir()
        (mod / "case" / "flow.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?><cases><case execute="是" id="LOGIN" title="登录">'
            '<test_case><test_step action="type" model="Login" data="L001"/></test_case></case></cases>',
            encoding="utf-8")
        (mod / "model").mkdir()
        (mod / "model" / "model.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?><models><model name="Login" type="ui">'
            '<element name="username" type="web"><location type="id">u</location></element>'
            '<element name="password" type="web"><location type="id">p</location></element></model></models>',
            encoding="utf-8")
        (mod / "plan").mkdir()
        (mod / "plan" / "p.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?><test_plan id="p" kind="suite">'
            '<case file="flow.xml" id="LOGIN" data_driven="LoginMatrix"/></test_plan>', encoding="utf-8")
        (mod / "data" / "globalvalue.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?><globalvalue><group name="DefaultValue">'
            '<var name="WaitTime" value="0"/></group></globalvalue>', encoding="utf-8")
        (mod / "fun").mkdir()
        (mod / "result").mkdir()
        return mod

    def test_precheck_and_dry_run_on_csv_module(self, tmp_path, capsys):
        mod = self._module(tmp_path)
        from core import data_driven as dd
        from core.case_parser import CaseParser
        from core.plan_parser import PlanParser
        plan = PlanParser(str(mod / "plan" / "p.xml")).parse_plan()
        cases = CaseParser(str(mod / "case")).parse_cases()
        assert dd.precheck_plan(plan, cases, mod) == []
        # 不混用的 CSV 模块可以走完整 dry-run 流程（数据驱动实例按文件行顺序展开）
        import argparse
        from rodski.rodski_cli import run as run_cli
        parser = argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="command")
        run_cli.setup_parser(sub)
        args = parser.parse_args(["run", "@p", "--dry-run"])
        args.plan_id = "p"
        # 直接调用 _handle_dry_run 避免依赖 cwd
        code = run_cli._handle_dry_run(mod / "case", mod / "model" / "model.xml", False,
                                       plan_path=mod / "plan" / "p.xml", module_dir=mod)
        out = capsys.readouterr().out
        assert code == 0, out
        assert "LOGIN[admin]" in out and "LOGIN[base]" in out
        # 驱动表行顺序 = 文件行顺序：admin 在 base 前
        assert out.index("LOGIN[admin]") < out.index("LOGIN[base]")

    def test_mixed_module_plan_precheck_reports_mixed(self, tmp_path):
        mod = self._module(tmp_path)
        (mod / "data" / "data.sqlite").write_bytes(b"")
        from core import data_driven as dd
        from core.case_parser import CaseParser
        from core.plan_parser import PlanParser
        plan = PlanParser(str(mod / "plan" / "p.xml")).parse_plan()
        cases = CaseParser(str(mod / "case")).parse_cases()
        with pytest.raises(dd.DataDrivenError) as ei:
            dd.precheck_plan(plan, cases, mod)
        assert "data_format_mixed" in str(ei.value)


class TestLegacyRowModeRoundtrip:
    def test_legacy_row_mode_preserved(self, tmp_path):
        """旧库历史 row_mode 值（如 single，不在新 DDL 的 CHECK 内）转换往返无损。"""
        mod = tmp_path / "m"
        (mod / "data").mkdir(parents=True)
        conn = sqlite3.connect(str(mod / "data" / "data.sqlite"))
        conn.executescript("""
            CREATE TABLE rs_datatable (table_name TEXT PRIMARY KEY, model_name TEXT NOT NULL,
                table_kind TEXT NOT NULL, row_mode TEXT NOT NULL, remark TEXT DEFAULT '', updated_at TEXT DEFAULT '');
            CREATE TABLE rs_datatable_field (table_name TEXT NOT NULL, field_name TEXT NOT NULL,
                field_order INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (table_name, field_name));
            CREATE TABLE rs_row (table_name TEXT NOT NULL, data_id TEXT NOT NULL,
                remark TEXT DEFAULT '', PRIMARY KEY (table_name, data_id));
            CREATE TABLE rs_field (table_name TEXT NOT NULL, data_id TEXT NOT NULL,
                field_name TEXT NOT NULL, field_value TEXT NOT NULL,
                PRIMARY KEY (table_name, data_id, field_name));
        """)
        conn.execute("INSERT INTO rs_datatable VALUES ('Legacy','Legacy','data','single','','')")
        conn.execute("INSERT INTO rs_datatable_field VALUES ('Legacy','a',0)")
        conn.execute("INSERT INTO rs_row VALUES ('Legacy','L1','')")
        conn.execute("INSERT INTO rs_field VALUES ('Legacy','L1','a','1')")
        conn.commit(); conn.close()
        r1 = convert_module(mod, "csv")
        assert r1["written"] and "Legacy,data,Legacy,single," in (mod / "data" / "_tables.csv").read_text(encoding="utf-8")
        r2 = convert_module(mod, "sqlite")
        assert r2["diff"] == []
        conn = sqlite3.connect(str(mod / "data" / "data.sqlite"))
        assert conn.execute("SELECT row_mode FROM rs_datatable WHERE table_name='Legacy'").fetchone()[0] == "single"
        conn.close()
