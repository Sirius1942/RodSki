"""数据 schema 校验器 — SQLite schema 完整性与行字段一致性校验

v11.15.0（GitLab rodski#3）：一次列出所有不一致的表 / 行（最多 20 处），每处写明数据表名
（= 模型名）、DataID、缺少 / 多出的列名和修复建议；结构化明细放在异常 ``details["problems"]``。
"""
from typing import Any, Dict, List

from .exceptions import DataParseError

MAX_PROBLEMS = 20

HINT_MISSING_SCHEMA = "用 `rodski data import <模块>` 重新导入数据，或在用例中心给该表补上列定义"
HINT_MISSING_COLUMN = "在这一行把缺少的列显式填上 BLANK / NULL / NONE（该步不需要操作也不能省略）"
HINT_EXTRA_COLUMN = "把多出的列加到该表的列定义里（同名模型也要有对应元素），或从这一行删掉"


def describe_problem(problem: Dict[str, Any]) -> str:
    """一处不一致的中文描述（保留 ``missing=[...]`` / ``extra=[...]`` 原文，兼容按此检索的调用方）。"""
    table = problem["table"]
    if problem.get("kind") == "missing_schema":
        return (f"SQLite 逻辑表 '{table}' 缺少 schema 定义 (rs_datatable_field 中无对应记录)。"
                f"修复建议: {HINT_MISSING_SCHEMA}")
    missing = problem.get("missing") or []
    extra = problem.get("extra") or []
    raw = []
    if missing:
        raw.append(f"missing={missing}")
    if extra:
        raw.append(f"extra={extra}")
    parts, hints = [], []
    if missing:
        parts.append(f"缺少列 {', '.join(missing)}")
        hints.append(HINT_MISSING_COLUMN)
    if extra:
        parts.append(f"多出列 {', '.join(extra)}")
        hints.append(HINT_EXTRA_COLUMN)
    return (f"{table}.{problem['data_id']}: {', '.join(raw)}。"
            f"数据表 {table}（对应模型 {table}）的数据行 {problem['data_id']} {'，'.join(parts)}。"
            f"缺字段必须显式填 BLANK/NULL/NONE，不能省略。修复建议: {'；'.join(hints)}")


class DataSchemaValidator:
    @staticmethod
    def collect_problems(
        tables: Dict[str, Dict[str, Dict[str, Any]]],
        schemas: Dict[str, List[str]],
    ) -> List[Dict[str, Any]]:
        """全部不一致项（不在第一处就停）。"""
        problems: List[Dict[str, Any]] = []
        for table_name, rows in tables.items():
            if table_name not in schemas:
                problems.append({"kind": "missing_schema", "table": table_name, "model": table_name})
                continue
            expected = set(schemas[table_name])
            for data_id, row_data in rows.items():
                actual = set(row_data.keys())
                missing = sorted(expected - actual)
                extra = sorted(actual - expected)
                if missing or extra:
                    problems.append({"kind": "row_fields", "table": table_name, "model": table_name,
                                     "data_id": data_id, "missing": missing, "extra": extra})
        return problems

    @staticmethod
    def check_sqlite_schema(
        tables: Dict[str, Dict[str, Dict[str, Any]]],
        schemas: Dict[str, List[str]],
        label: str = "data.sqlite",
    ) -> None:
        problems = DataSchemaValidator.collect_problems(tables, schemas)
        if not problems:
            return
        shown = problems[:MAX_PROBLEMS]
        lines = [describe_problem(p) for p in shown]
        if len(problems) == 1:
            message = lines[0]
        else:
            more = f"（只列前 {MAX_PROBLEMS} 处）" if len(problems) > MAX_PROBLEMS else ""
            message = (f"{label} 有 {len(problems)} 处表 / 行字段不一致{more}:\n"
                       + "\n".join(f"  - {line}" for line in lines))
        raise DataParseError(message, details={"problems": shown, "total": len(problems)})
