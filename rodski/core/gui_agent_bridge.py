"""rodski 与 rodski-gui-agent SDK 的唯一接点（v11.13.0，REQ-018 / SSPEC-001-D C-1～C-7）。

- SDK（``gui_agent_sdk``）只在用到时 import；未安装时给出 ``pip install "rodski[gui-agent]"`` 提示。
- 截图外发授权只看环境变量 ``GUI_AGENT_ALLOW_SCREENSHOT_EGRESS=1``（E-8 ④）；未授权时 rodski 不调 SDK，
  直接判 ERROR（ai_cause=no_egress）。rodski 不解析 GUI_AGENT_MODEL_* 等模型变量（由 SDK 自己读）。
- globalvalue 的 ``gui_agent`` 组转为 SDK policy（E-8 ⑦）。
- 结论映射（C-5）：passed→PASS、failed→FAIL、error（含 inconclusive）→ERROR。
"""
from __future__ import annotations

import logging
import os
import shlex
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Union

logger = logging.getLogger("rodski")

EGRESS_ENV = "GUI_AGENT_ALLOW_SCREENSHOT_EGRESS"
INSTALL_HINT = 'pip install "rodski[gui-agent]"（gui-agent 需要 Python >= 3.11）'
GROUP = "gui_agent"
BACKEND_NAME = "gui_agent"

# 平台写法 → SDK 平台名（windows / android / ubuntu / macos / harmony）
_PLATFORM_ALIASES = {
    "linux": "ubuntu", "ubuntu": "ubuntu",
    "mac": "macos", "macos": "macos", "darwin": "macos", "osx": "macos",
    "windows": "windows", "win": "windows", "win32": "windows",
    "android": "android",
    # v11.14.0：鸿蒙 HarmonyOS NEXT 手机（SSPEC-010 C-1 / C-5，需 rodski-gui-agent >= 0.4.0.0）
    "harmony": "harmony",
}
# SDK 平台名 → 能力词表中的操作系统名（工厂能力 gui-linux 等）
_CAPABILITY_OS = {"ubuntu": "linux", "macos": "macos", "windows": "windows", "android": "android",
                  "harmony": "harmony"}
# 有设备号概念的平台：gui_agent.serial 未填时继承 rodski 的设备号 Mobile.UDID（SSPEC-010 C-2）
DEVICE_PLATFORMS = ("android", "harmony")

TRACE_MODES = ("failed", "all", "none")

# gui_agent 组中 rodski 自用、不进 policy 的变量
_RODSKI_ONLY_KEYS = {"platform", "serial", "policy_file", "keep_trace", "perception_backend"}
_BUDGET_KEYS = {
    "max_steps": ("steps_per_intent", int),
    "max_seconds": ("seconds_per_intent", float),
    "max_model_calls": ("model_calls_per_run", int),
    "max_invalid_actions": ("invalid_actions", int),
}


class GuiAgentError(RuntimeError):
    """gui-agent 相关步骤的非通过结论。

    status = "failed"（AI 判定不通过 → FAIL）或 "error"（无法给出结论 → ERROR）；
    cause 为 gui-agent 归因（no_egress / inconclusive / model_error / config …）；
    trace 为轨迹目录（绝对路径，可能为 None）。
    不在关键字重试白名单内：重试不会改变 AI 结论，也会重复外发截图。
    """

    # 识别标记：模块可能以 ``core.gui_agent_bridge`` 与 ``rodski.core.gui_agent_bridge`` 两种名字各加载一次，
    # 判断时看标记而不是 isinstance。
    RODSKI_GUI_AGENT_ERROR = True

    def __init__(self, reason: str, *, status: str = "error", cause: Optional[str] = None,
                 trace: Optional[Union[str, Path]] = None):
        super().__init__(reason)
        self.status = status if status in ("failed", "error") else "error"
        self.cause = cause or ("" if self.status == "failed" else "execution_error")
        self.reason = reason
        self.trace = Path(trace) if trace else None


def is_gui_error(exc: Any) -> bool:
    return isinstance(exc, BaseException) and bool(getattr(type(exc), "RODSKI_GUI_AGENT_ERROR", False))


