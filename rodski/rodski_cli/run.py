"""run 子命令 - 通过 SKIExecutor 执行测试用例（XML 版本）"""
import argparse
import sys
import logging
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("rodski")

# 需要浏览器驱动的 action 集合
#
# verify 必须在内：UI 模型的 verify 要读界面文本（driver.get_text），
# 漏掉会让「只有 verify 步骤的用例」被判为不需要浏览器 → driver 为 None
# → verify 报 "'NoneType' object has no attribute 'get_text'"。
# 接口 / 数据库 / 移动端的 verify 由 _needs_browser 内的 driver_type 判定跳过。
_BROWSER_ACTIONS = frozenset({
    'navigate', 'click', 'type', 'evaluate', 'hover', 'screenshot',
    'get', 'select', 'upload', 'launch', 'double_click', 'right_click',
    'upload_file', 'clear', 'get_text', 'assert', 'verify',
})


def _normalize_cdp_endpoint(value: Optional[str]) -> str:
    """把 --cdp 值归一为可 connect_over_cdp 的端点 URL。

    - ``:9222`` / ``localhost:9222`` → ``http://127.0.0.1:9222``
    - 已带 scheme（http/https）原样返回
    - 空值原样返回（由调用方按无 --cdp 处理）
    """
    value = (value or "").strip()
    if not value or "://" in value:
        return value
    host_port = value
    if host_port.startswith(":"):
        host_port = f"127.0.0.1{host_port}"
    else:
        host, _, port = host_port.rpartition(":")
        if not port.isdigit():
            # 只有主机名没有端口，补默认调试端口不适用，交给 connect 失败提示
            return f"http://{host_port}"
        if not host or host == "localhost":
            host = "127.0.0.1"
        host_port = f"{host}:{port}"
    return f"http://{host_port}"


def _model_driver_types(model_path: Optional[Path]) -> Dict[str, str]:
    # v11.11.0：统一走 core.capability（CORE §7.9.3，全框架唯一的能力推导实现）
    try:
        from ..core.capability import model_driver_types
    except ImportError:
        from rodski.core.capability import model_driver_types
    return model_driver_types(model_path)


def _is_mobile_app_target(value: str) -> bool:
    lower = (value or "").strip().lower()
    return lower.startswith(("app://android/", "app://ios/", "app://harmony/"))


def _resolve_globalvalue_for_browser_scan(module_dir: Path, value: str) -> str:
    if not isinstance(value, str) or not value.startswith("GlobalValue."):
        return value
    parts = value.split(".", 2)
    if len(parts) != 3:
        return value
    _, group_name, var_name = parts
    globalvalue_path = module_dir / "data" / "globalvalue.xml"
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


def _needs_browser(case_path: Path, model_path: Optional[Path] = None) -> bool:
    """扫描 case XML，判断是否有需要浏览器的步骤"""
    try:
        from ..core.case_discovery import discover_case_files
    except ImportError:
        from rodski.core.case_discovery import discover_case_files

    xml_files: List[Path] = []
    if case_path.is_dir():
        xml_files = discover_case_files(case_path)
    elif case_path.is_file():
        xml_files = [case_path]

    model_driver_types = _model_driver_types(model_path)
    module_dir = _resolve_module_dir(case_path)

    for xml_file in xml_files:
        try:
            root = ET.parse(xml_file).getroot()
            for step in root.iter('test_step'):
                action = (step.get('action') or '').strip().lower()
                if action not in _BROWSER_ACTIONS:
                    continue
                data_value = _resolve_globalvalue_for_browser_scan(module_dir, step.get("data") or "")
                if action == "navigate" and _is_mobile_app_target(data_value):
                    continue
                model_name = (step.get("model") or "").strip()
                driver_type = model_driver_types.get(model_name, "web") if model_name else "web"
                if driver_type in {"android", "ios", "harmony", "mobile", "interface", "database", "gui_agent"}:
                    continue
                if action == "launch" and driver_type in {"windows", "macos", "other"}:
                    continue
                if action in {"type", "verify", "get", "get_text", "clear"} and driver_type in {"windows", "macos", "other"}:
                    continue
                if action in _BROWSER_ACTIONS:
                    return True
        except ET.ParseError:
            pass
    return False


def setup_parser(subparsers):
    parser = subparsers.add_parser("run", help="执行测试用例")
    parser.add_argument("case", nargs="?", help="用例路径（XML 文件、case/ 目录或其子目录、测试模块目录）或计划引用 (@plan_id)")
    parser.add_argument("--case-id", type=str, default=None, dest="case_id",
                        help="指定用例 ID（逗号分隔多个），必须与单个用例文件路径一起使用；"
                             "与 @plan_id 互斥；与 --tag/--priority 同用时在指定用例内过滤")
    # v11.9.0 计划级数据驱动（CORE §7.8.5）：实例过滤，不属于执行范围 selector，可与 @plan_id 同用
    parser.add_argument("--data-id", type=str, default=None, dest="data_id",
                        help="只执行指定的数据驱动实例（逗号分隔；值为 DataID 或 用例ID[DataID]），需配合 @plan_id")
    parser.add_argument("--exclude-data-id", type=str, default=None, dest="exclude_data_id",
                        help="排除指定的数据驱动实例（逗号分隔；值为 DataID 或 用例ID[DataID]），需配合 @plan_id")
    parser.add_argument("--model", help="模型文件路径 (model.xml)，不指定则自动推断")
    parser.add_argument("--browser", choices=["chromium", "firefox", "webkit"],
                        default="chromium", help="浏览器类型 (默认: chromium)")
    parser.add_argument("--headless", action="store_true", help="无头模式")
    parser.add_argument("--verbose", action="store_true", help="详细输出模式")
    parser.add_argument("--dry-run", action="store_true", dest="dry_run",
                        help="验证用例但不实际执行")
    parser.add_argument("--by-description", action="store_true", dest="by_description",
                        help="v11.13.0：有 <description> 的用例一律按描述交给 gui-agent 执行（忽略其步骤），"
                             "结果 judged_by=ai；需 pip install \"rodski[gui-agent]\" 与 "
                             "GUI_AGENT_ALLOW_SCREENSHOT_EGRESS=1")
    parser.add_argument("--output", help="报告输出路径")
    parser.add_argument("--output-format", choices=["text", "json"],
                        default="text", help="输出格式 (默认: text)")
    parser.add_argument("--report", type=_parse_report_formats, default=None,
                        help="执行完毕后自动生成报告，可选 html / junit，逗号分隔可同时指定"
                             "（如 --report html,junit）；junit 在运行目录生成 junit.xml")
    parser.add_argument("--trace", action="store_true",
                        help="启用 observability，导出 trace.json（执行 trace 树 + 耗时/重试指标）")
    parser.add_argument("--coverage", action="store_true",
                        help="启用 JS 代码覆盖率采集（基于 Playwright page.coverage，仅 Chromium 支持）")
    parser.add_argument("--coverage-output", type=str, default=None, dest="coverage_output",
                        help="覆盖率报告输出路径（默认: 本次运行结果目录下的 coverage.json）")
    parser.add_argument("--insert-step", action="append", dest="insert_steps",
                        help="插入动态步骤 (格式: action,model,data)")
    parser.add_argument("--cdp", type=str, default=None, dest="cdp_endpoint",
                        help="附加到已启动的远程调试浏览器（如 --cdp :9222 或 http://127.0.0.1:9222），"
                             "复用其页面与登录态；适用于「暂停→Agent 接管→继续」工作流。"
                             "仅对 Web 用例生效，附加模式下 --headless/--browser 不生效")
    parser.add_argument("--tag", "--tags", type=str, default=None, action="append", dest="tags",
                        help="按标签过滤用例 (逗号分隔，OR 匹配；--tag 为推荐别名)")
    parser.add_argument("--group", type=str, default=None, dest="filter_group",
                        help="按 scenario group 过滤")
    parser.add_argument("--priority", type=str, default=None,
                        help="按优先级过滤用例 (逗号分隔，如 P0,P1)")
    parser.add_argument("--exclude-tag", "--exclude-tags", type=str, default=None, action="append", dest="exclude_tags",
                        help="排除包含指定标签的用例 (逗号分隔；--exclude-tag 为推荐别名)")
    parser.add_argument("--record", action="store_true",
                        help="启用本次执行的视频录制")
    parser.add_argument("--record-mode", choices=["auto", "screen", "playwright", "off"],
                        default=None, help="录制模式 (默认读取配置)")
    parser.add_argument("--record-scope", choices=["target", "full_screen", "all_screens"],
                        default=None, help="屏幕录制范围 (默认读取配置)")
    parser.add_argument("--record-monitor", type=int, default=None,
                        help="屏幕录制 monitor_id，未指定则自动选择目标/主屏")
    parser.add_argument("--record-resolution", type=str, default=None,
                        help="录制分辨率 (screen/2k/hd/WxH，如 1920x1080)")
    parser.add_argument("--debug", action="store_true",
                        help="启用调试执行模式（仅对 scenario_debug/step_debug 类型的 plan 生效）")
    parser.add_argument("--no-compile", action="store_true", dest="no_compile",
                        help="压测模式：跳过预编译，直接使用已有 perf/*.py")
    parser.add_argument("--load-ui", action="store_true", dest="load_ui",
                        help="压测模式：启动 Locust Web UI")
    parser.add_argument("--platform", choices=["android", "ios", "harmony"], default=None,
                        help="移动端平台（android/ios/harmony），覆盖 globalvalue.xml Mobile.Platform")
    parser.add_argument("--udid", type=str, default=None,
                        help="目标设备 UDID（harmony 为 hdc 设备号，即 hdc list targets 的连接键），"
                             "覆盖 globalvalue 中的 Mobile.UDID；"
                             "给定时始终单设备执行（不转队列）")
    parser.add_argument("--no-queue", action="store_true", dest="no_queue",
                        help="即使模块配置要求多设备，也强制单设备执行（不自动转 queue）")
    parser.add_argument("--load-ui-port", type=int, default=8089, dest="load_ui_port",
                        help="压测 Web UI 端口 (默认: 8089)")
    parser.add_argument("--force-compliance", action="store_true", dest="force_compliance",
                        help="on_run_start 内置合规检查失败时显式跳过（目录结构缺失除外），跳过会留痕到日志")
    parser.add_argument("--roam", action="store_true",
                        help="对本次执行中满足三层开关的通过用例执行漫游测试")
    parser.add_argument("--roam-engine", dest="roam_engine_module", default=None,
                        metavar="MODULE_PATH",
                        help="漫游决策引擎模块路径（Python 文件），须导出 create_engine() 工厂函数")
    # v11.6.0：会话模式 / 记录模式（不是执行范围 selector，可与 @plan_id 同用）
    parser.add_argument("--session-mode", choices=["isolated", "shared_browser", "shared_session"],
                        default=None, dest="session_mode",
                        help="浏览器会话模式，覆盖 globalvalue DefaultValue.SessionMode（默认 isolated）："
                             "isolated=用例 close 后重启浏览器；shared_browser=整个 run 复用浏览器进程、"
                             "每用例新建 context（隔离不变，推荐）；shared_session=用例间共用同一会话")
    parser.add_argument("--evidence", choices=["full", "concise"], default=None, dest="evidence_mode",
                        help="证据记录模式，覆盖 globalvalue DefaultValue.EvidenceMode（默认 full）："
                             "full=每步截图+失败截图；concise=只在失败时截图。录像不受影响（仍由 --record 决定）")
    # v11.6.0 P4：run 级并行（不是执行范围 selector，可与 @plan_id 同用）
    parser.add_argument("--workers", type=_parse_workers, default=None, dest="workers", metavar="N",
                        help="按用例文件并行执行，N 个 worker 进程各自独立浏览器；同一文件内的用例在同一 "
                             "worker 中顺序执行，结果合并到同一运行目录。仅作用于 Web / 接口 / DB 用例"
                             "（默认 1 = 顺序执行）；计划写了 <suite> 时按测试套并行（一套一 worker）")
    # v11.11.0：测试套（CORE §7.9），只能与 @plan_id 同用
    parser.add_argument("--suite", type=str, default=None, dest="suite", metavar="ID[,ID...]",
                        help="只执行计划中的指定测试套（逗号分隔）；隐式计划可用 default")
    parser.add_argument("--expect-digest", type=str, default=None, dest="expect_digest", metavar="DIGEST",
                        help="执行前校验计划 digest（rodski plan compile --json 输出），不一致即报错不执行")
    parser.add_argument("--allow-cross-platform-plan", action="store_true", dest="allow_cross_platform_plan",
                        help="允许同一测试套同时需要 android 与 ios 设备")

    # REQ-012: 调试与部分执行参数
    parser.add_argument("--break-at", type=str, default=None, dest="break_at",
                        help="设置断点（逗号分隔多个），支持：step:N, scenario:ID, node:NAME, "
                             "flow:ID, driver:ACTION, batch:row:N")
    parser.add_argument("--start-from", type=int, default=None, dest="start_from",
                        help="从第 N 个测试步骤开始执行（跳过前面的步骤）")
    parser.add_argument("--stop-at", type=int, default=None, dest="stop_at",
                        help="执行到第 N 个测试步骤后停止")
    parser.add_argument("--step-mode", action="store_true", dest="step_mode",
                        help="单步执行模式（每执行一步就暂停）")
    parser.add_argument("--driver-level", action="store_true", dest="driver_level",
                        help="驱动级别单步执行（配合 --step-mode 使用，在每个驱动动作后暂停）")


