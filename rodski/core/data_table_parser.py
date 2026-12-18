"""数据表解析器 — 数据表 facade（v11.16.0 / SSPEC-019 C-1：CSV 与 SQLite 两种格式）

规则：
- 一个模块 `data/` 目录只允许一种格式：`_tables.csv`（CSV）或 `data.sqlite`（SQLite）
- 两种同时存在 → 报 `data_format_mixed`（不按优先级猜）；同一项目不同模块可各用各的格式
- data.xml / data_verify.xml 已废弃；存在时运行时报错，请先执行 `rodski data import`
- 逻辑表必须有显式 schema，且所有行字段集合完全一致（CSV 与 SQLite 同样校验）
- globalvalue.xml 由 GlobalValueParser 独立处理，不进入本解析器
"""
from pathlib import Path
from typing import Dict, Any, Optional

from .data_schema_validator import DataSchemaValidator
from .exceptions import DataFormatMixedError, DataParseError


class DataTableParser:
    def __init__(self, data_dir: str):
        self.data_dir = Path(data_dir)
        self.sqlite_file = self.data_dir / "data.sqlite"
        self.tables_file = self.data_dir / "_tables.csv"
        self.tables: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self._sqlite_source = None
        self._csv_source = None
        self.data_source = None   # 当前格式的数据源（SQLiteDataSource 或 CsvDataSource）
        self.data_format = "none"
        # v11.9.0：数据驱动表名（不加载、不能被 type/send/verify/DB 当作数据表读取）
        self.driver_tables: set = set()

    def parse_all_tables(self) -> Dict[str, Dict[str, Dict[str, Any]]]:
        self.tables = {}

        for legacy in ("data.xml", "data_verify.xml"):
            if (self.data_dir / legacy).exists():
                raise DataParseError(
                    f"[v6.0.0] 检测到已废弃的 XML 数据文件: {legacy}。"
                    f"请先执行 `rodski data import <module>` 迁移至 data.sqlite（或 CSV），然后删除该文件。"
                )

        has_csv = self.tables_file.is_file()
        has_sqlite = self.sqlite_file.is_file()
        if has_csv and has_sqlite:
            # 抛 DataFormatMixedError（错误码 data_format_mixed）
            module_dir = self.data_dir.parent if self.data_dir.name == "data" else self.data_dir
            raise DataFormatMixedError(module_dir)

        if has_csv:
            try:
                from .csv_data_source import CsvDataSource
            except ImportError:
                from rodski.core.csv_data_source import CsvDataSource
            self._csv_source = CsvDataSource(str(self.data_dir))
            self.data_source = self._csv_source
            csv_tables = self._csv_source.load_tables()
            DataSchemaValidator.check_sqlite_schema(csv_tables, self._csv_source.get_schema(), label="CSV 数据表")
            self.tables.update(csv_tables)
            self.driver_tables = set(self._csv_source.get_driver_table_names())
            self.data_format = "csv"

        elif has_sqlite:
            try:
                from .sqlite_data_source import SQLiteDataSource
            except ImportError:
                from rodski.core.sqlite_data_source import SQLiteDataSource
            if self._sqlite_source:
                self._sqlite_source.close()
            self._sqlite_source = SQLiteDataSource(str(self.sqlite_file))
            self.data_source = self._sqlite_source
            sqlite_tables = self._sqlite_source.load_tables()
            DataSchemaValidator.check_sqlite_schema(
                sqlite_tables, self._sqlite_source.get_schema()
            )
            self.tables.update(sqlite_tables)
            self.driver_tables = set(self._sqlite_source.get_driver_table_names())
            self.data_format = "sqlite"

        return self.tables

    def merge_table(
        self, table_name: str, rows: Dict[str, Dict[str, Any]]
    ) -> None:
        """合并临时数据表（用于 insert 步骤注入临时资源）"""
        if table_name in self.tables:
            self.tables[table_name].update(rows)
        else:
            self.tables[table_name] = dict(rows)

    def get(self, table_name: str, data_id: Optional[str] = None) -> Any:
        if table_name in self.driver_tables and table_name not in self.tables:
            raise DataParseError(
                f"{table_name} 是数据驱动表（table_kind='driver'），只能由测试计划 <case data_driven> 引用，"
                f"不能作为模型数据表读取（CORE §7.8）"
            )
        if table_name not in self.tables:
            return None
        if data_id is None:
            return self.tables[table_name]
        return self.tables[table_name].get(data_id)

    def get_data(self, table_name: str, data_id: str) -> Dict[str, Any]:
        return self.get(table_name, data_id) or {}

    def close(self) -> None:
        self.tables.clear()
        if self._sqlite_source:
            self._sqlite_source.close()
            self._sqlite_source = None
        if self._csv_source:
            self._csv_source.close()
            self._csv_source = None
        self.data_source = None