def find_gui_error(exc: Optional[BaseException]) -> Optional[GuiAgentError]:
    """沿异常链（__cause__ / __context__ / cause / last_error）查找 GuiAgentError。"""
    seen = set()
    while exc is not None and id(exc) not in seen:
        if is_gui_error(exc):
            return exc
        seen.add(id(exc))
        exc = (getattr(exc, "__cause__", None) or getattr(exc, "cause", None)
               or getattr(exc, "last_error", None) or getattr(exc, "__context__", None))
        if exc is not None and not isinstance(exc, BaseException):
            return None
    return None


def egress_allowed(env: Optional[Mapping[str, str]] = None) -> bool:
    env = os.environ if env is None else env
    return str(env.get(EGRESS_ENV, "")).strip() == "1"


def require_egress(what: str = "gui-agent") -> None:
    if not egress_allowed():
        raise GuiAgentError(
            f"{what} 需要把截图发送给模型服务，但未授权外发：设置 {EGRESS_ENV}=1 后重试",
            status="error", cause="no_egress",
        )


def import_sdk():
    """导入 gui_agent_sdk；未安装 → GuiAgentError(cause=config)。"""
    try:
        import gui_agent_sdk  # type: ignore
    except ImportError as exc:
        raise GuiAgentError(f"未安装 rodski-gui-agent（gui_agent_sdk 不可导入）：{INSTALL_HINT}",
                            status="error", cause="config") from exc
    return gui_agent_sdk


def sdk_available() -> bool:
    if "gui_agent_sdk" in sys.modules:  # 已导入（或被置为 None 表示禁止导入）
        return sys.modules["gui_agent_sdk"] is not None
    try:
        import importlib.util
        return importlib.util.find_spec("gui_agent_sdk") is not None
    except (ImportError, ValueError):
        return False


def gui_group(global_vars: Optional[Mapping[str, Any]]) -> Dict[str, str]:
    group = (global_vars or {}).get(GROUP) or {}
    return dict(group) if isinstance(group, Mapping) else {}


def normalize_platform(value: Optional[str]) -> str:
    """把平台写法规范为 SDK 平台名；缺省按本机。未知写法报错（校验先于副作用）。"""
    raw = (value or "").strip().lower()
    if not raw:
        raw = sys.platform
        if raw.startswith("linux"):
            raw = "linux"
    platform = _PLATFORM_ALIASES.get(raw)
    if platform is None:
        raise GuiAgentError(f"gui_agent.platform={value!r} 不支持，可选: linux/ubuntu, macos, windows, android, harmony",
                            status="error", cause="config")
    return platform


def resolve_platform(global_vars: Optional[Mapping[str, Any]]) -> str:
    return normalize_platform(gui_group(global_vars).get("platform"))


def resolve_serial(global_vars: Optional[Mapping[str, Any]], platform: Optional[str] = None) -> Optional[str]:
    """gui-agent 的设备号（SSPEC-010 C-2）：``gui_agent.serial`` 优先，未填时继承 ``Mobile.UDID``
    （CLI ``--udid`` / 工厂下发都写在这里）。只对 android / harmony 生效，其他平台返回 None。"""
    platform = platform or resolve_platform(global_vars)
    if platform not in DEVICE_PLATFORMS:
        return None
    serial = str(gui_group(global_vars).get("serial") or "").strip()
    if not serial:
        mobile = (global_vars or {}).get("Mobile") or {}
        if isinstance(mobile, Mapping):
            serial = str(mobile.get("UDID") or "").strip()
    return serial or None


def capability_os(global_vars: Optional[Mapping[str, Any]]) -> str:
    """能力名中的操作系统部分（gui-linux / gui-macos / gui-windows / gui-android / gui-harmony）。"""
    try:
        platform = resolve_platform(global_vars)
    except GuiAgentError:
        platform = "ubuntu"
    return _CAPABILITY_OS.get(platform, "linux")


def resolve_perception_backend(global_vars: Optional[Mapping[str, Any]]) -> Optional[str]:
    """perception_backend 依次取：顶层（旧写法）→ DefaultValue → gui_agent 组。都没有返回 None。"""
    gv = global_vars or {}
    top = gv.get("perception_backend")
    if isinstance(top, str) and top.strip():
        return top.strip()
    for group in ("DefaultValue", GROUP):
        value = (gv.get(group) or {}).get("perception_backend") if isinstance(gv.get(group), Mapping) else None
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def trace_mode(global_vars: Optional[Mapping[str, Any]]) -> str:
    mode = (gui_group(global_vars).get("keep_trace") or "failed").strip().lower()
    if mode not in TRACE_MODES:
        raise GuiAgentError(f"gui_agent.keep_trace={mode!r} 不支持，可选: {', '.join(TRACE_MODES)}",
                            status="error", cause="config")
    return mode