REPORT_FORMATS = ("html", "junit")


def _parse_report_formats(value: str) -> str:
    """--report 取值：html / junit，逗号分隔可同时指定；返回归一化的逗号串（如 "html,junit"）。"""
    items = [v.strip().lower() for v in str(value or "").split(",") if v.strip()]
    bad = [v for v in items if v not in REPORT_FORMATS]
    if not items or bad:
        raise argparse.ArgumentTypeError(
            f"无效的报告格式 '{value}'，可选: {' / '.join(REPORT_FORMATS)}，逗号分隔可同时指定（如 html,junit）"
        )
    return ",".join(dict.fromkeys(items))


def _report_formats(args) -> set:
    """读取本次运行要生成的报告格式集合（兼容直接赋值 args.report="html" 的旧调用）。"""
    raw = getattr(args, "report", None)
    if not raw:
        return set()
    if isinstance(raw, (list, tuple, set)):
        raw = ",".join(raw)
    return {v.strip().lower() for v in str(raw).split(",") if v.strip()}


def _parse_workers(value: str) -> int:
    try:
        n = int(str(value).strip())
    except (TypeError, ValueError):
        n = 0
    if n < 1:
        raise argparse.ArgumentTypeError(f"--workers 需要正整数（如 --workers 4），收到 '{value}'")
    return n


def _get_plan_kind(plan_path) -> str:
    """从 plan XML 读取 kind 属性（不做完整解析），失败时返回 'suite'。"""
    try:
        return ET.parse(plan_path).getroot().get("kind") or "suite"
    except Exception:
        return "suite"


def _split_csv_values(raw_values):
    """将逗号分隔的 CLI 参数归一化为列表。

    argparse 中 --tag/--tags 等别名使用 action=append；为兼容测试或旧代码
    直接传入字符串的情况，这里同时接受 str、list/tuple 或 None。
    """
    if raw_values is None:
        return None
    if isinstance(raw_values, str):
        values = [raw_values]
    else:
        values = list(raw_values)

    parsed = []
    for value in values:
        if not value:
            continue
        parsed.extend(part.strip() for part in str(value).split(",") if part.strip())
    return parsed or None


def _build_selector_filters(args) -> Dict[str, Any]:
    """构建 selector 相关过滤参数，供 executor 保留/后续编译使用。

    v11.5.0: 新增 filter_case_ids（从 --case-id 解析而来）。
    """
    case_id_filter = getattr(args, "case_id", None)
    filter_case_ids = None
    if case_id_filter:
        filter_case_ids = [cid.strip() for cid in case_id_filter.split(",") if cid.strip()]

    return {
        "filter_tags": _split_csv_values(getattr(args, "tags", None)),
        "filter_group": getattr(args, "filter_group", None),
        "filter_priority": _split_csv_values(getattr(args, "priority", None)),
        "exclude_tags": _split_csv_values(getattr(args, "exclude_tags", None)),
        "filter_case_ids": filter_case_ids,
    }


def _build_hook_context(
    case_path: Path,
    module_dir: Path,
    plan_path: Optional[Path],
    selector_filters: Dict[str, Any],
) -> Dict[str, Any]:
    """构建所有外部 hook 共享的版本、能力和本次运行上下文。"""
    try:
        from .capabilities import get_capabilities
    except ImportError:
        from rodski.rodski_cli.capabilities import get_capabilities

    capabilities = get_capabilities()
    context = dict(capabilities)
    context.update({
        "rodski_version": capabilities.get("version", "dev"),
        "case_path": str(case_path),
        "module_dir": str(module_dir),
        "plan_id": plan_path.stem if plan_path is not None else None,
        "plan_path": str(plan_path) if plan_path is not None else None,
        "selector_filters": selector_filters,
    })
    return context


def _default_compliance_audit() -> Dict[str, Any]:
    return {
        "passed": True,
        "failed_checks": [],
        "skipped": False,
        "skipped_checks": [],
    }


def _is_plan_ref(value) -> bool:
    """判断参数是否为 @plan_id 引用。"""
    return isinstance(value, str) and value.startswith("@") and len(value) > 1


def _resolve_plan_path(plan_ref: str, module_dir: Path) -> Path:
    """将 @plan_id 解析为测试模块下的 plan/{plan_id}.xml。"""
    if not _is_plan_ref(plan_ref):
        raise ValueError(f"无效的计划引用: {plan_ref}")
    plan_id = plan_ref[1:]
    return module_dir / "plan" / f"{plan_id}.xml"


def _resolve_default_plan(module_dir: Path) -> Optional[Path]:
    """解析未指定 case/plan 时的默认计划。"""
    plan_dir = module_dir / "plan"
    if not plan_dir.is_dir():
        return None

    project_full = plan_dir / "project_full.xml"
    if project_full.is_file():
        return project_full

    full_plans = sorted(plan_dir.glob("*_full.xml"))
    if len(full_plans) == 1:
        return full_plans[0]
    if len(full_plans) > 1:
        names = ", ".join(p.stem for p in full_plans)
        raise ValueError(f"存在多个 full 计划 ({names})，请显式指定 @plan_id")
    return None


def _resolve_module_dir_from_cwd(cwd: Optional[Path] = None) -> Path:
    """从当前目录推导测试模块目录。

    v11.5.0: 支持 cwd 位于 case/ 的任意嵌套子目录时定位模块根。
    """
    try:
        from ..core.case_discovery import resolve_module_dir, RESERVED_CASE_SUBDIR_NAMES
    except ImportError:
        from rodski.core.case_discovery import resolve_module_dir, RESERVED_CASE_SUBDIR_NAMES

    current = cwd or Path.cwd()
    # 优先用 case_discovery.resolve_module_dir（支持 case/ 任意嵌套子目录）
    resolved = resolve_module_dir(current)
    if resolved != current:
        return resolved
    # 兜底：cwd 直接位于 model/data/plan 等模块保留子目录时向上一级
    if current.name in RESERVED_CASE_SUBDIR_NAMES:
        return current.parent
    return current


def _resolve_case_path(input_path: Path) -> Path:
    """智能解析用例路径"""
    if input_path.is_file() and input_path.suffix == '.xml':
        return input_path
    if input_path.is_dir():
        if input_path.name == 'case':
            return input_path
        case_dir = input_path / 'case'
        if case_dir.is_dir():
            return case_dir
    return input_path


def _resolve_module_dir(case_path: Path) -> Path:
    """从 case 路径推导测试模块目录（v11.5.0: 支持嵌套目录）"""
    try:
        from ..core.case_discovery import resolve_module_dir
    except ImportError:
        from rodski.core.case_discovery import resolve_module_dir
    return resolve_module_dir(case_path)


def _apply_mobile_cli_overrides(executor, module_dir: Path, args) -> None:
    """把 CLI 的移动端覆盖项写进 executor.global_vars。

    --platform：注入 Mobile.Platform，使 keyword_engine._resolve_mobile_platform()
    返回正确平台；并合并平台专属 globalvalue 文件（如 globalvalue_ios.xml），
    覆盖 AppTarget / BundleId 等平台特有变量。

    --udid：覆盖 Mobile.UDID，最终经 KeywordEngine.mobile_caps 传给驱动
    （UiAutomator2 / XCUITest 的 appium:udid），避免 Appium 回落到 devices[0]。

    **顺序是硬约束**：globalvalue_ios.xml 自身带 Mobile.UDID，--udid 若写在平台
    合并之前会被静默改回文件里的那台设备——不报错但打错机器。故 --udid 必须在
    平台合并之后写入。同时把 DeviceName 对齐到同一台设备，消除 XCUITest
    「udid 与 deviceName+platformVersion 二选一」的歧义。
    """
    cli_platform = getattr(args, "platform", None)
    if cli_platform:
        executor.global_vars.setdefault("Mobile", {})["Platform"] = cli_platform
        # 尝试加载平台专属 globalvalue 文件（优先级高于默认 globalvalue.xml）
        platform_gv_path = module_dir / "data" / f"globalvalue_{cli_platform}.xml"
        if platform_gv_path.exists():
            try:
                from ..core.global_value_parser import GlobalValueParser as _GVP
            except ImportError:
                from rodski.core.global_value_parser import GlobalValueParser as _GVP
            platform_vars = _GVP(str(platform_gv_path)).parse()
            # 深度合并：平台 globalvalue 的 group/var 覆盖默认值
            for group, vars_ in platform_vars.items():
                executor.global_vars.setdefault(group, {}).update(vars_)
            logger.info(f"--platform 覆盖：加载 {platform_gv_path.name}，"
                        f"Mobile.AppTarget={executor.global_vars.get('Mobile',{}).get('AppTarget','')}")
        else:
            logger.info(f"--platform 覆盖：Mobile.Platform = {cli_platform}"
                        f"（未找到 {platform_gv_path.name}，仅覆盖 Platform 字段）")

    # --udid 必须晚于平台合并（见上方 docstring）
    cli_udid = getattr(args, "udid", None)
    if cli_udid:
        mobile_group = executor.global_vars.setdefault("Mobile", {})
        mobile_group["UDID"] = cli_udid
        device_name = getattr(args, "_resolved_device_name", None)
        if device_name:
            mobile_group["DeviceName"] = device_name
        logger.info(f"--udid 覆盖：Mobile.UDID = {cli_udid}")


