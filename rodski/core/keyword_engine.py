"""关键字引擎 - 支持14个操作关键字（UI / API / DB / Code）"""
import json
import logging
import os
import subprocess
import sys
import time
from datetime import datetime
from typing import Dict, Any, Optional, List, Tuple, Union, Callable
from pathlib import Path
try:
    from ..drivers.base_driver import BaseDriver
    from ..drivers.web_selector import to_playwright_selector
except ImportError:
    from rodski.drivers.base_driver import BaseDriver
    from rodski.drivers.web_selector import to_playwright_selector
from .performance import monitor_performance
from .exceptions import (
    UnknownKeywordError,
    InvalidParameterError,
    RetryExhaustedError,
    ElementNotFoundError,
    ElementNotInteractableError,
    TimeoutError,
    StaleElementError,
    DriverStoppedError,
    DriverError,
    AssertionFailedError,
    AutoCaptureError,
    HookDeniedError,
    UnexpectedDialogError,
    is_retryable_error,
    is_critical_error,
)
from .assertion.image_matcher import ImageMatcher, _require_cv_deps
from .assertion.video_analyzer import VideoAnalyzer
from .assertion_engine import AssertionEngine
from .assertion_engine import AssertionError as AssertOpError
from .case_discovery import resolve_module_dir
from .model_parser import (
    ModelParser,
    MODEL_TYPE_UI,
    MODEL_TYPE_INTERFACE,
    MODEL_TYPE_DATABASE,
    LEGACY_DRIVER_TYPE_WEB,
    LEGACY_DRIVER_TYPE_INTERFACE,
)
from .runtime_context import RuntimeContext
from . import auto_wait as _aw
from .auto_wait import AutoWaitConfigError, Deadline, ElementWaitTimeoutError, LocatorsUnsupportedError
from .gui_agent_bridge import GuiAgentError, is_gui_error
from . import secret_store as _secret_store

logger = logging.getLogger("rodski")


import re as _re_path

# v11.0.0: 与 data_resolver 同步，支持 .first()/.last()/.length
_PATH_TOKEN_KE = _re_path.compile(r'(?:(?:\.([A-Za-z0-9_$]+)(?:\(\))?)|(?:\[(-?\d+)\]))')

# run 外部脚本（v11.12.0）：默认超时、报错里附带的输出末尾长度、日志里保留的输出长度
DEFAULT_RUN_TIMEOUT_S = 300.0
_RUN_TAIL_LINES = 30
_RUN_TAIL_CHARS = 3000
_RUN_LOG_CHARS = 20000


def _decode_output(data) -> str:
    """TimeoutExpired 带出的输出在 POSIX 上是 bytes（即使 text=True），统一转成 str。"""
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace")
    return str(data)


def _tail(text: str, max_lines: int = _RUN_TAIL_LINES, max_chars: int = _RUN_TAIL_CHARS) -> str:
    """取输出末尾若干行（且不超过 max_chars 字符），被截掉时在开头注明。"""
    text = (text or "").rstrip()
    if not text:
        return ""
    lines = text.splitlines()
    kept = lines[-max_lines:]
    out = "\n".join(kept)
    if len(out) > max_chars:
        out = out[-max_chars:]
        return f"…（前略，仅保留末尾 {max_chars} 字符）\n{out}"
    if len(kept) < len(lines):
        return f"…（前略 {len(lines) - len(kept)} 行）\n{out}"
    return out


def _format_output_tail(stdout, stderr, empty_hint: str) -> str:
    """把 stderr / stdout 末尾拼到报错信息里；两者都为空时给出 empty_hint。"""
    parts = []
    for label, text in (("stderr", stderr), ("stdout", stdout)):
        tail = _tail(text)
        if tail:
            parts.append(f"\n--- {label}（末尾） ---\n{tail}")
    return "".join(parts) if parts else f"\n{empty_hint}"


def _log_run_output(level: int, title: str, stdout, stderr) -> None:
    """把脚本输出写入执行日志（每路最多保留末尾 _RUN_LOG_CHARS 字符）。"""
    lines = [title]
    for label, text in (("stdout", stdout), ("stderr", stderr)):
        text = (text or "").rstrip()
        if not text:
            continue
        if len(text) > _RUN_LOG_CHARS:
            text = f"…（前略，仅保留末尾 {_RUN_LOG_CHARS} 字符）\n" + text[-_RUN_LOG_CHARS:]
        lines.append(f"--- {label} ---\n{text}")
    logger.log(level, "\n".join(lines))


# 多设备并发时的端口基址与步长（v11.2.0）
_WDA_PORT_BASE = 8100
_MJPEG_PORT_BASE = 9100
_SYSTEM_PORT_BASE = 8200
_PORT_STEP = 10
_PORT_SLOTS = 100        # 基址 +10*slot，最多支持 100 个并发槽位


def mobile_port_slot(udid) -> int:
    """由 UDID 推导并发槽位号（0-99），保证同一台设备在不同进程里得到同一组端口。

    不能按「队列里的下标」分配：`rodski queue` 与 `rodski run` 是两个独立进程，
    单个 run 不知道自己在队列中的位置。按 UDID 哈希取模则：
      - 同一台设备在任何进程、任何顺序下都是同一组端口（可复现）；
      - 不同设备大概率不同槽位。
    哈希碰撞（两台设备落同一槽位）由调度器侧的数量上限兜底 —— 见
    `rodski/core/device_scheduler.py` 的并发上限说明。
    """
    import hashlib as _hashlib
    digest = _hashlib.sha1(str(udid).encode("utf-8")).hexdigest()
    return int(digest, 16) % _PORT_SLOTS


def _nav_path_value(value, path):
    """Navigate `value` along path supporting .key, [idx], and array helpers.

    v11.0.0 新增数组辅助方法:
    - .first() - 取第一个元素
    - .last() - 取最后一个元素
    - .length - 数组长度

    与 DataResolver._nav_path 保持一致。
    """
    if value is None or not isinstance(path, str):
        return value
    # tolerate bare paths (no leading dot), e.g. 'data.data[0].name'
    if path and path[0] not in ('.', '['):
        path = '.' + path
    pos = 0
    cur = value
    while pos < len(path):
        m = _PATH_TOKEN_KE.match(path, pos)
        if not m:
            return None
        if m.group(1) is not None:  # .key or .method()
            key = m.group(1)
            # v11.0.0: 数组辅助方法
            if key == 'first' and isinstance(cur, (list, tuple)):
                cur = cur[0] if len(cur) > 0 else None
            elif key == 'last' and isinstance(cur, (list, tuple)):
                cur = cur[-1] if len(cur) > 0 else None
            elif key == 'length' and isinstance(cur, (list, tuple)):
                return len(cur)
            elif isinstance(cur, dict):
                cur = cur.get(key)
            else:
                return None
        else:  # [idx]
            idx = int(m.group(2))
            if isinstance(cur, (list, tuple)):
                try:
                    cur = cur[idx]
                except IndexError:
                    return None
            else:
                return None
        if cur is None:
            return None
        pos = m.end()
    return cur


def _add_parsed_arg(token: str, args: list, kwargs: dict) -> None:
    """将解析出的参数 token 添加到 args 或 kwargs

    Args:
        token: 参数 token 字符串
        args: 位置参数列表（原地修改）
        kwargs: 关键字参数字典（原地修改）
    """
    if not token:
        return
    if '=' in token:
        eq_pos = token.index('=')
        key = token[:eq_pos].strip()
        val = token[eq_pos + 1:].strip()
        if key.isidentifier():
            kwargs[key] = _coerce_value(val)
            return
    args.append(_coerce_value(token))


def _coerce_value(val: str):
    """将字符串值转为 Python 类型

    支持: 整数、浮点数、字符串（带引号或不带引号）

    Args:
        val: 原始字符串值

    Returns:
        转换后的 Python 值
    """
    if not val:
        return val
    # 去掉引号
    if (val.startswith("'") and val.endswith("'")) or \
       (val.startswith('"') and val.endswith('"')):
        return val[1:-1]
    # 整数
    try:
        return int(val)
    except ValueError:
        pass
    # 浮点数
    try:
        return float(val)
    except ValueError:
        pass
    # 布尔值
    if val.lower() == 'true':
        return True
    if val.lower() == 'false':
        return False
    return val


class HookDecision:
    """before_keyword 回调返回的裁决结果（v8.2.0 Hooks 机制）。"""

    __slots__ = ("allow", "reason")

    def __init__(self, allow: bool, reason: Optional[str] = None):
        self.allow = allow
        self.reason = reason


class HookResult:
    """传给 after_keyword 回调的执行结果摘要（v8.2.0 Hooks 机制）。"""

    __slots__ = ("status", "attempts", "elapsed")

    def __init__(self, status: str, attempts: int, elapsed: float):
        self.status = status
        self.attempts = attempts
        self.elapsed = elapsed