def _split_list(value: str) -> List[str]:
    return [item.strip() for item in str(value).replace("\n", ",").split(",") if item.strip()]


def _parse_bool(name: str, value: str) -> bool:
    text = str(value).strip().lower()
    if text in ("true", "1", "yes", "是"):
        return True
    if text in ("false", "0", "no", "否", ""):
        return False
    raise GuiAgentError(f"gui_agent.{name}={value!r} 不是布尔值", status="error", cause="config")


def _parse_apps(value: str, platform: str) -> Dict[str, Dict[str, List[str]]]:
    """``别名=命令 参数;别名2=命令`` → ``{别名: {platform: argv}}``（android 写包名）。"""
    apps: Dict[str, Dict[str, List[str]]] = {}
    for item in str(value).replace("\n", ";").split(";"):
        item = item.strip()
        if not item:
            continue
        if "=" not in item:
            raise GuiAgentError(f"gui_agent.allowed_apps 项 {item!r} 应写成 别名=启动命令",
                                status="error", cause="config")
        alias, command = item.split("=", 1)
        argv = shlex.split(command.strip())
        if not alias.strip() or not argv:
            raise GuiAgentError(f"gui_agent.allowed_apps 项 {item!r} 别名或命令为空", status="error", cause="config")
        apps[alias.strip()] = {platform: argv}
    return apps


def _load_policy_file(path: Path) -> Dict[str, Any]:
    try:
        import tomllib  # type: ignore  # Python >= 3.11（gui-agent 的最低版本）
    except ImportError:  # pragma: no cover - 3.8~3.10 无 tomllib
        try:
            import tomli as tomllib  # type: ignore
        except ImportError as exc:
            raise GuiAgentError("读取 gui_agent.policy_file 需要 Python >= 3.11", status="error",
                                cause="config") from exc
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GuiAgentError(f"gui_agent.policy_file 读取失败: {path}: {exc}", status="error", cause="config") from exc


