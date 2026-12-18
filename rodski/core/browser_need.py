"""浏览器需求判定（v11.16.0 修复：`rodski run` 的 business_call 浏览器判定）

全框架唯一的“这个用例 / 这批用例是否需要 Web 浏览器驱动”判定，`rodski_cli/run.py` 与旧入口
`ski_run.py` 都调用这里，避免两处分叉。

规则：
- 普通 `test_step`：只有浏览器动作（`_BROWSER_ACTIONS`）才可能启用浏览器；再按模型 driver_type 跳过：
  - `interface` / `database` / `android` / `ios` / `harmony` / `mobile` / `gui_agent`：不启用浏览器
  - `windows` / `macos` / `other`（桌面端）：`launch` 跳过；`type` / `verify` / `get` / `get_text` / `clear`
    跳过；其他浏览器动作（如 `screenshot`）照常启用
  - 无 model 的 `navigate` 目标（`GlobalValue` 解析后）以 `app://android/`、`app://ios/`、`app://harmony/`
    开头时不启用浏览器（移动端 App URI）
- `business_call`：按 `ref` 在模块 `business/*.xml` 的 `business_model@id` 找到业务模型，对模型内全部
  `test_step` 应用与上相同的规则。业务模型可以是 `send` / `DB` 等接口/数据库步骤（不启用浏览器），
  也可以包含 UI 步骤（启用浏览器）。引用缺失 / 业务 XML 无效时不抛错（由执行阶段报错）。
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_BROWSER_ACTIONS = frozenset({
    "navigate", "click", "type", "evaluate", "hover", "screenshot",
    "get", "select", "upload", "launch", "double_click", "right_click",
    "upload_file", "clear", "get_text", "assert", "verify",
})

# 不需要浏览器驱动的模型 driver_type（接口 / 数据库 / 移动端 / gui-agent）
_NON_BROWSER_DRIVER_TYPES = frozenset({
    "android", "ios", "harmony", "mobile", "interface", "database", "gui_agent",
})
_DESKTOP_DRIVER_TYPES = frozenset({"windows", "macos", "other"})
_DESKTOP_SKIPPED_ACTIONS = frozenset({"type", "verify", "get", "get_text", "clear"})


def _model_driver_types(model_path: Optional[Path]) -> Dict[str, str]:
    try:
        from .capability import model_driver_types
    except ImportError:  # pragma: no cover
        from rodski.core.capability import model_driver_types  # type: ignore
    return model_driver_types(model_path)


def _resolve_globalvalue(module_dir: Path, value: str) -> str:
    if not isinstance(value, str) or not value.startswith("GlobalValue."):
        return value
    parts = value.split(".", 2)
    if len(parts) != 3:
        return value
    _, group_name, var_name = parts
    globalvalue_path = Path(module_dir) / "data" / "globalvalue.xml"
    if not globalvalue_path.exists():
        return value
    try:
        root = ET.parse(globalvalue_path).getroot()
    except ET.ParseError:
        return value
    for group in root.findall("group"):
        if group.get("name") != group_name:
            continue
        for var in group.findall("var"):
            if var.get("name") == var_name:
                return var.get("value") or value
    return value


def _is_mobile_app_target(value: str) -> bool:
    lower = (value or "").strip().lower()
    return lower.startswith(("app://android/", "app://ios/", "app://harmony/"))


def step_needs_browser(step: ET.Element, module_dir: Path, driver_types: Dict[str, str]) -> bool:
    """单个 `test_step` 是否需要 Web 浏览器（按 driver_type 跳过规则）。"""
    action = (step.get("action") or "").strip().lower()
    if action not in _BROWSER_ACTIONS:
        return False
    data_value = _resolve_globalvalue(module_dir, step.get("data") or "")
    if action == "navigate" and _is_mobile_app_target(data_value):
        return False
    model_name = (step.get("model") or "").strip()
    driver_type = driver_types.get(model_name, "web") if model_name else "web"
    if driver_type in _NON_BROWSER_DRIVER_TYPES:
        return False
    if action == "launch" and driver_type in _DESKTOP_DRIVER_TYPES:
        return False
    if action in _DESKTOP_SKIPPED_ACTIONS and driver_type in _DESKTOP_DRIVER_TYPES:
        return False
    return True


def _parse_business_models(module_dir: Path) -> Dict[str, ET.Element]:
    """{business_model@id: element}（按文件排序；同 id 先到者优先）。"""
    business_dir = Path(module_dir) / "business"
    models: Dict[str, ET.Element] = {}
    if not business_dir.is_dir():
        return models
    for business_path in sorted(business_dir.glob("*.xml")):
        try:
            root = ET.parse(business_path).getroot()
        except (ET.ParseError, OSError):
            continue
        if root.tag != "business_models":
            continue
        for business_model in root.findall("business_model"):
            model_id = (business_model.get("id") or "").strip()
            if model_id and model_id not in models:
                models[model_id] = business_model
    return models


def business_model_needs_browser(business_model: ET.Element, module_dir: Path,
                                 driver_types: Dict[str, str]) -> bool:
    for step in business_model.iter("test_step"):
        if step_needs_browser(step, module_dir, driver_types):
            return True
    return False


def business_call_needs_browser(business_call: ET.Element, module_dir: Path,
                                driver_types: Dict[str, str],
                                business_models: Optional[Dict[str, ET.Element]] = None) -> bool:
    ref = (business_call.get("ref") or "").strip()
    if not ref or ref in {".", ".."} or "/" in ref or "\\" in ref:
        return False
    if business_models is None:
        business_models = _parse_business_models(module_dir)
    business_model = business_models.get(ref)
    if business_model is None:
        return False
    return business_model_needs_browser(business_model, module_dir, driver_types)


def needs_browser(case_path: Path, model_path: Optional[Path] = None,
                  module_dir: Optional[Path] = None) -> bool:
    """扫描用例文件 / 目录（含 `business_call` 引用的业务模型）判断是否需要 Web 浏览器。

    - `case_path` 可以是单个用例 XML、`case/` 目录或其子目录；
    - `model_path` 为 `--model` 覆盖模型文件时传入；缺省用模块 `model/model.xml`；
    - `module_dir` 缺省由 `case_path` 推导（`core.case_discovery.resolve_module_dir`）。
    """
    try:
        from .case_discovery import discover_case_files, resolve_module_dir
    except ImportError:  # pragma: no cover
        from rodski.core.case_discovery import discover_case_files, resolve_module_dir  # type: ignore

    case_path = Path(case_path)
    if case_path.is_dir():
        xml_files: List[Path] = discover_case_files(case_path)
    elif case_path.is_file():
        xml_files = [case_path]
    else:
        xml_files = []
    if not xml_files:
        return False

    resolved_module = Path(module_dir) if module_dir is not None else resolve_module_dir(case_path)
    effective_model = Path(model_path) if model_path is not None else resolved_module / "model" / "model.xml"
    driver_types = _model_driver_types(effective_model)
    business_models = _parse_business_models(resolved_module)

    for xml_file in xml_files:
        try:
            root = ET.parse(xml_file).getroot()
        except ET.ParseError:
            continue
        for step in root.iter("test_step"):
            if step_needs_browser(step, resolved_module, driver_types):
                return True
        for business_call in root.iter("business_call"):
            if business_call_needs_browser(business_call, resolved_module, driver_types, business_models):
                return True
    return False