def _selected_suites_need_device(args) -> bool:
    """本次要执行的测试套是否需要 android / ios / harmony 设备（v11.11.0）。没有编译清单时按需要处理（兼容 v11.10）。"""
    compiled = getattr(args, "_compiled_plan", None)
    if compiled is None:
        return True
    wanted = set(getattr(args, "_suite_filter", None) or [])
    for suite in compiled.manifest["suites"]:
        if not suite["execute"] or (wanted and suite["id"] not in wanted):
            continue
        if {"android", "ios", "harmony"} & set(suite.get("requires") or []):
            return True
    return False


def _maybe_dispatch_to_queue(args, module_dir: Path) -> Optional[int]:
    """配置要求多设备时，把 `rodski run` 自动转成 `rodski queue`。

    触发条件（全部满足才转）：执行的是**计划**（`@plan_id` 或默认计划）、没有显式
    `--udid`（用户点名单台设备就是不想并行）、且模块 globalvalue 的 Mobile 组里
    写了 DeviceCount/DeviceMix/DeviceScope/DeviceList。

    语义与 `rodski queue` 完全一致 —— 复用同一条 handle()，不复制任何调度逻辑。
    返回 None 表示「不转，按原单设备路径继续」。
    """
    if getattr(args, "udid", None):
        return None
    if getattr(args, "no_queue", False):
        return None

    try:
        from ..core.device_scheduler import (
            is_multi_device_configured, load_mobile_group,
        )
    except ImportError:
        from rodski.core.device_scheduler import (
            is_multi_device_configured, load_mobile_group,
        )

    raw_case = getattr(args, "case", None)
    platform = getattr(args, "platform", None)
    if raw_case is None:
        plan_id = None
    elif _is_plan_ref(raw_case):
        plan_id = str(raw_case)[1:]
    else:
        return None                      # 直接给 case 路径 → 单设备语义，不转

    if plan_id is None:
        try:
            plan_path = _resolve_default_plan(module_dir)
        except ValueError:
            return None
        if plan_path is None:
            return None
        plan_id = plan_path.stem

    try:
        mobile_group = load_mobile_group(module_dir, platform or _module_platform(module_dir))
    except Exception:                     # noqa: BLE001 - 配置读不出就按单设备继续
        return None
    if not is_multi_device_configured(mobile_group):
        return None
    if not _selected_suites_need_device(args):
        return None                      # 本次选中的测试套都不需要移动设备：直接在本进程执行

    print(f"配置检测: Mobile 组要求多设备执行（{_describe_device_config(mobile_group)}）"
          f"，转 `rodski queue` 调度（单设备执行请加 --no-queue）")

    try:
        from . import queue as queue_cli
    except ImportError:                   # pragma: no cover
        from rodski_cli import queue as queue_cli

    ns = argparse.Namespace(
        module=str(module_dir),
        plans=[f"@{plan_id}"],
        devices=None,
        platform=platform,
        max_parallel=None,
        list_devices=False,
        retry_failed_plans=0,
        no_requeue_on_device_loss=False,
        allow_cross_platform_plan=getattr(args, "allow_cross_platform_plan", False),
        suites=getattr(args, "_suite_filter", None),
        dry_run=False,
        report=getattr(args, "report", None),
        trace=getattr(args, "trace", False),
        verbose=getattr(args, "verbose", False),
        coverage=getattr(args, "coverage", False),
        data_id=getattr(args, "data_id", None),
        exclude_data_id=getattr(args, "exclude_data_id", None),
    )
    return queue_cli.handle(ns)


def _module_platform(module_dir: Path) -> Optional[str]:
    """从模块 globalvalue 的 Mobile.Platform 推平台（纯配置读取，不探测设备）。"""
    try:
        from ..core.device_scheduler import load_mobile_group
    except ImportError:
        from rodski.core.device_scheduler import load_mobile_group
    return str((load_mobile_group(module_dir) or {}).get("Platform") or "").strip().lower() or None


def _describe_device_config(mobile_group: Dict[str, Any]) -> str:
    parts = [f"{key}={mobile_group[key]}"
             for key in ("DeviceCount", "DeviceMix", "DeviceScope", "DeviceList")
             if mobile_group.get(key)]
    return ", ".join(parts) or "默认"


def handle(args):
    verbose = getattr(args, "verbose", False)
    dry_run = getattr(args, "dry_run", False)

    raw_case = getattr(args, "case", None)
    case_id_filter = getattr(args, "case_id", None)
    plan_path = None

    # v11.5.0: --case-id 与 @plan_id 固定互斥（CORE §7.7）
    if case_id_filter and _is_plan_ref(raw_case):
        try:
            from ..core.exceptions import CaseIdRequiresFileError
        except ImportError:
            from rodski.core.exceptions import CaseIdRequiresFileError
        print(f"错误: --case-id 不能与 @plan_id 同时使用（CORE §7.7 固定互斥）", file=sys.stderr)
        return 1

    if _is_plan_ref(raw_case):
        module_dir = _resolve_module_dir_from_cwd()
        case_path = _resolve_case_path(module_dir)
        plan_path = _resolve_plan_path(raw_case, module_dir)
        if not plan_path.exists():
            print(f"错误: 测试计划不存在: {plan_path}", file=sys.stderr)
            return 1
    elif raw_case is None and _has_active_selector(_build_selector_filters(args)):
        # 无路径 + selector（GUIDE §10.5 `rodski run --group negative`）：在当前模块全部
        # 用例上临时选择，不解析默认计划（@plan_id 与 selector 固定互斥，CORE §7.7）
        module_dir = _resolve_module_dir_from_cwd()
        case_path = _resolve_case_path(module_dir)
    elif raw_case is None:
        module_dir = _resolve_module_dir_from_cwd()
        try:
            plan_path = _resolve_default_plan(module_dir)
        except ValueError as e:
            print(f"错误: {e}", file=sys.stderr)
            return 1
        if plan_path is None:
            print("错误: 未指定用例路径，且未找到默认测试计划", file=sys.stderr)
            print("提示: 使用 rodski run <case_path> 或 rodski run @plan_id", file=sys.stderr)
            return 1
        case_path = _resolve_case_path(module_dir)
    else:
        raw_path = Path(raw_case)
        if not raw_path.exists():
            print(f"错误: 路径不存在: {raw_case}", file=sys.stderr)
            return 1

        case_path = _resolve_case_path(raw_path)
        module_dir = _resolve_module_dir(case_path)

        # v11.5.0: --case-id 必须与单个用例文件路径一起使用
        if case_id_filter:
            if not case_path.is_file() or case_path.suffix.lower() != '.xml':
                try:
                    from ..core.exceptions import CaseIdRequiresFileError
                except ImportError:
                    from rodski.core.exceptions import CaseIdRequiresFileError
                print(f"错误: --case-id 必须与单个用例文件路径一起使用（给定的是目录或非 XML 文件）", file=sys.stderr)
                return 1

    # v11.16.0（SSPEC-019 C-1）：同一模块 data/_tables.csv 与 data/data.sqlite 同时存在 → data_format_mixed
    mixed_error = _precheck_data_format(module_dir)
    if mixed_error:
        print(f"错误: {mixed_error}", file=sys.stderr)
        return 1

    # v11.11.0 测试套 / digest：同样先于任何副作用（CORE §7.9）
    suite_errors = _precheck_plan_suites(plan_path, module_dir, args)
    if suite_errors:
        print("错误: 测试计划无效（未执行任何用例）:", file=sys.stderr)
        for line in suite_errors:
            print(f"  - {line}", file=sys.stderr)
        return 1

    # v11.9.0 计划级数据驱动：校验先于副作用（CORE §7.8.8）——在多设备转发、hooks、创建任何驱动之前完成
    if (getattr(args, "data_id", None) or getattr(args, "exclude_data_id", None)) and plan_path is None:
        print("错误: --data-id / --exclude-data-id 只能与测试计划（@plan_id）一起使用", file=sys.stderr)
        return 1
    if plan_path is not None:
        dd_errors = _precheck_data_driven(plan_path, case_path, module_dir, args)
        if dd_errors:
            print("错误: 数据驱动配置无效（未执行任何用例）:", file=sys.stderr)
            for line in dd_errors:
                print(f"  - {line}", file=sys.stderr)
            return 1

    # 执行层设备配置要求多设备时，自动转 `rodski queue`（复用同一条调度链路）。
    # 放在这里：module_dir 已定、任何执行副作用之前。`--udid` 一给即视为用户
    # 点名跑单台，`--dry-run` 则是「只想看这次会选什么用例」，两者都不转。
    if not dry_run:
        queue_exit = _maybe_dispatch_to_queue(args, module_dir)
        if queue_exit is not None:
            return queue_exit

    if args.model:
        model_path = Path(args.model)
    else:
        model_path = module_dir / "model" / "model.xml"

    if not model_path.exists():
        print(f"错误: 模型文件不存在: {model_path}", file=sys.stderr)
        print(f"提示: 使用 --model 参数指定模型文件路径", file=sys.stderr)
        return 1

    if verbose:
        logging.basicConfig(level=logging.DEBUG)
        logger.setLevel(logging.DEBUG)

    # 构建 selector 过滤参数。@plan_id 与 selector 互斥检查已归入下方 v8.2.0
    # on_run_start 合规检查聚合（run_compliance_checks 内的 plan_selector_conflict
    # 项），不再在此单独硬校验——这样该检查项与其余三项一致，可用 --force-compliance
    # 显式跳过；只有 directory_structure 检查不可跳过。默认行为（未加
    # --force-compliance 时冲突仍会阻断执行）与迭代前一致。
    selector_filters = _build_selector_filters(args)
    plan_path_str = str(plan_path) if plan_path else None

    # v8.2.0 Hooks 机制：hooks.json 加载 + on_session_start + on_run_start 合规检查
    try:
        from ..core.hooks_config import load_hooks_config
        from ..core.hooks_runner import run_external_hook
        from ..core.compliance_check import run_compliance_checks
        from ..core.exceptions import ComplianceCheckFailedError, InvalidConfigError
    except ImportError:
        from rodski.core.hooks_config import load_hooks_config
        from rodski.core.hooks_runner import run_external_hook
        from rodski.core.compliance_check import run_compliance_checks
        from rodski.core.exceptions import ComplianceCheckFailedError, InvalidConfigError

    try:
        hooks_config = load_hooks_config(module_dir)
    except InvalidConfigError as e:
        print(f"错误: {e}", file=sys.stderr)
        return 1

    hook_context = _build_hook_context(
        case_path=case_path,
        module_dir=module_dir,
        plan_path=plan_path,
        selector_filters=selector_filters,
    )

    if hooks_config.get("on_session_start"):
        decision = run_external_hook(
            "on_session_start",
            hook_context,
            hooks_config["on_session_start"],
        )
        if not decision.allow:
            print(f"错误: on_session_start hook 拒绝: {decision.reason}", file=sys.stderr)
            return 1

    force_compliance = getattr(args, "force_compliance", False)
    compliance_report = run_compliance_checks(
        case_path=str(case_path),
        module_dir=str(module_dir),
        plan_path=plan_path_str,
        selector_filters=selector_filters,
    )
    compliance_audit = compliance_report.to_dict()
    compliance_audit["skipped"] = bool(force_compliance and not compliance_report.passed)
    compliance_audit["skipped_checks"] = (
        list(compliance_report.failed_checks) if compliance_audit["skipped"] else []
    )
    if not compliance_report.passed:
        # 目录结构缺失是硬性前提（连基本文件都定位不到），--force-compliance 不能跳过
        directory_failure = any(
            c["check_name"] == "directory_structure" for c in compliance_report.failed_checks
        )
        if directory_failure or not force_compliance:
            try:
                raise ComplianceCheckFailedError(checks_failed=compliance_report.failed_checks)
            except ComplianceCheckFailedError as e:
                print(f"错误: {e}", file=sys.stderr)
                if not directory_failure:
                    print("提示: 可使用 --force-compliance 显式跳过（跳过会记录到日志）", file=sys.stderr)
                return 1
        else:
            names = ", ".join(c["check_name"] for c in compliance_report.failed_checks)
            logger.warning(f"[--force-compliance] 已跳过合规检查失败项: {names}")

    if hooks_config.get("on_run_start"):
        decision = run_external_hook(
            "on_run_start",
            {**hook_context, "compliance": compliance_audit},
            hooks_config["on_run_start"],
        )
        if not decision.allow:
            print(f"错误: on_run_start hook 拒绝: {decision.reason}", file=sys.stderr)
            return 1

    needs_browser = _needs_browser(case_path, model_path)

    print(f"用例路径: {case_path}")
    if plan_path is not None:
        print(f"测试计划: {plan_path}")
    print(f"模型文件: {model_path}")
    if needs_browser:
        print(f"浏览器: {args.browser}")
    else:
        print(f"执行模式: 接口 / 浏览器: 未启用")

    # 供 _handle_execute 内 on_case_failure/on_run_end 挂载点和 JSON 审计输出读取。
    # 这些属性仅用于同一次 handle() 调用内传递，不属于 argparse 的公开契约。
    args._hooks_config = hooks_config
    args._hook_context = hook_context
    args._compliance_audit = compliance_audit
    args._executor_hooks = {}

    if hooks_config.get("on_case_failure"):
        failure_specs = hooks_config["on_case_failure"]

        def _notify_case_failure(case, error, screenshot_path):
            decision = run_external_hook(
                "on_case_failure",
                {
                    **hook_context,
                    "case_id": case.get("case_id", ""),
                    "title": case.get("title", ""),
                    "description": case.get("description", ""),
                    "component_type": case.get("component_type", ""),
                    "error_type": type(error).__name__,
                    "error_message": str(error),
                    "screenshot_path": screenshot_path,
                },
                failure_specs,
            )
            if not decision.allow:
                logger.warning(
                    "on_case_failure hook 返回 deny；用例已失败，继续失败处理: %s",
                    decision.reason,
                )

        args._executor_hooks["on_case_failure"] = [_notify_case_failure]

    roam_engine_module = getattr(args, "roam_engine_module", None)
    if roam_engine_module and getattr(args, "roam", False):
        import importlib.util as _ilu
        _spec = _ilu.spec_from_file_location("_roam_engine_module", roam_engine_module)
        if _spec is None or _spec.loader is None:
            logger.error("--roam-engine: 无法加载模块文件 %s", roam_engine_module)
            sys.exit(1)
        _mod = _ilu.module_from_spec(_spec)
        try:
            _spec.loader.exec_module(_mod)  # type: ignore[union-attr]
        except Exception as _exc:
            logger.error("--roam-engine: 加载模块 %s 失败: %s", roam_engine_module, _exc)
            sys.exit(1)
        _factory = getattr(_mod, "create_engine", None)
        if not callable(_factory):
            logger.error("--roam-engine: 模块 %s 未导出 create_engine() 工厂函数", roam_engine_module)
            sys.exit(1)
        _engine = _factory()
        args._executor_hooks.setdefault("on_case_pass_roam_ready", []).append(_engine)
        logger.info("--roam-engine: 已注册引擎 %s", type(_engine).__name__)

    if dry_run:
        return _handle_dry_run(case_path, model_path, verbose, plan_path=plan_path, selector_filters=selector_filters,
                               module_dir=module_dir, data_id_filters=_data_id_filters(args),
                               suite_filter=getattr(args, "_suite_filter", None))

    if plan_path is not None:
        _plan_kind = _get_plan_kind(plan_path)
        if _plan_kind == "load":
            return _handle_load_run(plan_path, module_dir, args)

    return _handle_execute(case_path, module_dir, args, plan_path=plan_path, selector_filters=selector_filters, needs_browser=needs_browser)


