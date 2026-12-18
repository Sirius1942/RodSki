"""init 子命令 — 创建 RodSki 测试模块骨架"""
import sys
import sqlite3
import warnings
from pathlib import Path

try:
    from ..core.sqlite_schema import SQLITE_DDL
except ImportError:
    from rodski.core.sqlite_schema import SQLITE_DDL


_MODEL_XML = '<?xml version="1.0" encoding="UTF-8"?>\n<models>\n</models>\n'
_GLOBALVALUE_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<globalvalue>\n'
    '  <group name="DefaultValue">\n'
    '    <!-- 自动等待（毫秒）：type 每个字段 / verify / get 等查找测试对象的步骤最多等这么久，\n'
    '         每 1 秒探测一次，元素出现即继续。不写本行默认 10000；填 0 关闭自动等待 -->\n'
    '    <var name="AutoWait" value="10000"/>\n'
    '    <!-- 步骤固定等待，单位毫秒（v11.6.0），只用于演示或录屏 -->\n'
    '    <var name="WaitTime" value="0"/>\n'
    '  </group>\n'
    '</globalvalue>\n'
)


def setup_parser(subparsers):
    p = subparsers.add_parser("init", help="创建 RodSki 测试模块骨架")
    p.add_argument("target", help="目标目录路径")
    p.add_argument("--data-format", choices=["csv", "sqlite"], default="csv",
                   help="数据表格式（默认 csv，生成 data/_tables.csv；sqlite 为旧格式 data/data.sqlite）")
    p.add_argument("--no-sqlite", action="store_true", help="不创建数据表文件（已废弃）")
    p.add_argument("--force", action="store_true", help="覆盖已有模板文件")


def _write(path: Path, content: str, force: bool) -> bool:
    if path.exists() and not force:
        print(f"  跳过 (已存在): {path}")
        return False
    path.write_text(content, encoding="utf-8")
    print(f"  创建: {path}")
    return True


def handle(args):
    target = Path(args.target).expanduser().resolve()
    data_format = getattr(args, "data_format", "csv") or "csv"

    if args.no_sqlite:
        print("警告: --no-sqlite 已废弃，v11.16+ 默认生成 CSV 数据表（data/_tables.csv，不再是 data.sqlite），"
              "旧格式用 --data-format sqlite", file=sys.stderr)

    dirs = ["case", "model", "fun", "data", "plan", "result"]
    for d in dirs:
        (target / d).mkdir(parents=True, exist_ok=True)
        print(f"  目录: {target / d}")

    _write(target / "model" / "model.xml", _MODEL_XML, args.force)
    _write(target / "data" / "globalvalue.xml", _GLOBALVALUE_XML, args.force)

    if not args.no_sqlite:
        if data_format == "sqlite":
            db_path = target / "data" / "data.sqlite"
            if db_path.exists() and not args.force:
                print(f"  跳过 (已存在): {db_path}")
            else:
                conn = sqlite3.connect(str(db_path))
                conn.executescript(SQLITE_DDL)
                conn.close()
                print(f"  创建: {db_path}")
        else:
            tables_path = target / "data" / "_tables.csv"
            if tables_path.exists() and not args.force:
                print(f"  跳过 (已存在): {tables_path}")
            else:
                try:
                    from ..core.csv_data_source import TABLES_HEADER, write_csv_rows
                except ImportError:
                    from rodski.core.csv_data_source import TABLES_HEADER, write_csv_rows
                write_csv_rows(tables_path, [list(TABLES_HEADER)])
                print(f"  创建: {tables_path}")

    print(f"\n初始化完成: {target}")
    return 0