def build_policy(global_vars: Optional[Mapping[str, Any]], *, module_dir: Optional[Union[str, Path]] = None,
                 timeout_s: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """globalvalue gui_agent 组 → gui-agent policy（dict，结构同 gui-agent 策略 TOML）。

    什么都没配置时返回 None（SDK 用默认策略）。``timeout_s``（gui_step@timeout）覆盖 budget.seconds_per_intent。
    """
    group = gui_group(global_vars)
    platform = normalize_platform(group.get("platform"))
    policy: Dict[str, Any] = {}
    policy_file = (group.get("policy_file") or "").strip()
    if policy_file:
        path = Path(policy_file)
        if not path.is_absolute() and module_dir:
            path = Path(module_dir) / path
        policy = _load_policy_file(path)
    unknown = []
    for name, value in group.items():
        if name in _RODSKI_ONLY_KEYS or value is None or str(value).strip() == "":
            continue
        if name == "allowed_apps":
            policy.setdefault("apps", {}).update(_parse_apps(value, platform))
        elif name in ("allowed_hosts", "url_hosts"):
            policy.setdefault("network", {})["url_hosts"] = _split_list(value)
        elif name == "allowed_keys":
            policy.setdefault("keys", {})["allowed"] = _split_list(value)
        elif name in _BUDGET_KEYS:
            key, conv = _BUDGET_KEYS[name]
            try:
                number = conv(str(value).strip())
            except ValueError as exc:
                raise GuiAgentError(f"gui_agent.{name}={value!r} 不是数字", status="error", cause="config") from exc
            policy.setdefault("budget", {})[key] = number
        elif name == "require_launch_window":
            policy.setdefault("window", {})["require_launch"] = _parse_bool(name, value)
        else:
            unknown.append(name)
    if unknown:
        raise GuiAgentError(f"gui_agent 组有未知变量: {', '.join(sorted(unknown))}", status="error", cause="config")
    if timeout_s is not None:
        policy.setdefault("budget", {})["seconds_per_intent"] = float(timeout_s)
    return policy or None


def validate_group(global_vars: Optional[Mapping[str, Any]], *, module_dir: Optional[Union[str, Path]] = None) -> None:
    """启动驱动前校验 gui_agent 组（平台、未知变量、数值、keep_trace、policy_file）。不 import SDK。"""
    resolve_platform(global_vars)
    trace_mode(global_vars)
    build_policy(global_vars, module_dir=module_dir)


def _outcome_field(outcome: Any, name: str, default: Any = None) -> Any:
    if isinstance(outcome, Mapping):
        return outcome.get(name, default)
    return getattr(outcome, name, default)


def run_gui_task(text: str, *, global_vars: Optional[Mapping[str, Any]], output_dir: Union[str, Path],
                 run_id: Optional[str] = None, timeout_s: Optional[float] = None,
                 module_dir: Optional[Union[str, Path]] = None, io: Any = None) -> Dict[str, Any]:
    """执行一段自然语言任务。通过返回 ``{status, cause, reason, report, trace}``；
    未通过抛 GuiAgentError（status failed / error）。"""
    if not str(text or "").strip():
        raise GuiAgentError("gui-agent 任务文本为空", status="error", cause="config")
    require_egress("gui-agent 任务")
    sdk = import_sdk()
    platform = resolve_platform(global_vars)
    policy = build_policy(global_vars, module_dir=module_dir, timeout_s=timeout_s)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    kwargs: Dict[str, Any] = {"platform": platform, "policy": policy, "output_dir": str(out), "run_id": run_id}
    owned_io = None
    serial = resolve_serial(global_vars, platform) if io is None else None
    if io is not None:
        kwargs["io"] = io
    elif serial:
        # v11.14.0：透传设备号。SDK >= 0.4 的 run_task 直接收 serial；旧 SDK 没有该参数时
        # 先 open_io(platform, serial=...) 再把通道交给 run_task（用完由 rodski 关闭）。
        if _accepts_kwarg(sdk.run_task, "serial"):
            kwargs["serial"] = serial
        else:
            try:
                owned_io = sdk.open_io(platform, serial=serial)
            except Exception as exc:
                raise GuiAgentError(f"gui-agent 打开 {platform} I/O 通道失败（设备号 {serial}）: {exc}",
                                    status="error", cause="io_error", trace=out) from exc
            kwargs["io"] = owned_io
    try:
        outcome = sdk.run_task(str(text), **kwargs)
    except Exception as exc:  # SDK 约定不抛异常；防御性兜底
        raise GuiAgentError(f"gui-agent run_task 异常: {type(exc).__name__}: {exc}", status="error",
                            cause="execution_error", trace=out) from exc
    finally:
        if owned_io is not None and hasattr(owned_io, "close"):
            try:
                owned_io.close()
            except Exception as exc:  # pragma: no cover - 关闭失败不影响结论
                logger.debug(f"关闭 gui-agent I/O 通道失败（忽略）: {exc}")
    status = str(_outcome_field(outcome, "status", "") or "").strip().lower()
    cause = _outcome_field(outcome, "cause") or None
    reason = str(_outcome_field(outcome, "reason", "") or "")
    trace = _outcome_field(outcome, "trace_dir") or str(out)
    info = {"status": status, "cause": cause, "reason": reason,
            "report": _outcome_field(outcome, "report"), "trace": trace}
    if status == "passed":
        return info
    if status == "failed":
        raise GuiAgentError(f"gui-agent 判定不通过: {reason}".rstrip(": "), status="failed", cause=cause,
                            trace=trace)
    if status != "error":
        reason = f"未知的 gui-agent 结论 status={status!r}; {reason}"
        cause = cause or "execution_error"
    raise GuiAgentError(f"gui-agent 无法给出结论（{cause or 'error'}）: {reason}".rstrip(": "),
                        status="error", cause=cause or "execution_error", trace=trace)


def _accepts_kwarg(fn: Any, name: str) -> bool:
    import inspect
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return name in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


def finalize_trace(trace_dir: Optional[Union[str, Path]], *, passed: bool, mode: str) -> Optional[Path]:
    """按保留策略处理轨迹目录（E-8 ⑤：默认只保留失败步骤的完整轨迹）。返回保留下来的目录或 None。"""
    if not trace_dir:
        return None
    path = Path(trace_dir)
    keep = mode == "all" or (mode == "failed" and not passed)
    if keep:
        return path if path.exists() else None
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
    return None