def _apply_recording_args(config, args):
    recording = dict(config.get("recording", {}) or {})
    if getattr(args, "record", False):
        recording["enabled"] = True
    record_mode = getattr(args, "record_mode", None)
    if record_mode:
        recording["mode"] = record_mode
        if record_mode == "off":
            recording["enabled"] = False
    record_scope = getattr(args, "record_scope", None)
    if record_scope:
        recording["scope"] = record_scope
    record_monitor = getattr(args, "record_monitor", None)
    if record_monitor is not None:
        recording["monitor_id"] = record_monitor
    record_resolution = getattr(args, "record_resolution", None)
    if record_resolution is not None:
        _validate_record_resolution(record_resolution)
        recording["video_size"] = record_resolution
    config.config["recording"] = recording
    return config


def _apply_session_evidence_args(config, args):
    """v11.6.0：把 --session-mode / --evidence 透传给执行器（经 ConfigManager，未指定则沿用 globalvalue）。"""
    session_mode = getattr(args, "session_mode", None)
    if session_mode:
        config.config["session_mode"] = session_mode
    evidence_mode = getattr(args, "evidence_mode", None)
    if evidence_mode:
        config.config["evidence_mode"] = evidence_mode
    return config


def _validate_record_resolution(value: str) -> None:
    """校验 --record-resolution 参数格式，无效时抛出 SystemExit。"""
    import re
    valid_presets = {"screen", "2k", "hd"}
    v = value.strip().lower()
    if v in valid_presets:
        return
    if re.match(r"^\d+x\d+$", v):
        return
    import sys
    print(
        f"错误: 无效的录制分辨率 '{value}'。\n"
        f"支持的格式: screen, 2k, hd, WxH（如 1920x1080）",
        file=sys.stderr,
    )
    raise SystemExit(1)


def _handle_dry_run(
    case_path: Path,
    model_path: Path,
    verbose: bool,
    plan_path: Optional[Path] = None,
    selector_filters: Optional[Dict[str, Any]] = None,
    module_dir: Optional[Path] = None,
    data_id_filters: Optional[Dict[str, List[str]]] = None,
    suite_filter: Optional[List[str]] = None,
) -> int:
    """验证用例可执行性但不实际执行"""
    try:
        from ..core.case_parser import CaseParser
        from ..core.model_parser import ModelParser
        from ..core.plan_parser import PlanParser
        from ..core.test_plan_selection import TestPlanSelection, compile_from_selector
    except ImportError:
        from rodski.core.case_parser import CaseParser
        from rodski.core.model_parser import ModelParser
        from rodski.core.plan_parser import PlanParser
        from rodski.core.test_plan_selection import TestPlanSelection, compile_from_selector

    try:
        model_parser = ModelParser(str(model_path))
        case_parser = CaseParser(str(case_path))
        cases = case_parser.parse_cases()
        case_parser.close()
    except Exception as e:
        print(f"解析失败: {e}", file=sys.stderr)
        return 1

    print(f"\n[Dry Run] 用例验证结果:")
    print(f"  模型数: {len(model_parser.models)}")
    print(f"  用例数: {len(cases)}")

    if plan_path is not None:
        try:
            parser = PlanParser(str(plan_path))
            parse = getattr(parser, 'parse', None) or parser.parse_plan
            plan = parse()
            # v11.11.0：与执行共用测试套选择（CORE §7.9），--suite 只列出指定套
            selection = _select_plan_for_suites(plan, cases, module_dir, suite_filter)
        except Exception as e:
            print(f"Plan 解析失败: {e}", file=sys.stderr)
            return 1
        _print_plan_dry_run_selection(plan, selection)
        _print_data_driven_dry_run(plan, cases, selection, module_dir, data_id_filters or {})
    elif selector_filters and _has_active_selector(selector_filters):
        metadata = CaseParser.collect_scenario_metadata_from_cases(cases)
        selection = compile_from_selector(
            metadata,
            filter_tags=selector_filters.get("filter_tags"),
            filter_group=selector_filters.get("filter_group"),
            exclude_tags=selector_filters.get("exclude_tags"),
            filter_priority=selector_filters.get("filter_priority"),
        )
        _print_selector_dry_run_selection(selection)

    for i, case in enumerate(cases, 1):
        print(f"\n  用例 {i}: {case['case_id']} - {case['title']}")
        for phase_name, steps_key in (
            ('pre_process', 'pre_process'),
            ('test_case', 'test_case'),
            ('post_process', 'post_process'),
        ):
            steps = case.get(steps_key) or []
            for j, step in enumerate(steps, 1):
                action = step.get('action', '')
                if not action:
                    continue
                model = step.get('model', '')
                data = step.get('data', '')
                print(f"    {phase_name}[{j}]: action={action}, model={model}, data={data}")
                if verbose and model:
                    model_info = model_parser.get_model(model)
                    if model_info:
                        print(f"      模型元素: {list(model_info.keys())}")
                    else:
                        print(f"      [警告] 模型 '{model}' 不存在")

    print(f"\n验证通过: {len(cases)} 个用例可执行")
    return 0


def _select_plan_for_suites(plan, cases, module_dir, suite_filter=None) -> Dict[str, Any]:
    """计划选择（有测试套时按套归属），``suite_filter`` 只保留指定套的条目。"""
    try:
        from ..core.plan_suites import select_plan
    except ImportError:
        from rodski.core.plan_suites import select_plan
    selection = select_plan(plan, cases, module_dir)
    if suite_filter:
        wanted = set(suite_filter)
        for key in ("selected", "skipped", "stale_references"):
            selection[key] = [e for e in selection.get(key, []) or [] if e.get("suite") in wanted]
    return selection


def _precheck_data_format(module_dir: Path):
    """v11.16.0（SSPEC-019 C-1）：模块数据格式混用（_tables.csv + data.sqlite）时返回错误信息（data_format_mixed）。"""
    try:
        from ..core.data_format import detect_data_format
        from ..core.exceptions import DataFormatMixedError
    except ImportError:
        from rodski.core.data_format import detect_data_format
        from rodski.core.exceptions import DataFormatMixedError
    try:
        if detect_data_format(Path(module_dir)) == "mixed":
            return str(DataFormatMixedError(module_dir).message)
    except Exception:  # noqa: BLE001 - 探测本身失败交给后续步骤报错
        return None
    return None