def _mask_passwords(value: Any) -> Any:
    """日志输出用：把以 `.Password` 结尾的字符串（含嵌套 dict/list 中的）替换为 `***`；
    v11.15.0（SREQ-012 C-3）起，字符串中出现的已解密明文（按值登记的敏感值）也替换为 `***`。"""
    if isinstance(value, str):
        return '***' if value.endswith('.Password') else _secret_store.mask_text(value)
    if isinstance(value, dict):
        return {k: _mask_passwords(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(_mask_passwords(v) for v in value)
    return value


class KeywordEngine:
    """关键字引擎 - 执行测试关键字并管理驱动操作
    
    日志级别说明:
    - INFO: 关键字执行开始/结束
    - DEBUG: 详细参数信息
    - WARNING: 可恢复的错误
    - ERROR: 执行失败
    - CRITICAL: 严重错误（驱动停止等）
    """
    
    SUPPORTED = [
        "close", "type", "verify", "wait", "navigate", "launch",
        "assert", "evaluate", "screenshot",
        "upload_file", "clear", "get_text", "get",
        "send", "set", "DB", "run",
    ]

    # 默认重试配置
    DEFAULT_RETRY_CONFIG = {
        "max_retries": 0,
        "retry_delay": 1.0,
        "retry_on_errors": ["ElementNotFound", "Timeout", "StaleElement"],
    }

    def __init__(self, driver: BaseDriver, data_dir: Optional[Path] = None, 
                 retry_config: Optional[Dict[str, Any]] = None,
                 model_parser=None, data_manager=None,
                 global_vars: Optional[Dict] = None,
                 case_file: Optional[str] = None,
                 data_resolver=None,
                 driver_factory: Optional[Any] = None,
                 module_dir: Optional[str] = None):
        self.driver = driver
        self._driver_factory = driver_factory
        self._desktop_drivers: Dict[str, Any] = {}  # 按类型缓存的桌面驱动
        self._variables: Dict[str, Any] = {}
        self._context = RuntimeContext()
        self.model_parser = model_parser
        self.data_manager = data_manager
        self.data_resolver = data_resolver
        self._global_vars = global_vars or {}
        self._db_connections: Dict[str, Any] = {}
        self._case_file = Path(case_file) if case_file else None
        self._module_dir = Path(module_dir) if module_dir else None
        self._current_recording_path: Optional[str] = None
        # v11.7.0: 最近一次 UI 步骤所用驱动类型（无 model 的 clear/upload_file/get 选择器模式据此选驱动）
        self._last_ui_driver_type: Optional[str] = None
        # v11.13.1: 取证（截图 / 录像）所用驱动类型：最近一次 UI 步骤实际使用的驱动
        # （web / android / ios / macos ...）。接口 / 数据库步骤不改变它。执行器在用例开始时
        # 按用例涉及的驱动预置，避免纯手机用例对空白浏览器截图。
        self._evidence_driver_type: Optional[str] = None
        # v11.13.1: screenshot 关键字的输出目录（执行器设为当前用例结果目录下的 screenshots/），
        # 以及最近一次 screenshot 关键字写出的文件（执行器据此登记 step@screenshot）
        self.evidence_dir: Optional[Path] = None
        self._last_screenshot_file: Optional[str] = None

        # 初始化重试配置
        self._retry_config = {**self.DEFAULT_RETRY_CONFIG, **(retry_config or {})}
        self._retry_stats: Dict[str, List[int]] = {}

        # Observability（可选）：由 SKIExecutor 在 enable_trace 时注入。
        # 默认 None，关键字执行不产生任何 trace/metrics 开销。
        self._metrics = None
        self._tracer = None

        # 慢步骤检测阈值（秒）。超过此阈值的关键字执行会输出 [SLOW] 警告到执行日志。
        # 可通过外部设置覆盖，例如: engine.slow_step_threshold = 10.0
        self.slow_step_threshold: float = 5.0

        # 移动端/桌面端 driver 懒加载创建后的回调（由 SKIExecutor 注入）。
        # 用于在真实 driver 就绪后再启动用例录像（移动端 driver 是懒加载的）。
        self.on_mobile_driver_created = None

        # v8.2.0 Hooks 机制：进程内 before_keyword/after_keyword 回调列表（由
        # SKIExecutor(hooks=...) 注入，默认为空列表，不产生任何行为变化）。
        self.before_keyword_hooks: List[Callable] = []
        self.after_keyword_hooks: List[Callable] = []

    def set_current_recording_path(self, path: Optional[str]) -> None:
        self._current_recording_path = path

    # ── 驱动自动路由 ──────────────────────────────────────────────

    NON_WEB_DRIVER_TYPES = {"macos", "windows", "other", "android", "ios", "harmony", "gui_agent"}
    MOBILE_PLATFORMS = ("android", "ios", "harmony")
    DESKTOP_DRIVER_TYPES = NON_WEB_DRIVER_TYPES  # 向后兼容别名

    def _get_driver_for_type(self, driver_type: str) -> BaseDriver:
        """根据 driver_type 返回对应的驱动实例（v11.7.0: 新建驱动时下发 AutoWait）。"""
        created_before = set(self._desktop_drivers)
        drv = self._resolve_driver_for_type(driver_type)
        resolved = self._resolve_mobile_platform() if driver_type == "mobile" else driver_type
        self._last_ui_driver_type = resolved if resolved in self.NON_WEB_DRIVER_TYPES else "web"
        if resolved in self.NON_WEB_DRIVER_TYPES:
            self._evidence_driver_type = resolved
        elif (resolved or "web") == "web":
            self._evidence_driver_type = "web"
        if set(self._desktop_drivers) != created_before:
            self._push_auto_wait(drv)
        elif resolved == "harmony" and getattr(self, "_harmony_reconnect_pending", False):
            # SSPEC-010 C-7：gui_step 之后第一次用到鸿蒙驱动（定位器步骤前）先探活，失效则自动重连一次
            self._harmony_reconnect_pending = False
            ensure = getattr(drv, "ensure_connected", None)
            if callable(ensure) and ensure():
                logger.info("gui_step 之后鸿蒙连接已失效，已自动重连")
        return drv

    def mark_gui_step_finished(self) -> None:
        """SSPEC-010 C-7：gui_step 结束后由执行器调用；下一个鸿蒙定位器步骤前先探活、必要时重连一次。"""
        self._harmony_reconnect_pending = True

    @staticmethod
    def web_driver_idle(drv) -> bool:
        """Web 驱动尚未启动浏览器（懒加载，还没有页面）：对它截图 / 录像只会拉起一个空白浏览器。"""
        if drv is None:
            return True
        if getattr(drv, "recording_backend", None) != "playwright":
            return False
        return getattr(drv, "browser", None) is None and getattr(drv, "page", None) is None

    def active_driver(self):
        """v11.13.1: 当前活跃驱动——取证（步骤截图、失败截图、screenshot 关键字）的对象。

        - 最近一次 UI 步骤用的是移动端 / 桌面端驱动且仍在缓存中 → 该驱动；
        - 最近一次 UI 步骤是 Web → Web 驱动；
        - 尚无 UI 步骤：Web 驱动已有页面则用它，否则用已缓存的移动端 / 桌面端驱动；
        都没有时返回 Web 驱动（可能为 None）。
        """
        dtype = getattr(self, "_evidence_driver_type", None)
        cache = getattr(self, "_desktop_drivers", None) or {}
        web = getattr(self, "driver", None)
        if dtype and dtype != "web" and cache.get(dtype) is not None:
            return cache[dtype]
        if dtype == "web" and web is not None:
            return web
        if web is not None and not self.web_driver_idle(web):
            return web
        for drv in cache.values():
            if drv is not None:
                return drv
        return web

    def _resolve_driver_for_type(self, driver_type: str) -> BaseDriver:
        """根据 driver_type 返回对应的驱动实例

        遵循设计约束：驱动类型由模型元素的 type 属性决定。
        - web/interface → 使用 self.driver（PlaywrightDriver/InterfaceDriver）
        - mobile → 按 global Platform 解析为 android/ios/harmony（平台无关移动端标记）
        - android/ios → 懒加载创建 AppiumDriver 并缓存
        - harmony → 懒加载创建 HarmonyDriver（hmdriver2）并缓存（v11.14.0）
        - macos/windows/other → 懒加载创建 DesktopDriver 并缓存
        """
        # 平台无关 mobile 标记：运行期解析为具体平台 android/ios/harmony
        if driver_type == "mobile":
            driver_type = self._resolve_mobile_platform()

        if driver_type not in self.NON_WEB_DRIVER_TYPES:
            return self.driver

        # 已缓存则返回
        if driver_type in self._desktop_drivers:
            return self._desktop_drivers[driver_type]

        # v11.14.0 harmony → 从 global_vars['Mobile'] 取设备号 / bundleName / abilityName（SSPEC-010 C-2 / C-4）
        if driver_type == "harmony":
            mobile_group = (self._global_vars or {}).get("Mobile", {})
            harmony_caps = {
                "udid": mobile_group.get("UDID") or None,
                "app_package": mobile_group.get("AppPackage") or None,
                "app_activity": mobile_group.get("AppActivity") or None,
            }
            if self._driver_factory:
                mobile_driver = self._driver_factory(driver_type=driver_type, **harmony_caps)
            else:
                try:
                    from ..core.driver_factory import DriverFactory
                except ImportError:
                    from core.driver_factory import DriverFactory
                mobile_driver = DriverFactory.get_driver(driver_type, **harmony_caps)
            if mobile_driver is None:
                raise DriverError("鸿蒙驱动创建失败（driver_factory 未返回驱动）")
            self._desktop_drivers[driver_type] = mobile_driver
            logger.info(f"创建鸿蒙驱动: device={getattr(mobile_driver, 'serial', '')}")
            self._notify_mobile_driver_created(driver_type, mobile_driver)
            return mobile_driver

        # android/ios → 从 global_vars['Mobile'] 提取配置，通过 DriverFactory 创建
        if driver_type in ("android", "ios"):
            mobile_group = (self._global_vars or {}).get("Mobile", {})
            no_reset_val = mobile_group.get("NoReset", "false")
            mobile_caps = {
                "device_name": mobile_group.get("DeviceName", "Android"),
                "server_url": mobile_group.get("AppiumServer", "http://localhost:4723"),
                "app_package": mobile_group.get("AppPackage"),
                "app_activity": mobile_group.get("AppActivity"),
                "bundle_id": mobile_group.get("BundleId"),
                "no_reset": str(no_reset_val).lower() == "true",
                # 目标设备：UiAutomator2/XCUITest 的 appium:udid。缺失时 Appium 会
                # 回落到 devices[0]，多设备同跑必然抢同一台手机（deviceName 在
                # Android 侧只是输出，不参与选设备），故这里必须透传。
                "udid": mobile_group.get("UDID"),
            }
            mobile_caps.update(self._mobile_port_caps(mobile_group))

            if self._driver_factory:
                try:
                    mobile_driver = self._driver_factory(driver_type=driver_type, **mobile_caps)
                    self._desktop_drivers[driver_type] = mobile_driver
                    logger.info(f"自动创建移动端驱动: {driver_type}")
                    self._notify_mobile_driver_created(driver_type, mobile_driver)
                    return mobile_driver
                except Exception as e:
                    logger.warning(f"通过 driver_factory 创建移动端驱动失败: {e}")

            try:
                from ..core.driver_factory import DriverFactory
            except ImportError:
                from core.driver_factory import DriverFactory
            mobile_driver = DriverFactory.get_driver(driver_type, **mobile_caps)
            self._desktop_drivers[driver_type] = mobile_driver
            logger.info(f"直接创建移动端驱动: {driver_type}")
            self._notify_mobile_driver_created(driver_type, mobile_driver)
            return mobile_driver

        # v11.13.0: gui_agent → GuiAgentDriver（平台 / 设备取 globalvalue gui_agent 组）
        if driver_type == "gui_agent":
            try:
                from ..drivers.gui_agent_driver import GuiAgentDriver
            except ImportError:
                from rodski.drivers.gui_agent_driver import GuiAgentDriver
            gui_driver = GuiAgentDriver(global_vars=self._global_vars)
            self._desktop_drivers[driver_type] = gui_driver
            logger.info(f"创建 gui_agent 驱动: platform={gui_driver.platform}")
            self._notify_mobile_driver_created(driver_type, gui_driver)
            return gui_driver

        # 尝试通过 driver_factory 创建桌面驱动
        if self._driver_factory:
            try:
                desktop_driver = self._driver_factory(driver_type=driver_type)
                self._desktop_drivers[driver_type] = desktop_driver
                logger.info(f"自动创建桌面驱动: {driver_type}")
                self._notify_mobile_driver_created(driver_type, desktop_driver)
                return desktop_driver
            except Exception as e:
                logger.warning(f"通过 driver_factory 创建桌面驱动失败: {e}")

        # 回退：直接创建 DesktopDriver
        try:
            from ..drivers.desktop_driver import DesktopDriver
        except ImportError:
            from rodski.drivers.desktop_driver import DesktopDriver
        try:
            desktop_driver = DesktopDriver(target_platform=driver_type if driver_type != "other" else None)
            self._desktop_drivers[driver_type] = desktop_driver
            logger.info(f"直接创建桌面驱动: {driver_type}")
            self._notify_mobile_driver_created(driver_type, desktop_driver)
            return desktop_driver
        except ImportError:
            raise DriverError(
                "DesktopDriver 不可用，请确认 pyautogui 已安装: pip install pyautogui"
            )

    def _notify_mobile_driver_created(self, driver_type: str, driver) -> None:
        """移动端/桌面端 driver 懒加载创建后通知回调（供录像懒启动）。"""
        cb = getattr(self, "on_mobile_driver_created", None)
        if cb is not None:
            try:
                cb(driver_type, driver)
            except Exception as e:
                logger.warning(f"on_mobile_driver_created 回调异常: {e}")

    def _current_locator_platform(self, model_name: str) -> Optional[str]:
        """返回用于 location 平台过滤的当前平台。

        模型 driver_type 为 android/ios/harmony/mobile 时返回具体平台（mobile 经
        global Platform 解析）；其他（web/interface/...）返回 None 表示不过滤。
        """
        if not self.model_parser:
            return None
        driver_type = (self.model_parser.get_model_driver_type(model_name) or "").strip()
        if driver_type in self.MOBILE_PLATFORMS:
            return driver_type
        if driver_type == "mobile":
            return self._resolve_mobile_platform()
        return None

    def _mobile_port_caps(self, mobile_group: Dict[str, Any]) -> Dict[str, Any]:
        """按设备推导并发端口（v11.2.0 多设备并发）。

        为什么需要：XCUITest 的 `wdaLocalPort` 与 `mjpegServerPort` **默认 8100/9100**，
        与设备无关。同一个 Appium server 上跑两个并发会话时，第二个会话会
        「reuse previously cached WDA instance at 127.0.0.1:8100」——即复用了**第一台设备**
        的 WebDriverAgent，于是两个 run 实际都操作同一台模拟器，表现为随机的
        `invalid session id` / 元素定位失败。UiAutomator2 的 `systemPort` 同理。

        步长 10 与 Appium 自身约定一致（WDA 用 8100/9100，UiAutomator2 用 8200/8201）。

        只在**显式指定了 UDID** 时注入：单设备路径（无 UDID）行为逐字节不变，
        继续沿用 Appium 默认端口，不引入任何兼容性风险。
        """
        udid = mobile_group.get("UDID")
        if not udid:
            return {}
        slot = mobile_port_slot(udid)
        offset = slot * _PORT_STEP
        return {
            "wda_local_port": _WDA_PORT_BASE + offset,
            "mjpeg_server_port": _MJPEG_PORT_BASE + offset,
            "system_port": _SYSTEM_PORT_BASE + offset,
        }

    def _resolve_mobile_platform(self) -> str:
        """将平台无关的 'mobile' driver_type 解析为具体平台。

        读取顺序：global_vars['Mobile']['Platform'] → global_vars['DefaultValue']['Platform']
        → 默认 'android'（未填时）。返回值为 'android' / 'ios' / 'harmony'。

        v11.14.0（SSPEC-010 C-1）：填了不认识的平台名直接报「不支持的平台」，
        不再静默退回 android（否则鸿蒙用例会被拿去连 Android 设备，报错指向别处）。
        """
        gv = self._global_vars or {}
        platform = (
            gv.get("Mobile", {}).get("Platform")
            or gv.get("DefaultValue", {}).get("Platform")
            or "android"
        )
        platform = str(platform).strip().lower() or "android"
        if platform not in self.MOBILE_PLATFORMS:
            raise DriverError(
                f"不支持的平台: {platform}（Mobile.Platform 可选 {' / '.join(self.MOBILE_PLATFORMS)}）")
        return platform

    def _get_mobile_driver(self, platform: str = None) -> BaseDriver:
        """获取移动端驱动（navigate App URI 专用）

        platform 为 'android' / 'ios' / 'harmony'，不传时按 Mobile.Platform 解析（不认识的平台报错）。
        """
        if platform is None:
            platform = self._resolve_mobile_platform()
        return self._get_driver_for_type(platform)

    @monitor_performance
    def execute(self, keyword: str, params: Dict[str, Any]) -> bool:
        """执行关键字
        
        Args:
            keyword: 关键字名称
            params: 关键字参数
            
        Returns:
            执行结果 (True/False)
            
        Raises:
            UnknownKeywordError: 未知关键字
            InvalidParameterError: 参数错误
            DriverStoppedError: 驱动已停止
            RetryExhaustedError: 重试耗尽
            DriverError: 驱动操作失败
        """
        if not isinstance(keyword, str) or not keyword.strip():
            raise InvalidParameterError(
                keyword="(unknown)", 
                param_name="keyword", 
                reason="关键字不能为空"
            )

        # 参数解析由 data_resolver 在更早阶段完成
        resolved_params = params or {}

        method = getattr(self, f"_kw_{keyword.lower()}", None)
        if not method:
            logger.error(f"❌ 未知关键字: '{keyword}'")
            raise UnknownKeywordError(keyword, self.SUPPORTED)
        
        # v8.2.0 Hooks 机制：before_keyword 回调（deny 时直接拒绝，不进入执行/重试逻辑）
        for hook in self.before_keyword_hooks:
            try:
                decision = hook(keyword, resolved_params)
            except Exception as e:
                logger.warning(f"before_keyword 回调异常，忽略并继续: {e}")
                continue
            if decision is not None and getattr(decision, "allow", True) is False:
                reason = getattr(decision, "reason", None) or "before_keyword hook denied"
                logger.error(f"❌ before_keyword 拦截: keyword={keyword}, reason={reason}")
                raise HookDeniedError(event="before_keyword", reason=reason)

        # v11.6.0 (C1): 把 DefaultValue.DialogPolicy 同步到 Web 驱动（校验先于副作用）
        self._sync_dialog_policy()
        # v11.7.0: 把 DefaultValue.AutoWait 下发到所有已创建驱动（校验先于副作用）
        self._sync_auto_wait()

        # 打印关键字执行日志
        self._log_keyword_start(keyword, resolved_params)
        
        # 获取重试配置
        max_retries = self._retry_config.get("max_retries", 0)
        retry_delay = self._retry_config.get("retry_delay", 1.0)
        retry_on_errors = self._retry_config.get("retry_on_errors", [])
        
        last_error = None
        attempts = 0

        # Observability：关键字级 span + 耗时/重试指标（仅 enable_trace 时生效）
        _kw_lower = keyword.lower()
        _span_open = False
        if self._tracer is not None:
            self._tracer.start_span(f"keyword.{_kw_lower}", keyword=keyword)
            _span_open = True
        _kw_start = time.time()
        _span_status = "error"

        try:
            while attempts <= max_retries:
                attempts += 1
                try:
                    result = method(resolved_params)
                    # v11.6.0 (C1): 本步骤中出现了未预期弹窗（DialogPolicy=fail）→ 步骤失败
                    self._raise_on_unexpected_dialog(keyword)

                    # 成功日志
                    self._log_keyword_success(keyword, attempts, result)
                    self._log_step_summary(keyword, resolved_params, result)

                    if attempts > 1:
                        self._record_retry(keyword, attempts - 1)
                    _span_status = "ok"
                    return result

                except DriverStoppedError:
                    # 严重错误：驱动已停止
                    logger.critical(f"❌ 驱动已停止，无法继续执行关键字 '{keyword}'")
                    raise

                except (InvalidParameterError, UnknownKeywordError) as e:
                    # 参数错误和未知关键字不重试
                    logger.error(f"❌ 参数错误: {e}")
                    raise

                except AssertionFailedError as e:
                    # 断言失败不重试，直接向上抛出
                    logger.error(f"❌ 断言失败: {e}")
                    raise

                except UnexpectedDialogError as e:
                    # 未预期弹窗不重试（重试会再次触发同一弹窗）
                    logger.error(f"❌ {e}")
                    raise

                except ElementWaitTimeoutError as e:
                    # v11.7.0: 已等满 AutoWait，步骤级重试不再重试（二者是乘法关系）
                    self._raise_on_unexpected_dialog(keyword)
                    logger.error(f"❌ {e.message}")
                    raise

                except GuiAgentError as e:
                    # v11.13.0：gui-agent 结论 / 未授权外发 / 配置错误不重试（重试会重复外发截图）
                    logger.error(f"❌ gui-agent: {e}")
                    raise

                except DriverError as e:
                    # 驱动错误：若期间出现了未预期弹窗，弹窗才是根因
                    self._raise_on_unexpected_dialog(keyword)
                    last_error = e
                    logger.error(f"❌ 驱动操作失败: {e}")
                    if attempts <= max_retries:
                        logger.warning(f"   等待 {retry_delay}s 后重试 ({attempts}/{max_retries})...")
                        time.sleep(retry_delay)
                        continue
                    break

                except RuntimeError as e:
                    if is_gui_error(e):  # 另一份模块实例加载的 GuiAgentError（同上，不重试）
                        logger.error(f"❌ gui-agent: {e}")
                        raise
                    last_error = e
                    # 检查是否为严重错误
                    if is_critical_error(e):
                        logger.critical(f"❌ 严重错误: {e}")
                        raise DriverStoppedError(str(e))

                    # 检查是否应该重试
                    should_retry = self._should_retry(str(e), retry_on_errors)
                    can_retry = attempts <= max_retries

                    if should_retry and can_retry:
                        logger.warning(f"   等待 {retry_delay}s 后重试 ({attempts}/{max_retries})...")
                        time.sleep(retry_delay)
                        continue
                    elif not should_retry:
                        raise
                    else:
                        break

                except Exception as e:
                    last_error = e
                    # 检查是否为严重错误
                    if is_critical_error(e):
                        logger.critical(f"❌ 严重错误: {e}")
                        raise DriverStoppedError(str(e))

                    logger.error(f"❌ 执行异常: {type(e).__name__}: {e}")
                    if attempts <= max_retries:
                        logger.warning(f"   等待 {retry_delay}s 后重试 ({attempts}/{max_retries})...")
                        time.sleep(retry_delay)
                        continue
                    break

            # 重试耗尽
            self._record_retry(keyword, max_retries)
            logger.error(f"❌ 重试 {attempts} 次后仍失败: {last_error}")
            raise RetryExhaustedError(keyword, attempts, last_error)
        finally:
            if self._metrics is not None:
                _labels = {"keyword": _kw_lower}
                self._metrics.increment("keyword.total", labels=_labels)
                self._metrics.record("keyword.duration", time.time() - _kw_start, labels=_labels)
                if attempts > 1:
                    self._metrics.increment("keyword.retry", value=attempts - 1, labels=_labels)
                if _span_status != "ok":
                    self._metrics.increment("keyword.error", labels=_labels)
            if _span_open:
                self._tracer.end_span(_span_status)

            # ── 慢步骤检测 ──────────────────────────────────────────
            _elapsed = time.time() - _kw_start
            if _elapsed >= self.slow_step_threshold:
                logger.warning(
                    f"[SLOW] action={keyword} 耗时 {_elapsed:.1f}s"
                    f"（阈值 {self.slow_step_threshold}s）"
                )

            # v8.2.0 Hooks 机制：after_keyword 回调（成功/失败/重试三种路径都会调用一次）
            if self.after_keyword_hooks:
                hook_result = HookResult(status=_span_status, attempts=attempts, elapsed=_elapsed)
                for hook in self.after_keyword_hooks:
                    try:
                        hook(keyword, resolved_params, hook_result)
                    except Exception as e:
                        logger.warning(f"after_keyword 回调异常，忽略: {e}")

    # ── v11.6.0 (C1) 原生弹窗策略 ───────────────────────────────────

    _DIALOG_POLICIES = ("accept", "dismiss", "fail")

    def _sync_dialog_policy(self) -> None:
        """读取 DefaultValue.DialogPolicy（accept|dismiss|fail，默认 fail）并下发到 Web 驱动。"""
        raw = ((self._global_vars or {}).get('DefaultValue', {}) or {}).get('DialogPolicy')
        policy = str(raw).strip().lower() if raw not in (None, '') else 'fail'
        if policy not in self._DIALOG_POLICIES:
            raise InvalidParameterError(
                keyword="(config)", param_name="DialogPolicy",
                reason=(
                    f"DefaultValue.DialogPolicy 只能是 accept / dismiss / fail，得到: '{raw}'。"
                    f"修复: globalvalue.xml 中写 <var name=\"DialogPolicy\" value=\"fail\"/>"
                ),
            )
        driver = self.driver
        if driver is None or getattr(driver, '_dialog_policy', None) == policy:
            return
        setter = getattr(driver, 'set_dialog_policy', None)
        if callable(setter):
            setter(policy)

    def _raise_on_unexpected_dialog(self, keyword: str) -> None:
        """驱动记录了未预期弹窗（DialogPolicy=fail）时抛出 UnexpectedDialogError。"""
        consume = getattr(self.driver, 'consume_unexpected_dialog', None)
        if not callable(consume):
            return
        text = consume()
        if isinstance(text, str) and text:
            raise UnexpectedDialogError(text, keyword=keyword)

    # ── v11.7.0 自动等待（AutoWait）──────────────────────────────────

    def _auto_wait_ms(self) -> float:
        """DefaultValue.AutoWait（毫秒；不设置默认 10000，0 = 不自动等待）；非法 / 旧键 VerifyTimeout → InvalidParameterError。"""
        try:
            return _aw.resolve_auto_wait_ms(getattr(self, "_global_vars", None) or {})
        except AutoWaitConfigError as e:
            raise InvalidParameterError(keyword="(config)", param_name=e.param_name, reason=e.message)

    def _new_deadline(self) -> Deadline:
        """为一个元素新建等待预算（按元素计时）。"""
        return Deadline(self._auto_wait_ms())

    def _push_auto_wait(self, driver, ms: Optional[float] = None) -> None:
        if driver is None:
            return
        setter = getattr(driver, 'set_auto_wait', None)
        if not callable(setter):
            return
        try:
            value = self._auto_wait_ms() if ms is None else ms
            current = getattr(driver, '_auto_wait_ms', None)
            if current == value and _aw.is_default_auto_wait(current) == _aw.is_default_auto_wait(value):
                return
            setter(value)
        except InvalidParameterError:
            raise
        except Exception as e:  # 驱动下发失败不影响执行（关键字层总会显式传 timeout_ms）
            logger.debug(f"下发 AutoWait 到 {type(driver).__name__} 失败（忽略）: {e}")

    def _sync_auto_wait(self) -> None:
        """每次 execute() 前把 AutoWait 下发给当前所有已创建驱动（仿照 _sync_dialog_policy）。"""
        ms = self._auto_wait_ms()
        for drv in [self.driver, *self._desktop_drivers.values()]:
            self._push_auto_wait(drv, ms)

    @staticmethod
    def _accepts_timeout_ms(fn) -> bool:
        """驱动方法是否显式声明了 timeout_ms 参数（**kwargs 不算：Playwright 会把未知参数透传给 page.click）。"""
        return KeywordEngine._accepts_param(fn, 'timeout_ms')

    @staticmethod
    def _accepts_param(fn, name: str) -> bool:
        """驱动方法是否显式声明了参数 name（**kwargs 不算）。"""
        import inspect
        try:
            params = inspect.signature(fn).parameters
        except (TypeError, ValueError):
            return False
        p = params.get(name)
        return p is not None and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)

    def _call_driver(self, fn, *args, timeout_ms: Optional[int] = None, **kwargs):
        """调用驱动动作；驱动支持时传入 timeout_ms（剩余预算，≥1ms，永不为 0）。"""
        if timeout_ms is not None and self._accepts_timeout_ms(fn):
            kwargs['timeout_ms'] = max(_aw.MIN_ACTION_TIMEOUT_MS, int(timeout_ms))
        return fn(*args, **kwargs)

    @staticmethod
    def _driver_probe(driver, locator: str, frame: Optional[str] = None):
        """即时探测（不等待）。驱动没有 probe（旧式/鸭子类型驱动）时视为命中，交给带 timeout 的动作。"""
        probe = getattr(driver, 'probe', None)
        if not callable(probe):
            return True
        return probe(locator, frame=frame) if frame else probe(locator)

    @staticmethod
    def _describe_location(loc: Dict[str, Any]) -> str:
        text = f"{loc.get('type')}={loc.get('value')}"
        if loc.get('frame'):
            text += f"(frame={loc['frame']})"
        return text

    _COORD_LOCATOR_TYPES = ("vision", "vision_image")

    def _probe_location(self, target_driver, loc: Dict[str, Any]):
        """即时探测一个 location：vision/vision_image 由核心截图匹配（返回 bbox 或 None，每轮新截图）；
        其余交给驱动 probe（返回 bool）。"""
        loc_type, loc_value = loc["type"], loc["value"]
        if loc_type == "vision_image":
            return self._locate_by_vision_image(loc_value, driver=target_driver)
        if loc_type == "vision":
            return self._locate_by_perception(loc_value, loc, driver=target_driver)
        return self._driver_probe(target_driver, f"{loc_type}={loc_value}", loc.get("frame"))

    def _ui_candidates(self, model_name: str, element_info: Dict[str, Any]) -> List[Dict[str, Any]]:
        """元素的全部 location（平台过滤后按 priority 排序）；旧格式回退到主定位器。"""
        locations = element_info.get('locations') or []
        if not locations:
            loc_type = element_info.get('locator_type') or element_info.get('type')
            loc_value = element_info.get('locator_value') or element_info.get('value')
            locations = [{"type": loc_type, "value": loc_value, "priority": 1,
                          "frame": element_info.get('frame')}]
        else:
            _platform = self._current_locator_platform(model_name) if model_name else None
            if _platform is not None:
                locations = self.model_parser.select_locations(locations, _platform) or locations
        return sorted(locations, key=lambda x: x.get("priority", 1))

    def _raw_locator_driver(self):
        """无 model 的元素步骤（clear / upload_file / get 选择器模式）所用驱动：最近一次 UI 步骤的驱动。"""
        dtype = getattr(self, "_last_ui_driver_type", None)
        if dtype and dtype in self._desktop_drivers:
            return self._desktop_drivers[dtype]
        return self.driver

    def _read_locator(self, target_driver, loc_type: str, loc_value: str) -> str:
        """读取文本时传给驱动的定位器：Web 沿用 v11.6.0 写法（id→#v、css→v），其他驱动统一 type=value。"""
        if target_driver is self.driver:
            if loc_type == 'id':
                return f"#{loc_value}"
            if loc_type == 'css':
                return loc_value
        return f"{loc_type}={loc_value}"

    def _read_text_once(self, target_driver, locator: str, frame: Optional[str], timeout_ms: int,
                        loc_type: str = "", loc_value: str = ""):
        """元素已命中后读取一次文本。"""
        mobile_reader = getattr(target_driver, 'get_element_text_by_locator', None)
        if callable(mobile_reader) and target_driver is not self.driver and loc_type:
            return mobile_reader(loc_type, loc_value)
        getter = getattr(target_driver, 'get_text_locator', None)
        if callable(getter):
            kw = {'frame': frame} if frame else {}
            return self._call_driver(getter, locator, timeout_ms=timeout_ms, **kw)
        return target_driver.get_text(locator)

    def _wait_and_read(self, target_driver, qualified: str, candidates: List[Dict[str, Any]],
                       read_locator=None):
        """get / get_text / type 后自动取值：元素出现即读；AutoWait 内读不到 → ElementWaitTimeoutError。

        ``read_locator(loc)`` 返回传给驱动读取的定位器（默认 :meth:`_read_locator`）。
        """
        def act(loc, hit, dl):
            if loc["type"] in self._COORD_LOCATOR_TYPES:
                x1, y1, x2, y2 = hit
                text = target_driver.get_text(x1, y1, x2, y2)
            else:
                locator = read_locator(loc) if read_locator else self._read_locator(
                    target_driver, loc["type"], loc["value"])
                text = self._read_text_once(target_driver, locator, loc.get("frame"),
                                            dl.action_timeout_ms(), loc["type"], loc["value"])
            # None = 驱动读取失败（元素瞬时消失等）：按"未找到"抛出，由自动等待捕获后重试
            if text is None:
                raise ElementNotFoundError(f"{self._describe_location(loc)} 读取不到文本")
            return ("ok", text)

        _, (_, text) = self._run_element_layered(
            qualified, candidates,
            probe=lambda loc: self._probe_location(target_driver, loc),
            act=act, deadline=self._new_deadline(),
        )
        return text

    #: E-7：GUI Agent 定位器（看图）。同一元素的其余定位器先试，全部失败后才用它兜底。
    GUI_LOCATOR_TYPES = frozenset({"vision"})

    def _run_element_layered(self, element: str, candidates: List[Dict[str, Any]], *, probe, act,
                             deadline: Deadline):
        """v11.13.0 E-7：先非 GUI 定位器（原 priority 顺序，用 ``deadline``），
        超时或全部不支持后再用 GUI 定位器（vision）兜底，第二层新开一个 AutoWait 预算。

        只有一层（全是非 GUI 或全是 GUI）时与 11.12.0 行为一致。
        作者显式写了 ``priority`` 且把 GUI 定位器排在所有非 GUI 定位器之前时，尊重显式顺序（不分层）。
        """
        primary = [c for c in candidates if c.get("type") not in self.GUI_LOCATOR_TYPES]
        fallback = [c for c in candidates if c.get("type") in self.GUI_LOCATOR_TYPES]
        if primary and fallback and self._gui_explicitly_first(primary, fallback):
            primary, fallback = [], candidates
        if not primary or not fallback:
            return _aw.run_element(
                element, candidates, probe=probe, act=act, deadline=deadline,
                describe=self._describe_location,
                interval_s=_aw.poll_interval_for(c["type"] for c in candidates),
            )
        try:
            return _aw.run_element(
                element, primary, probe=probe, act=act, deadline=deadline,
                describe=self._describe_location,
                interval_s=_aw.poll_interval_for(c["type"] for c in primary),
            )
        except (ElementWaitTimeoutError, LocatorsUnsupportedError) as first:
            logger.warning(f"{element}: 非 GUI 定位器未命中，改用 GUI Agent 定位兜底"
                           f"（{', '.join(self._describe_location(c) for c in fallback)}）；"
                           f"第一层: {getattr(first, 'message', None) or first}")
        return _aw.run_element(
            element, fallback, probe=probe, act=act, deadline=self._new_deadline(),
            describe=self._describe_location,
            interval_s=_aw.poll_interval_for(c["type"] for c in fallback),
        )

    @classmethod
    def _fused_as_layered(cls, locations: List[Dict[str, Any]]) -> bool:
        """E-7：未写 priority（融合模式）但混有非视觉定位器（id / css / xpath / text …）与 vision 时，
        不做融合裁决，改为分层：先非 GUI 定位器（文档顺序），再 vision 兜底。"""
        try:
            from .model_parser import VISION_LOCATOR_TYPES
        except ImportError:  # pragma: no cover
            from core.model_parser import VISION_LOCATOR_TYPES  # type: ignore
        types = {loc.get("type") for loc in locations}
        return bool(types & cls.GUI_LOCATOR_TYPES) and bool(types - VISION_LOCATOR_TYPES)

    @staticmethod
    def _gui_explicitly_first(primary: List[Dict[str, Any]], fallback: List[Dict[str, Any]]) -> bool:
        """GUI 定位器带显式 priority，且其最小值小于全部非 GUI 定位器的 priority。"""
        explicit = [c.get("priority", 1) for c in fallback if c.get("_has_priority")]
        return bool(explicit) and min(explicit) < min(c.get("priority", 1) for c in primary)

    def _wait_and_act_raw(self, target_driver, locator: str, action, element: Optional[str] = None):
        """单定位器元素步骤（clear / upload_file / 单字段 type）：probe 轮询，命中后 action(timeout_ms)。"""
        _, result = _aw.run_element(
            element or locator, [locator],
            probe=lambda loc: self._driver_probe(target_driver, loc),
            act=lambda loc, _hit, dl: action(loc, dl.action_timeout_ms()),
            deadline=self._new_deadline(),
            interval_s=_aw.poll_interval_for([self._locator_type_of(locator)]),
        )
        return result

    @staticmethod
    def _split_raw_locator(locator: str) -> Tuple[str, str]:
        """裸定位器 → (type, value)：``id=x`` → (id, x)；``#x`` / ``.c`` → (css, 原值)；``//a`` → (xpath, 原值)。"""
        text = str(locator or "")
        if "=" in text:
            head, value = text.split("=", 1)
            if head and head.replace("_", "").isalnum():
                return head.strip().lower(), value
        if text.startswith("//") or text.startswith("(/"):
            return "xpath", text
        return "css", text

    @classmethod
    def _locator_type_of(cls, locator: str) -> str:
        return cls._split_raw_locator(locator)[0]

    def _log_keyword_start(self, keyword: str, params: Dict) -> None:
        param_str = ", ".join(f"{k}={v}" for k, v in params.items() if v)
        logger.info(f"执行关键字: {keyword}({param_str})" if param_str else f"执行关键字: {keyword}()")
    
    def _log_keyword_success(self, keyword: str, attempts: int, result: bool) -> None:
        if attempts > 1:
            logger.info(f"{keyword} 成功 (第{attempts}次尝试)")
        else:
            logger.debug(f"{keyword} 成功")
    
    def _log_step_summary(self, keyword: str, params: Dict, result: Any) -> None:
        """Info 模式：每步执行后输出结构化摘要行"""
        model = params.get('model', '') or '-'
        history = self._context.history
        last = history[-1] if history else None

        if isinstance(last, dict) and '_capture' in last:
            return_source = 'auto_capture'
            cap = last.get('_capture', {})
            extra = f" capture={_mask_passwords(cap)}"
        elif keyword == 'evaluate':
            return_source = 'evaluate'
            extra = ''
        elif keyword == 'get' and params.get('data', '') and not any(
            params.get('data', '').startswith(p) for p in self._SELECTOR_PREFIXES
        ):
            return_source = 'get_named'
            extra = ''
        else:
            return_source = 'keyword_result'
            extra = ''

        if keyword == 'set':
            data = params.get('data', '')
            if '=' in data:
                extra += f" named_write={data.split('=', 1)[0].strip()}"

        logger.info(f"[STEP] action={keyword} model={model} status=OK source={return_source}{extra}")

        if logger.isEnabledFor(logging.DEBUG):
            # v11.8.22 (BUG-A16)：返回值中的 .Password 字段在日志中脱敏（CORE §4.1）
            logger.debug(f"  history[{len(history)-1}]={repr(_mask_passwords(last))[:200]}")
            if self._context.named:
                logger.debug(f"  named={_mask_passwords(self._context.named)}")

    def _should_retry(self, error_message: str, retry_on_errors: List[str]) -> bool:
        """检查错误是否应该重试"""
        error_lower = error_message.lower()
        for error_type in retry_on_errors:
            if error_type.lower() in error_lower:
                return True
        return False
    
    def _record_retry(self, keyword: str, count: int) -> None:
        """记录重试次数"""
        if keyword not in self._retry_stats:
            self._retry_stats[keyword] = []
        self._retry_stats[keyword].append(count)
    
    def get_retry_stats(self) -> Dict[str, List[int]]:
        """获取重试统计"""
        return dict(self._retry_stats)
    
    def set_retry_config(self, config: Dict[str, Any]) -> None:
        """动态设置重试配置"""
        self._retry_config.update(config)

    def get_keywords(self) -> list:
        return self.SUPPORTED

    def store_return(self, value: Any) -> None:
        """存储返回值"""
        self._context.append_history(value)

    def get_return(self, index: int) -> Any:
        """获取返回值，支持正负索引"""
        return self._context.get_history(index)

    def _get_nested_return(self, data: Any, path: str) -> Any:
        """从 Return 值中按点号路径获取嵌套字段

        Args:
            data: Return 值（通常为 dict）
            path: 字段路径，如 "data.inquiryId" 或 "code"
        """
        # support array indices: data.data[0].name
        if isinstance(path, str) and ('[' in path or '.' in path):
            return _nav_path_value(data, path)
        if not isinstance(data, dict):
            return data
        # 先尝试直接 key
        if path in data:
            return data[path]
        # 再按点号路径导航
        keys = path.split('.')
        current = data
        for key in keys:
            if isinstance(current, dict):
                current = current.get(key)
            else:
                return None
            if current is None:
                return None
        return current

    # ── 多定位器支持 ─────────────────────────────────────────────

    def _try_locators(
        self,
        element_info: Dict[str, Any],
        deadline: Optional[Deadline] = None,
        driver=None,
    ) -> Optional[Tuple[int, int, int, int]]:
        """尝试多个定位器（按 priority 顺序或融合裁决），在 AutoWait 内轮询直到命中。

        v11.7.0: 所有 location 共享同一个 deadline（不是 N × AutoWait）；
        ``deadline`` 为空时按 DefaultValue.AutoWait 新建。

        Args:
            element_info: 元素信息，包含 locations 列表
            deadline: 共享的等待预算
            driver: 目标驱动（默认 self.driver）

        Returns:
            边界框坐标 (x1, y1, x2, y2)，AutoWait 内所有定位器都未命中返回 None
        """
        try:
            return self._wait_bbox(element_info, driver or self.driver,
                                   deadline or self._new_deadline(),
                                   element_info.get("name") or "element")
        except ElementWaitTimeoutError as e:
            logger.warning(str(e.message))
            return None

    def _locate_bbox_once(self, driver, loc: Dict[str, Any]) -> Optional[Tuple[int, int, int, int]]:
        """对一个 location 做一次即时坐标定位（不等待）。"""
        locator_type = loc["type"]
        locator_value = loc["value"]
        if locator_type == "vision_image":
            # vision_image 由 rodski 核心实现（OpenCV 模板匹配），不经过 driver.locate_element
            return self._locate_by_vision_image(locator_value, driver=driver)
        if locator_type == "vision":
            # vision (VLM 语义定位) 通过 PerceptionRegistry 取 backend 路由（v7.1.0）；
            # backend 不可用时抛 PerceptionUnavailableError（立即失败，不重试）
            return self._locate_by_perception(locator_value, loc, driver=driver)
        return driver.locate_element(locator_type, locator_value)

    def _wait_bbox(self, element_info: Dict[str, Any], driver, deadline: Deadline,
                   element_name: str) -> Tuple[int, int, int, int]:
        """在 deadline 内轮询元素的全部 location，返回首个命中的 bbox；超时 → ElementWaitTimeoutError。"""
        locations = element_info.get("locations", [])
        locator_mode = element_info.get("locator_mode", "sequential")
        if not locations:
            # 兼容旧格式：使用主定位器
            loc_type = element_info.get("type")
            loc_value = element_info.get("value")
            if loc_type and loc_value:
                locations = [{"type": loc_type, "value": loc_value, "priority": 1}]

        # 融合裁决模式：多 hint 并行，由 perception backend 共识裁决（每轮新截图）
        if locator_mode == "fused" and len(locations) > 1 and not self._fused_as_layered(locations):
            _, bbox = _aw.run_element(
                element_name, [locations],
                probe=lambda locs: self._try_fused_locators(locs, element_info, driver=driver),
                act=lambda _c, hit, _d: hit, deadline=deadline,
                describe=lambda locs: "fused[" + ", ".join(self._describe_location(l) for l in locs) + "]",
                interval_s=_aw.VISION_POLL_INTERVAL_S,
            )
            return bbox

        sorted_locations = sorted(locations, key=lambda x: x.get("priority", 1))
        loc, bbox = self._run_element_layered(
            element_name, sorted_locations,
            probe=lambda l: self._locate_bbox_once(driver, l),
            act=lambda _l, hit, _d: hit, deadline=deadline,
        )
        logger.info(f"定位成功: {self._describe_location(loc)}")
        return bbox

    def _try_fused_locators(
        self,
        locations: List[Dict[str, Any]],
        element_info: Dict[str, Any],
        driver=None,
    ) -> Optional[Tuple[int, int, int, int]]:
        """融合裁决模式：调用 perception backend.locate_fused（一次，不等待；轮询由调用方负责）。"""
        driver = driver or self.driver
        try:
            from ..vision.perception_interface import (
                LocatorHint,
                PerceptionUnavailableError,
            )
            from ..vision.registry import PerceptionRegistry
        except ImportError:
            from vision.perception_interface import (  # type: ignore
                LocatorHint,
                PerceptionUnavailableError,
            )
            from vision.registry import PerceptionRegistry  # type: ignore

        registry = PerceptionRegistry()
        backend = registry.get_backend(self._perception_config())
        if backend is None or not backend.is_available():
            raise PerceptionUnavailableError()

        # 截图（v11.7.0: 用目标驱动截图，每轮新截图）
        screenshot_path = driver.take_screenshot()
        element_type = element_info.get("element_type", None)

        # 构建 hints（解析参考图路径）
        hints = []
        for loc in locations:
            loc_type = loc["type"]
            loc_value = loc["value"]
            # vision_image 需要解析为绝对路径
            if loc_type == "vision_image":
                try:
                    from ..vision.image_matcher import resolve_template_path
                except ImportError:
                    from vision.image_matcher import resolve_template_path  # type: ignore
                model_dir = None
                if self.model_parser is not None:
                    xml_path = getattr(self.model_parser, "xml_path", None)
                    if xml_path is not None:
                        model_dir = str(Path(xml_path).parent)
                loc_value = str(resolve_template_path(
                    loc_value, model_dir=model_dir, global_vars=self._global_vars
                ))
            hints.append(LocatorHint(type=loc_type, value=loc_value))

        logger.info("融合裁决: hints=%s element_type=%s", [(h.type, h.value) for h in hints], element_type)
        result = backend.locate_fused(screenshot_path, hints, element_type=element_type)
        if result is None:
            logger.warning("融合裁决: 所有 hints 均失败")
            return None

        logger.info(
            "融合裁决成功: confidence=%.2f consensus=%d bbox=%s",
            result.confidence, result.consensus_count, result.bbox,
        )
        # DPR 校正
        return self._scale_bbox_to_viewport(result.bbox, screenshot_path, driver=driver)

    def _locate_by_vision_image(
        self,
        template_value: str,
        driver=None,
    ) -> Optional[Tuple[int, int, int, int]]:
        """vision_image 定位：截图 + OpenCV 模板匹配。

        实现细节：
            1. 通过 ``model_parser.xml_path`` 推导参考图相对路径基目录
            2. 通过 ``self._global_vars`` 替换 ``${var}`` 引用
            3. 调用 driver.take_screenshot() 取当前屏幕
            4. ImageTemplateMatcher.locate 返回 bbox（截图像素坐标）
            5. 若驱动是 web 且 screenshot 分辨率 > viewport（Retina DPR>1），
               将 bbox 缩放回 viewport 逻辑像素，使后续 click/type_text 可直接用

        FileNotFoundError 会向上传播，由调用方判定是否致命。
        """
        try:
            from ..vision.image_matcher import (
                ImageTemplateMatcher,
                resolve_template_path,
            )
        except ImportError:
            from vision.image_matcher import (
                ImageTemplateMatcher,
                resolve_template_path,
            )

        # 1. 解析参考图绝对路径
        model_dir: Optional[str] = None
        if self.model_parser is not None:
            try:
                xml_path = getattr(self.model_parser, "xml_path", None)
                if xml_path is not None:
                    model_dir = str(Path(xml_path).parent)
            except Exception:
                model_dir = None

        template_path = resolve_template_path(
            template_value,
            model_dir=model_dir,
            global_vars=self._global_vars,
        )

        # 2. 截图（v11.7.0: 目标驱动截图，而不是固定用 Web 驱动）
        driver = driver or self.driver
        screenshot_path = driver.take_screenshot()

        # 3. 模板匹配
        matcher = ImageTemplateMatcher()
        t0 = time.time()
        bbox = matcher.locate(screenshot_path, template_path)
        elapsed_ms = int((time.time() - t0) * 1000)
        logger.info(
            "vision_image 定位 template=%s screenshot=%s bbox=%s latency=%dms",
            template_path, screenshot_path, bbox, elapsed_ms,
        )
        if bbox is None:
            return None

        # 4. 截图像素 → viewport 逻辑像素（DPR 校正）
        # Playwright 在 Retina/headed 模式下截图分辨率 = viewport × devicePixelRatio。
        # click()/type_text() 接收 viewport 逻辑坐标，因此 bbox 需要按比例缩放。
        scaled = self._scale_bbox_to_viewport(bbox, screenshot_path, driver=driver)
        return scaled

    def _locate_by_perception(
        self,
        description: str,
        loc: Dict[str, Any],
        driver=None,
    ) -> Optional[Tuple[int, int, int, int]]:
        """vision (VLM 语义定位) 通过 PerceptionRegistry 取 backend 路由。

        - 截图来自 ``self.driver.take_screenshot()``
        - 通过 ``PerceptionRegistry.get_backend(config)`` 取 backend；
          backend 不可用时抛 :class:`PerceptionUnavailableError`（含
          ``pip install rodski[perception]`` 与 ``ollama pull`` 指引）
        - backend 找不到目标返回 None；上层会尝试下一个 location 或最终
          报"未找到元素"

        本方法**不吞** ``PerceptionUnavailableError``——遵循 v7.1.0 §2.6.8
        错误处理契约。

        v11.13.0：目标驱动自带看图定位（GuiAgentDriver.locate_vision）时直接用驱动的，
        坐标即该驱动的截图像素坐标。
        """
        own_locator = getattr(driver, "locate_vision", None) if driver is not None else None
        if callable(own_locator):
            element_type = loc.get("element_type") or loc.get("type_hint")
            bbox = own_locator(description, element_type=element_type)
            return tuple(bbox) if bbox else None
        try:
            from ..vision.perception_interface import (
                PerceptionUnavailableError,
            )
            from ..vision.registry import PerceptionRegistry
        except ImportError:  # 兼容直接以 rodski/ 为 sys.path 的运行模式
            from vision.perception_interface import (  # type: ignore
                PerceptionUnavailableError,
            )
            from vision.registry import PerceptionRegistry  # type: ignore

        # 1. 组装 backend 配置：global_vars 中可携带 perception_backend /
        #    perception_model / ollama_host 等键
        cfg = self._perception_config()

        # 2. 取 backend（PerceptionUnavailableError 会自然抛出）
        backend = PerceptionRegistry.get_backend(cfg)

        # 3. 截图（v11.7.0: 目标驱动截图）
        driver = driver or self.driver
        screenshot_path = driver.take_screenshot()

        # 4. 调 backend
        element_type = loc.get("element_type") or loc.get("type_hint")
        try:
            result = backend.locate(
                screenshot_path, description, element_type=element_type,
            )
        except TypeError:
            # 旧版 backend 可能没有 element_type 参数
            result = backend.locate(screenshot_path, description)

        if result is None:
            logger.debug(
                "perception backend %r 未定位到 %r",
                getattr(backend, "name", "?"), description,
            )
            return None

        bbox = tuple(result.bbox)  # type: ignore[assignment]
        # 同 vision_image：DPR 校正使 click/type_text 直接可用
        return self._scale_bbox_to_viewport(bbox, screenshot_path, driver=driver)

    _PERCEPTION_KEYS = ("perception_model", "ollama_host", "perception_server")

    def _perception_config(self) -> Dict[str, Any]:
        """perception backend 配置（v11.13.0）。

        ``perception_backend`` 依次取 global_vars 顶层（旧写法）→ DefaultValue → gui_agent 组；
        都没有时交给 registry（环境变量 RODSKI_PERCEPTION_BACKEND / 默认顺序）。
        选中 gui_agent 时先检查截图外发授权与 SDK（未授权 → ERROR no_egress，不截图不外发）。
        """
        from . import gui_agent_bridge as _gb
        gv = getattr(self, "_global_vars", None) or {}
        cfg: Dict[str, Any] = {}
        backend_name = _gb.resolve_perception_backend(gv)
        if backend_name:
            cfg["perception_backend"] = backend_name
        default_group = gv.get("DefaultValue") if isinstance(gv.get("DefaultValue"), dict) else {}
        for key in self._PERCEPTION_KEYS:
            if key in gv:
                cfg[key] = gv[key]
            elif key in default_group:
                cfg[key] = default_group[key]
        effective = backend_name or os.getenv("RODSKI_PERCEPTION_BACKEND")
        if effective == _gb.BACKEND_NAME:
            _gb.require_egress("vision 定位（perception_backend=gui_agent）")
            _gb.import_sdk()
            cfg["global_vars"] = gv
        return cfg

    def _scale_bbox_to_viewport(
        self,
        bbox: Tuple[int, int, int, int],
        screenshot_path: str,
        driver=None,
    ) -> Tuple[int, int, int, int]:
        """将截图像素坐标 bbox 转换为 viewport 逻辑像素。

        非 web 驱动或无法获取 viewport 时原样返回。
        """
        try:
            page = getattr(driver or self.driver, "page", None)
            if page is None:
                return bbox
            # 优先 viewport_size；headed `no_viewport=True` 时 viewport_size 为 None，
            # 回退到 window.innerWidth/innerHeight 拿到逻辑像素尺寸。
            vw = vh = None
            vp = None
            try:
                vp = page.viewport_size
            except Exception:
                vp = None
            if vp and vp.get("width") and vp.get("height"):
                vw, vh = vp["width"], vp["height"]
            else:
                try:
                    vw = int(page.evaluate("window.innerWidth"))
                    vh = int(page.evaluate("window.innerHeight"))
                except Exception:
                    return bbox
            if not vw or not vh:
                return bbox
            from PIL import Image
            with Image.open(screenshot_path) as img:
                sw, sh = img.size
            if sw == vw and sh == vh:
                return bbox
            sx = vw / float(sw)
            sy = vh / float(sh)
            x1, y1, x2, y2 = bbox
            scaled = (
                int(round(x1 * sx)),
                int(round(y1 * sy)),
                int(round(x2 * sx)),
                int(round(y2 * sy)),
            )
            logger.debug(
                "DPR 校正 bbox screenshot=%dx%d viewport=%dx%d %s -> %s",
                sw, sh, vw, vh, bbox, scaled,
            )
            return scaled
        except Exception as exc:
            logger.debug("DPR 校正失败（沿用原 bbox）: %s", exc)
            return bbox

    def _is_vision_locator(self, locator_type: str) -> bool:
        """判断是否是视觉定位器类型"""
        return ModelParser.is_vision_locator(locator_type)

    def _execute_at_element(
        self,
        element_info: Dict[str, Any],
        action: str,
        value: str = None,
        driver=None,
    ) -> bool:
        """在元素位置执行操作（支持多定位器自动切换）

        v11.7.0: 定位阶段在 AutoWait 内轮询全部 location（共享一个预算）；坐标动作无可操作阶段。

        Args:
            element_info: 元素信息，包含 locations 列表
            action: 操作类型 ('click', 'type', 'get_text', 'double_click', 'right_click', 'hover')
            value: 输入值（仅 action='type' 时使用）
            driver: 目标驱动（默认 self.driver）

        Returns:
            操作是否成功

        Raises:
            ElementWaitTimeoutError: AutoWait 内所有定位器都未命中（ElementNotFoundError 子类）
        """
        if action == "type" and value is None:
            raise InvalidParameterError(
                keyword="type",
                param_name="value",
                reason="type 操作需要提供 value 参数"
            )
        if action not in ("click", "double_click", "right_click", "hover", "type", "get_text"):
            raise InvalidParameterError(
                keyword="action",
                param_name="action",
                reason=f"不支持的操作类型: {action}"
            )
        drv = driver or self.driver
        bbox = self._wait_bbox(element_info, drv, self._new_deadline(),
                               element_info.get("name") or "element")

        x1, y1, x2, y2 = bbox
        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2

        if action == "click":
            drv.click(cx, cy)
        elif action == "double_click":
            drv.double_click(cx, cy)
        elif action == "right_click":
            drv.right_click(cx, cy)
        elif action == "hover":
            drv.hover(cx, cy)
        elif action == "type":
            drv.type_text(cx, cy, value)
        else:  # get_text
            return drv.get_text(x1, y1, x2, y2)
        return True

    # ── UI 操作关键字 ─────────────────────────────────────────────

    def _ensure_driver(self) -> None:
        """确保驱动可用，如果为 None 或已关闭则通过工厂重新创建"""
        is_none = self.driver is None
        is_closed = getattr(self.driver, '_is_closed', False)
        if is_none or is_closed is True:
            if self._driver_factory:
                if is_none:
                    logger.info("driver 为 None，自动创建新浏览器实例...")
                else:
                    logger.info("浏览器已关闭，自动创建新浏览器实例...")
                self.driver = self._driver_factory()
                # v11.6.0 (C1): 新建的驱动同样遵循 DialogPolicy
                self._sync_dialog_policy()
                # v11.7.0: 新建的驱动同样下发 AutoWait
                self._push_auto_wait(self.driver)
            else:
                raise DriverStoppedError(
                    "浏览器未启动且未提供 driver_factory，无法自动创建"
                )

    def _kw_close(self, params: Dict) -> bool:
        """关闭浏览器或移动端驱动"""
        logger.info("关闭驱动")
        # 关闭移动端驱动（android/ios/harmony）
        for mobile_type in self.MOBILE_PLATFORMS:
            if mobile_type in self._desktop_drivers:
                try:
                    self._desktop_drivers[mobile_type].close()
                except Exception:
                    pass
                del self._desktop_drivers[mobile_type]
            # 同时释放 DriverFactory 全局缓存，避免新 KeywordEngine 复用旧 session
            try:
                from ..core.driver_factory import DriverFactory
            except ImportError:
                from core.driver_factory import DriverFactory
            if DriverFactory.has_driver(mobile_type):
                DriverFactory.release_driver(mobile_type)
        # 关闭主驱动（web/desktop）
        if self.driver is not None:
            self.driver.close()
        self.store_return(True)
        return True

    def _kw_type(self, params: Dict) -> bool:
        """输入文本"""
        locator = params.get("locator", "")
        text = params.get("text", "")
        model_name = params.get("model", "")
        data_ref = params.get("data", "")

        # 批量输入模式：type 模型名 数据引用
        if model_name and data_ref and self.model_parser and self.data_manager:
            return self._batch_type(model_name, data_ref)

        # 单字段输入模式
        if not locator:
            raise InvalidParameterError(
                keyword="type",
                param_name="locator",
                reason="缺少必需参数 'locator'"
            )
        
        logger.info(f"输入: {locator} <- '{text}'")
        # v11.7.0: 定位阶段在 AutoWait 内轮询，命中后以剩余预算执行输入
        driver = self.driver
        return self._wait_and_act_raw(
            driver, locator,
            lambda loc, tmo: self._call_driver(driver.type_locator, loc, text, timeout_ms=tmo),
        )

    # ── 数据表动作值支持 ─────────────────────────────────────────
    # 数据表单元格中可写入 UI 动作关键字，type 批量模式会自动识别并执行。
    # 支持: click / double_click / right_click / hover / select【值】
    #       key_press【按键】 / drag【目标】 / scroll / scroll【x,y】

    ELEMENT_ACTIONS = {
        'click', 'double_click', 'right_click', 'hover', 'scroll',
    }

    @staticmethod
    def _extract_bracket_value(value: str) -> str:
        """提取中文方括号【】中的参数值"""
        start = value.find('【')
        end = value.find('】')
        if start != -1 and end != -1 and end > start:
            return value[start + 1:end]
        return ''

    @staticmethod
    def _parse_kv_args(kv_string: str) -> Dict[str, str]:
        """解析 key=value,key=value 格式的参数字符串

        Args:
            kv_string: 参数字符串，如 "type=image,reference=img/foo.png,threshold=0.85"

        Returns:
            {key: value, ...} 字典

        注意:
            value 中可以包含逗号（但不能包含等号），解析时以第一个 = 为界拆分 key 和 value。
            element_bbox 的值格式为 x,y,w,h（4个整数），需特殊处理以保留逗号。
        """
        result = {}
        if not kv_string.strip():
            return result

        # 用逗号分割，注意 value 中可能含有逗号
        parts = []
        current = ""
        in_bracket = False
        i = 0
        while i < len(kv_string):
            c = kv_string[i]
            if c == '[':
                in_bracket = True
                current += c
            elif c == ']':
                in_bracket = False
                current += c
            elif c == ',' and not in_bracket:
                parts.append(current.strip())
                current = ""
            else:
                current += c
            i += 1
        if current.strip():
            parts.append(current.strip())

        # 二次合并：element_bbox=x,y,w,h 格式，4个整数用逗号分隔
        # 合并策略：如果某个 part 只有数字（含负号），且前一个 part 是 element_bbox，
        # 则将其视为 bbox 的一部分合并回来
        merged_parts = []
        skip_count = 0
        for idx, part in enumerate(parts):
            if skip_count > 0:
                skip_count -= 1
                continue
            # 检查是否是 element_bbox 且后面跟数字（x,y,w,h 格式）
            if part.startswith("element_bbox=") and idx + 3 < len(parts):
                # 检查后续3个部分是否都是数字（bbox 的 y, w, h）
                following = parts[idx + 1:idx + 4]
                if all(p.strip().lstrip('-').isdigit() for p in following):
                    # 合并为 element_bbox=x,y,w,h
                    merged = ",".join([part] + following)
                    merged_parts.append(merged)
                    skip_count = 3
                    continue
            merged_parts.append(part)

        for part in merged_parts:
            if '=' not in part:
                continue
            # 找第一个 = 的位置（value 中不应有 =）
            eq_idx = part.index('=')
            key = part[:eq_idx].strip()
            value = part[eq_idx + 1:].strip()
            result[key] = value

        return result

    def _execute_element_action(self, value: str, locator: str, element_name: str, driver=None,
                                frame: Optional[str] = None, deadline: Optional[Deadline] = None):
        """检查数据表值是否为 UI 动作关键字，是则执行对应操作。

        Args:
            driver: 指定驱动实例，默认使用 self.driver
            frame: v11.6.0 (C2) 元素所在 iframe（location@frame），None 为顶层页面
            deadline: v11.7.0 该元素的等待预算；动作 timeout_ms 取其剩余（≥1ms）。
                元素的定位阶段由调用方（_batch_type）完成，这里只执行动作；
                drag 的目标端在同一 deadline 内等待出现。
        """
        target_driver = driver or self.driver
        value_lower = value.strip().lower()

        def tmo() -> Optional[int]:
            return deadline.action_timeout_ms() if deadline is not None else None

        def call(fn, *args, **kwargs):
            return self._call_driver(fn, *args, timeout_ms=tmo(), **kwargs)

        if frame:
            return self._execute_frame_element_action(value, locator, element_name, target_driver, frame,
                                                      deadline=deadline)

        # 简单动作：值恰好等于关键字名
        if value_lower in self.ELEMENT_ACTIONS:
            if value_lower == 'scroll':
                logger.debug(f"{element_name}: scroll {locator}")
                return ('scroll', element_name, target_driver.scroll(0, 300))
            fallback = target_driver.click_locator
            fn = {
                'click': target_driver.click_locator,
                'double_click': getattr(target_driver, 'double_click_locator', fallback),
                'right_click': getattr(target_driver, 'right_click_locator', fallback),
                'hover': getattr(target_driver, 'hover_locator', fallback),
            }[value_lower]
            logger.debug(f"{element_name}: {value_lower} {locator}")
            return (value_lower, element_name, call(fn, locator))

        # 带参数的动作：key_press【按键】—— 作用于字段对应元素（v11.8.27 B06/D3：驱动支持时先聚焦该元素再按键）
        if value_lower.startswith('key_press'):
            key = self._extract_bracket_value(value)
            if not key:
                logger.warning(f"{element_name}: key_press 缺少按键参数，格式应为 key_press【按键】")
                return None
            logger.debug(f"{element_name}: 按键 '{key}' @ {locator}")
            if self._accepts_param(target_driver.key_press, 'locator'):
                return ('key_press', element_name, call(target_driver.key_press, key, locator=locator))
            return ('key_press', element_name, target_driver.key_press(key))

        # 带参数的动作：select【选项值】
        if value_lower.startswith('select'):
            select_value = self._extract_bracket_value(value)
            if not select_value:
                return None
            logger.debug(f"{element_name}: 选择 {locator} = '{select_value}'")
            return ('select', element_name, call(target_driver.select, locator, select_value))

        # 带参数的动作：drag【目标定位器】（两端都在同一 deadline 内等待）
        if value_lower.startswith('drag'):
            target = self._extract_bracket_value(value)
            if not target:
                return None
            if deadline is not None:
                _aw.wait_until(
                    f"{element_name}→{target}",
                    lambda: self._driver_probe(target_driver, target),
                    deadline, locators=[target],
                )
            logger.debug(f"{element_name}: 拖拽 {locator} -> {target}")
            return ('drag', element_name, call(target_driver.drag, locator, target))

        # 带参数的动作：scroll【x,y】
        if value_lower.startswith('scroll'):
            params_str = self._extract_bracket_value(value)
            parts = params_str.split(',')
            x = int(parts[0].strip()) if len(parts) > 0 and parts[0].strip() else 0
            y = int(parts[1].strip()) if len(parts) > 1 and parts[1].strip() else 300
            logger.debug(f"{element_name}: 滚动 ({x}, {y})")
            return ('scroll', element_name, target_driver.scroll(x, y))

        return None

    # v11.6.0 (C2): iframe 内元素支持的动作（方法均接受 frame 关键字参数）
    _FRAME_ACTION_METHODS = {
        'click': 'click_locator', 'double_click': 'double_click_locator',
        'right_click': 'right_click_locator', 'hover': 'hover_locator',
    }

    def _execute_frame_element_action(self, value: str, locator: str, element_name: str,
                                      target_driver, frame: str, deadline: Optional[Deadline] = None):
        """iframe 内元素的数据表动作值；非动作值返回 None（由调用方按文本输入处理）。"""
        value_lower = value.strip().lower()
        tmo = deadline.action_timeout_ms() if deadline is not None else None
        if value_lower in self._FRAME_ACTION_METHODS:
            fn = getattr(target_driver, self._FRAME_ACTION_METHODS[value_lower])
            logger.debug(f"{element_name}: {value_lower} {locator} (frame={frame})")
            return (value_lower, element_name, self._call_driver(fn, locator, timeout_ms=tmo, frame=frame))
        if value_lower.startswith('select'):
            select_value = self._extract_bracket_value(value)
            if not select_value:
                return None
            return ('select', element_name,
                    self._call_driver(target_driver.select, locator, select_value, timeout_ms=tmo, frame=frame))
        if value_lower.startswith('key_press'):
            key = self._extract_bracket_value(value)
            if key and self._accepts_param(target_driver.key_press, 'locator'):
                return ('key_press', element_name,
                        self._call_driver(target_driver.key_press, key, locator=locator, frame=frame, timeout_ms=tmo))
            return self._execute_element_action(value, locator, element_name, driver=target_driver)
        if value_lower == 'scroll' or value_lower.startswith('scroll【') or value_lower.startswith('drag'):
            raise InvalidParameterError(
                keyword="type", param_name=element_name,
                reason=(
                    f"iframe 内元素（frame={frame}）暂不支持 '{value}'；"
                    f"支持 click / double_click / right_click / hover / select【值】 / key_press【键】 与文本输入"
                ),
            )
        return None

    # v11.6.0 (C1): type 批量中 <location type="page">dialog</location> 字段的取值
    _DIALOG_FIELD_HINT = (
        "dialog 字段只能填 accept / dismiss / accept:输入文本（prompt 用），BLANK 表示不注册；"
        "该元素须排在触发弹窗的按钮之前，例如 dialog=accept、deleteBtn=click"
    )

    def _register_dialog_field(self, element_name: str, page_prop: str, value: str, target_driver) -> tuple:
        """处理 type 批量中的 page 定位元素：dialog 注册一次性处理器，其余 page 属性只读。"""
        if page_prop != 'dialog':
            raise InvalidParameterError(
                keyword="type", param_name=element_name,
                reason=(
                    f"<location type=\"page\">{page_prop}</location> 是只读的页面属性，"
                    f"type 数据行中该字段只能填 BLANK；断言请用 verify"
                ),
            )
        raw = value.strip()
        action, sep, prompt_text = raw.partition(':')
        action = action.strip().lower()
        if action not in ('accept', 'dismiss') or (action == 'dismiss' and sep):
            raise InvalidParameterError(
                keyword="type", param_name=element_name,
                reason=f"无效的弹窗处理 '{value}'。{self._DIALOG_FIELD_HINT}",
            )
        if not hasattr(target_driver, 'register_dialog_handler'):
            raise InvalidParameterError(
                keyword="type", param_name=element_name,
                reason=f"当前驱动 {type(target_driver).__name__} 不支持原生弹窗处理（目前仅 Web/Playwright）",
            )
        target_driver.register_dialog_handler(action, prompt_text if sep else None)
        return ('dialog', element_name, True)

    def _act_at_bbox(self, target_driver, bbox, value: str, element_name: str, via: str) -> tuple:
        """视觉命中（bbox）后的坐标动作：click 类动作或"点击聚焦 → 全选清空 → 输入"。"""
        x1, y1, x2, y2 = bbox
        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
        v_lower = value.strip().lower()
        if v_lower in {"click", "double_click", "right_click", "hover"}:
            logger.debug(f"{element_name}: {v_lower} @({cx},{cy}) via {via}")
            getattr(target_driver, v_lower)(cx, cy)
            return (v_lower, element_name, True)
        input_value = value
        display_value = value
        if input_value.endswith('.Password'):
            input_value = input_value[:-9]
            display_value = '***'
        logger.debug(f"{element_name}: {via} @({cx},{cy}) <- '{display_value}'")
        # 1) 点击聚焦
        target_driver.click(cx, cy)
        # 2) 全选 + 删除（兼容 Mac/Windows/Linux）
        page = getattr(target_driver, "page", None)
        if page is not None:
            try:
                select_combo = "Meta+A" if sys.platform == "darwin" else "Control+A"
                page.keyboard.press(select_combo)
                page.keyboard.press("Delete")
            except Exception as _exc:
                logger.debug(f"{via} 清空已有内容失败（忽略）: {_exc}")
        # 3) 输入新文本
        target_driver.type_text(cx, cy, input_value)
        return ('type', element_name, True)

    def _act_on_location(self, target_driver, loc: Dict[str, Any], hit, value: str,
                         element_name: str, deadline: Deadline):
        """type 批量中已命中的 location 上执行动作（可操作阶段，timeout = deadline 剩余）。

        Returns:
            操作元组 (action, element_name, True)；动作失败返回 False（run_element 视为该定位器本轮不可用）。
        """
        locator_type = loc["type"]
        if locator_type in self._COORD_LOCATOR_TYPES:
            return self._act_at_bbox(target_driver, hit, value, element_name, locator_type)
        locator = f"{locator_type}={loc['value']}"
        loc_frame = loc.get("frame")
        action_result = self._execute_element_action(
            value, locator, element_name, driver=target_driver, frame=loc_frame, deadline=deadline,
        )
        if action_result is not None:
            if not action_result[2]:
                # 旧式驱动以返回 False 表示失败：转换为"不可操作"异常，交给自动等待捕获重试
                raise ElementNotInteractableError(f"{locator} {action_result[0]} 未成功")
            return action_result

        input_value = value
        display_value = value
        if input_value.endswith('.Password'):
            input_value = input_value[:-9]
            display_value = '***'
        logger.debug(f"{element_name}: {locator} <- '{display_value}'")
        kw = {'frame': loc_frame} if loc_frame else {}
        result = self._call_driver(target_driver.type_locator, locator, input_value,
                                   timeout_ms=deadline.action_timeout_ms(), **kw)
        if result is False:
            raise ElementNotInteractableError(f"{locator} 输入未成功")
        return ('type', element_name, True)

    def _batch_type(self, model_name: str, data_ref: str) -> bool:
        """批量输入：遍历模型元素，匹配数据表字段

        数据引用格式: type ModelName DataID
        - 数据表名 = 模型名（强制一致）
        - data_ref 直接就是 DataID

        数据表单元格的值决定对该元素执行什么操作：
        - 普通文本 → 输入到元素
        - click / double_click / right_click / hover → 执行对应 UI 动作
        - select【值】 → 下拉选择
        - key_press【按键】 → 按键（支持组合键如 Control+C）
        - drag【目标】 → 拖拽到目标元素
        - scroll / scroll【x,y】 → 页面滚动
        """
        table_name = model_name
        data_id = data_ref

        if '.' in data_id:
            raise InvalidParameterError(
                keyword="type", param_name="data",
                reason=f"data 只能是 DataID（如 'L001'），不能包含表名前缀，错误值: '{data_id}'"
            )

        model = self.model_parser.get_model(model_name)
        data_row = self.data_manager.get_data(table_name, data_id)

        if not model:
            raise InvalidParameterError(
                keyword="type",
                param_name="model",
                reason=f"模型不存在: '{model_name}'"
            )
        if self.model_parser.get_model_type(model_name) != MODEL_TYPE_UI:
            raise InvalidParameterError(
                keyword="type",
                param_name="model",
                reason=f"type 仅支持 UI 模型: '{model_name}'"
            )

        if not data_row:
            raise InvalidParameterError(
                keyword="type",
                param_name="data",
                reason=f"数据不存在: 表 '{table_name}' 中找不到 DataID='{data_id}'"
            )

        logger.info(f"批量输入: 模型={model_name}, DataID={data_id}")

        operations = []
        resolved_values = {}
        missing_fields = [name for name in model
                          if not name.startswith('__') and name not in data_row]
        if missing_fields:
            # GitLab rodski#3：报模型名 / 表名 / DataID / 全部缺列，并给修复建议
            # 保留旧措辞「模型元素 'x' 在数据行 'y' 中缺少对应字段」便于检索
            raise InvalidParameterError(
                keyword="type",
                param_name="data",
                reason=(
                    f"type 批量输入失败: 模型元素 '{missing_fields[0]}' 在数据行 '{data_id}' 中缺少对应字段"
                    f"（模型 {model_name} 有 {len(missing_fields)} 个元素在数据表 {table_name} 的行 {data_id} "
                    f"中没有同名列: {', '.join(missing_fields)}）。"
                    f"修复建议: 在数据表 {table_name} 补上这些列，本步不操作的元素填 BLANK；"
                    f"若元素已废弃，从模型 {model_name} 删除"
                ),
            )
        for element_name, element_info in model.items():
            if element_name.startswith('__'):
                continue
            if element_name not in data_row:
                raise InvalidParameterError(
                    keyword="type",
                    param_name="data",
                    reason=f"type 批量输入失败: 模型元素 '{element_name}' 在数据行 '{data_id}' 中缺少对应字段"
                )
            raw_value = data_row[element_name]
            if raw_value is None or raw_value == '':
                # 空值 → 跳过（CORE §4.1；v11.8.21 BUG-A14：此前按空串输入，清空了预填内容）
                logger.debug(f"{element_name}: 空值 → 跳过")
                resolved_values[element_name] = None
                continue
            value = str(raw_value)
            if self.data_resolver:
                value = self.data_resolver.resolve_with_return(value)

            value_upper = value.strip().upper()

            if value_upper == 'BLANK':
                logger.debug(f"{element_name}: BLANK → 跳过")
                resolved_values[element_name] = ''
                continue

            if value_upper in ('NULL', 'NONE'):
                logger.debug(f"{element_name}: {value_upper} → 跳过")
                resolved_values[element_name] = None
                continue

            resolved_values[element_name] = value
            target_driver = self._get_driver_for_type(self.model_parser.get_model_driver_type(model_name))

            locations = element_info.get('locations', [])
            if not locations:
                locations = [{"type": element_info['locator_type'], "value": element_info['locator_value'], "priority": 1}]
            else:
                # 平台感知过滤（WI-48）：移动端按当前平台筛选 location
                _platform = self._current_locator_platform(model_name)
                if _platform is not None:
                    locations = self.model_parser.select_locations(locations, _platform)

            # v11.6.0 (C1): <location type="page">dialog</location> → 为下一次弹窗注册一次性处理器
            _page_loc = next((l for l in locations if l.get("type") == "page"), None)
            if _page_loc is not None:
                operations.append(self._register_dialog_field(
                    element_name, str(_page_loc.get("value", "")).strip(), value, target_driver,
                ))
                continue

            locator_mode = element_info.get('locator_mode', 'sequential')
            qualified = f"{model_name}.{element_name}"
            # v11.7.0: 每个字段独立一个 AutoWait 预算；同一元素的全部 location 共享这一个预算
            deadline = self._new_deadline()

            # 融合裁决模式：每轮新截图做一次 locate_fused，命中后坐标动作
            if locator_mode == "fused" and len(locations) > 1 and not self._fused_as_layered(locations):
                _, op = _aw.run_element(
                    qualified, [locations],
                    probe=lambda locs: self._try_fused_locators(locs, element_info, driver=target_driver),
                    act=lambda _c, bbox, _d: self._act_at_bbox(target_driver, bbox, value, element_name, "fused"),
                    deadline=deadline,
                    describe=lambda locs: "fused[" + ", ".join(self._describe_location(l) for l in locs) + "]",
                    interval_s=_aw.VISION_POLL_INTERVAL_S,
                )
                operations.append(op)
                continue

            sorted_locations = sorted(locations, key=lambda x: x.get("priority", 1))
            hit_loc, op = self._run_element_layered(
                qualified, sorted_locations,
                probe=lambda loc: self._probe_location(target_driver, loc),
                act=lambda loc, hit, dl: self._act_on_location(target_driver, loc, hit, value, element_name, dl),
                deadline=deadline,
            )
            logger.debug(f"  ↳ 定位器 {self._describe_location(hit_loc)} 成功 (priority={hit_loc.get('priority', 1)})")
            operations.append(op)

        failed_ops = [op for op in operations if not op[2]]
        if failed_ops:
            failed_names = [op[1] for op in failed_ops]
            raise DriverError(f"批量输入失败: {', '.join(failed_names)}")

        self.store_return(resolved_values)

        if self.model_parser:
            ac_fields = self.model_parser.get_auto_capture(model_name, 'type')
            if ac_fields:
                capture = self._run_auto_capture_ui(model_name, ac_fields)
                self.store_return(capture)

        return True

    def _run_auto_capture_ui(self, model_name: str, fields: list) -> dict:
        """type 后自动取值（v11.7.0: 用模型对应的目标驱动；元素出现即读，AutoWait 内读不到 → 失败）。"""
        result = {}
        target_driver = self.driver
        if self.model_parser:
            try:
                target_driver = self._get_driver_for_type(
                    self.model_parser.get_model_driver_type(model_name))
            except InvalidParameterError:
                raise
            except Exception as e:
                logger.debug(f"自动取值解析目标驱动失败，回退 Web 驱动: {e}")
        for f in fields:
            loc_type = f.get('type', 'id')
            loc_value = f.get('value', '')
            name = f['name']
            try:
                result[name] = self._wait_and_read(
                    target_driver, f"{model_name}.{name}",
                    [{"type": loc_type, "value": loc_value, "priority": 1, "frame": f.get('frame')}],
                )
            except (InvalidParameterError, DriverStoppedError):
                raise
            except Exception as e:
                raise AutoCaptureError(field=name, source=f"{loc_type}={loc_value}", reason=str(e))
        return result

    def _run_auto_capture_send(self, response: dict, fields: list) -> dict:
        result = {}
        for f in fields:
            name = f['name']
            path = f.get('path', name)
            try:
                value = self._get_nested_return(response, path)
                if value is None:
                    raise KeyError(f"path '{path}' not found")
                result[name] = value
            except Exception as e:
                raise AutoCaptureError(field=name, source=path, reason=str(e))
        return result

    # ── 接口测试关键字 ─────────────────────────────────────────────

    def _kw_send(self, params: Dict) -> bool:
        """发送接口请求 — 与 type 对称的接口测试关键字

        公式: send ApiModel DataID
        从模型获取接口定义（请求方式/URL），从数据表取值发送 HTTP 请求，
        响应自动保存为步骤返回值（含 status 和响应体字段）。
        """
        model_name = params.get("model", "")
        data_ref = params.get("data", "")

        if not model_name or not data_ref:
            raise InvalidParameterError(
                keyword="send",
                param_name="model/data",
                reason="send 必须指定模型和 DataID (send ApiModel DataID)"
            )
        if not self.model_parser or not self.data_manager:
            raise InvalidParameterError(
                keyword="send",
                param_name="context",
                reason="send 需要 model_parser 和 data_manager（请通过 SKIExecutor 执行）"
            )
        if self.model_parser.get_model_type(model_name) != MODEL_TYPE_INTERFACE:
            raise InvalidParameterError(
                keyword="send",
                param_name="model",
                reason=f"send 仅支持接口模型: '{model_name}'"
            )
        return self._batch_send(model_name, data_ref)

    @staticmethod
    def _try_parse_json_value(value: str):
        """尝试将字符串解析为 JSON 对象/数组，失败则返回原始字符串"""
        if not isinstance(value, str):
            return value
        stripped = value.strip()
        if stripped and stripped[0] in ('[', '{'):
            try:
                import json
                return json.loads(stripped)
            except (ValueError, TypeError):
                pass
        return value

    def _batch_send(self, model_name: str, data_ref: str) -> bool:
        """批量发送接口请求：从模型和数据表组装 HTTP 请求

        数据引用格式: send ModelName DataID
        - 数据表名 = 模型名（强制一致）
        - data_ref 直接就是 DataID

        接口模型元素命名约定：
        - _method: HTTP 请求方式（GET/POST/PUT/DELETE），模型中定义默认值
        - _url: 请求 URL（绝对路径或相对路径）
        - _header_*: 请求头（如 _header_Authorization）
        - 其他元素: 请求体字段（POST/PUT → JSON body；GET/DELETE → 查询参数）
        """
        table_name = model_name
        data_id = data_ref

        if '.' in data_id:
            raise InvalidParameterError(
                keyword="send", param_name="data",
                reason=f"data 只能是 DataID（如 'D001'），不能包含表名前缀，错误值: '{data_id}'"
            )

        model = self.model_parser.get_model(model_name)
        data_row = self.data_manager.get_data(table_name, data_id)

        if not model:
            raise InvalidParameterError(
                keyword="send", param_name="model",
                reason=f"模型不存在: '{model_name}'"
            )
        if not data_row:
            raise InvalidParameterError(
                keyword="send", param_name="data",
                reason=f"数据不存在: 表 '{table_name}' 中找不到 DataID='{data_id}'"
            )

        logger.info(f"接口请求: 模型={model_name}, DataID={data_id}")

        method = "GET"
        url = ""
        headers = {}
        body = {}

        for element_name, element_info in model.items():
            if element_name.startswith('__'):
                continue
            if element_name in data_row:
                value = str(data_row[element_name])
                if self.data_resolver:
                    value = self.data_resolver.resolve_with_return(value)
            else:
                value = element_info.get('value', '')

            if not value or not value.strip():
                continue
            value = value.strip()

            if element_name == '_method':
                method = value.upper()
            elif element_name == '_url':
                url = value
            elif element_name.startswith('_header_'):
                header_name = element_name[8:]
                headers[header_name] = value
            else:
                value_upper = value.upper()
                if value_upper == 'BLANK':
                    body[element_name] = ''
                elif value_upper == 'NULL':
                    body[element_name] = None
                elif value_upper == 'NONE':
                    continue
                else:
                    # 自动解析 JSON 格式的值（数组或对象）
                    body[element_name] = self._try_parse_json_value(value)

        if not url:
            raise InvalidParameterError(
                keyword="send", param_name="_url",
                reason="接口模型或数据中缺少 _url（请求地址）"
            )

        try:
            from ..api.rest_helper import RestHelper, build_http_result
        except ImportError:
            from rodski.api.rest_helper import RestHelper, build_http_result

        # 从浏览器获取 cookies 以共享登录态
        browser_cookies = None
        if hasattr(self.driver, 'get_cookies'):
            browser_cookies = self.driver.get_cookies()
            if browser_cookies:
                logger.debug(f"携带 {len(browser_cookies)} 个浏览器 cookies")

        # 压测模式：通过 LoadDriver.http_request() 让 Locust 统计请求
        # 用 _is_load_driver is True 严格匹配，避免 MagicMock 误触发（MagicMock 的属性是 truthy 对象而非 True）
        if getattr(self.driver, '_is_load_driver', None) is True:
            try:
                result_data = self.driver.http_request(
                    method=method,
                    url=url,
                    headers=headers or None,
                    json=body if body else None,
                    name=f"{method} {url}",
                )
                self.store_return(result_data)
                # Auto Capture
                if self.model_parser and model_name:
                    ac_fields = self.model_parser.get_auto_capture(model_name, 'send')
                    if ac_fields:
                        capture = self._run_auto_capture_send(result_data, ac_fields)
                        result_data['_capture'] = capture
                        self._context.history[-1] = result_data
                logger.info(f"HTTP {method} {url} → {result_data.get('status')}")
                return True
            except Exception as e:
                raise DriverError(f"HTTP {method} 请求失败（load 模式）: {url} - {e}")

        try:
            if method in ('POST', 'PUT', 'PATCH'):
                response = RestHelper.send_request(
                    method=method, url=url,
                    headers=headers or None,
                    body=body if body else None,
                    cookies=browser_cookies,
                )
            else:
                if body:
                    from urllib.parse import urlencode
                    sep = '&' if '?' in url else '?'
                    url = f"{url}{sep}{urlencode(body)}"
                response = RestHelper.send_request(
                    method=method, url=url,
                    headers=headers or None,
                    cookies=browser_cookies,
                )
        except Exception as e:
            raise DriverError(f"HTTP {method} 请求失败: {url} - {e}")

        try:
            json_body = response.json()
            logger.debug(f"响应体: {json_body}")
        except (ValueError, TypeError):
            json_body = response.text
            logger.debug(f"响应文本(前500字): {response.text[:500]}")
        result_data = build_http_result(response.status_code, json_body)

        self.store_return(result_data)

        # Auto Capture
        if self.model_parser and model_name:
            ac_fields = self.model_parser.get_auto_capture(model_name, 'send')
            if ac_fields:
                capture = self._run_auto_capture_send(result_data, ac_fields)
                result_data['_capture'] = capture
                self._context.history[-1] = result_data

        logger.info(f"HTTP {method} {url} → {response.status_code}")
        return True

    def _kw_check(self, params: Dict) -> bool:
        """check → verify 的内部别名，保留向后兼容"""
        return self._kw_verify(params)

    def _kw_wait(self, params: Dict) -> bool:
        """等待"""
        import time
        seconds = params.get("seconds") or params.get("data", "1.0")
        logger.info(f"等待: {seconds}秒")
        time.sleep(float(seconds))
        self.store_return(True)
        return True

    def _kw_navigate(self, params: Dict) -> bool:
        """导航到URL，如果当前没有浏览器则自动创建新实例"""
        url = params.get("url", "") or params.get("data", "")
        if not url:
            raise InvalidParameterError(
                keyword="navigate",
                param_name="url",
                reason="缺少必需参数 'url'"
            )

        # 移动端 App URI 路由（在 HTTP URL 处理之前）
        if url.startswith("app://android/"):
            parts = url[len("app://android/"):].split("/", 1)
            package = parts[0]
            activity = parts[1] if len(parts) > 1 else None
            mobile_driver = self._get_mobile_driver("android")
            result = mobile_driver.start_app(package, activity)
            # 启动失败必须抛出去：start_app 返回 False 时若照常返回，步骤会记成
            # status=OK，而 App 其实停在别的页面 —— 后续元素定位失败的报错会指向
            # 「找不到元素」，真正的起因（没跳转成功）在几百行前，极难定位。
            if not result:
                raise DriverError(f"启动 App 失败: {url}")
            self.store_return(True)
            return result

        # v11.14.0 鸿蒙：app://harmony/<bundleName>[/<abilityName>]，ability 省略时用应用主 Ability（SSPEC-010 C-1 / C-4）
        if url.startswith("app://harmony/"):
            parts = url[len("app://harmony/"):].split("/", 1)
            bundle = parts[0].strip()
            ability = parts[1].strip() if len(parts) > 1 and parts[1].strip() else None
            if not bundle:
                raise InvalidParameterError(
                    keyword="navigate", param_name="url",
                    reason=f"鸿蒙应用地址缺少 bundleName: {url}（格式 app://harmony/<bundleName>[/<abilityName>]）")
            mobile_driver = self._get_mobile_driver("harmony")
            result = mobile_driver.start_app(bundle, ability)
            if not result:
                raise DriverError(f"启动 App 失败: {url}")
            self.store_return(True)
            return result

        if url.startswith("app://ios/"):
            bundle_id = url[len("app://ios/"):]
            mobile_driver = self._get_mobile_driver("ios")
            result = mobile_driver.start_app(bundle_id)
            if not result:
                raise DriverError(f"启动 App 失败: {url}")
            self.store_return(True)
            return result

        # 原有 HTTP URL 逻辑
        self._ensure_driver()
        self._evidence_driver_type = "web"
        logger.info(f"导航: {url}")
        result = self.driver.navigate(url)
        if not result:
            raise DriverError(f"导航失败: {url}")
        self.store_return(True)
        return result

    def _kw_launch(self, params: Dict) -> bool:
        """启动应用或打开页面

        Web 模型: 等同于 navigate，打开 URL
        Desktop 模型: 启动桌面应用
        接口模型: 不支持，抛出明确错误
        """
        model_name = params.get("model", "")
        data_ref = params.get("data", "")

        # 检查模型类型：接口模型不支持 launch
        model_type = self.model_parser.get_model_type(model_name) if self.model_parser else None
        if model_type == MODEL_TYPE_INTERFACE:
            raise InvalidParameterError(
                keyword="launch",
                param_name="model",
                reason=f"launch 不支持接口模型，请使用 send: '{model_name}'"
            )

        driver_type = self.model_parser.get_model_driver_type(model_name) if self.model_parser else LEGACY_DRIVER_TYPE_WEB
        if driver_type == LEGACY_DRIVER_TYPE_WEB:
            # Web 模型或无模型名时，尝试作为 URL 导航
            target = data_ref
            if not target:
                raise InvalidParameterError(
                    keyword="launch",
                    param_name="data",
                    reason="缺少必需参数（URL 或应用路径）"
                )
            if target.startswith(("http://", "https://")):
                logger.info(f"打开页面: {target}")
                self._ensure_driver()
                result = self.driver.navigate(target)
            else:
                # 非 URL 且无特定驱动，当作桌面应用启动
                logger.info(f"启动应用: {target}")
                self._ensure_driver()
                result = self.driver.launch(app_path=target)
        else:
            target_driver = self._get_driver_for_type(driver_type)
            if driver_type in self._MOBILE_LAUNCH_TYPES:
                # 移动端模型（v11.15.0，GitLab rodski#1）：按包名 / Bundle ID 启动，支持重启与清数据
                platform = self._resolve_mobile_platform() if driver_type == "mobile" else driver_type
                result = self._execute_mobile_launch(model_name, data_ref, target_driver, platform)
            else:
                # Desktop 模型: 启动桌面应用
                result = self._execute_desktop_launch(model_name, data_ref, target_driver)

        self.store_return(True)
        return result

    _MOBILE_LAUNCH_TYPES = ("android", "ios", "harmony", "mobile")
    # 各平台 launch 数据行字段：(应用标识字段, 入口字段或 None)
    _MOBILE_LAUNCH_FIELDS = {
        "android": ("app_package", "app_activity"),
        "ios": ("bundle_id", None),
        "harmony": ("bundle_name", "ability_name"),
    }
    _TRUE_VALUES = ("true", "1", "yes", "y", "是")
    _FALSE_VALUES = ("", "false", "0", "no", "n", "否", "blank", "null", "none")

    def _launch_flag(self, model_name: str, data_ref: str, field: str, raw: Any) -> bool:
        if raw is None or isinstance(raw, bool):
            return bool(raw)
        text = str(raw).strip().lower()
        if text in self._TRUE_VALUES:
            return True
        if text in self._FALSE_VALUES:
            return False
        raise InvalidParameterError(
            "launch", field,
            f"{model_name}.{data_ref} 的 {field}='{raw}' 不是布尔值，请填 true / false（也接受 1/0、是/否）")

    def _launch_text(self, raw: Any) -> str:
        if raw is None:
            return ""
        text = str(raw).strip()
        if self.data_resolver and text:
            text = str(self.data_resolver.resolve_with_return(text)).strip()
        return "" if text.upper() in ("BLANK", "NULL", "NONE") else text

    def _execute_mobile_launch(self, model_name: str, data_ref: str, driver: BaseDriver, platform: str) -> bool:
        """移动端 launch：数据行字段见 ``_MOBILE_LAUNCH_FIELDS``，另有 restart / clear_data（布尔，可省略）。"""
        if not self.data_manager:
            raise DriverError("data_manager 未初始化")
        if not data_ref:
            raise InvalidParameterError("launch", "data", f"移动端 launch 需要 DataID（模型 '{model_name}' 的数据行）")
        data = self.data_manager.get_data(model_name, data_ref)
        if not data:
            raise InvalidParameterError(
                "launch", "data", f"数据不存在: 表 '{model_name}' 中找不到 DataID='{data_ref}'")
        id_field, entry_field = self._MOBILE_LAUNCH_FIELDS[platform]
        app_id = self._launch_text(data.get(id_field))
        if not app_id:
            raise InvalidParameterError(
                "launch", id_field,
                f"{platform} 模型 '{model_name}' 的数据行 {data_ref} 缺少 {id_field}"
                + {"android": "（应用包名，如 com.android.settings）",
                   "ios": "（Bundle ID，如 com.apple.Preferences）",
                   "harmony": "（bundleName）"}[platform])
        entry = self._launch_text(data.get(entry_field)) if entry_field else ""
        restart = self._launch_flag(model_name, data_ref, "restart", data.get("restart"))
        clear_data = self._launch_flag(model_name, data_ref, "clear_data", data.get("clear_data"))
        kwargs: Dict[str, Any] = {id_field: app_id, "restart": restart, "clear_data": clear_data}
        if entry_field:
            kwargs[entry_field] = entry or None
        logger.info(f"启动 App: {app_id}" + (f"/{entry}" if entry else "")
                    + (" [清数据]" if clear_data else " [重启]" if restart else ""))
        result = driver.launch(**kwargs)
        if result is False:
            raise DriverError(f"启动 App 失败: {app_id}")
        return True

    def _execute_navigate(self, model_name: str, data_ref: str) -> bool:
        """执行 Web 导航"""
        if not self.data_manager:
            raise DriverError("data_manager 未初始化")
        data = self.data_manager.get_data(model_name, data_ref)
        url = data.get("url", "")
        if not url:
            raise InvalidParameterError("launch", "url", "数据中缺少 url 字段")
        logger.info(f"导航: {url}")
        return self.driver.navigate(url)

    def _execute_desktop_launch(self, model_name: str, data_ref: str, driver: Optional[BaseDriver] = None) -> bool:
        """执行 Desktop 应用启动"""
        if not self.data_manager:
            raise DriverError("data_manager 未初始化")
        data = self.data_manager.get_data(model_name, data_ref)
        app_path = data.get("app_path", "")
        app_name = data.get("app_name", "")
        if not app_path and not app_name:
            raise InvalidParameterError("launch", "app_path/app_name", "数据中缺少 app_path 或 app_name 字段")
        logger.info(f"启动应用: {app_path or app_name}")
        target_driver = driver or self.driver
        return target_driver.launch(app_path=app_path or None, app_name=app_name or None)

    def _screenshot_target_driver(self):
        """screenshot 关键字的截图对象：当前活跃驱动（最近一次 UI 步骤实际用的驱动）。

        当前活跃驱动是 Web 驱动（或还没有任何驱动）时沿用旧行为：必要时自动创建浏览器。
        """
        drv = self.active_driver()
        if drv is not None and drv is not self.driver:
            return drv
        self._ensure_driver()
        return self.driver

    def _screenshot_output_path(self, raw_path: str) -> str:
        """screenshot 关键字的输出文件。

        v11.13.1：执行器设置了 evidence_dir（当前用例结果目录下的 screenshots/）时，相对路径写到
        该目录下（结果目录随结果一起上传），未写路径时按时间戳命名；绝对路径照写。
        未设置 evidence_dir（引擎单独使用）时保持旧行为：相对 module_dir。
        """
        evidence_dir = getattr(self, "evidence_dir", None)
        if evidence_dir:
            base = Path(evidence_dir)
            if not raw_path:
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                return str(base / f"screenshot_{stamp}.png")
            path_obj = Path(raw_path)
            if path_obj.is_absolute():
                return str(path_obj)
            target = (base / path_obj).resolve()
            try:
                target.relative_to(base.resolve())
            except ValueError:  # ../ 逃出结果目录：只取文件名
                target = base / path_obj.name
            return str(target)
        path = raw_path or "screenshot.png"
        # 解析相对路径：相对于 module_dir（与 assert 关键字一致）
        if self._module_dir:
            path_obj = Path(path)
            if not path_obj.is_absolute():
                path = str(self._module_dir / path)
        return path

    def _kw_screenshot(self, params: Dict) -> bool:
        """截图（v11.13.1：对当前活跃驱动截图，文件写到用例结果目录）"""
        self._last_screenshot_file = None
        target_driver = self._screenshot_target_driver()
        path = self._screenshot_output_path(params.get("path", "") or params.get("data", "") or "")
        if getattr(self, "evidence_dir", None):
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        logger.info(f"截图: {path}")
        ok = target_driver.screenshot(path)
        if ok:
            self._last_screenshot_file = path
        return ok

    def _kw_assert(self, params: Dict) -> bool:
        """图片/视频视觉断言

        支持两种数据格式：
        1. 直接格式（assert 关键字直接携带参数）:
           assert[type=image,reference=img/expected_modal.png,threshold=0.85]

        2. 数据引用格式（通过数据表间接引用）:
           assert[type=video,reference=img/expected_frame.png,threshold=0.85,video_source=recording,position=middle]

        参数说明（type=image）:
        - type: 断言类型，image 或 video
        - reference: 预期图片路径（相对于 images/assert/ 或绝对路径）
        - threshold: 匹配度阈值，默认 0.8
        - scope: 断言范围，full（全屏）或 element（元素区域），默认 full
        - wait: 等待秒数，0=立即断言，>0=轮询等待，默认 0
        - element_bbox: 元素区域，scope=element 时格式 x,y,w,h

        参数说明（type=video）:
        - type: 断言类型，固定为 video
        - reference: 预期图片路径
        - threshold: 匹配度阈值，默认 0.8
        - video_source: 视频源，recording（内置录屏）或文件路径，默认 recording
        - position: 关键帧位置，start/middle/end/any，默认 any
        - time_range: 时间范围，start,end 格式（秒）
        - wait: 等待秒数，0=立即断言，>0=轮询等待，默认 0
        """
        # 1. 获取断言参数字符串
        raw_data = params.get("data", "") or params.get("assert_params", "")
        if not raw_data:
            raise InvalidParameterError(
                keyword="assert",
                param_name="data",
                reason="assert 缺少参数，格式: assert[type=image,reference=...,threshold=...]"
            )

        # 2. 解析参数字符串
        inner = raw_data.strip()
        if inner.startswith("assert[") and inner.endswith("]"):
            inner = inner[7:-1]  # 去掉 assert[...] 包装

        parsed = self._parse_kv_args(inner)

        # 3. 提取参数
        assert_type = parsed.get("type", "image")

        # 获取公共参数
        reference = parsed.get("reference", "")
        threshold = float(parsed.get("threshold", "0.8"))
        scope = parsed.get("scope", "full")
        wait = int(parsed.get("wait", "0"))
        element_bbox_str = parsed.get("element_bbox", "")

        # 解析 element_bbox
        element_bbox = None
        if scope == "element" and element_bbox_str:
            parts = element_bbox_str.split(",")
            if len(parts) == 4:
                element_bbox = {
                    "x": int(parts[0].strip()),
                    "y": int(parts[1].strip()),
                    "w": int(parts[2].strip()),
                    "h": int(parts[3].strip()),
                }

        # 解析 reference 路径
        module_dir = self._module_dir or (
            resolve_module_dir(self._case_file) if self._case_file else None
        )
        if module_dir is None:
            raise DriverError(
                "assert 需要知道模块目录（module_dir）以定位 images/assert/ 目录"
            )
        module_dir = Path(module_dir)

        ref_path = ImageMatcher.resolve_reference_path(Path(reference), module_dir)
        if not ref_path.exists():
            raise FileNotFoundError(f"预期图片不存在: {ref_path}")

        # ── type=image ────────────────────────────────────────────
        if assert_type == "image":
            if not reference:
                raise InvalidParameterError(
                    keyword="assert",
                    param_name="reference",
                    reason="assert[type=image] 缺少必需参数: reference"
                )

            logger.info(
                f"视觉断言: type={assert_type}, reference={reference}, "
                f"threshold={threshold}, scope={scope}, wait={wait}"
            )
            screenshot_path = self.driver.take_screenshot()
            if screenshot_path is None:
                raise DriverError("截图失败，无法执行视觉断言")
            # v11.8.17 (BUG-A27): cv2 为可选依赖（rodski[vision]），使用处再导入；缺失时给出安装提示
            _require_cv_deps()
            import cv2
            screenshot = cv2.imread(screenshot_path)
            if screenshot is None:
                raise DriverError(f"无法读取截图文件: {screenshot_path}")

            matcher = ImageMatcher()
            result = matcher.match(
                screenshot=screenshot,
                reference=ref_path,
                threshold=threshold,
                scope=scope,
                wait=wait,
                element_bbox=element_bbox,
            )

            result["screenshot"] = None

            if not result["matched"]:
                saved_path = ImageMatcher.save_failure_screenshot(
                    screenshot,
                    Path(reference).name,
                    failures_dir=module_dir / "images" / "assert" / "failures",
                )
                result["failure_screenshot"] = saved_path
                logger.warning(
                    f"图片断言失败: similarity={result['similarity']} < "
                    f"threshold={threshold}, reference={reference}"
                )
                if saved_path:
                    logger.info(f"失败截图已保存: {saved_path}")

            self.store_return(result)
            if not result["matched"]:
                # v11.8.17 (BUG-A27)：不匹配必须使步骤失败；此前返回 False 仍被记为 PASS
                raise AssertionFailedError(
                    message=(f"图片断言失败: similarity={result['similarity']} < threshold={threshold}, "
                             f"reference={reference}"),
                    details={'similarity': result['similarity'], 'threshold': threshold,
                             'failure_screenshot': result.get('failure_screenshot')},
                )
            return True

        # ── type=video ─────────────────────────────────────────────
        elif assert_type == "video":
            if not reference:
                raise InvalidParameterError(
                    keyword="assert",
                    param_name="reference",
                    reason="assert[type=video] 缺少必需参数: reference"
                )

            video_source = parsed.get("video_source", "recording")
            resolved_video_source = self._current_recording_path if video_source == "recording" and self._current_recording_path else video_source
            position = parsed.get("position", "any")
            time_range_str = parsed.get("time_range", "")

            # 解析 time_range: start,end 格式
            time_range = None
            if time_range_str:
                parts = time_range_str.split(",")
                if len(parts) == 2:
                    time_range = {
                        "start": float(parts[0].strip()),
                        "end": float(parts[1].strip()),
                    }

            logger.info(
                f"视频断言: type={assert_type}, reference={reference}, "
                f"threshold={threshold}, video_source={video_source}, "
                f"resolved_video_source={resolved_video_source}, "
                f"position={position}, wait={wait}"
            )

            analyzer = VideoAnalyzer()
            result = analyzer.match(
                video_source=resolved_video_source,
                reference=ref_path,
                threshold=threshold,
                position=position,
                time_range=time_range,
                scope=scope,
                element_bbox=element_bbox,
                wait=wait,
            )

            if not result["matched"]:
                recording_path = self._current_recording_path if video_source == "recording" else None

                logger.warning(
                    f"视频断言失败: similarity={result['similarity']} < "
                    f"threshold={threshold}, reference={reference}, "
                    f"frames_checked={result['total_frames_checked']}"
                )
                result["failure_recording"] = recording_path

            self.store_return(result)
            if not result["matched"]:
                raise AssertionFailedError(
                    message=(f"视频断言失败: similarity={result['similarity']} < threshold={threshold}, "
                             f"reference={reference}"),
                    details={'similarity': result['similarity'], 'threshold': threshold,
                             'failure_recording': result.get('failure_recording')},
                )
            return True

        else:
            raise InvalidParameterError(
                keyword="assert",
                param_name="type",
                reason=f"暂不支持的断言类型: {assert_type}，目前仅支持 type=image 和 type=video"
            )

    def _kw_verify(self, params: Dict) -> bool:
        """验证 - 与 type 对称的批量验证关键字

        公式: verify ModelName DataID [match_mode=strict|subset]
        自动在 ModelName_verify 数据表中查找 DataID 行，
        遍历模型元素，从界面/接口读取实际值并与期望值比较。

        v11.0.0 新增:
        - match_mode="strict" (默认): 严格模式，_verify 表必须包含所有模型字段
        - match_mode="subset": 子集模式，只校验 _verify 表中声明的字段
        """
        model_name = params.get("model", "")
        data_ref = params.get("data", "")
        match_mode = params.get("match_mode", "strict")  # v11.0.0

        if not model_name or not data_ref:
            raise InvalidParameterError(
                keyword="verify",
                param_name="model/data",
                reason="verify 必须指定模型和 DataID (verify ModelName DataID)"
            )

        # v11.0.0: 验证 match_mode 参数
        if match_mode not in ("strict", "subset"):
            raise InvalidParameterError(
                keyword="verify",
                param_name="match_mode",
                reason=f"match_mode 必须是 'strict' 或 'subset'，得到: '{match_mode}'"
            )

        if not self.model_parser or not self.data_manager:
            raise InvalidParameterError(
                keyword="verify",
                param_name="context",
                reason="verify 需要 model_parser 和 data_manager（请通过 SKIExecutor 执行）"
            )
        return self._batch_verify(model_name, data_ref, match_mode)

    def _batch_verify(self, model_name: str, data_ref: str, match_mode: str = "strict") -> bool:
        """批量验证：遍历模型元素，读取界面/接口实际值，与期望值比较

        数据引用格式: verify ModelName DataID
        - 数据表名 = ModelName_verify（自动拼接，若已含 _verify 则不重复拼接）
        - data_ref 直接就是 DataID

        v11.0.0 新增:
        - match_mode="strict": 迭代 model.items()，要求所有字段都在 data_row 中
        - match_mode="subset": 迭代 data_row.items()，只验证声明的字段
        - 支持断言操作符: {"$gt": 100}, {"$contains": "text"}
        """
        table_name = f"{model_name}_verify" if not model_name.endswith("_verify") else model_name
        data_id = data_ref

        if '.' in data_id:
            raise InvalidParameterError(
                keyword="verify", param_name="data",
                reason=f"data 只能是 DataID（如 'V001'），不能包含表名前缀，错误值: '{data_id}'"
            )

        model = self.model_parser.get_model(model_name)
        data_row = self.data_manager.get_data(table_name, data_id)

        if not model:
            raise InvalidParameterError(
                keyword="verify", param_name="model",
                reason=f"模型不存在: '{model_name}'"
            )
        if not data_row:
            raise InvalidParameterError(
                keyword="verify", param_name="data",
                reason=f"数据不存在: 表 '{table_name}' 中找不到 DataID='{data_id}'"
            )

        logger.info(f"批量验证: 模型={model_name}, 期望数据={data_ref}")

        results = {}
        mismatches = []
        model_type = self.model_parser.get_model_type(model_name)
        driver_type = self.model_parser.get_model_driver_type(model_name)
        target_driver = self._get_driver_for_type(driver_type)

        # 自引用检测：非 UI 模型的 verify 数据中不应使用 ${Return[-1]}
        # 接口/DB 的实际值自动从 Return[-1] 读取，期望值再引用 Return[-1] 等于自比较
        if model_type != MODEL_TYPE_UI:
            for _field_name, _field_val in data_row.items():
                if '${Return[-1]' in str(_field_val):
                    raise InvalidParameterError(
                        keyword="verify",
                        param_name=_field_name,
                        reason=(
                            "接口/DB verify 的实际值已自动从 Return[-1] 读取，"
                            "_verify 期望值必须写字面值或 GlobalValue，"
                            "不能使用 ${Return[-1]}"
                        ),
                    )

        # ── DB verify: 由 _verify 数据行字段驱动比较 ──────────────────
        if model_type == MODEL_TYPE_DATABASE:
            return self._batch_verify_db(data_row, model_name)

        # v11.0.0: 根据 match_mode 选择迭代策略
        if model_type == MODEL_TYPE_INTERFACE:
            # v11.8.14 (BUG-A21/A22): 接口模型同时声明请求与响应字段，_verify 只比较行内出现的字段；
            # status（HTTP 状态码，CORE §4.1）即使模型未声明也从 Return[-1] 取值比较，不能静默忽略；
            # 其余未在模型中声明的列按 CORE §4.7 跳过；`_` 前缀控制元素任何模式下都不参与比较
            fields_to_verify = [(name, model.get(name)) for name in data_row.keys()
                               if not name.startswith('_') and (name in model or name == 'status')]
            logger.debug(f"接口模型: 验证 _verify 行内 {len(fields_to_verify)} 个字段")
        elif match_mode == "subset":
            # 子集模式：迭代 data_row 中的字段，只验证声明的字段
            fields_to_verify = [(name, model.get(name)) for name in data_row.keys()
                               if not name.startswith('__') and name in model]
            logger.debug(f"match_mode=subset: 验证 {len(fields_to_verify)} 个声明字段")
        else:
            # 严格模式（默认）：迭代 model 中的字段，要求全部在 data_row 中
            fields_to_verify = [(name, info) for name, info in model.items()
                               if not name.startswith('__')]
            logger.debug(f"match_mode=strict: 验证 {len(fields_to_verify)} 个模型字段")

        # v11.6.0 (A2) / v11.7.0: UI 模型 verify 在 AutoWait（自动等待）内轮询，直到全部字段匹配或超时；
        # 每 1s 轮询一次（v11.10.0 / REQ-015 起 DOM 与视觉统一；含视觉字段时每轮新截图）；
        # 接口/DB 结果是一次性的，保持单次比对
        auto_wait_ms = self._auto_wait_ms() if model_type == MODEL_TYPE_UI else 0.0
        verify_timeout = auto_wait_ms / 1000.0
        deadline = Deadline(auto_wait_ms)
        poll_interval = _aw.poll_interval_for(
            (info or {}).get('locator_type', '') for _n, info in fields_to_verify
        ) if model_type == MODEL_TYPE_UI else self.VERIFY_RETRY_INTERVAL
        attempts = 0
        last_error: Optional[BaseException] = None
        # 轮询期间驱动使用无等待读取（元素不在 DOM 中立即返回），总等待只由 AutoWait 控制
        instant_toggle = (
            getattr(target_driver, 'set_instant_reads', None) if model_type == MODEL_TYPE_UI else None
        )
        if callable(instant_toggle):
            instant_toggle(True)
        try:
            while True:
                attempts += 1
                round_start = deadline.now()
                try:
                    results, mismatches = self._verify_fields_once(
                        model_name, data_id, data_row, fields_to_verify, match_mode,
                        model_type, driver_type, target_driver,
                    )
                    last_error = None
                except Exception as e:
                    # 读取失败（页面跳转中 context 被销毁、元素瞬时不可读等）视为本轮未匹配继续重试；
                    # 契约类错误与驱动已停止/未预期弹窗直接抛出（CORE §4.6.5）
                    if verify_timeout <= 0 or not self._is_transient_verify_error(e):
                        raise
                    last_error = e
                    results, mismatches = {}, []
                    logger.debug(f"verify 第 {attempts} 次读取失败，视为本轮未匹配继续重试: {e}")
                if (not mismatches and last_error is None) or deadline.expired():
                    break
                deadline.sleep_round(round_start, poll_interval)
        finally:
            if callable(instant_toggle):
                try:
                    instant_toggle(False)
                except Exception:
                    pass
        if last_error is not None:
            # 超时时最后一轮仍读取失败：按最后一次的错误报告
            logger.error(
                f"verify 自动重试 {attempts} 次（AutoWait={_aw.format_ms(auto_wait_ms)}ms）后仍读取失败: {last_error}"
            )
            raise last_error
        if mismatches and attempts > 1:
            logger.info(
                f"verify 自动重试 {attempts} 次（AutoWait={_aw.format_ms(auto_wait_ms)}ms）后仍不匹配，"
                f"按最后一次读取的实际值报告失败"
            )
        elif attempts > 1:
            logger.info(f"verify 第 {attempts} 次读取时全部字段匹配（自动重试）")

        if mismatches:
            failure_payload = dict(results)
            failure_payload['_verify_passed'] = False
            failure_payload['passed'] = False
            failure_payload['_verify_mismatches'] = mismatches
            self.store_return(failure_payload)

            detail = "; ".join(
                f"{m['element']}(期望='{m['expected']}', 实际='{m['actual']}'"
                + (f"，{m['reason']}" if m.get('reason') else "") + ")"
                for m in mismatches
            )
            if attempts > 1:
                default_note = "，未设置，使用默认值" if _aw.is_default_auto_wait(auto_wait_ms) else ""
                detail += (f"（已自动重试等待 {_aw.format_ms(auto_wait_ms)}ms{default_note}，"
                           f"每 {_aw.format_ms(poll_interval * 1000)}ms 读取一次，共 {attempts} 次，DefaultValue.AutoWait）")
            logger.error(f"批量验证失败: {detail}")
            raise AssertionFailedError(
                message=f"批量验证失败: {detail}",
                details={'mismatches': mismatches},
            )

        if len(results) == 0:
            raise AssertionFailedError(
                message="verify 失败: 比较字段数为 0，不允许空校验通过",
                details={'data_id': data_id, 'model': model_name},
            )

        success_payload = dict(results)
        success_payload['_verify_passed'] = True
        success_payload['passed'] = True
        self.store_return(success_payload)
        logger.info(f"批量验证通过: {len(results)} 个字段全部匹配")
        return True

    # v11.6.0 (A2): verify 自动重试的轮询间隔（秒）；v11.7.0 起统一取自 core.auto_wait
    VERIFY_RETRY_INTERVAL = _aw.DOM_POLL_INTERVAL_S
    # 未配置 DefaultValue.AutoWait（自动等待）时的默认值（毫秒）：v11.10.0 起 10000（REQ-015）
    DEFAULT_AUTO_WAIT_MS = _aw.DEFAULT_AUTO_WAIT_MS

    @staticmethod
    def _is_transient_verify_error(exc: BaseException) -> bool:
        """verify 轮询中可视为「本轮未匹配」的瞬时读取错误。

        DriverError（驱动已停止、未预期弹窗除外）与 Playwright 原生错误（如跳转中
        'Execution context was destroyed'）为瞬时错误；契约类错误（InvalidParameterError 等）不是。
        """
        if isinstance(exc, (DriverStoppedError, UnexpectedDialogError)):
            return False
        if isinstance(exc, DriverError):
            return True
        return type(exc).__module__.startswith('playwright')

    def _resolve_verify_timeout(self) -> float:
        """读取 DefaultValue.AutoWait（自动等待，毫秒）并换算为秒（兼容 v11.6.0 接口）。

        解析规则见 :func:`core.auto_wait.resolve_auto_wait_ms`：未配置默认 10000ms，0 = 不自动等待；
        负数 / 非数字 / 旧键 VerifyTimeout → InvalidParameterError。
        """
        try:
            return _aw.resolve_auto_wait_ms(self._global_vars) / 1000.0
        except AutoWaitConfigError as e:
            raise InvalidParameterError(keyword="verify", param_name=e.param_name, reason=e.message)

    @staticmethod
    def _web_selector(locator_type: str, locator_value: str) -> str:
        """把模型定位器转换为 Playwright 选择器（与驱动 _convert_locator 同一实现）。"""
        return to_playwright_selector(locator_type, locator_value)

    def _read_element_state(self, target_driver, operator: str, element_name: str,
                            locator_type: str, locator_value: str, frame: Optional[str]):
        """读取元素状态操作符的实际值：$count*/$exists → 匹配数量，$visible → 是否可见。"""
        if locator_type == 'page':
            # CORE §2.5.6 page 约束第 3 条：元素级操作符不适用于 page 元素（校验先于执行）
            raise InvalidParameterError(
                keyword="verify", param_name=element_name,
                reason=(
                    f"{operator} 是元素级断言，不能用于 page 元素（<location type=\"page\">{locator_value}</location>）。"
                    f"提示: page 元素请写字面值或 $contains 比较；"
                    f"要判断元素是否存在请对 DOM 元素使用 {operator}"
                ),
            )
        if self._is_vision_locator(locator_type):
            raise InvalidParameterError(
                keyword="verify", param_name=element_name,
                reason=f"{operator} 不支持视觉定位器（{locator_type}），请改用 css/id/xpath 等 DOM 定位器",
            )
        selector = self._web_selector(locator_type, locator_value)
        if operator in AssertionEngine.VISIBILITY_OPERATORS:
            if not hasattr(target_driver, 'is_element_visible'):
                raise InvalidParameterError(
                    keyword="verify", param_name=element_name,
                    reason=f"当前驱动 {type(target_driver).__name__} 不支持 $visible 断言（目前仅 Web/Playwright）",
                )
            return bool(target_driver.is_element_visible(selector, frame=frame))
        if not hasattr(target_driver, 'count_elements'):
            raise InvalidParameterError(
                keyword="verify", param_name=element_name,
                reason=f"当前驱动 {type(target_driver).__name__} 不支持 {operator} 断言（目前仅 Web/Playwright）",
            )
        count = target_driver.count_elements(selector, frame=frame)
        return 0 if count is None else int(count)

    def _verify_fields_once(self, model_name: str, data_id: str, data_row: Dict,
                            fields_to_verify: List, match_mode: str, model_type: str,
                            driver_type: str, target_driver) -> Tuple[Dict, List]:
        """读取一次所有待验证字段的实际值并比对，返回 (results, mismatches)。

        契约类错误（字段缺失、操作符参数非法）直接抛出，不进入重试。
        """
        results: Dict[str, Any] = {}
        mismatches: List[Dict[str, Any]] = []
        for element_name, element_info in fields_to_verify:
            if element_name.startswith('__'):
                continue

            # subset 模式：element_info 可能为 None（字段不在 model 中）；接口模型按字段名从 Return 取值
            if match_mode == "subset" and element_info is None and model_type != MODEL_TYPE_INTERFACE:
                logger.debug(f"{element_name}: 不在模型中，跳过（subset 模式）")
                continue

            # strict 模式：要求字段在 data_row 中
            if match_mode == "strict" and element_name not in data_row:
                raise InvalidParameterError(
                    keyword="verify",
                    param_name="data",
                    reason=(
                        f"verify 批量验证失败: 字段 '{element_name}' 在验证数据行 '{data_id}' 中缺失。"
                        f"提示: 默认 strict 模式要求验证行包含模型全部字段；"
                        f"只校验部分字段请在步骤上写 match_mode=\"subset\"，"
                        f"或在该字段填 BLANK 跳过"
                    )
                )

            raw_expected = str(data_row[element_name])

            expected = raw_expected
            if self.data_resolver:
                expected = self.data_resolver.resolve_with_return(expected)

            expected_upper = expected.strip().upper()

            # BLANK: UI 跳过该字段不验证, 接口期望空字符串
            if expected_upper == 'BLANK':
                if model_type == MODEL_TYPE_UI:
                    logger.debug(f"{element_name}: BLANK → 跳过验证")
                    continue
                expected = ''

            # NONE → 跳过验证（CORE §4.1，v11.8.15 BUG-A15：此前接口模型当作期望字符串 "none"）
            if expected_upper == 'NONE':
                logger.debug(f"{element_name}: NONE → 跳过验证")
                continue

            # NULL → 接口期望 null; UI 跳过
            if expected_upper == 'NULL':
                if model_type == MODEL_TYPE_UI:
                    logger.debug(f"{element_name}: {expected_upper} → 跳过验证")
                    continue
                expected_mapped = expected.lower()
                last_return = self.get_return(-1)
                actual_val = last_return.get(element_name) if isinstance(last_return, dict) else last_return
                actual_str = str(actual_val) if actual_val is not None else "null"
                results[element_name] = actual_val
                matched = actual_str == expected_mapped or (expected_mapped == "null" and actual_val is None)
                if not matched:
                    mismatches.append({'element': element_name, 'expected': expected_mapped, 'actual': actual_str})
                logger.debug(f"{element_name}: 实际={actual_str}, 期望={expected_mapped} → {'OK' if matched else 'FAIL'}")
                continue

            # v11.0.0: 检查是否为断言操作符（v11.6.0 起在读取实际值之前解析，
            # 以便元素状态操作符 $count/$exists/$visible 读取数量/可见性而非文本）
            expected_for_comparison = expected
            is_operator = False
            if isinstance(expected, str) and expected.strip().startswith('{'):
                try:
                    expected_dict = json.loads(expected)
                    if AssertionEngine.is_operator_dict(expected_dict):
                        is_operator = True
                        expected_for_comparison = expected_dict
                except json.JSONDecodeError:
                    pass  # 不是 JSON，当普通字符串处理
            elif isinstance(expected, dict) and AssertionEngine.is_operator_dict(expected):
                is_operator = True
                expected_for_comparison = expected
            element_op = (next(iter(expected_for_comparison))
                          if is_operator and AssertionEngine.is_element_operator(expected_for_comparison)
                          else None)
            if element_op and model_type != MODEL_TYPE_UI:
                raise InvalidParameterError(
                    keyword="verify", param_name=element_name,
                    reason=(
                        f"{element_op} 是元素状态断言，只能用于 UI 模型；"
                        f"接口/DB 结果请用 $gt/$gte/$lt/$lte/$contains 或字面值比较"
                    ),
                )

            element_info = element_info or {}
            locator_type = element_info.get('locator_type', '')
            locator_value = element_info.get('locator_value', '')
            frame = element_info.get('frame')
            # 平台感知过滤（WI-48）：移动端按当前平台选取主定位器
            if model_type == MODEL_TYPE_UI:
                _platform = self._current_locator_platform(model_name)
                _locs = element_info.get('locations') or []
                if _platform is not None and _locs:
                    _selected = self.model_parser.select_locations(_locs, _platform)
                    if _selected:
                        locator_type = _selected[0]['type']
                        locator_value = _selected[0]['value']
                        frame = _selected[0].get('frame')
            locator = f"{locator_type}={locator_value}"

            element_state = None
            if model_type == MODEL_TYPE_UI:
                if element_op:
                    # v11.6.0 (A1): 数量 / 存在 / 可见断言，0 匹配按实际数量 0 判定，绝不跳过
                    element_state = self._read_element_state(
                        target_driver, element_op, element_name, locator_type, locator_value, frame,
                    )
                    actual_str = str(element_state)
                elif locator_type == "page":
                    # v11.6.0 (A1/C1): 页面级属性 url / title / path / dialog
                    if not hasattr(target_driver, 'get_page_property'):
                        raise InvalidParameterError(
                            keyword="verify", param_name=element_name,
                            reason=f"当前驱动 {type(target_driver).__name__} 不支持 page 定位类型（目前仅 Web/Playwright）",
                        )
                    actual = target_driver.get_page_property(locator_value)
                    actual_str = str(actual) if actual is not None else ""
                elif locator_type == "vision_image":
                    # vision_image verify 语义：模板存在性断言
                    # 找到模板 → 视为"actual 与 expected 一致"（presence check）
                    # 找不到 → actual 设为明确标识，触发不匹配
                    try:
                        bbox = self._locate_by_vision_image(locator_value, driver=target_driver)
                    except FileNotFoundError as ferr:
                        raise AssertionFailedError(
                            message=f"vision_image 参考图文件不存在: {locator_value}",
                            details={'element': element_name, 'cause': str(ferr)},
                        )
                    if bbox is not None:
                        actual_str = expected  # presence check passed
                        logger.debug(
                            f"{element_name}: vision_image 命中 bbox={bbox} → 视为符合期望 '{expected}'"
                        )
                    else:
                        actual_str = "<vision_image_not_found>"
                        logger.debug(
                            f"{element_name}: vision_image 未命中 (template={locator_value})"
                        )
                elif locator_type == "vision":
                    # vision verify 语义：VLM 语义存在性断言（同 vision_image）
                    # PerceptionUnavailableError 直接向上抛，给用户清晰指引
                    bbox = self._locate_by_perception(
                        locator_value,
                        {"type": locator_type, "value": locator_value},
                        driver=target_driver,
                    )
                    if bbox is not None:
                        actual_str = expected
                        logger.debug(
                            f"{element_name}: vision 命中 bbox={bbox} → 视为符合期望 '{expected}'"
                        )
                    else:
                        actual_str = "<vision_not_found>"
                        logger.debug(
                            f"{element_name}: vision 未命中 (desc={locator_value})"
                        )
                elif driver_type in ("android", "ios", "harmony", "mobile"):
                    # 移动端：通过 locator 直接读取元素文本
                    actual = target_driver.get_element_text_by_locator(
                        locator_type, locator_value
                    )
                    actual_str = str(actual) if actual is not None else ""
                elif frame and hasattr(target_driver, 'get_text_locator'):
                    # v11.6.0 (C2): iframe 内元素
                    actual = target_driver.get_text_locator(
                        self._web_selector(locator_type, locator_value), frame=frame
                    )
                    actual_str = str(actual) if actual is not None else ""
                elif hasattr(target_driver, 'get_text_locator'):
                    if locator_type == 'id':
                        actual = target_driver.get_text_locator(f"#{locator_value}")
                    elif locator_type == 'css':
                        actual = target_driver.get_text_locator(locator_value)
                    else:
                        actual = target_driver.get_text_locator(locator)
                    actual_str = str(actual) if actual is not None else ""
                else:
                    actual = target_driver.get_text(locator)
                    actual_str = str(actual) if actual is not None else ""
            else:
                last_return = self.get_return(-1)
                if isinstance(last_return, dict):
                    actual_val = self._get_nested_return(last_return, locator_value or element_name)
                    actual_str = str(actual_val) if actual_val is not None else ""
                else:
                    actual_str = str(last_return) if last_return is not None else ""

            results[element_name] = actual_str

            # 执行比较
            if is_operator:
                # v11.0.0: 使用断言操作符
                try:
                    # 获取实际值（非字符串形式）
                    if element_op:
                        actual_val = element_state
                    elif model_type == MODEL_TYPE_UI:
                        actual_val = actual_str
                    else:
                        last_return = self.get_return(-1)
                        if isinstance(last_return, dict):
                            actual_val = self._get_nested_return(last_return, locator_value or element_name)
                        else:
                            actual_val = last_return

                    AssertionEngine.evaluate(actual_val, expected_for_comparison)
                    matched = True
                    logger.debug(
                        f"{element_name}: 实际={actual_val}, 操作符={expected_for_comparison} → OK"
                    )
                except ValueError as ve:
                    # 操作符期望值格式错误属于契约错误，不重试
                    raise InvalidParameterError(
                        keyword="verify", param_name=element_name,
                        reason=f"{ve}。示例: {{\"$count\": 10}} / {{\"$exists\": true}} / {{\"$visible\": false}}",
                    )
                except AssertOpError as ae:
                    matched = False
                    logger.debug(f"{element_name}: 断言操作符失败 - {ae}")
                    mismatches.append({
                        'element': element_name,
                        'expected': str(expected_for_comparison),
                        'actual': actual_str,
                        'reason': str(ae),
                    })
            else:
                # 传统字符串相等比较
                matched = actual_str == expected
                logger.debug(
                    f"{element_name}: 实际='{actual_str}', 期望='{expected}' → {'OK' if matched else 'FAIL'}"
                )

                if not matched:
                    mismatches.append({
                        'element': element_name,
                        'expected': expected,
                        'actual': actual_str,
                    })

        return results, mismatches

    def _batch_verify_db(self, data_row: Dict, model_name: str) -> bool:
        """DB verify: 由 _verify 数据行字段驱动比较

        - 实际值来自 Return[-1]（查询结果）
        - 若 Return[-1] 是 list，自动取第一项（设计决策 D2）
        - 遍历 data_row 中非 __* 字段，逐一与实际值比较
        """
        last_return = self.get_return(-1)

        # 若查询结果为空 → 直接失败
        if last_return is None or (isinstance(last_return, list) and len(last_return) == 0):
            raise AssertionFailedError(
                message="DB verify 失败: 查询结果为空",
                details={'model': model_name},
            )

        # list 结果自动取第一项（设计决策 D2）
        actual_data = last_return
        if isinstance(actual_data, list):
            actual_data = actual_data[0]

        results = {}
        mismatches = []
        compared_count = 0

        for field, raw_expected in data_row.items():
            if field.startswith('__'):
                continue

            raw_expected = str(raw_expected)

            # 自引用检测
            if '${Return[-1]' in raw_expected:
                raise InvalidParameterError(
                    keyword="verify",
                    param_name=field,
                    reason=(
                        "接口/DB verify 的实际值已自动从 Return[-1] 读取，"
                        "_verify 期望值必须写字面值或 GlobalValue，"
                        "不能使用 ${Return[-1]}"
                    ),
                )

            expected = raw_expected
            if self.data_resolver:
                expected = self.data_resolver.resolve_with_return(expected)

            expected_upper = expected.strip().upper()

            # BLANK / NONE → 跳过该字段不验证
            if expected_upper in ('BLANK', 'NONE'):
                # NONE 跳过验证（CORE §4.1，v11.8.15 BUG-A15），字段缺失也不报错
                logger.debug(f"{field}: {expected_upper} → 跳过验证")
                continue

            # 检查字段是否存在于实际结果中
            if not isinstance(actual_data, dict):
                raise AssertionFailedError(
                    message="DB verify 失败: 查询结果不是字典类型，无法按字段比较",
                    details={'model': model_name, 'actual_type': type(actual_data).__name__},
                )

            if field not in actual_data:
                raise AssertionFailedError(
                    message=f"DB verify 失败: 查询结果中缺少字段 '{field}'",
                    details={'model': model_name, 'field': field},
                )

            actual_val = actual_data[field]

            # NULL 特殊处理
            if expected_upper == 'NULL':
                expected_mapped = expected.lower()
                actual_str = str(actual_val) if actual_val is not None else "null"
                results[field] = actual_val
                compared_count += 1
                matched = actual_str == expected_mapped or (expected_mapped == "null" and actual_val is None)
                if not matched:
                    mismatches.append({'element': field, 'expected': expected_mapped, 'actual': actual_str})
                logger.debug(f"{field}: 实际={actual_str}, 期望={expected_mapped} → {'OK' if matched else 'FAIL'}")
                continue

            actual_str = str(actual_val) if actual_val is not None else ""
            results[field] = actual_str
            compared_count += 1

            # v11.8.16 (BUG-A23): 断言操作符（GUIDE §5.7.1 适用 DB），按查询结果原始值求值
            operator = None
            if expected.strip().startswith('{'):
                try:
                    parsed = json.loads(expected)
                    if AssertionEngine.is_operator_dict(parsed):
                        operator = parsed
                except json.JSONDecodeError:
                    pass
            if operator is not None:
                if AssertionEngine.is_element_operator(operator):
                    raise InvalidParameterError(
                        keyword="verify", param_name=field,
                        reason=(
                            f"{next(iter(operator))} 是元素状态断言，只能用于 UI 模型；"
                            f"接口/DB 结果请用 $gt/$gte/$lt/$lte/$contains 或字面值比较"
                        ),
                    )
                try:
                    AssertionEngine.evaluate(actual_val, operator)
                    logger.debug(f"{field}: 实际={actual_val}, 操作符={operator} → OK")
                except ValueError as ve:
                    raise InvalidParameterError(keyword="verify", param_name=field, reason=str(ve))
                except AssertOpError as ae:
                    logger.debug(f"{field}: 断言操作符失败 - {ae}")
                    mismatches.append({
                        'element': field, 'expected': str(operator),
                        'actual': actual_str, 'reason': str(ae),
                    })
                continue

            matched = actual_str == expected
            logger.debug(f"{field}: 实际='{actual_str}', 期望='{expected}' → {'OK' if matched else 'FAIL'}")

            if not matched:
                mismatches.append({
                    'element': field,
                    'expected': expected,
                    'actual': actual_str,
                })

        # 0 字段比较 → 失败
        if compared_count == 0:
            raise AssertionFailedError(
                message="verify 失败: 比较字段数为 0，不允许空校验通过",
                details={'model': model_name},
            )

        if mismatches:
            failure_payload = dict(results)
            failure_payload['_verify_passed'] = False
            failure_payload['passed'] = False
            failure_payload['_verify_mismatches'] = mismatches
            self.store_return(failure_payload)

            detail = "; ".join(
                f"{m['element']}(期望='{m['expected']}', 实际='{m['actual']}')"
                for m in mismatches
            )
            logger.error(f"批量验证失败: {detail}")
            raise AssertionFailedError(
                message=f"批量验证失败: {detail}",
                details={'mismatches': mismatches},
            )

        success_payload = dict(results)
        success_payload['_verify_passed'] = True
        success_payload['passed'] = True
        self.store_return(success_payload)
        logger.info(f"DB 批量验证通过: {compared_count} 个字段全部匹配")
        return True

    # 选择器前缀：含这些前缀的 data 视为 UI 选择器模式
    _SELECTOR_PREFIXES = ("#", ".", "//", "css=", "xpath=", "id=", "text=")

    def _kw_get(self, params: Dict) -> bool:
        """三模式取值关键字

        模式判断（按 model/data 格式）:
        1. model 非空 + data 为 DataID → 模型模式：按模型元素定位读取文本，返回 dict
        2. model 空 + data 含选择器前缀 → UI 选择器模式（低级补充）：直接读取元素文本
        3. model 空 + data 为普通标识符 → 命名访问模式：从 context.named 读取
        三种模式均写入 history。
        """
        model_name = params.get("model", "")
        data = params.get("data", "") or params.get("locator", "")

        # 模式 1: 模型模式
        if model_name and data and self.model_parser and self.data_manager:
            return self._get_model_mode(model_name, data)

        # 模式 2: UI 选择器模式
        if data and any(data.startswith(p) for p in self._SELECTOR_PREFIXES):
            return self._get_selector_mode(data, params.get("var_name", ""))

        # 模式 3: 命名访问模式
        if data:
            return self._get_named_mode(data)

        raise InvalidParameterError(keyword="get", param_name="data", reason="缺少必需参数")

    def _get_model_mode(self, model_name: str, data_ref: str) -> bool:
        """模型模式：按模型元素定位，读取各元素文本，返回 dict

        v11.7.0: 每个元素独立 AutoWait 预算，元素出现即读；AutoWait 内读不到 → ElementWaitTimeoutError
        （v11.6.0 为"静默 None + warning"）。使用模型对应的目标驱动。
        """
        if self.model_parser.get_model_type(model_name) != MODEL_TYPE_UI:
            raise InvalidParameterError(keyword="get", param_name="model", reason=f"get 模型模式仅支持 UI 模型: '{model_name}'")
        model = self.model_parser.get_model(model_name) or {}
        target_driver = self._get_driver_for_type(self.model_parser.get_model_driver_type(model_name))
        result = {}
        for name, elem in model.items():
            if name.startswith('__'):
                continue
            candidates = self._ui_candidates(model_name, elem)
            page_loc = next((l for l in candidates if l.get("type") == "page"), None)
            if page_loc is not None:
                # 页面级属性无查找阶段
                getter = getattr(target_driver, 'get_page_property', None)
                result[name] = getter(page_loc["value"]) if callable(getter) else None
                continue
            result[name] = self._wait_and_read(target_driver, f"{model_name}.{name}", candidates)
        logger.info(f"get 模型模式: {model_name} -> {result}")
        self.store_return(result)
        return True

    def _get_selector_mode(self, locator: str, var_name: str = "") -> bool:
        """UI 选择器模式（低级补充）：直接用选择器读取元素文本"""
        logger.info(f"get UI选择器: {locator}")
        # v11.7.0: 元素出现即读，AutoWait 内读不到 → ElementWaitTimeoutError
        target_driver = self._raw_locator_driver()
        loc_type, loc_value = self._split_raw_locator(locator)
        text = self._wait_and_read(
            target_driver, locator,
            [{"type": loc_type, "value": loc_value, "priority": 1}],
            read_locator=lambda _loc: locator,
        )
        if var_name:
            self._variables[var_name] = text
        self.store_return(text)
        return True

    def _get_named_mode(self, key: str) -> bool:
        """命名访问模式：从 context.named 读取"""
        if key not in self._context.named:
            raise InvalidParameterError(keyword="get", param_name="data", reason=f"命名变量 '{key}' 不存在，请先用 set 写入")
        value = self._context.named[key]
        logger.info(f"get 命名访问: {key} = '{value}'")
        self.store_return(value)
        return True

    def _kw_clear(self, params: Dict) -> bool:
        """清空输入框"""
        locator = params.get("locator", "") or params.get("data", "")
        logger.info(f"清空: {locator}")
        # v11.7.0: 纳入 AutoWait；使用当前 UI 上下文的目标驱动
        target_driver = self._raw_locator_driver()
        # 驱动类上显式实现了 clear_locator（v11.7.0 契约）优先，否则沿用 clear(locator)
        clear_fn = (target_driver.clear_locator
                    if callable(getattr(type(target_driver), 'clear_locator', None))
                    else target_driver.clear)
        result = self._wait_and_act_raw(
            target_driver, locator,
            lambda loc, tmo: self._call_driver(clear_fn, loc, timeout_ms=tmo),
        )
        self.store_return(True)
        return result

    def _kw_get_text(self, params: Dict) -> bool:
        """[已废弃] 请改用 get 关键字"""
        import warnings
        warnings.warn("get_text 已废弃，请改用 get 关键字", DeprecationWarning, stacklevel=2)
        logger.warning("get_text 已废弃，请改用 get 关键字")
        return self._kw_get(params)

    def _kw_evaluate(self, params: Dict) -> bool:
        """在浏览器中执行 JavaScript 表达式并存储返回值

        用法: evaluate | javascript_expression
        表达式结果会自动 store_return，后续步骤通过 ${Return[-N]} 引用。

        执行期间自动捕获浏览器 console.warn / console.error 并输出到执行日志，
        使脚本内部发出的性能告警（如 [rs-perf]）能被自动发现。
        """
        expression = params.get("expression", "") or params.get("data", "")
        if not expression:
            raise InvalidParameterError(
                keyword="evaluate",
                param_name="expression",
                reason="缺少 JavaScript 表达式"
            )

        if expression.strip().startswith("file:"):
            # v11.6.0 (C3): 从模块目录读取脚本，绕开 XML 属性转义（&& < 引号）；
            # 脚本内容原样执行，不做 ${...} 替换（避免误伤 JS 模板字符串）
            script_path = self._resolve_evaluate_file(expression.strip()[len("file:"):].strip())
            expression = script_path.read_text(encoding="utf-8")
            logger.info(f"evaluate 读取脚本: {script_path}")
        elif self.data_resolver:
            # 先解析表达式中的 Return 引用
            expression = self.data_resolver.resolve_with_return(expression)

        logger.info(f"执行 JS: {expression[:200]}")

        try:
            from ..drivers.playwright_driver import PlaywrightDriver
        except ImportError:
            from rodski.drivers.playwright_driver import PlaywrightDriver
        if not isinstance(self.driver, PlaywrightDriver):
            raise DriverError("evaluate 仅支持 Web 浏览器驱动（PlaywrightDriver）")

        # evaluate 绕过 driver 的公开动作方法、直接操作 page，因此必须自己把
        # （懒启动的）浏览器拉起来：否则 page 为 None，报
        # "'NoneType' object has no attribute 'on'"。探索场景尤其容易命中——
        # `rodski explore-step --action evaluate` 常是本进程的第一个关键字。
        self._ensure_driver()
        ensure_browser = getattr(self.driver, "_ensure_browser", None)
        if callable(ensure_browser):
            ensure_browser()

        # ── 注册 console 事件监听，捕获 warn/error 级别消息 ──
        page = self.driver.page
        console_messages: list = []

        def _on_console(msg):
            if msg.type in ("warning", "error"):
                console_messages.append((msg.type, msg.text))

        page.on("console", _on_console)
        try:
            result = page.evaluate(expression)
        except Exception as e:
            raise DriverError(f"JavaScript 执行失败: {e}")
        finally:
            page.remove_listener("console", _on_console)

        # ── 输出捕获到的 console 告警 ──
        for level, text in console_messages:
            # 截断过长消息，避免日志爆炸
            logger.warning(f"[JS:{level}] {text[:500]}")

        logger.info(f"JS 结果: {str(result)[:200]}")
        self.store_return(result)
        return True

    def _resolve_evaluate_file(self, rel: str) -> Path:
        """解析 evaluate 的 file: 脚本路径：只允许模块目录内的相对路径，拒绝越界与绝对路径。"""
        example = '示例: <test_step action="evaluate" model="" data="file:fun/js/check.js"/>'
        if not rel:
            raise InvalidParameterError(
                keyword="evaluate", param_name="data",
                reason=f"file: 后缺少脚本路径。{example}",
            )
        module_dir = self._module_dir or (
            resolve_module_dir(self._case_file) if self._case_file else None
        )
        if module_dir is None:
            raise InvalidParameterError(
                keyword="evaluate", param_name="data",
                reason="无法确定模块目录，file: 脚本需通过 rodski run 在模块内执行",
            )
        base = Path(module_dir).resolve()
        raw = Path(rel)
        if raw.is_absolute() or raw.drive:
            raise InvalidParameterError(
                keyword="evaluate", param_name="data",
                reason=f"file: 只接受模块目录内的相对路径，不能是绝对路径: '{rel}'。{example}",
            )
        target = (base / raw).resolve()
        try:
            target.relative_to(base)
        except ValueError:
            raise InvalidParameterError(
                keyword="evaluate", param_name="data",
                reason=f"file: 路径越出模块目录（{base}）: '{rel}'。脚本请放在模块内，如 fun/js/",
            )
        if not target.is_file():
            raise InvalidParameterError(
                keyword="evaluate", param_name="data",
                reason=f"file: 脚本不存在: {target}（路径相对模块目录 {base}）",
            )
        return target

    def _kw_upload_file(self, params: Dict) -> bool:
        """上传文件"""
        locator = params.get("locator", "") or params.get("model", "")
        file_path = params.get("file_path", "") or params.get("data", "")
        logger.info(f"上传文件: {file_path} -> {locator}")
        # v11.7.0: file input 纳入 AutoWait；使用当前 UI 上下文的目标驱动
        target_driver = self._raw_locator_driver()
        result = self._wait_and_act_raw(
            target_driver, locator,
            lambda loc, tmo: self._call_driver(target_driver.upload_file, loc, file_path, timeout_ms=tmo),
        )
        self.store_return(True)
        return result

    # ── 高级关键字 ─────────────────────────────────────────────────

    def _kw_set(self, params: Dict) -> bool:
        """写入命名变量到 context.named —— **不进 Return 历史**

        格式: set | key=value_expr
        value_expr 支持 ${Return[-1].field} 等已解析模板（由 data_resolver 在上游处理）

        变量可从三处读到：`${key}` 模板、`get | | key`、context.named。
        产物**不**追加到 Return 历史，故 set 不改变 `${Return[-N]}` 的语义。
        """
        data = params.get("data", "") or params.get("value", "")
        if not data or "=" not in data:
            raise InvalidParameterError(keyword="set", param_name="data", reason="格式应为 key=value")
        key, value = data.split("=", 1)
        key = key.strip()
        if not key:
            raise InvalidParameterError(keyword="set", param_name="data", reason="key 不能为空")
        # 执行器已用 resolve_case_data 解析过（resolved=True）时不再解析：二次解析会把
        # $${random(...)} 转义还原出的字面量 ${random(...)} 当作调用求值（v11.8.24 BUG-A18）
        if self.data_resolver and not params.get("resolved"):
            value = self.data_resolver.resolve_with_return(value)
        logger.info(f"set: {key} = '{value}'")
        self._context.named[key] = value
        # Also write into data_resolver.data_source so `${key}` resolves in
        # subsequent send/verify steps (not only via get/named access).
        if self.data_resolver:
            self.data_resolver.set_var(key, value)
        # 注意：不调用 store_return(value)。set 的语义是“命名变量 + 模板解析源”，
        # 而不是产生一个新的 Return 历史项。若此处 store_return，会污染紧随其后的
        # ${Return[-1]}（例如 send -> set auth_token=${Return[-1].token} -> verify
        # 本应读取 send 响应，却会读到 set 的 auth_token 值）。
        return True

    def _kw_run(self, params: Dict) -> bool:
        """执行代码 - 支持内置函数和外部脚本

        优先级:
        1. 内置函数：data 匹配 "函数名(参数...)" 格式时，查 BUILTIN_REGISTRY
        2. 外部脚本：未匹配内置函数时，走 fun/ 目录脚本逻辑

        内置函数格式: run | | mock_route('/api/users', status=200, body='[]')
        外部脚本格式: run | 工程名 | 代码文件路径

        目录结构:
            test_project/
            ├── case/          ← 用例文件
            └── fun/           ← 代码工程根目录
                └── <工程名>/  ← model 列指定
                    └── xxx.py ← data 列指定

        脚本的 stdout 输出自动保存为步骤返回值（尝试 JSON 解析）。

        超时（v11.12.0）：test_step 的 timeout 属性（秒）> DefaultValue.RunTimeout（秒）> 300。
        失败 / 超时时，报错信息附带 stderr 与 stdout 的末尾部分，完整输出写入执行日志。
        """
        project_name = params.get("model", "")
        code_path = params.get("data", "")

        # timeout 只对外部脚本生效；内置函数各有自己的超时参数
        if params.get("timeout") not in (None, "") and code_path and not project_name \
                and self._parse_builtin_call(code_path) is not None:
            raise InvalidParameterError(
                keyword="run", param_name="timeout",
                reason="timeout 属性只对 fun/ 外部脚本生效，内置函数请用函数自身的超时参数"
            )

        # ── 内置函数查找 ──────────────────────────────────────────
        if code_path and not project_name:
            builtin_result = self._try_builtin_call(code_path)
            if builtin_result is not None:
                return builtin_result

        if not code_path:
            raise InvalidParameterError(
                keyword="run", param_name="data",
                reason="缺少代码文件路径"
            )

        if not self._module_dir and not self._case_file:
            raise InvalidParameterError(
                keyword="run", param_name="context",
                reason="run 需要知道测试模块目录以定位 fun/ 目录"
            )

        base_dir = self._module_dir or (resolve_module_dir(self._case_file) if self._case_file else None)
        if base_dir is None:
            raise InvalidParameterError(
                keyword="run", param_name="context",
                reason="run 需要知道测试模块目录以定位 fun/ 目录"
            )
        base_dir = Path(base_dir).resolve()
        fun_dir = base_dir / "fun"

        # ── 解析 code_path：分离脚本路径和参数 ──
        parts = code_path.split(None, 1)
        script_file = parts[0]
        script_args = parts[1].split() if len(parts) > 1 else []

        # ── 路径规范化：防止 fun/fun/ 双重前缀 ──
        # 如果 data 以 "fun/" 开头，去掉该前缀（因为会自动拼接 fun_dir）
        if script_file.startswith("fun/") or script_file.startswith("fun\\"):
            script_file = script_file[4:]  # strip "fun/"

        if project_name:
            project_dir = (fun_dir / project_name).resolve()
            script_path = (project_dir / script_file).resolve()
        else:
            project_dir = fun_dir.resolve()
            script_path = (fun_dir / script_file).resolve()

        # ── 路径安全检查：禁止逃出 fun/ 目录 ──
        fun_dir_resolved = fun_dir.resolve()
        try:
            script_path.relative_to(fun_dir_resolved)
        except ValueError:
            raise InvalidParameterError(
                keyword="run", param_name="data",
                reason="run 脚本路径不能逃出 fun/ 目录"
            )

        if not script_path.exists():
            raise InvalidParameterError(
                keyword="run", param_name="data",
                reason=f"代码文件不存在: {script_path}"
            )

        timeout = self._resolve_run_timeout(params)
        logger.info(f"执行代码: {script_path}（超时 {timeout:g}s）")

        # 子进程不缓冲输出：超时被 kill 时，已 print 的内容仍能拿到；统一 UTF-8 避免 Windows 乱码
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        try:
            result = subprocess.run(
                [sys.executable, str(script_path)] + script_args,
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                cwd=str(project_dir.resolve()),
                timeout=timeout,
                env=env,
            )
        except subprocess.TimeoutExpired as e:
            stdout, stderr = _decode_output(e.stdout), _decode_output(e.stderr)
            _log_run_output(logging.ERROR, f"代码执行超时 ({timeout:g}s): {script_path}", stdout, stderr)
            raise DriverError(
                f"代码执行超时 ({timeout:g}s): {script_path}；"
                f"可用 test_step 的 timeout 属性或 DefaultValue.RunTimeout 调整（单位秒）"
                + _format_output_tail(stdout, stderr, empty_hint="（超时前脚本没有任何输出）")
            )

        if result.returncode != 0:
            _log_run_output(logging.ERROR, f"代码执行失败（退出码 {result.returncode}）: {script_path}",
                            result.stdout, result.stderr)
            raise DriverError(
                f"代码执行失败（退出码 {result.returncode}）: {script_path}"
                + _format_output_tail(result.stdout, result.stderr, empty_hint="（脚本没有任何输出）")
            )
        if (result.stderr or "").strip():
            # 成功但有 stderr（警告等）：写日志，便于排查
            _log_run_output(logging.INFO, f"代码执行成功但有 stderr 输出: {script_path}", "", result.stderr)

        output = (result.stdout or "").strip()
        if output:
            try:
                parsed = json.loads(output)
                self.store_return(parsed)
            except (json.JSONDecodeError, ValueError):
                self.store_return(output)
        else:
            self.store_return(None)

        logger.info(f"代码执行成功: {script_path}")
        return True

    def _resolve_run_timeout(self, params: Dict) -> float:
        """run 外部脚本的超时（秒）：test_step 的 timeout 属性 > DefaultValue.RunTimeout > 300。"""
        step_value = params.get("timeout")
        if step_value not in (None, ""):
            source, raw = "test_step 的 timeout 属性", step_value
        else:
            raw = ((self._global_vars or {}).get("DefaultValue", {}) or {}).get("RunTimeout")
            if raw is None or str(raw).strip() == "":
                return DEFAULT_RUN_TIMEOUT_S
            source = "DefaultValue.RunTimeout"
        try:
            value = float(str(raw).strip())
        except ValueError:
            value = -1.0
        if not value > 0 or value == float("inf"):
            raise InvalidParameterError(
                keyword="run", param_name="timeout",
                reason=f"{source} 必须是大于 0 的秒数，得到: '{raw}'"
            )
        return value

    @staticmethod
    def _parse_builtin_call(expr: str) -> Optional[tuple]:
        """解析内置函数调用表达式

        支持格式: 函数名(参数1, key=value, ...)

        Args:
            expr: 表达式字符串

        Returns:
            (函数名, args列表, kwargs字典) 或 None（不是函数调用格式）
        """
        expr = expr.strip()
        paren_start = expr.find('(')
        if paren_start == -1 or not expr.endswith(')'):
            return None

        func_name = expr[:paren_start].strip()
        if not func_name or not func_name.isidentifier():
            return None

        args_str = expr[paren_start + 1:-1].strip()
        if not args_str:
            return (func_name, [], {})

        # 解析参数：支持字符串引号、嵌套括号
        args = []
        kwargs = {}
        current = ""
        depth = 0
        in_str = None  # None / "'" / '"'

        for ch in args_str:
            if in_str:
                current += ch
                if ch == in_str:
                    in_str = None
                continue
            if ch in ("'", '"'):
                in_str = ch
                current += ch
                continue
            if ch in ('(', '[', '{'):
                depth += 1
                current += ch
                continue
            if ch in (')', ']', '}'):
                depth -= 1
                current += ch
                continue
            if ch == ',' and depth == 0:
                _add_parsed_arg(current.strip(), args, kwargs)
                current = ""
                continue
            current += ch

        if current.strip():
            _add_parsed_arg(current.strip(), args, kwargs)

        return (func_name, args, kwargs)

    def _try_builtin_call(self, expr: str) -> Optional[bool]:
        """尝试将 data 作为内置函数调用（官方进程内扩展点）。

        这是 run 关键字的内置函数分发机制。当 model 为空且 data 匹配
        "函数名(参数...)" 格式时，优先在 BUILTIN_REGISTRY 中查找并执行，
        不走外部脚本逻辑。

        扩展方式：
            1. 在 builtin_ops/ 包中新建模块
            2. 用 @register_builtin 装饰器注册函数
            3. 函数签名接收 _context kwarg（包含 driver, context, global_vars）

        已注册的内置函数：mock_route, wait_for_response, clear_routes

        Args:
            expr: data 列的值，格式为 "函数名(参数1, key=value, ...)"

        Returns:
            True — 调用成功，结果已通过 store_return 保存
            None — 非内置函数格式或函数未注册，调用方应继续走脚本逻辑
        """
        parsed = self._parse_builtin_call(expr)
        if parsed is None:
            return None

        func_name, args, kwargs = parsed

        try:
            from ..builtin_ops import get_builtin
        except ImportError:
            try:
                from builtin_ops import get_builtin
            except ImportError:
                return None

        func = get_builtin(func_name)
        if func is None:
            return None

        # 注入运行时上下文
        kwargs["_context"] = {
            "driver": self.driver,
            "context": self._context,
            "global_vars": self._global_vars,
        }

        logger.info(f"调用内置函数: {func_name}")

        try:
            result = func(*args, **kwargs)
            self.store_return(result)
            logger.info(f"内置函数 {func_name} 执行成功")
            return True
        except Exception as e:
            logger.error(f"内置函数 {func_name} 执行失败: {e}")
            raise

    def _kw_db(self, params: Dict) -> bool:
        """数据库操作 - v5.0 新语法

        新语法格式: DB | 模型名 | 数据行ID

        执行流程:
        1. model 字段 = 数据模型名称 (如 OrderQuery)
        2. data 字段 = 数据行 ID (如 Q001)
        3. 从模型读取 connection 属性和 query 定义
        4. 从数据表读取 query 名称和参数
        5. 替换 SQL 中的 :param 占位符
        6. 执行 SQL → 截断处理 → store_return 保存结果

        ⚠️ 破坏性更新: 不兼容旧语法 (model=连接名, data=TableName.DataID)
        """
        model_name = params.get("model", "")
        data_id = params.get("data", "")

        if not model_name:
            raise InvalidParameterError(
                keyword="DB",
                param_name="model",
                reason="缺少模型名称。新语法: action='DB' model='模型名' data='数据ID'"
            )

        if not data_id:
            raise InvalidParameterError(
                keyword="DB",
                param_name="data",
                reason="缺少数据行 ID"
            )

        # 检测旧语法并报错
        if '.' in data_id:
            raise InvalidParameterError(
                keyword="DB",
                param_name="data",
                reason=(
                    f"检测到旧语法格式 '{data_id}'。\n"
                    f"v5.0+ 不再支持旧语法，请迁移到新语法:\n"
                    f"  旧: <test_step action='DB' model='sqlite_db' data='QuerySQL.Q001'/>\n"
                    f"  新: <test_step action='DB' model='OrderQuery' data='Q001'/>\n"
                    f"详见迁移文档: .pb/specs/db_keyword_design_v2.md"
                )
            )

        # 1. 从 model_parser 读取模型
        if not self.model_parser:
            raise DriverError("ModelParser 未初始化")

        db_model = self.model_parser.get_database_model(model_name)
        if not db_model:
            model_type = self.model_parser.get_model_type(model_name)
            if model_type and model_type != 'database':
                raise InvalidParameterError(
                    keyword="DB",
                    param_name="model",
                    reason=f"模型 '{model_name}' 的类型是 '{model_type}'，不是 'database'。DB 关键字只能使用 type='database' 的模型。"
                )
            raise InvalidParameterError(
                keyword="DB",
                param_name="model",
                reason=f"模型 '{model_name}' 不存在或不是 database 类型"
            )

        connection_name = db_model.get('connection', '')
        if not connection_name:
            raise InvalidParameterError(
                keyword="DB",
                param_name="model",
                reason=f"模型 '{model_name}' 缺少 connection 属性"
            )

        queries = db_model.get('queries', {})

        # 2. 从数据表读取数据
        if not self.data_manager:
            raise DriverError("DataManager 未初始化")

        row_data = self.data_manager.get_data(model_name, data_id)
        if not row_data:
            raise InvalidParameterError(
                keyword="DB",
                param_name="data",
                reason=f"数据表 '{model_name}' 中未找到数据行 '{data_id}'"
            )

        # 3. 获取 SQL（支持两种模式）
        sql = None
        operation = 'query'

        def _effective(value) -> str:
            """BLANK / NULL / NONE / 空串 视为未提供（同一逻辑表字段集合一致，缺省字段须填占位值）"""
            text = str(value if value is not None else '').strip()
            return '' if text.upper() in ('', 'BLANK', 'NULL', 'NONE') else text

        raw_sql = _effective(row_data.get('sql', '') or row_data.get('SQL', ''))
        raw_query = _effective(row_data.get('query', ''))

        # 模式1: 数据表中直接写 SQL
        if raw_sql:
            sql = raw_sql
            operation = str(row_data.get('operation', '') or row_data.get('Operation', 'query')).strip().lower()

        # 模式2: 数据表引用模型中的 query
        elif raw_query:
            query_name = raw_query

            if query_name not in queries:
                raise InvalidParameterError(
                    keyword="DB",
                    param_name="data",
                    reason=f"模型 '{model_name}' 中未定义查询 '{query_name}'。可用查询: {list(queries.keys())}"
                )

            sql = queries[query_name]['sql']
            # 根据 SQL 类型自动判断 operation
            operation = 'query' if sql.strip().upper().startswith('SELECT') else 'execute'

        if not sql:
            raise InvalidParameterError(
                keyword="DB",
                param_name="data",
                reason=(
                    f"数据行 '{data_id}' 既没有有效的 'sql' 也没有有效的 'query'"
                    f"（BLANK/NULL/NONE/空值视为未提供）。请为该行填写其中之一"
                )
            )

        # 4. 替换参数化查询中的 :param
        sql = self._replace_sql_params(sql, row_data)

        logger.info(f"DB {operation}: {sql[:80]}{'...' if len(sql) > 80 else ''}")

        # 5. 获取数据库连接
        connection = self._get_db_connection(connection_name)
        if not connection:
            raise DriverError(f"数据库连接失败: 连接配置 '{connection_name}' 未配置或连接失败")

        # 6. 执行 SQL
        try:
            result = self._execute_db_sql(connection, operation, sql)

            # 7. 大数据量截断处理
            if operation == 'query' and isinstance(result, list):
                result = self._truncate_result(result)

            self.store_return(result)
            logger.info(f"DB 操作成功 ({operation})")
            return True
        except Exception as e:
            logger.error(f"SQL 执行失败: {e}")
            self.store_return(None)
            raise DriverError(f"SQL 执行失败: {e}")

    def _replace_sql_params(self, sql: str, params: Dict[str, Any]) -> str:
        """替换 SQL 中的 :param 占位符

        Args:
            sql: SQL 语句，包含 :param 占位符
            params: 参数字典

        Returns:
            替换后的 SQL

        示例:
            sql = "SELECT * FROM orders WHERE status = :status LIMIT :limit"
            params = {"status": "completed", "limit": 10}
            返回: "SELECT * FROM orders WHERE status = 'completed' LIMIT 10"
        """
        import re

        def render_value(param_name: str, position: int) -> str:
            if param_name not in params:
                snippet_start = max(0, position - 20)
                snippet = sql[snippet_start:position + len(param_name) + 21].replace("\n", " ")
                raise InvalidParameterError(
                    keyword="DB",
                    param_name=param_name,
                    reason=(
                        f"SQL 中引用了参数 ':{param_name}'，但数据表中未提供该参数"
                        f"（位置附近: ...{snippet}...）。"
                        f"提示: 参数名须以字母或下划线开头，写在引号内的冒号（如时间 '00:00:00'）不会被当作参数；"
                        f"请在数据行中增加字段 '{param_name}'，或改写该处 SQL"
                    )
                )

            value = params[param_name]

            # None → NULL
            if value is None or str(value).upper() == 'NULL':
                return 'NULL'

            # 数字类型不加引号
            if isinstance(value, (int, float)):
                return str(value)

            # 字符串类型加单引号，并转义单引号
            value_str = str(value).replace("'", "''")
            return f"'{value_str}'"

        # 按 SQL 词法扫描：引号内的内容、`::` 类型转换原样保留；
        # 占位符为 `:name`，name 必须以字母或下划线开头（`'00:00:00'` 中的 `:00` 不是参数）
        out: List[str] = []
        i, n = 0, len(sql)
        while i < n:
            ch = sql[i]
            if ch in ("'", '"'):
                j = i + 1
                while j < n:
                    if sql[j] == ch:
                        if j + 1 < n and sql[j + 1] == ch:  # '' / "" 为转义
                            j += 2
                            continue
                        break
                    j += 1
                out.append(sql[i:j + 1])
                i = j + 1
                continue
            if ch == ':':
                if i + 1 < n and sql[i + 1] == ':':  # PostgreSQL `::type`
                    out.append('::')
                    i += 2
                    continue
                m = re.match(r'[A-Za-z_]\w*', sql[i + 1:])
                if m and not (i > 0 and (sql[i - 1].isalnum() or sql[i - 1] == '_')):
                    out.append(render_value(m.group(0), i))
                    i += 1 + m.end()
                    continue
            out.append(ch)
            i += 1

        return ''.join(out)

    def _truncate_result(self, result: List[Dict], limit: int = 1000) -> Union[List[Dict], Dict]:
        """截断查询结果

        Args:
            result: 查询结果列表
            limit: 最大行数，默认 1000

        Returns:
            如果未超过限制，返回原结果
            如果超过限制，返回截断后的结果（包含 _truncated 标记）
        """
        if not isinstance(result, list):
            return result

        total_rows = len(result)
        if total_rows <= limit:
            return result

        # 截断并添加标记
        logger.warning(f"查询结果超过 {limit} 行（实际 {total_rows} 行），已自动截断")

        truncated_result = result[:limit]
        # 添加元数据（作为特殊字段）
        return {
            '_truncated': True,
            '_total_rows': total_rows,
            '_limit': limit,
            'data': truncated_result
        }

    # ── 数据库连接管理 ──────────────────────────────────────────

    def _resolve_db_file_path(self, database: str) -> str:
        """将 SQLite 的 database 相对路径解析为绝对路径（相对测试模块目录）。"""
        if not database:
            return database
        p = Path(database)
        if p.is_absolute():
            return str(p)
        base = self._module_dir
        if base is None and self._case_file is not None:
            base = resolve_module_dir(self._case_file)
        if base is not None:
            return str((Path(base) / database).resolve())
        return str(p.resolve())

    def _get_db_connection(self, conn_var: str):
        """根据 GlobalValue 中的连接变量名获取/创建数据库连接
        
        从 global_vars（通过 SKIExecutor 传入的 keyword_engine 上下文）读取:
            conn_var.type     → mysql / postgresql / sqlite
            conn_var.host     → 主机
            conn_var.port     → 端口
            conn_var.database → 数据库名
            conn_var.username → 用户名
            conn_var.password → 密码
        """
        if not conn_var:
            return None

        # 连接池复用
        if conn_var in self._db_connections:
            conn = self._db_connections[conn_var]
            try:
                # 简单存活检测
                conn.cursor().execute("SELECT 1")
                return conn
            except Exception:
                self._db_connections.pop(conn_var, None)

        # 从 SKIExecutor 上下文获取 global_vars
        global_vars = {}
        if hasattr(self, '_global_vars'):
            global_vars = self._global_vars
        elif self.data_manager and hasattr(self.data_manager, '_global_vars'):
            global_vars = self.data_manager._global_vars

        config = global_vars.get(conn_var, {})
        if not config:
            logger.warning(f"GlobalValue 中未找到连接配置: {conn_var}")
            return None

        # v11.15.0 SREQ-012 C-3：连接配置里的 ENC:v1: 密文在建连时解密
        config = {k: _secret_store.reveal(v, f"GlobalValue.{conn_var}.{k}") for k, v in config.items()}
        db_type = config.get('type', 'sqlite').lower()
        host = config.get('host', 'localhost')
        port = config.get('port', '')
        database = config.get('database', '')
        username = config.get('username', '')
        password = config.get('password', '')

        if db_type == 'sqlite' and database:
            database = self._resolve_db_file_path(database)

        logger.info(f"建立数据库连接: {conn_var} ({db_type}://{host}/{database})")

        try:
            conn = self._create_connection(db_type, host, port, database, username, password)
            if conn:
                self._db_connections[conn_var] = conn
            return conn
        except Exception as e:
            logger.error(f"创建数据库连接失败 [{conn_var}]: {e}")
            return None

    @staticmethod
    def _create_connection(db_type: str, host: str, port: str, database: str,
                           username: str, password: str):
        """根据数据库类型创建连接"""
        port_int = int(port) if port else None

        if db_type in ('mysql', 'mariadb'):
            import pymysql
            return pymysql.connect(
                host=host, port=port_int or 3306,
                user=username, password=password,
                database=database, charset='utf8mb4',
                cursorclass=pymysql.cursors.DictCursor
            )
        elif db_type in ('postgresql', 'postgres', 'pg'):
            import psycopg2
            import psycopg2.extras
            return psycopg2.connect(
                host=host, port=port_int or 5432,
                user=username, password=password,
                dbname=database
            )
        elif db_type == 'sqlite':
            import sqlite3
            sqlite3.Row
            conn = sqlite3.connect(database)
            conn.row_factory = sqlite3.Row
            return conn
        elif db_type in ('sqlserver', 'mssql'):
            import pymssql
            return pymssql.connect(
                server=host, port=str(port_int or 1433),
                user=username, password=password,
                database=database, charset='utf8'
            )
        else:
            raise ValueError(f"不支持的数据库类型: {db_type}")

    @staticmethod
    def _execute_db_sql(connection, operation: str, sql: str):
        """执行 SQL 并返回结果"""
        cursor = connection.cursor()
        cursor.execute(sql)

        if operation == 'query':
            if hasattr(cursor, 'description') and cursor.description:
                columns = [desc[0] for desc in cursor.description]
                rows = cursor.fetchall()
                # 兼容 DictCursor (pymysql) 和普通 cursor
                if rows and isinstance(rows[0], dict):
                    return rows
                return [dict(zip(columns, row)) for row in rows]
            return []
        else:
            connection.commit()
            return {"affected_rows": cursor.rowcount}
