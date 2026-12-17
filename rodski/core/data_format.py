"""数据格式识别与公共数据源（SSPEC-019 C-1）

一个模块 `data/` 目录的数据格式只有三种单一状态和一种错误状态：
- `csv`：有 `_tables.csv`，没有 `data.sqlite`
- `sqlite`：有 `data.sqlite`，没有 `_tables.csv`
- `none`：两者都没有
- `mixed`：两者同时存在 → 报 `data_format_mixed`，不按优先级猜

同一项目里不同模块可以用不同格式。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from .exceptions import DataFormatMixedError, DataParseError
except ImportError:  # pragma: no cover
    from core.exceptions import DataFormatMixedError, DataParseError  # type: ignore

TABLES_CSV = "_tables.csv"
SQLITE_FILE = "data.sqlite"
DATA_FORMATS = ("csv", "sqlite", "none", "mixed")


def data_dir_of(module_dir: Path) -> Path:
    return Path(module_dir) / "data"


def detect_data_format(module_dir: Path) -> str:
    """返回 `csv` / `sqlite` / `none` / `mixed`（看 `<module>/data/`）。"""
    data_dir = data_dir_of(module_dir)
    has_csv = (data_dir / TABLES_CSV).is_file()
    has_sqlite = (data_dir / SQLITE_FILE).is_file()
    if has_csv and has_sqlite:
        return "mixed"
    if has_csv:
        return "csv"
    if has_sqlite:
        return "sqlite"
    return "none"


def ensure_not_mixed(module_dir: Path) -> None:
    """混用时报 `DataFormatMixedError`（错误码 data_format_mixed）。"""
    module_dir = Path(module_dir)
    if detect_data_format(module_dir) == "mixed":
        raise DataFormatMixedError(module_dir)


def make_data_source(module_dir: Path):
    """按目录格式创建数据源（CSV → CsvDataSource，sqlite → SQLiteDataSource）；都没有返回 None。

    混用时抛 `DataFormatMixedError`。
    """
    module_dir = Path(module_dir)
    fmt = detect_data_format(module_dir)
    if fmt == "mixed":
        raise DataFormatMixedError(module_dir)
    if fmt == "csv":
        try:
            from .csv_data_source import CsvDataSource
        except ImportError:  # pragma: no cover
            from rodski.core.csv_data_source import CsvDataSource  # type: ignore
        return CsvDataSource(str(data_dir_of(module_dir)))
    if fmt == "sqlite":
        try:
            from .sqlite_data_source import SQLiteDataSource
        except ImportError:  # pragma: no cover
            from rodski.core.sqlite_data_source import SQLiteDataSource  # type: ignore
        return SQLiteDataSource(str(data_dir_of(module_dir) / SQLITE_FILE))
    return None


def data_fingerprint(module_dir: Path) -> Tuple[str, str]:
    """用于缓存 hash / mtime 检查的 (格式, 指纹)：csv 用文件清单+大小+mtime，sqlite 用 mtime。"""
    module_dir = Path(module_dir)
    data_dir = data_dir_of(module_dir)
    fmt = detect_data_format(module_dir)
    if fmt == "none":
        return "none", ""
    if fmt == "sqlite":
        path = data_dir / SQLITE_FILE
        try:
            return "sqlite", str(path.stat().st_mtime_ns)
        except OSError:
            return "sqlite", ""
    if fmt == "csv":
        parts: List[str] = []
        for path in sorted(data_dir.glob("*.csv")):
            try:
                st = path.stat()
                parts.append(f"{path.name}:{st.st_size}:{st.st_mtime_ns}")
            except OSError:
                parts.append(path.name)
        return "csv", "|".join(parts)
    # mixed：调用方可能还没拦，指纹按两者合并（实际使用前 ensure_not_mixed）
    parts = []
    for path in sorted(data_dir.iterdir()) if data_dir.is_dir() else []:
        if path.suffix in (".csv", ".sqlite") and path.is_file():
            try:
                st = path.stat()
                parts.append(f"{path.name}:{st.st_size}:{st.st_mtime_ns}")
            except OSError:
                parts.append(path.name)
    return "mixed", "|".join(parts)


def data_dir_mtime_floor(module_dir: Path) -> float:
    """数据目录整体最新 mtime（用于缓存失效）。"""
    data_dir = data_dir_of(module_dir)
    if not data_dir.is_dir():
        return 0.0
    latest = 0.0
    for path in data_dir.iterdir():
        if path.suffix in (".csv", ".sqlite") and path.is_file():
            try:
                latest = max(latest, path.stat().st_mtime)
            except OSError:
                pass
    return latest