def _precheck_plan_suites(plan_path: Optional[Path], module_dir: Path, args) -> List[str]:
    """测试套 / digest 执行前校验（v11.11.0，CORE §7.9）。

    通过后在 ``args`` 上留下 ``_suite_filter``（list 或 None）、``_plan_meta``（写入 summary 的
    plan_id / suites / digest）、``_compiled_plan``（编译过才有）供执行阶段使用。
    """
    try:
        from ..core.plan_parser import PlanParser
        from ..core import plan_suites
    except ImportError:
        from rodski.core.plan_parser import PlanParser
        from rodski.core import plan_suites

    args._suite_filter = None
    args._plan_meta = {}
    args._compiled_plan = None
    raw_suite = getattr(args, "suite", None)
    expect_digest = (getattr(args, "expect_digest", None) or "").strip()
    wanted = [s.strip() for s in (raw_suite or "").split(",") if s.strip()]
    if plan_path is None:
        if raw_suite is not None or expect_digest:
            return ["--suite / --expect-digest 只能与测试计划（@plan_id）一起使用"]
        return []
    if raw_suite is not None and not wanted:
        return ["--suite 需要至少一个测试套 id"]

    try:
        plan = PlanParser(str(plan_path)).parse_plan()
    except Exception as e:  # XSD / id 不一致：在任何副作用之前报出
        return [f"测试计划解析失败: {e}"]
    errors = plan_suites.check_plan_structure(plan)
    if errors:
        return errors
    plan_id = plan.get("id") or plan_path.stem
    args._plan_meta = {"plan_id": plan_id}
    if not (plan_suites.has_suites(plan) or wanted or expect_digest):
        return []

    compiled = plan_suites.compile_plan(module_dir, plan_id, platform=getattr(args, "platform", None),
                                        allow_cross_platform=getattr(args, "allow_cross_platform_plan", False))
    if not compiled.ok:
        return compiled.errors
    all_ids = [s["id"] for s in compiled.manifest["suites"]]
    for sid in wanted:
        suite = compiled.suite(sid)
        if suite is None:
            errors.append(f"测试套不存在: {sid}（计划 {plan_id} 的测试套: {', '.join(all_ids)}）")
        elif not suite["execute"]:
            errors.append(f"测试套 {sid} 已停用（execute=\"否\"），不能用 --suite 执行")
    if expect_digest and expect_digest != compiled.digest:
        errors.append(f"计划 digest 不一致: 期望 {expect_digest}，当前 {compiled.digest}"
                      f"（计划 / 模型 / 用例 / 业务模型已变化，请重新 rodski plan compile）")
    if errors:
        return errors

    args._compiled_plan = compiled
    if not compiled.manifest["implicit_suite"]:
        # 隐式计划只有 default 一个套，--suite default 等于不过滤
        args._suite_filter = list(dict.fromkeys(wanted)) or None
        args._plan_meta["suites"] = ",".join(args._suite_filter or all_ids)
    args._plan_meta["digest"] = compiled.digest
    return []


def _precheck_data_driven(plan_path: Path, case_path: Path, module_dir: Path, args=None) -> List[str]:
    """计划中数据驱动配置与实例过滤的执行前校验（v11.9.0，CORE §7.8.8）；计划本身无效时交给后续流程报错。"""
    try:
        from ..core.plan_parser import PlanParser
        from ..core.case_parser import CaseParser
        from ..core import data_driven
    except ImportError:
        from rodski.core.plan_parser import PlanParser
        from rodski.core.case_parser import CaseParser
        from rodski.core import data_driven
    try:
        plan = PlanParser(str(plan_path)).parse_plan()
    except Exception:
        return []
    filters = _data_id_filters(args) if args is not None else {"include": [], "exclude": []}
    if not data_driven.plan_data_driven_entries(plan) and not (filters["include"] or filters["exclude"]):
        return []
    try:
        cases = CaseParser(str(case_path)).parse_cases()
    except Exception as e:  # noqa: BLE001 - 用例解析失败同样在副作用之前报出
        return [f"解析用例失败，无法校验数据驱动配置: {e}"]
    try:
        errors = data_driven.precheck_plan(plan, cases, module_dir)
        if errors:
            return errors
        errors, warnings = data_driven.check_instance_filters(
            plan, cases, module_dir, filters["include"], filters["exclude"])
        for line in warnings:
            print(f"[WARN] {line}", file=sys.stderr)
        return errors
    except data_driven.DataDrivenError as e:
        return e.errors


def _print_data_driven_dry_run(plan: Dict[str, Any], cases: List[Dict[str, Any]], selection: Dict[str, Any],
                               module_dir: Optional[Path], filters: Dict[str, List[str]]) -> None:
    """--dry-run 时列出数据驱动实例（v11.9.0）：实例 ID、实例标题与替换内容。"""
    try:
        from ..core import data_driven
    except ImportError:
        from rodski.core import data_driven
    if module_dir is None or not data_driven.plan_data_driven_entries(plan):
        return
    skips = {}
    for entry in (selection or {}).get("skipped", []) or []:
        if entry.get("type") == "case":
            uid = f"{entry.get('case_file', '')}::{entry.get('case_id', '')}"
            skips[uid] = entry.get("reason", "")
    expanded = data_driven.expand_plan_cases(plan, list(cases), skips, module_dir,
                                             include=filters.get("include") or (),
                                             exclude=filters.get("exclude") or ())
    instances = [c for c in expanded if c.get("_data_driven")]
    print(f"\n  数据驱动实例（{len(instances)} 个）:")
    for inst in instances:
        dd = inst["_data_driven"]
        title = f"  {dd['instance_title']}" if dd.get("instance_title") else ""
        print(f"    {inst['case_id']}{title}  ← {dd['driver']}  替换: {dd['replacements'] or '（无，沿用基础 DataID）'}")


def _data_id_filters(args) -> Dict[str, List[str]]:
    try:
        from ..core.data_driven import parse_id_list
    except ImportError:
        from rodski.core.data_driven import parse_id_list
    return {
        "include": parse_id_list(getattr(args, "data_id", None)),
        "exclude": parse_id_list(getattr(args, "exclude_data_id", None)),
    }


def _has_active_selector(selector_filters: Dict[str, Any]) -> bool:
    """判断 selector_filters 中是否有任何活跃的过滤条件。"""
    for k in ("filter_tags", "filter_group", "exclude_tags", "filter_priority"):
        v = selector_filters.get(k)
        if v is None:
            continue
        if isinstance(v, (list, tuple)):
            if len(v) > 0:
                return True
        elif v:
            return True
    return False


def _print_selector_dry_run_selection(selection: Dict[str, List[Dict[str, Any]]]) -> None:
    """Print selector-based selection details for dry-run (no stale section)."""
    print(f"\n[Dry Run] Selector 选择:")

    print("  Selected:")
    for entry in selection.get('selected', []) or []:
        entry_type = entry.get('type')
        if entry_type == 'case':
            print(f"    case {entry.get('case_id')} ({entry.get('reason', '')})")
        elif entry_type == 'scenario':
            print(f"    case {entry.get('case_id')} scenario {entry.get('scenario_id')} ({entry.get('reason', '')})")
    if not selection.get('selected'):
        print("    (none)")

    print("  Skipped:")
    for entry in selection.get('skipped', []) or []:
        entry_type = entry.get('type')
        if entry_type == 'case':
            print(f"    case {entry.get('case_id')} ({entry.get('reason', '')})")
        elif entry_type == 'scenario':
            print(f"    case {entry.get('case_id')} scenario {entry.get('scenario_id')} ({entry.get('reason', '')})")
    if not selection.get('skipped'):
        print("    (none)")


def _print_plan_dry_run_selection(plan, selection) -> None:
    """Print explicit plan selection details for dry-run."""
    print(f"\n[Dry Run] 测试计划选择:")
    print(f"  Plan: {plan.get('id', '')} (kind={plan.get('kind', '')}, default_execute={plan.get('default_execute', '')})")

    def _format_case_ref(entry):
        """Format case reference with file path when available (v11.5.0)."""
        case_file = entry.get('case_file', '')
        case_id = entry.get('case_id', '')
        ref = f"{case_file}::{case_id}" if case_file else case_id
        if entry.get('suite'):
            ref = f"[{entry['suite']}] {ref}"   # v11.11.0 测试套归属
        return ref

    print("  Selected:")
    for entry in selection.get('selected', []) or []:
        entry_type = entry.get('type')
        case_ref = _format_case_ref(entry)
        if entry_type == 'case':
            print(f"    case {case_ref} ({entry.get('reason', '')})")
        elif entry_type == 'scenario':
            print(f"    case {case_ref} scenario {entry.get('scenario_id')} ({entry.get('reason', '')})")
        elif entry_type == 'step':
            print(
                f"    case {case_ref} scenario {entry.get('scenario_id')} "
                f"step {entry.get('step_no')} ({entry.get('reason', '')})"
            )
    if not selection.get('selected'):
        print("    (none)")

    print("  Skipped:")
    for entry in selection.get('skipped', []) or []:
        entry_type = entry.get('type')
        case_ref = _format_case_ref(entry)
        if entry_type == 'case':
            print(f"    case {case_ref} ({entry.get('reason', '')})")
        elif entry_type == 'scenario':
            print(f"    case {case_ref} scenario {entry.get('scenario_id')} ({entry.get('reason', '')})")
        elif entry_type == 'step':
            print(
                f"    case {case_ref} scenario {entry.get('scenario_id')} "
                f"step {entry.get('step_no')} ({entry.get('reason', '')})"
            )
    if not selection.get('skipped'):
        print("    (none)")

    print("  Stale references:")
    for entry in selection.get('stale_references', []) or []:
        entry_type = entry.get('type')
        if entry_type == 'case_dir':
            # case_dir stale reference
            print(f"    case_dir {entry.get('path', '')} ({entry.get('reason', '')})")
        else:
            # case/scenario/step stale reference
            case_file = entry.get('case_file', '')
            case_id = entry.get('case_id', '')
            case_ref = f"{case_file}::{case_id}" if case_file else case_id
            if entry_type == 'case':
                print(f"    case {case_ref} ({entry.get('reason', '')})")
            elif entry_type == 'scenario':
                print(f"    case {case_ref} scenario {entry.get('scenario_id')} ({entry.get('reason', '')})")
            elif entry_type == 'step':
                print(
                    f"    case {case_ref} scenario {entry.get('scenario_id')} "
                    f"step {entry.get('step_no')} ({entry.get('reason', '')})"
                )
    if not selection.get('stale_references'):
        print("    (none)")


