"""init CLI 单元测试 — v6.0.0"""
import sqlite3
import pytest
from pathlib import Path
from argparse import Namespace
from rodski_cli.init import handle


class TestInitBasic:
    def test_creates_dirs(self, tmp_path):
        target = tmp_path / "mymod"
        handle(Namespace(target=str(target), no_sqlite=True, force=False))
        for d in ["case", "model", "fun", "data", "result"]:
            assert (target / d).is_dir()

    def test_creates_template_files(self, tmp_path):
        target = tmp_path / "mymod"
        handle(Namespace(target=str(target), no_sqlite=True, force=False))
        assert (target / "model" / "model.xml").exists()
        assert (target / "data" / "globalvalue.xml").exists()
        assert not (target / "data" / "data.xml").exists()

    def test_template_auto_wait_10000(self, tmp_path):
        """v11.10.0（REQ-015 Q2）：模板显式写 AutoWait=10000，并说明不写时的默认值与 0 = 关闭"""
        from core.auto_wait import DEFAULT_AUTO_WAIT_MS, resolve_auto_wait_ms
        from core.global_value_parser import GlobalValueParser
        target = tmp_path / "mymod"
        handle(Namespace(target=str(target), no_sqlite=True, force=False))
        text = (target / "data" / "globalvalue.xml").read_text(encoding="utf-8")
        assert '<var name="AutoWait" value="10000"/>' in text
        assert "不写本行默认 10000" in text and "填 0 关闭自动等待" in text
        gv = GlobalValueParser(str(target / "data" / "globalvalue.xml")).parse()
        assert resolve_auto_wait_ms(gv) == DEFAULT_AUTO_WAIT_MS

    def test_no_sqlite_flag_skips_db(self, tmp_path):
        target = tmp_path / "mymod"
        handle(Namespace(target=str(target), no_sqlite=True, force=False))
        assert not (target / "data" / "data.sqlite").exists()


class TestInitDefaultCsv:
    def test_default_creates_csv_tables(self, tmp_path):
        target = tmp_path / "mymod"
        handle(Namespace(target=str(target), no_sqlite=False, force=False))
        assert (target / "data" / "_tables.csv").is_file()
        assert not (target / "data" / "data.sqlite").exists()
        assert (target / "data" / "_tables.csv").read_text(encoding="utf-8") == \
            "table_name,table_kind,model_name,row_mode,remark\n"

    def test_csv_usable_by_data_manager(self, tmp_path):
        from core.data_table_parser import DataTableParser
        target = tmp_path / "mymod"
        handle(Namespace(target=str(target), no_sqlite=False, force=False))
        tables = DataTableParser(str(target / "data")).parse_all_tables()
        assert isinstance(tables, dict) and tables == {}


class TestInitSQLite:
    def test_data_format_sqlite_creates_sqlite(self, tmp_path):
        target = tmp_path / "mymod"
        handle(Namespace(target=str(target), no_sqlite=False, force=False, data_format="sqlite"))
        assert (target / "data" / "data.sqlite").exists()
        assert not (target / "data" / "_tables.csv").exists()

    def test_sqlite_has_meta_tables(self, tmp_path):
        target = tmp_path / "mymod"
        handle(Namespace(target=str(target), no_sqlite=False, force=False, data_format="sqlite"))
        db = target / "data" / "data.sqlite"
        conn = sqlite3.connect(str(db))
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        conn.close()
        assert {"rs_datatable", "rs_datatable_field", "rs_row", "rs_field"} <= tables

    def test_sqlite_usable_by_data_manager(self, tmp_path):
        from core.data_table_parser import DataTableParser
        target = tmp_path / "mymod"
        handle(Namespace(target=str(target), no_sqlite=False, force=False, data_format="sqlite"))
        tables = DataTableParser(str(target / "data")).parse_all_tables()
        assert isinstance(tables, dict)


class TestInitForce:
    def test_skip_existing_without_force(self, tmp_path):
        target = tmp_path / "mymod"
        handle(Namespace(target=str(target), no_sqlite=False, force=False))
        tables = target / "data" / "_tables.csv"
        mtime1 = tables.stat().st_mtime
        handle(Namespace(target=str(target), no_sqlite=False, force=False))
        assert tables.stat().st_mtime == mtime1

    def test_force_overwrites(self, tmp_path):
        target = tmp_path / "mymod"
        handle(Namespace(target=str(target), no_sqlite=False, force=False))
        (target / "data" / "_tables.csv").write_text("changed", encoding="utf-8")
        handle(Namespace(target=str(target), no_sqlite=False, force=True))
        assert (target / "data" / "_tables.csv").read_text(encoding="utf-8").startswith("table_name,table_kind")

    def test_force_overwrites_sqlite(self, tmp_path):
        target = tmp_path / "mymod"
        handle(Namespace(target=str(target), no_sqlite=False, force=False, data_format="sqlite"))
        handle(Namespace(target=str(target), no_sqlite=False, force=True, data_format="sqlite"))
        assert (target / "data" / "data.sqlite").exists()
