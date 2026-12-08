"""RodSki XML 与 XSD Schema 对照校验（公共模块）

用例执行时读取的 case / data / globalvalue / model 等 XML 均应对应
``rodski/schemas/*.xsd``。本模块提供统一校验入口；不符合约束时抛出
:class:`core.exceptions.XmlSchemaValidationError`。

依赖: ``pip install xmlschema``（已写入 requirements.txt）
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

try:
    import xmlschema
    from xmlschema.validators.exceptions import XMLSchemaValidationError as _XsdValidationError
except ImportError:  # pragma: no cover
    xmlschema = None  # type: ignore
    _XsdValidationError = Exception  # type: ignore

from .exceptions import XmlSchemaValidationError, XmlSyntaxError

# 文档类型 -> XSD 文件名（位于 rodski/schemas/）
SCHEMA_FILES: Dict[str, str] = {
    "business": "business.xsd",
    "case": "case.xsd",
    "data": "data.xsd",
    "globalvalue": "globalvalue.xsd",
    "model": "model.xsd",
    "plan": "plan.xsd",
    "result": "result.xsd",
}

_schema_cache: Dict[str, "xmlschema.XMLSchema"] = {}


def schemas_directory() -> Path:
    """返回 ``rodski/schemas`` 目录绝对路径。"""
    return Path(__file__).resolve().parent.parent / "schemas"


def _ensure_xmlschema() -> None:
    if xmlschema is None:
        raise ImportError(
            "缺少依赖 xmlschema，无法进行 XSD 校验。请执行: pip install xmlschema"
        )


def _get_xsd_path(kind: str) -> Path:
    if kind not in SCHEMA_FILES:
        raise ValueError(
            f"不支持的 document_kind: {kind!r}，可选: {', '.join(sorted(SCHEMA_FILES))}"
        )
    path = schemas_directory() / SCHEMA_FILES[kind]
    if not path.is_file():
        raise FileNotFoundError(f"XSD 文件不存在: {path}")
    return path


def _load_schema(kind: str) -> "xmlschema.XMLSchema":
    _ensure_xmlschema()
    if kind not in _schema_cache:
        xsd = _get_xsd_path(kind)
        _schema_cache[kind] = xmlschema.XMLSchema(str(xsd))
    return _schema_cache[kind]


_MAX_ERRORS = 40
_SCHEMA_SNIPPET_LINES = 6

# xmlschema 英文原因 → 中文（v11.15.0，GitLab rodski#2）。匹配不上的保留英文原文。
_REASON_RULES = (
    (re.compile(r"^attribute (\S+)='(.*)': value must be one of \[(.*)\]$", re.S),
     lambda m: (f"{m.group(1)}='{m.group(2)}'",
                f"属性 {m.group(1)} 的值不在允许范围内，可选值: "
                + " / ".join(v.strip().strip("'\"") for v in m.group(3).split(",")))),
    (re.compile(r"^attribute (\S+)='(.*)': (.*)$", re.S),
     lambda m: (f"{m.group(1)}='{m.group(2)}'", f"属性 {m.group(1)} 的值不合法（{m.group(3).strip()}）")),
    (re.compile(r"^'(\S+)' attribute not allowed for element$"),
     lambda m: (m.group(1), f"该元素不允许属性 {m.group(1)}（拼写错误或放错了元素）")),
    (re.compile(r"^missing required attribute '(\S+)'$"),
     lambda m: ("", f"缺少必填属性 {m.group(1)}")),
    (re.compile(r"^The content of element '(\S+)' is not complete\. Tag '(\S+)' expected\.$"),
     lambda m: ("", f"<{m.group(1)}> 内容不完整，缺少子元素 <{m.group(2)}>")),
    (re.compile(r"^Unexpected child with tag '(\S+)' at position (\d+)\.(?: Tag '(\S+)' expected\.)?$"),
     lambda m: (f"<{m.group(1)}>", f"第 {m.group(2)} 个子元素 <{m.group(1)}> 不允许出现在这里"
                + (f"（此处应为 <{m.group(3)}>）" if m.group(3) else ""))),
    (re.compile(r"^character data between child elements not allowed$"),
     lambda m: ("", "子元素之间不允许出现文本")),
)

# 常见错误的修复建议（按 document_kind + 中文原因匹配）
_FIX_HINTS = (
    ("model", re.compile(r"<element> 内容不完整，缺少子元素 <location>"),
     "元素没有定位器：至少写一个 <location type=\"id\">值</location>（type 可选 id / css / xpath / text / vision 等）"),
    ("model", re.compile(r"属性 type 的值不在允许范围内"),
     "<location type> 只能用列出的定位类型；旧的 <element type=\"id\" value=\"...\"> 写法已废弃"),
)


def _translate_reason(reason: str) -> Tuple[str, str]:
    """返回 (非法值, 中文原因)；不认识的原因返回 ("", 英文原文)。"""
    text = (reason or "").strip()
    for pattern, build in _REASON_RULES:
        m = pattern.match(text)
        if m:
            return build(m)
    return "", text


def _instance_line(err) -> Optional[int]:
    line = getattr(err, "sourceline", None)
    if isinstance(line, int):
        return line
    line = getattr(getattr(err, "elem", None), "sourceline", None)
    return line if isinstance(line, int) else None


def _element_label(err) -> str:
    """出错元素的简述：标签 + name/id 属性（便于在模型 / 用例里搜到）。"""
    elem = getattr(err, "elem", None)
    if elem is None or not hasattr(elem, "get"):
        return ""
    tag = elem.tag.split("}")[-1] if isinstance(elem.tag, str) else ""
    attrs = " ".join(f"{k}=\"{elem.get(k)}\"" for k in ("name", "id") if elem.get(k))
    return f"<{tag}{' ' + attrs if attrs else ''}>"


def _to_text(elem) -> str:
    try:
        from lxml import etree as _lx  # noqa: WPS433
        if isinstance(elem, _lx._Element):
            return _lx.tostring(elem, encoding="unicode", with_tail=False)
    except ImportError:  # pragma: no cover
        pass
    return ET.tostring(elem, encoding="unicode")


def _instance_snippet(err) -> str:
    elem = getattr(err, "elem", None)
    if elem is None:
        return ""
    try:
        raw = re.sub(r'\s+xmlns(:\w+)?="[^"]*"', "", _to_text(elem).strip())
    except Exception:  # noqa: BLE001
        return ""
    lines = raw.splitlines()
    first = lines[0] if lines else ""
    return first[:300] + ("…" if len(first) > 300 or len(lines) > 1 else "")


def _schema_snippet(err) -> str:
    elem = getattr(getattr(err, "validator", None), "elem", None)
    if elem is None:
        return ""
    try:
        raw = re.sub(r'\s+xmlns(:\w+)?="[^"]*"', "", ET.tostring(elem, encoding="unicode").strip())
    except Exception:  # noqa: BLE001
        return ""
    lines = [ln.rstrip() for ln in raw.splitlines() if ln.strip()]
    if len(lines) > _SCHEMA_SNIPPET_LINES:
        lines = lines[:_SCHEMA_SNIPPET_LINES] + [f"…（共 {len(lines)} 行，已截断）"]
    return "\n".join(lines)


def _problem_from_error(err, file_label: str, kind: Optional[str]) -> Dict[str, object]:
    reason_raw = str(getattr(err, "reason", None) or getattr(err, "message", None) or err).strip()
    value, reason = _translate_reason(reason_raw)
    hint = action_hint_for([reason_raw]) if kind == "case" else None
    for hint_kind, pattern, text in () if hint else _FIX_HINTS:
        if (kind is None or kind == hint_kind) and pattern.search(reason):
            hint = text
            break
    return {
        "file": file_label,
        "line": _instance_line(err),
        "path": getattr(err, "path", None) or "",
        "element": _element_label(err),
        "value": value,
        "reason": reason,
        "reason_raw": reason_raw,
        "instance": _instance_snippet(err),
        "schema": _schema_snippet(err),
        "hint": hint,
    }


def render_problem(p: Dict[str, object]) -> str:
    """一条错误的文本：首行 = 文件:行号 元素路径 非法值 —— 中文原因；其后是修复建议、原文、英文原因与 xsd 片段。"""
    loc = f"{p['file']}:{p['line']}" if p.get("line") else str(p["file"])
    head = f"{loc} {p['path']}"
    if p.get("element"):
        head += f" {p['element']}"
    if p.get("value"):
        head += f" 非法值 {p['value']}"
    head += f" —— {p['reason']}"
    lines = [head]
    if p.get("hint"):
        lines.append(f"    修复建议: {p['hint']}")
    if p.get("instance"):
        lines.append(f"    原文: {p['instance']}")
    if p.get("reason_raw") and p["reason_raw"] != p["reason"]:
        lines.append(f"    Reason: {p['reason_raw']}")
    if p.get("schema"):
        lines.append("    Schema 片段:")
        lines.extend(f"      {ln}" for ln in str(p["schema"]).splitlines())
    return "\n".join(lines)


def _parse_with_lines(instance):
    """文件路径用 lxml 解析以拿到行号（未安装 lxml 或解析失败时原样返回）。"""
    if not isinstance(instance, (str, Path)):
        return instance
    try:
        from lxml import etree as _lx  # noqa: WPS433
        return _lx.parse(str(instance))
    except Exception:  # noqa: BLE001
        return instance


def collect_problems(schema: "xmlschema.XMLSchema", instance, file_label: str = "",
                     kind: Optional[str] = None) -> List[Dict[str, object]]:
    """结构化校验错误（最多 40 条）：file / line / path / element / value / reason / reason_raw /
    instance / schema / hint。"""
    label = file_label or (str(instance) if isinstance(instance, (str, Path)) else "<in-memory>")
    problems: List[Dict[str, object]] = []
    try:
        for err in schema.iter_errors(_parse_with_lines(instance)):
            problems.append(_problem_from_error(err, label, kind))
            if len(problems) >= _MAX_ERRORS:
                break
    except Exception:  # noqa: BLE001
        pass
    return problems


def _format_validation_errors(schema: "xmlschema.XMLSchema", instance, file_label: str = "",
                              kind: Optional[str] = None) -> List[str]:
    """校验错误文本（最多 40 条）：每条先给 文件:行号、元素路径、非法值、中文原因，再给细节（v11.15.0）。"""
    return [render_problem(p) for p in collect_problems(schema, instance, file_label, kind)]


# v11.6.0 C4：UI 原子动作误写为 action 时的修复提示（CORE §1.2 / §5）
UI_ATOMIC_ACTIONS = (
    "click", "double_click", "right_click", "hover", "select", "key_press",
    "drag", "scroll", "switch_frame", "switch_window", "input", "fill",
)
UI_ACTION_HINT = (
    "click/hover/select 等是 type 数据表里的字段值，不是关键字（CORE §1.2）。"
    "最小示例: <test_step action=\"type\" model=\"Login\" data=\"L001\"/>，"
    "数据表 Login 行 L001 的 loginBtn 字段填 click"
)


def action_hint_for(errors: List[str]) -> Optional[str]:
    """从 XSD 错误中识别非法 action，返回修复提示（无关时返回 None）。"""
    import re
    for line in errors:
        m = re.search(r"attribute action='([^']*)'", line)
        if m:
            bad = m.group(1)
            if bad.lower() in UI_ATOMIC_ACTIONS:
                return f"action='{bad}' 不是关键字：{UI_ACTION_HINT}"
            return (f"action='{bad}' 不在 17 个关键字中（CORE §5）；"
                    f"若是 UI 原子动作：{UI_ACTION_HINT}")
    return None


def _schema_error_message(xsd_name: str, label: str, errs: List[str], hint: Optional[str]) -> str:
    msg = (f"XML 不符合 Schema 约束 ({xsd_name}): {label}（共 {len(errs)} 处）\n"
           + "\n".join(f"  - {line}" for line in errs[:_MAX_ERRORS]))
    if hint:
        msg += f"\n  提示: {hint}"
    return msg


def _syntax_error(path: Path, kind: str, err: Exception) -> XmlSyntaxError:
    """把 XML 非良构错误转换为带修复提示的 XmlSyntaxError（v11.6.0 C3）。

    错误位置落在属性值里、且该属性值含裸 ``&`` / ``<`` 时，提示改写为实体或把脚本移出属性。
    """
    import re
    line = col = None
    pos = getattr(err, "position", None)
    if isinstance(pos, tuple) and len(pos) == 2 and all(isinstance(v, int) for v in pos):
        line, col = pos
    else:
        m = re.search(r"line (\d+), column (\d+)", str(err))
        if m:
            line, col = int(m.group(1)), int(m.group(2))
    hint = None
    source_line = ""
    if line is not None:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            source_line = lines[line - 1] if 0 < line <= len(lines) else ""
        except OSError:
            source_line = ""
    if source_line:
        # 定位 column 所在的属性值：统计其前面未闭合的引号
        before = source_line[: col or 0]
        in_attr = before.count('"') % 2 == 1 or before.count("'") % 2 == 1
        attr_vals = re.findall(r'=\s*"([^"]*)"|=\s*\'([^\']*)\'', source_line)
        has_bad = any(re.search(r"&(?![A-Za-z]+;|#\d+;|#x[0-9A-Fa-f]+;)|<", a or b) for a, b in attr_vals)
        if in_attr or has_bad:
            hint = "XML 属性值中的 & 请写成 &amp;（&& 写成 &amp;&amp;），< 写成 &lt;"
            if kind == "case":
                hint += "；或把脚本移到模块内 fun/js/*.js，用 evaluate 的 data=\"file:fun/js/xxx.js\" 引用"
    where = f"第 {line} 行第 {col} 列" if line is not None else "未知位置"
    msg = f"XML 格式错误（非良构）: {path}（{where}）: {err}"
    if source_line:
        msg += f"\n  {source_line.strip()}"
    if hint:
        msg += f"\n  提示: {hint}"
    return XmlSyntaxError(msg, xml_path=str(path), line=line, column=col, hint=hint)


class RodskiXmlValidator:
    """RodSki 测试 XML 的公共 XSD 校验类。

    在执行路径中读取 XML 时调用，例如::

        RodskiXmlValidator.validate_file(path, RodskiXmlValidator.KIND_CASE)

    校验失败抛出 :class:`core.exceptions.XmlSchemaValidationError`。
    """

    KIND_BUSINESS = "business"
    KIND_CASE = "case"
    KIND_DATA = "data"
    KIND_GLOBALVALUE = "globalvalue"
    KIND_MODEL = "model"
    KIND_PLAN = "plan"
    KIND_RESULT = "result"

    @classmethod
    def validate_file(cls, xml_path: Union[str, Path], kind: str) -> None:
        """校验 XML 文件是否符合 ``kind`` 对应的 XSD。

        Args:
            xml_path: 实例 XML 文件路径
            kind: :attr:`KIND_CASE` / :attr:`KIND_DATA` / :attr:`KIND_GLOBALVALUE` /
                :attr:`KIND_MODEL` / :attr:`KIND_RESULT`

        Raises:
            FileNotFoundError: 文件不存在
            XmlSchemaValidationError: 不符合 Schema
        """
        _ensure_xmlschema()
        path = Path(xml_path).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"XML 文件不存在: {path}")

        schema = _load_schema(kind)
        xsd_path = _get_xsd_path(kind)

        try:
            schema.validate(str(path))
        except ET.ParseError as e:
            # 非良构 XML（如属性里写了裸 &&）：附带修复提示（v11.6.0 C3）
            raise _syntax_error(path, kind, e) from e
        except _XsdValidationError as e:
            problems = collect_problems(schema, str(path), str(path), kind)
            errs = [render_problem(p) for p in problems] or [str(e)]
            hint = action_hint_for([str(p["reason_raw"]) for p in problems] or errs) if kind == "case" else None
            details: Dict[str, object] = {"problems": problems}
            if hint:
                details["hint"] = hint
            raise XmlSchemaValidationError(
                _schema_error_message(SCHEMA_FILES[kind], str(path), errs, hint),
                xml_path=str(path),
                document_kind=kind,
                schema_path=str(xsd_path),
                validation_errors=errs,
                details=details,
            ) from e

    @classmethod
    def validate_element_tree(
        cls,
        tree: ET.ElementTree,
        kind: str,
        source_path: Optional[Union[str, Path]] = None,
    ) -> None:
        """校验内存中的 ElementTree（写入 result 前使用）。"""
        _ensure_xmlschema()
        schema = _load_schema(kind)
        xsd_path = _get_xsd_path(kind)
        label = str(source_path) if source_path else "<in-memory>"

        try:
            schema.validate(tree)
        except _XsdValidationError as e:
            problems = collect_problems(schema, tree, label, kind)
            errs = [render_problem(p) for p in problems] or [str(e)]
            raise XmlSchemaValidationError(
                _schema_error_message(SCHEMA_FILES[kind], label, errs, None),
                xml_path=label,
                document_kind=kind,
                schema_path=str(xsd_path),
                validation_errors=errs,
                details={"problems": problems},
            ) from e

    @classmethod
    def validate_element(
        cls,
        root: ET.Element,
        kind: str,
        source_path: Optional[Union[str, Path]] = None,
    ) -> None:
        """校验根元素（封装 :meth:`validate_element_tree`）。"""
        cls.validate_element_tree(ET.ElementTree(root), kind, source_path=source_path)

    @classmethod
    def clear_schema_cache(cls) -> None:
        """单元测试或热重载 XSD 时可清空缓存。"""
        _schema_cache.clear()