def _handle_execute(case_path: Path, module_dir: Path, args, plan_path: Optional[Path] = None, selector_filters: Optional[Dict[str, Any]] = None, needs_browser: bool = True) -> int:
    """实际执行测试用例"""
    try:
        from ..core.ski_executor import SKIExecutor
        from ..core.diagnosis_engine import DiagnosisEngine
        from ..core.config_manager import ConfigManager
        from ..drivers.playwright_driver import PlaywrightDriver
        from ..core.json_formatter import JSONFormatter
        from ..core.runtime_control import RuntimeCommandQueue
    except ImportError:
        from rodski.core.ski_executor import SKIExecutor
        from rodski.core.diagnosis_engine import DiagnosisEngine
        from rodski.core.config_manager import ConfigManager
        from rodski.drivers.playwright_driver import PlaywrightDriver
        from rodski.core.json_formatter import JSONFormatter
        from rodski.core.runtime_control import RuntimeCommandQueue
    import time

    headless = getattr(args, "headless", False)
    browser = getattr(args, "browser", "chromium")
    output_format = getattr(args, "output_format", "text")
    insert_steps = getattr(args, "insert_steps", None)

    # 使用已构建的 selector 过滤参数
    if selector_filters is None:
        selector_filters = _build_selector_filters(args)

    # v11.6.0 P4：--workers N（N>1）按用例文件并行；不适用的场景回落顺序执行并说明原因
    workers = getattr(args, "workers", None)
    if isinstance(workers, int) and workers > 1:
        parallel_tasks, fallback_reason = _plan_parallel(case_path, module_dir, args, plan_path)
        if fallback_reason:
            print(f"提示: --workers {workers} 未生效（{fallback_reason}），按顺序执行")
        else:
            return _handle_parallel_execute(
                case_path, module_dir, args, workers, parallel_tasks,
                plan_path=plan_path, selector_filters=selector_filters, needs_browser=needs_browser,
            )

    filter_tags = selector_filters["filter_tags"]
    filter_group = selector_filters["filter_group"]
    filter_priority = selector_filters["filter_priority"]
    exclude_tags = selector_filters["exclude_tags"]

    config = _apply_session_evidence_args(_apply_recording_args(ConfigManager(), args), args)

    cdp_endpoint = getattr(args, "cdp_endpoint", None)

    # --coverage：每创建一个 web 驱动实例即开启采集，run 结束后统一 stop 并聚合导出
    enable_coverage = bool(getattr(args, "coverage", False))
    coverage_drivers: List[Any] = []

    def create_driver(driver_type: str = "web", **kwargs):
        if driver_type in ("", "web"):
            if not needs_browser:
                return None
            if cdp_endpoint:
                # CDP 附加模式：headless/browser 由远端浏览器决定，此处不生效
                endpoint = _normalize_cdp_endpoint(cdp_endpoint)
                print(f"附加模式: 连接远程调试浏览器 {endpoint}"
                      f"（headless={headless}, browser={browser} 不生效）")
                web_driver = PlaywrightDriver(cdp_endpoint=endpoint)
            else:
                web_driver = PlaywrightDriver(headless=headless, browser=browser)
            if enable_coverage and hasattr(web_driver, "start_js_coverage"):
                web_driver.start_js_coverage()
                coverage_drivers.append(web_driver)
            return web_driver
        try:
            from ..core.driver_factory import DriverFactory
        except ImportError:
            from rodski.core.driver_factory import DriverFactory
        return DriverFactory.get_driver(driver_type, **kwargs)

    driver = create_driver("web")
    executor = None
    start_time = time.time()
    runtime_control = RuntimeCommandQueue() if insert_steps else None

    # observability：--trace 显式开启，--report html 也顺带采集性能数据
    enable_trace = bool(getattr(args, "trace", False)) or "html" in _report_formats(args)

    # REQ-012: 初始化调试会话
    debug_enabled = (
        getattr(args, "break_at", None) is not None
        or getattr(args, "start_from", None) is not None
        or getattr(args, "stop_at", None) is not None
        or getattr(args, "step_mode", False)
    )
    if debug_enabled:
        try:
            from ..core.debug_session import get_debug_session
            from ..core.breakpoint_manager import parse_breakpoints_from_args
        except ImportError:
            from rodski.core.debug_session import get_debug_session
            from rodski.core.breakpoint_manager import parse_breakpoints_from_args

        debug_session = get_debug_session()
        breakpoints = parse_breakpoints_from_args(getattr(args, "break_at", None))
        debug_session.enable(
            breakpoints=breakpoints,
            start_from=getattr(args, "start_from", None),
            stop_at=getattr(args, "stop_at", None),
            step_mode=getattr(args, "step_mode", False),
        )
        logger.info(f"[Debug] Enabled with {len(breakpoints)} breakpoints")

    try:
        executor = SKIExecutor(
            str(case_path),
            driver,
            config=config,
            driver_factory=create_driver,
            module_dir=str(module_dir),
            runtime_control=runtime_control,
            enable_trace=enable_trace,
            hooks=getattr(args, "_executor_hooks", None),
            diagnosis_engine=DiagnosisEngine(),
            debug_session=debug_session if debug_enabled else None,
        )
        executor.by_description = bool(getattr(args, "by_description", False))
        executor.roam_enabled = bool(getattr(args, "roam", False))
        executor.roam_mode = getattr(args, "roam_mode", None) or "batch_just_passed"
        executor.roam_case_id = getattr(args, "roam_case_id", None)
        _apply_mobile_cli_overrides(executor, module_dir, args)
        executor.selector_filters = {
            "filter_tags": filter_tags,
            "filter_group": filter_group,
            "filter_priority": filter_priority,
            "exclude_tags": exclude_tags,
            "filter_case_ids": selector_filters.get("filter_case_ids"),
        }
        if plan_path is not None:
            executor.plan_path = str(plan_path)
        # v11.11.0 测试套：--suite 过滤；summary 记 plan_id / suites / digest
        executor.suite_filter = getattr(args, "_suite_filter", None)
        executor.result_writer.run_meta.update(getattr(args, "_plan_meta", None) or {})
        executor.data_id_filters = _data_id_filters(args)
        if getattr(args, "debug", False):
            executor.debug_mode = True

        # 处理插入步骤
        if insert_steps and runtime_control:
            steps = []
            for step_spec in insert_steps:
                parts = step_spec.split(',', 2)
                if len(parts) >= 1:
                    steps.append({
                        'action': parts[0].strip(),
                        'model': parts[1].strip() if len(parts) > 1 else '',
                        'data': parts[2].strip() if len(parts) > 2 else '',
                    })
            if steps:
                runtime_control.insert(steps)
                print(f"已插入 {len(steps)} 个动态步骤")

        if output_format == "text":
            print("-" * 60)

        results = executor.execute_all_cases(
            filter_tags=filter_tags,
            filter_priority=filter_priority,
            exclude_tags=exclude_tags,
            filter_case_ids=selector_filters.get("filter_case_ids"),
        )
        # SREQ-012 C-3：解密得到的明文不进 JSON / --output / 汇总
        from rodski.core.secret_store import mask_value as _mask_secret_values
        results = _mask_secret_values(results)
        duration = time.time() - start_time

        # v8.2.0 Hooks 机制：on_run_end 外部命令 hook（不影响退出码，仅通知）
        _hooks_cfg = getattr(args, "_hooks_config", None)
        if _hooks_cfg and _hooks_cfg.get("on_run_end"):
            try:
                from ..core.hooks_runner import run_external_hook
            except ImportError:
                from rodski.core.hooks_runner import run_external_hook
            _total = len(results)
            _passed = sum(1 for r in results if r.get('status', '').upper() == 'PASS')
            _failed = sum(1 for r in results if r.get('status', '').upper() == 'FAIL')
            _errors = sum(1 for r in results if r.get('status', '').upper() == 'ERROR')
            run_external_hook(
                "on_run_end",
                {
                    **getattr(args, "_hook_context", {}),
                    "case_path": str(case_path),
                    "total": _total,
                    "passed": _passed,
                    "failed": _failed,
                    "errors": _errors,
                    "skipped": sum(
                        1 for r in results if r.get('status', '').upper() == 'SKIP'
                    ),
                    "duration": duration,
                    "status": "passed" if _failed + _errors == 0 else "failed",
                    "compliance": getattr(
                        args, "_compliance_audit", _default_compliance_audit()
                    ),
                },
                _hooks_cfg["on_run_end"],
            )

        # observability：导出 trace.json 到本次 run 结果目录
        if enable_trace:
            _export_trace(executor, output_format)

        # --coverage：停止采集并导出 coverage.json 到本次 run 结果目录
        if enable_coverage:
            _export_coverage(executor, coverage_drivers, getattr(args, "coverage_output", None), output_format)

        # v11.6.0 --report junit：由本次 result.xml 生成 junit.xml（文本 / JSON 输出都生成）
        if "junit" in _report_formats(args):
            _write_junit_report(getattr(getattr(executor, "result_writer", None), "current_run_dir", None),
                                output_format)

        if output_format == "json":
            output = JSONFormatter.format_success(results, duration)
            output["compliance"] = getattr(
                args, "_compliance_audit", _default_compliance_audit()
            )
            print(JSONFormatter.to_json(output, pretty=True))
            return output["exit_code"]

        # Text format output
        print("-" * 60)
        total = len(results)
        passed = sum(1 for r in results if r.get('status', '').upper() == 'PASS')
        failed = sum(1 for r in results if r.get('status', '').upper() == 'FAIL')
        errors = sum(1 for r in results if r.get('status', '').upper() == 'ERROR')
        skipped = sum(1 for r in results if r.get('status', '').upper() == 'SKIP')

        print(f"执行完成: {passed}/{total} 通过, {failed} 失败" + (f", {errors} 异常" if errors else "")
              + (f", {skipped} 跳过" if skipped else ""))

        if failed + errors > 0:
            print(f"\n失败用例:")
            for r in results:
                if r.get('status', '').upper() in ('FAIL', 'ERROR'):
                    print(f"  - {r.get('case_id')}: {r.get('error', '未知错误')}")

        if args.output:
            import json
            output_path = Path(args.output)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps({
                "summary": {"total": total, "passed": passed, "failed": failed, "errors": errors},
                "results": results,
            }, indent=2, ensure_ascii=False))
            print(f"报告已保存: {args.output}")

        # --report html: 执行完毕后自动生成 HTML 报告
        if "html" in _report_formats(args):
            perf_metrics = None
            if enable_trace and getattr(executor, "_metrics", None) is not None:
                perf_metrics = executor._metrics.get_summary()
            # 报告写入本次 run 结果目录，使 screenshots/ recordings/ 相对路径可解析
            run_dir = getattr(getattr(executor, "result_writer", None), "current_run_dir", None)
            run_meta = getattr(getattr(executor, "result_writer", None), "run_meta", None)
            _generate_post_run_report(results, total, passed, failed, duration, perf_metrics,
                                      output_dir=str(run_dir) if run_dir else None,
                                      run_meta=run_meta if isinstance(run_meta, dict) else None)

        # v11.13.0：ERROR（如 gui-agent 无法给出结论）与 FAIL 一样计入退出码（退出码只有 0 / 1）
        return 0 if failed + errors == 0 else 1

    except Exception as e:
        if output_format == "json":
            error_output = JSONFormatter.format_error(e)
            error_output["compliance"] = getattr(
                args, "_compliance_audit", _default_compliance_audit()
            )
            print(JSONFormatter.to_json(error_output, pretty=True), file=sys.stderr)
            return error_output["exit_code"]

        print(f"执行错误: {e}", file=sys.stderr)
        if getattr(args, "verbose", False):
            import traceback
            traceback.print_exc()
        return 1
    finally:
        if executor:
            executor.close()
        elif driver:
            try:
                driver.close()
            except Exception:
                pass


def _write_junit_report(run_dir, output_format: str = "text") -> Optional[Path]:
    """v11.6.0 --report junit：由运行目录的 result.xml 生成 junit.xml；失败只告警，不影响退出码。"""
    if not run_dir:
        print("警告: 未找到本次运行目录，跳过 JUnit 报告", file=sys.stderr)
        return None
    try:
        try:
            from ..report.junit import write_junit_report
        except ImportError:
            from rodski.report.junit import write_junit_report
        path = write_junit_report(run_dir)
    except Exception as e:  # noqa: BLE001
        print(f"警告: JUnit 报告生成失败: {e}", file=sys.stderr)
        return None
    if output_format == "text":
        print(f"JUnit 报告已生成: {path}")
    return path


# 不能并行的场景：移动端 / 桌面端驱动共享一台设备或一块屏幕（多设备走 rodski queue）
_PARALLEL_UNSUPPORTED_DRIVERS = {"android", "ios", "harmony", "mobile", "windows", "macos", "other", "gui_agent"}


def _plan_parallel(case_path: Path, module_dir: Path, args, plan_path: Optional[Path] = None):
    """v11.6.0 --workers：列出可调度的用例文件；返回 (tasks, 回落顺序执行的原因或 None)。"""
    for attr, flag in (("cdp_endpoint", "--cdp"), ("insert_steps", "--insert-step"), ("debug", "--debug"),
                       ("roam", "--roam"), ("trace", "--trace"), ("coverage", "--coverage")):
        if getattr(args, attr, None):
            return [], f"{flag} 需要单进程执行，暂不支持与 --workers 同用"
    # 进程内 hook（函数对象）无法带进 worker 进程；只有 on_case_failure 外部命令 hook 会在
    # worker 内按配置重建，其余 hook 存在时回落顺序执行，避免静默失效
    in_process_hooks = sorted(
        k for k, v in (getattr(args, "_executor_hooks", None) or {}).items()
        if v and k != "on_case_failure"
    )
    if in_process_hooks:
        return [], f"进程内 hook（{', '.join(in_process_hooks)}）无法带进 worker 进程"
    if plan_path is not None and not getattr(args, "model", None):
        return _plan_parallel_from_manifest(case_path, module_dir, args, plan_path)
    compiled = getattr(args, "_compiled_plan", None)
    if plan_path is not None and compiled is not None and not compiled.manifest["implicit_suite"]:
        # 测试套清单按模块 model.xml 编译，--model 换了模型时能力判断不再可信：不按套并发
        return [], "--model 与测试套计划同用时不按套并发（清单按模块 model.xml 编译）"
    model_path = Path(args.model) if getattr(args, "model", None) else module_dir / "model" / "model.xml"
    drivers = set(_model_driver_types(model_path).values()) & _PARALLEL_UNSUPPORTED_DRIVERS
    if drivers:
        return [], f"模块含 {'/'.join(sorted(drivers))} 驱动模型，--workers 只作用于 Web / 接口 / DB 用例"
    try:
        from ..core.parallel_runner import discover_case_file_tasks
    except ImportError:
        from rodski.core.parallel_runner import discover_case_file_tasks
    tasks = discover_case_file_tasks(case_path, module_dir)
    for t in tasks:
        try:
            text = Path(t["path"]).read_text(encoding="utf-8", errors="ignore").lower()
        except OSError:
            continue
        if "app://android/" in text or "app://ios/" in text or "app://harmony/" in text:
            return [], f"{t['case_file']} 是移动端 App 用例，--workers 只作用于 Web / 接口 / DB 用例"
        if "<gui_step" in text or "<description" in text:
            # v11.13.0：gui-agent 操作整块屏幕，同机不能并发
            return [], f"{t['case_file']} 含 gui-agent 步骤（<gui_step> / <description>），--workers 只作用于 Web / 接口 / DB 用例"
    if len(tasks) <= 1:
        return tasks, "只有 1 个用例文件，调度单位是用例文件"
    return tasks, None


def _plan_parallel_from_manifest(case_path: Path, module_dir: Path, args, plan_path: Path):
    """计划模式的 --workers（v11.11.0）：只看计划选中的用例。

    - 计划写了 ``<suite>``：调度单位是测试套（一套一 worker，套内顺序），并发上限
      min(--workers, max_parallel, 启用套数)；返回 ``SuiteTask`` 列表。
    - 隐式计划：调度单位仍是用例文件，但只取计划选中（含 SKIP）的文件；能力判断看选中用例，
      不再因模块里其他用例的移动端 / 桌面模型整体回落。
    """
    try:
        from ..core import plan_suites
        from ..core.parallel_runner import SuiteTask, discover_case_file_tasks
    except ImportError:
        from rodski.core import plan_suites
        from rodski.core.parallel_runner import SuiteTask, discover_case_file_tasks

    compiled = getattr(args, "_compiled_plan", None)
    if compiled is None:
        compiled = plan_suites.compile_plan(module_dir, plan_path.stem, platform=getattr(args, "platform", None),
                                            allow_cross_platform=getattr(args, "allow_cross_platform_plan", False))
        if not compiled.ok:
            return [], f"计划编译失败: {'；'.join(compiled.errors)}"
        args._compiled_plan = compiled
    manifest = compiled.manifest
    # 只看本次会执行的套（--suite 过滤后、启用的）：未选中的 Android 套不应让 Web 套回落顺序执行
    wanted = set(getattr(args, "_suite_filter", None) or [])
    running = [s for s in manifest["suites"] if s["execute"] and (not wanted or s["id"] in wanted)]
    caps = sorted({c for s in running for c in s["requires"]} - {"web"})
    if caps:
        return [], f"计划选中的用例需要 {'/'.join(caps)} 执行器，--workers 只作用于 Web / 接口 / DB 用例"

    if not manifest["implicit_suite"]:
        tasks = []
        for suite in manifest["suites"]:
            if wanted and suite["id"] not in wanted:
                continue
            skipped = [] if suite["execute"] else [
                s for s in manifest["skipped"] if s.get("suite_id") == suite["id"]]
            tasks.append(SuiteTask(suite_id=suite["id"], execute=suite["execute"], weight=suite["weight"],
                                   cases=suite["cases"], skipped=skipped))
        active = [t for t in tasks if t["execute"]]
        if len(active) <= 1:
            return tasks, "只有 1 个启用的测试套，调度单位是测试套"
        return tasks, None

    files = {c["case_file"] for s in manifest["suites"] for c in s["cases"]}
    files.update(s["case_file"] for s in manifest["skipped"])
    tasks = [t for t in discover_case_file_tasks(case_path, module_dir) if t["case_file"] in files]
    if len(tasks) <= 1:
        return tasks, "只有 1 个用例文件，调度单位是用例文件"
    return tasks, None


def _handle_parallel_execute(case_path: Path, module_dir: Path, args, workers: int, tasks,
                             plan_path: Optional[Path] = None,
                             selector_filters: Optional[Dict[str, Any]] = None,
                             needs_browser: bool = True) -> int:
    """v11.6.0 P4：按用例文件分给 N 个 worker 进程并行执行，结果合并到同一个运行目录。"""
    import json
    import time
    try:
        from ..core.config_manager import ConfigManager
        from ..core.global_value_parser import GlobalValueParser
        from ..core.json_formatter import JSONFormatter
        from ..core.parallel_runner import run_parallel
        from ..core.result_writer import ResultWriter
        from ..core.session_mode import resolve_evidence_mode, resolve_session_mode, validate_default_values
    except ImportError:
        from rodski.core.config_manager import ConfigManager
        from rodski.core.global_value_parser import GlobalValueParser
        from rodski.core.json_formatter import JSONFormatter
        from rodski.core.parallel_runner import run_parallel
        from rodski.core.result_writer import ResultWriter
        from rodski.core.session_mode import resolve_evidence_mode, resolve_session_mode, validate_default_values

    output_format = getattr(args, "output_format", "text")
    start_time = time.time()
    config = _apply_session_evidence_args(_apply_recording_args(ConfigManager(), args), args)

    # 校验先于副作用：会话 / 记录模式取值非法时，在创建运行目录、启动任何 worker 之前报错
    try:
        global_vars = GlobalValueParser(str(module_dir / "data" / "globalvalue.xml")).parse()
        validate_default_values(global_vars)
        session_mode = resolve_session_mode(config.get("session_mode"), global_vars)
        evidence_mode = resolve_evidence_mode(config.get("evidence_mode"), global_vars)
    except ValueError as e:
        print(f"执行错误: {e}", file=sys.stderr)
        return 1

    writer = ResultWriter(str(module_dir / "result"))
    writer.run_meta = {"evidence_mode": evidence_mode, "session_mode": session_mode}
    writer.run_meta.update(getattr(args, "_plan_meta", None) or {})
    writer._init_run_dir()
    run_dir = writer.current_run_dir

    hooks_cfg = getattr(args, "_hooks_config", None) or {}
    worker_options = json.loads(json.dumps({
        "headless": bool(getattr(args, "headless", False)),
        "browser": getattr(args, "browser", "chromium") or "chromium",
        "needs_browser": needs_browser,
        "config_overrides": {k: config.config[k] for k in ("recording", "session_mode", "evidence_mode")
                             if k in config.config},
        "plan_path": str(plan_path) if plan_path else None,
        "selector_filters": selector_filters or {},
        "data_id_filters": _data_id_filters(args),
        "by_description": bool(getattr(args, "by_description", False)),
        "on_case_failure_specs": hooks_cfg.get("on_case_failure"),
        "hook_context": getattr(args, "_hook_context", {}) or {},
    }, default=str))

    suite_mode = bool(tasks) and "suite_id" in tasks[0]
    if suite_mode:
        # v11.11.0：一套一 worker，并发 = min(--workers, max_parallel, 启用套数)（CORE §7.9.4）
        active = [t for t in tasks if t.get("execute", True)]
        compiled = getattr(args, "_compiled_plan", None)
        max_parallel = compiled.manifest.get("max_parallel") if compiled is not None else None
        n_workers = min(workers, len(active), max_parallel or len(active))
        msg = (f"并行执行: {n_workers} 个 worker，{len(active)} 个测试套（套内顺序执行"
               + (f"，max_parallel={max_parallel}" if max_parallel else "") + f"），结果目录 {run_dir}")
    else:
        n_workers = min(workers, len(tasks))
        msg = (f"并行执行: {n_workers} 个 worker，{len(tasks)} 个用例文件（同一文件内顺序执行），"
               f"结果目录 {run_dir}")
    logger.info(msg)
    if output_format == "text":
        print(msg)
        print("-" * 60)

    def _on_worker_done(out: Dict[str, Any]) -> None:
        res = out.get("results") or []
        ok = sum(1 for r in res if str(r.get("status", "")).upper() == "PASS")
        unit = (f"测试套 {','.join(out['suite_filter'])}" if out.get("suite_filter")
                else f"{len(out.get('case_files') or [])} 个文件")
        line = f"[worker {out.get('worker_id')}] 完成 {unit}，{ok}/{len(res)} 通过（{out.get('seconds', 0)}s）"
        if out.get("error"):
            line += f"，异常: {out['error']}"
        logger.info(line)
        if output_format == "text":
            print(line)

    try:
        results, _outputs = run_parallel(case_path, module_dir, n_workers, run_dir, worker_options,
                                         tasks=tasks, on_worker_done=_on_worker_done)
        from rodski.core.secret_store import mask_value as _mask_secret_values
        results = _mask_secret_values(results)
        writer.write_results(results)
    except Exception as e:  # noqa: BLE001
        if output_format == "json":
            error_output = JSONFormatter.format_error(e)
            error_output["compliance"] = getattr(args, "_compliance_audit", _default_compliance_audit())
            print(JSONFormatter.to_json(error_output, pretty=True), file=sys.stderr)
            return error_output["exit_code"]
        print(f"执行错误: {e}", file=sys.stderr)
        return 1
    duration = time.time() - start_time

    total = len(results)
    passed = sum(1 for r in results if str(r.get("status", "")).upper() == "PASS")
    failed = sum(1 for r in results if str(r.get("status", "")).upper() == "FAIL")
    errors = sum(1 for r in results if str(r.get("status", "")).upper() == "ERROR")
    skipped = sum(1 for r in results if str(r.get("status", "")).upper() == "SKIP")

    if hooks_cfg.get("on_run_end"):
        try:
            from ..core.hooks_runner import run_external_hook
        except ImportError:
            from rodski.core.hooks_runner import run_external_hook
        run_external_hook("on_run_end", {
            **getattr(args, "_hook_context", {}),
            "case_path": str(case_path), "total": total, "passed": passed, "failed": failed,
            "errors": errors, "skipped": skipped, "duration": duration,
            "status": "passed" if failed + errors == 0 else "failed",
            "compliance": getattr(args, "_compliance_audit", _default_compliance_audit()),
        }, hooks_cfg["on_run_end"])

    if "junit" in _report_formats(args):
        _write_junit_report(run_dir, output_format)

    if output_format == "json":
        output = JSONFormatter.format_success(results, duration)
        output["compliance"] = getattr(args, "_compliance_audit", _default_compliance_audit())
        print(JSONFormatter.to_json(output, pretty=True))
        return output["exit_code"]

    print("-" * 60)
    print(f"执行完成: {passed}/{total} 通过, {failed} 失败" + (f", {errors} 异常" if errors else "")
          + (f", {skipped} 跳过" if skipped else "")
          + f"（--workers {n_workers}，耗时 {duration:.1f}s）")
    if failed + errors > 0:
        print("\n失败用例:")
        for r in results:
            if str(r.get("status", "")).upper() in ("FAIL", "ERROR"):
                print(f"  - {r.get('case_file', '')}::{r.get('case_id')}: {r.get('error', '未知错误')}")

    if getattr(args, "output", None):
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps({
            "summary": {"total": total, "passed": passed, "failed": failed, "errors": errors},
            "results": results,
        }, indent=2, ensure_ascii=False))
        print(f"报告已保存: {args.output}")

    if "html" in _report_formats(args):
        _generate_post_run_report(results, total, passed, failed, duration, None, output_dir=str(run_dir),
                                  run_meta=writer.run_meta)

    return 0 if failed + errors == 0 else 1


def _export_trace(executor, output_format="text"):
    """导出 observability trace + metrics 到本次 run 结果目录的 trace.json。

    导出失败不影响 run 主流程退出码。
    """
    try:
        try:
            from observability import JsonExporter
        except ImportError:
            from rodski.observability import JsonExporter
        tracer = getattr(executor, "_tracer", None)
        metrics = getattr(executor, "_metrics", None)
        if tracer is None:
            return
        run_dir = getattr(getattr(executor, "result_writer", None), "current_run_dir", None)
        if not run_dir:
            return
        out_path = str(Path(run_dir) / "trace.json")
        JsonExporter.export_to_file(out_path, tracer=tracer, collector=metrics)
        if output_format == "text":
            print(f"trace 已导出: {out_path}")
    except Exception as e:
        print(f"警告: trace 导出失败: {e}", file=sys.stderr)


def _export_coverage(executor, coverage_drivers: List[Any], coverage_output: Optional[str], output_format="text"):
    """停止 JS 覆盖率采集，聚合所有驱动实例的结果并导出到 coverage.json。

    - 逐个驱动调用 stop_js_coverage()，聚合原始 entry 列表
    - 计算每个文件的覆盖率百分比及整体平均值
    - 默认写入本次 run 结果目录下的 coverage.json，--coverage-output 可覆盖路径

    导出失败不影响 run 主流程退出码。
    """
    try:
        raw_entries: List[Dict[str, Any]] = []
        for web_driver in coverage_drivers:
            stop_fn = getattr(web_driver, "stop_js_coverage", None)
            if stop_fn is None:
                continue
            try:
                raw_entries.extend(stop_fn() or [])
            except Exception as e:
                logger.warning(f"停止覆盖率采集失败: {e}")

        files = []
        total_pct = 0.0
        for entry in raw_entries:
            source = entry.get("source") if entry.get("source") is not None else entry.get("text")
            if not source:
                continue
            total_bytes = len(source)
            if total_bytes == 0:
                continue
            used_bytes = sum(
                max(0, r.get("end", 0) - r.get("start", 0))
                for r in entry.get("ranges", []) or []
            )
            covered_pct = used_bytes / total_bytes * 100
            total_pct += covered_pct
            files.append({
                "url": entry.get("url", ""),
                "covered_pct": round(covered_pct, 1),
                "used_bytes": used_bytes,
                "total_bytes": total_bytes,
            })

        report = {
            "summary": {
                "total_files": len(files),
                "average_coverage_pct": round(total_pct / len(files), 1) if files else 0.0,
            },
            "files": files,
        }

        if coverage_output:
            out_path = Path(coverage_output)
        else:
            run_dir = getattr(getattr(executor, "result_writer", None), "current_run_dir", None)
            if not run_dir:
                return
            out_path = Path(run_dir) / "coverage.json"

        out_path.parent.mkdir(parents=True, exist_ok=True)
        import json
        out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

        if output_format == "text":
            print(f"覆盖率报告已导出: {out_path} (平均覆盖率: {report['summary']['average_coverage_pct']}%)")
    except Exception as e:
        print(f"警告: 覆盖率导出失败: {e}", file=sys.stderr)


def _print_load_summary(stats, elapsed: float = 0) -> None:
    """将压测摘要指标打印到终端。"""
    data = stats.summary()
    total_req   = data.get("total_requests", 0)
    error_rate  = data.get("error_rate_pct", 0.0)
    rps_avg     = data.get("rps_avg", 0.0)
    p50         = data.get("p50_ms", 0)
    p95         = data.get("p95_ms", 0)
    p99         = data.get("p99_ms", 0)
    print("\n" + "=" * 60)
    print("压测结果摘要")
    print("=" * 60)
    print(f"  总请求数   : {total_req}")
    print(f"  错误率     : {error_rate:.2f}%")
    print(f"  平均 RPS   : {rps_avg:.2f}")
    print(f"  P50 延迟   : {p50} ms")
    print(f"  P95 延迟   : {p95} ms")
    print(f"  P99 延迟   : {p99} ms")
    if elapsed:
        print(f"  总耗时     : {elapsed:.1f}s")
    print("=" * 60)


def _handle_load_run(plan_path: Path, module_dir: Path, args) -> int:
    """执行压测计划（plan kind=load）。"""
    # 1. 检查 locust 是否安装
    try:
        import locust  # noqa: F401
    except ImportError:
        print("错误: 压测模式需要 locust，请先安装：", file=sys.stderr)
        print("  pip install locust", file=sys.stderr)
        return 1

    import time

    try:
        from ..core.plan_parser import PlanParser
        from ..load.context import SharedLoadContext
        from ..load.compiler import LoadCompiler
        from ..load.locust_engine import LocustLoadEngine
        from ..load.result_writer import LoadResultWriter
    except ImportError:
        try:
            from rodski.core.plan_parser import PlanParser  # type: ignore[no-redef]
            from rodski.load.context import SharedLoadContext  # type: ignore[no-redef]
            from rodski.load.compiler import LoadCompiler  # type: ignore[no-redef]
            from rodski.load.locust_engine import LocustLoadEngine  # type: ignore[no-redef]
            from rodski.load.result_writer import LoadResultWriter  # type: ignore[no-redef]
        except ImportError:
            from rodski.core.plan_parser import PlanParser  # type: ignore[no-redef]
            from load.context import SharedLoadContext  # type: ignore[no-redef]
            from load.compiler import LoadCompiler  # type: ignore[no-redef]
            from load.locust_engine import LocustLoadEngine  # type: ignore[no-redef]
            from load.result_writer import LoadResultWriter  # type: ignore[no-redef]

    # 2. 解析 plan
    try:
        parser = PlanParser(str(plan_path))
        plan = parser.parse_plan()
    except Exception as e:
        print(f"错误: 压测计划解析失败: {e}", file=sys.stderr)
        return 1

    # 3. 构建共享上下文
    try:
        shared_ctx = SharedLoadContext.build(module_dir)
    except Exception as e:
        print(f"错误: 上下文构建失败: {e}", file=sys.stderr)
        return 1

    # 4. 预编译（可跳过）
    no_compile = getattr(args, "no_compile", False)
    if not no_compile:
        try:
            from ..core.case_discovery import discover_case_files
        except ImportError:
            from rodski.core.case_discovery import discover_case_files
        try:
            perf_dir = module_dir / "perf"
            compiler = LoadCompiler(shared_ctx, plan, perf_dir)
            compiler.compile_if_needed(
                plan_path=plan_path,
                case_paths=discover_case_files(module_dir / "case"),
                model_path=module_dir / "model" / "model.xml",
                data_path=module_dir / "data",
            )
        except Exception as e:
            print(f"警告: 预编译失败，继续执行: {e}", file=sys.stderr)

    # 5. 执行压测
    enable_web_ui = getattr(args, "load_ui", False)
    web_ui_port   = getattr(args, "load_ui_port", 8089)

    profile = plan.get("load_profile", {})
    concurrency = profile.get("concurrency", "?")
    duration    = profile.get("duration_seconds", "?")
    mode_str    = "预编译" if not no_compile else "解释"
    print(f"\n压测计划: {plan.get('id')} | {concurrency} VU × {duration}s | 模式: {mode_str}")
    if enable_web_ui:
        print(f"监控界面: http://127.0.0.1:{web_ui_port}  (启动中...)")
    print("启动压测引擎...")

    start_time = time.time()
    try:
        engine = LocustLoadEngine(
            plan,
            shared_ctx,
            enable_web_ui=enable_web_ui,
            web_ui_host="127.0.0.1",
            web_ui_port=web_ui_port,
        )
        stats = engine.run()
    except Exception as e:
        print(f"错误: 压测执行失败: {e}", file=sys.stderr)
        return 1
    elapsed = time.time() - start_time

    # 6. 写结果
    try:
        writer = LoadResultWriter()
        result_path = writer.write(stats, plan, module_dir)
        print(f"压测结果已保存: {result_path}")
    except Exception as e:
        print(f"警告: 结果写入失败: {e}", file=sys.stderr)

    # 7. 打印摘要
    _print_load_summary(stats, elapsed=elapsed)

    # 8. 错误率 > 5% 返回 1
    error_rate = stats.summary().get("error_rate_pct", 0.0)
    return 1 if error_rate > 5.0 else 0


def _generate_post_run_report(results, total, passed, failed, duration, metrics=None, output_dir=None,
                              run_meta=None):
    """执行后自动生成 HTML 报告（--report html 触发）

    报告生成失败不影响 run 主流程的退出码。
    """
    try:
        try:
            from .report import generate_html_from_run_results
        except ImportError:
            from rodski_cli.report import generate_html_from_run_results
        report_path = generate_html_from_run_results(
            results=results,
            total=total,
            passed=passed,
            failed=failed,
            duration=duration,
            metrics=metrics,
            output_dir=output_dir,
            run_meta=run_meta,
        )
        print(f"HTML 报告已生成: {report_path}")
    except Exception as e:
        print(f"警告: 报告生成失败: {e}", file=sys.stderr)
