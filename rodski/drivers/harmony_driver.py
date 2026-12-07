"""鸿蒙（HarmonyOS NEXT）手机驱动 — 底层 hmdriver2（SREQ-010 / SSPEC-010，v11.14.0）。

行为与 AndroidDriver（AppiumDriver）对齐：同一套 AutoWait 驱动契约（即时 probe、动作接受
``timeout_ms``、失败按 rodski 异常抛出）、同一套视觉定位、同一组关键字可用。

- 依赖：``pip install 'rodski[harmony]'``（hmdriver2==1.4.4，MIT，依赖 lxml）+ 本机 hdc。
  hmdriver2 **懒导入**：只有创建本驱动时才 import，未安装只让鸿蒙用例失败并给出安装提示。
- 设备号（C-2）：``hdc list targets`` 的连接键；选择规则见 :mod:`rodski.core.harmony_device`。
- 定位类型（C-3）：id / text（完全匹配）/ desc|description / type|class / xpath；
  视觉类型（vision / ocr / vision_bbox）沿用截图 + VisionLocator；其他类型报「鸿蒙不支持的定位类型」。
- 应用（C-4）：bundleName + abilityName（可空，空时由 hmdriver2 取应用主 Ability）。
- 按键：BACK / HOME 等键名映射为 OpenHarmony KeyCode。
- C-7：gui_step 之后 rodski 调 :meth:`ensure_connected`，连接失效时自动重连一次。
"""
from __future__ import annotations

import logging
import os
import tempfile
from typing import Any, Callable, List, Optional, Tuple

from .base_driver import BaseDriver

try:
    from ..core import auto_wait as _aw
    from ..core import harmony_device as _hd
    from ..core.exceptions import (
        DriverError, DriverStoppedError, ElementNotFoundError, ElementNotInteractableError,
        StaleElementError, TimeoutError as DriverTimeoutError, is_critical_error,
    )
except ImportError:  # pragma: no cover - 以 rodski/ 为根运行
    from core import auto_wait as _aw
    from core import harmony_device as _hd
    from core.exceptions import (
        DriverError, DriverStoppedError, ElementNotFoundError, ElementNotInteractableError,
        StaleElementError, TimeoutError as DriverTimeoutError, is_critical_error,
    )

logger = logging.getLogger("rodski")

_VISION_TYPES = {"vision", "ocr", "vision_bbox"}

# C-3：rodski 定位类型 → hmdriver2 By 条件（xpath 单独处理）
_BY_KEY = {
    "id": "id",
    "text": "text",
    "desc": "description",
    "description": "description",
    "type": "type",
    "class": "type",
}
SUPPORTED_LOCATOR_TYPES = tuple(sorted(set(_BY_KEY) | {"xpath"} | _VISION_TYPES))

# 键名 → OpenHarmony KeyCode（@ohos.multimodalInput.keyCode，与 hmdriver2.proto.KeyCode 一致）。
# 键名集合与 Android 驱动的 _ANDROID_KEYCODES 对齐，另补 SPACE / FORWARD_DEL。
HARMONY_KEYCODES = {
    "HOME": 1, "BACK": 2,
    "ENTER": 2054, "DELETE": 2055, "DEL": 2055, "BACKSPACE": 2055,
    "FORWARD_DEL": 2071, "MENU": 2067,
    "VOLUME_UP": 16, "VOLUME_DOWN": 17, "TAB": 2049, "ESCAPE": 2070, "ESC": 2070,
    "SPACE": 2050,
}
# Android 的 SEARCH 键在 OpenHarmony KeyCode 中没有对应项（hmdriver2 1.4.4 proto.KeyCode 已核实），按未知键处理。

# 连接失效的典型信号（hmdriver2 经本机端口转发的 socket 与设备端 uitest 通信）
_CONNECTION_ERROR_NAMES = {
    "DeviceNotFoundError", "HdcError", "ConnectionResetError", "ConnectionRefusedError",
    "BrokenPipeError", "ConnectionAbortedError",
}


def import_hmdriver2():
    """懒导入 hmdriver2；未安装抛 DriverError（含安装提示）。"""
    try:
        import hmdriver2  # noqa: F401
        from hmdriver2.driver import Driver
    except ImportError as e:
        raise DriverError(f"{_hd.HMDRIVER2_INSTALL_HINT}（{e}）") from e
    return Driver


class HarmonyDriver(BaseDriver):
    """鸿蒙手机驱动（hmdriver2）。"""

    platform = "harmony"

    def __init__(self, serial: Optional[str] = None, app_package: Optional[str] = None,
                 app_activity: Optional[str] = None, *, udid: Optional[str] = None,
                 hdc_runner: Optional[Callable[[], str]] = None,
                 driver_cls: Any = None, **kwargs):
        """
        Args:
            serial / udid: 设备号（hdc 连接键）；都不给时按 C-2 自动选择（只有一台在线才用）。
            app_package / app_activity: Mobile.AppPackage（bundleName）/ Mobile.AppActivity（abilityName）。
                本驱动初始化**不自动启动应用**（与 Android noReset 用法一致，由 navigate app:// 启动）。
            hdc_runner / driver_cls: 单测注入（替代 ``hdc list targets`` 与 hmdriver2.Driver）。
        """
        driver_cls = driver_cls or import_hmdriver2()
        if hdc_runner is None:
            try:
                _hd.ensure_hdc_on_path()
            except _hd.HarmonyDeviceError as e:
                raise DriverError(str(e)) from e
        try:
            self.serial = _hd.resolve_serial(serial or udid, runner=hdc_runner)
        except _hd.HarmonyDeviceError as e:
            raise DriverError(str(e)) from e
        self.udid = self.serial
        self.app_package = app_package
        self.app_activity = app_activity
        self._driver_cls = driver_cls
        # 鸿蒙暂不提供驱动级用例录屏（hmdriver2 录屏依赖 opencv）；执行器据此跳过 auto 录像，
        # 避免误起 screen 录本机桌面。
        self.recording_backend = None
        self.recording_unsupported = True
        # navigate 启动过的 bundleName：close 时逐个停掉（「关闭应用」，AC-N2）。鸿蒙没有 Appium 那样的
        # 会话，不停掉的话应用留在后台，下一条用例 navigate（aa start）会恢复到上次停留的页面。
        self._started_bundles: List[str] = []
        logger.info(f"初始化鸿蒙驱动: device={self.serial}")
        self.d = self._connect()
        logger.info("鸿蒙驱动初始化成功")

    # ── 连接管理（C-7）──────────────────────────────────────────────

    def _connect(self):
        try:
            return self._driver_cls(self.serial)
        except Exception as e:
            raise DriverError(f"连接鸿蒙设备 {self.serial} 失败: {self._brief(e)}", cause=e) from e

    def _drop_cached_instance(self) -> None:
        """hmdriver2.Driver 按设备号缓存单例：重连前必须移除旧实例，否则拿回的仍是失效连接。"""
        cache = getattr(self._driver_cls, "_instance", None)
        if isinstance(cache, dict):
            cache.pop(self.serial, None)

    def _release_client(self) -> None:
        client = getattr(self.d, "_client", None) if getattr(self, "d", None) is not None else None
        if client is not None and hasattr(client, "release"):
            try:
                client.release()
            except Exception as e:  # pragma: no cover - 释放失败不影响后续
                logger.debug(f"释放鸿蒙连接失败（忽略）: {e}")

    def is_connected(self) -> bool:
        """轻量探活：经 uitest 通道读一次屏幕方向（只读，不改设备状态）。"""
        try:
            self.d._invoke("Driver.getDisplayRotation")
            return True
        except Exception as e:
            logger.info(f"鸿蒙连接探活失败: {self._brief(e)}")
            return False

    def reconnect(self) -> None:
        """丢弃旧连接，按同一设备号重建（不换设备）。"""
        logger.warning(f"鸿蒙驱动重连: device={self.serial}")
        self._release_client()
        self._drop_cached_instance()
        self.d = self._connect()

    def ensure_connected(self) -> bool:
        """C-7：连接失效时自动重连一次。返回是否发生了重连；重连失败抛 DriverStoppedError。"""
        if self.is_connected():
            return False
        try:
            self.reconnect()
        except Exception as e:
            raise DriverStoppedError(f"鸿蒙设备 {self.serial} 连接失效且重连失败: {self._brief(e)}",
                                     driver_type="harmony") from e
        return True

    # ── BaseDriver 生命周期 ─────────────────────────────────────────

    def launch(self, bundle_name: Optional[str] = None, ability_name: Optional[str] = None,
               restart: bool = False, clear_data: bool = False, **kwargs) -> bool:
        """启动鸿蒙应用（v11.15.0，与 Android launch 对齐）：``bundle_name`` 必填，``ability_name`` 可选。

        ``restart`` 先停止应用再启动；``clear_data`` 先清除应用数据（hmdriver2 ``clear_app``）再启动。
        失败抛 :class:`DriverError`。
        """
        bundle = (bundle_name or "").strip()
        if not bundle:
            raise DriverError("鸿蒙 launch 缺少 bundle_name（应用 bundleName，如 com.huawei.hmos.settings）")
        if clear_data:
            clear = getattr(self.d, "clear_app", None)
            if not callable(clear):
                raise DriverError("当前 hmdriver2 不支持清除应用数据（缺少 clear_app），请升级 rodski[harmony]")
            try:
                clear(bundle)
            except Exception as e:
                raise DriverError(f"清除鸿蒙应用数据失败: {bundle} (device={self.serial}): {self._brief(e)}") from e
            logger.info(f"已清除鸿蒙应用数据: {bundle} (device={self.serial})")
        elif restart:
            self.stop_app(bundle)
        if not self.start_app(bundle, ability_name):
            raise DriverError(f"启动鸿蒙应用失败: {bundle}" + (f"/{ability_name}" if ability_name else "")
                              + f" (device={self.serial})")
        return True

    def close(self) -> None:
        if getattr(self, "d", None) is None:
            return
        logger.info(f"关闭鸿蒙驱动: device={self.serial}")
        for bundle in list(getattr(self, "_started_bundles", None) or []):
            if self.stop_app(bundle):
                logger.info(f"已关闭鸿蒙应用: {bundle} (device={self.serial})")
        self._started_bundles = []
        self._release_client()
        self._drop_cached_instance()
        self.d = None

    # ── 定位 ───────────────────────────────────────────────────────

    @staticmethod
    def _brief(error: Exception) -> str:
        text = str(error).strip()
        return text.splitlines()[0] if text else type(error).__name__

    def _split(self, locator: str) -> Tuple[str, str]:
        # 裸 xpath 先判断：xpath 里常带 ``[@text='x']``，不能按第一个 = 切分
        if locator.startswith("/") or locator.startswith("(/"):
            return "xpath", locator
        if "=" in locator:
            strategy, value = locator.split("=", 1)
            return strategy.strip().lower(), value
        return "id", locator

    @staticmethod
    def _unsupported(strategy: str, locator: str) -> DriverError:
        return DriverError(
            f"鸿蒙不支持的定位类型: {strategy}（{locator}）；可用: id / text / desc / description / "
            f"type / class / xpath / vision / ocr / vision_bbox", locator=locator)

    def _translate_error(self, operation: str, locator: str, error: Exception) -> Exception:
        """hmdriver2 / 连接异常 → rodski 异常（决定自动等待是否重试）。"""
        if isinstance(error, DriverError):
            return error
        name = type(error).__name__
        msg = self._brief(error)
        if is_critical_error(error) or name in _CONNECTION_ERROR_NAMES:
            return DriverStoppedError(f"{operation}失败（device={self.serial}）: {msg}", driver_type="harmony")
        if name in ("ElementNotFoundError", "XmlElementNotFoundError"):
            return ElementNotFoundError(f"{operation}: 元素 {locator} 未找到", locator=locator, cause=error)
        if name == "ElementFoundTimeout":
            return DriverTimeoutError(f"{operation}: {locator} 超时: {msg}", locator=locator, cause=error)
        return DriverError(f"{operation}失败: {locator}: {msg}", locator=locator, cause=error)

    def _find(self, locator: str):
        """即时查找一次（不等待），返回 ("ui", UiObject) 或 ("xml", _XMLElement)；未找到抛 ElementNotFoundError。"""
        strategy, value = self._split(locator)
        if strategy == "xpath":
            el = self.d.xpath(value)
            if not el.exists():
                raise ElementNotFoundError(f"元素 {locator} 未找到", locator=locator)
            return "xml", el
        key = _BY_KEY.get(strategy)
        if key is None:
            raise self._unsupported(strategy, locator)
        obj = self.d(**{key: value})
        # 不用 UiObject.exists()：它内部重试并 sleep，破坏 AutoWait 契约；count 是一次即时查询
        if not obj.count:
            raise ElementNotFoundError(f"元素 {locator} 未找到", locator=locator)
        # count>0 时 find_component(retries=1) 首次即命中，不会 sleep
        if obj.find_component(retries=1, wait_time=0) is None:
            raise StaleElementError(f"元素 {locator} 已失效", locator=locator)
        return "ui", obj

    def _vision_bbox(self, strategy: str, value: str) -> Optional[Tuple[int, int, int, int]]:
        from rodski.vision.locator import VisionLocator
        from rodski.vision.perception_interface import PerceptionUnavailableError
        path = self.take_screenshot()
        try:
            return VisionLocator(getattr(self, "_cfg", None)).locate(strategy, value, path)
        except PerceptionUnavailableError:
            raise
        except Exception as e:
            logger.warning(f"视觉定位失败: {strategy}={value}, error={e}")
            return None
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    def _vision_center(self, locator: str) -> Tuple[int, int]:
        strategy, value = self._split(locator)
        bbox = self._vision_bbox(strategy, value)
        if not bbox:
            raise ElementNotFoundError(f"视觉定位未匹配: {locator}", locator=locator)
        return (bbox[0] + bbox[2]) // 2, (bbox[1] + bbox[3]) // 2

    @staticmethod
    def _bbox_of(kind: str, el) -> Tuple[int, int, int, int]:
        b = el.bounds
        return (int(b.left), int(b.top), int(b.right), int(b.bottom))

    def locate_element(self, locator_type: str, locator_value: str) -> Optional[Tuple[int, int, int, int]]:
        strategy = (locator_type or "").lower()
        if strategy in _VISION_TYPES:
            return self._vision_bbox(strategy, locator_value)
        locator = f"{strategy}={locator_value}"
        try:
            kind, el = self._find(locator)
            return self._bbox_of(kind, el)
        except (ElementNotFoundError, StaleElementError):
            return None

    def probe(self, locator: str, frame: Optional[str] = None) -> bool:
        """即时探测元素当前是否存在（不等待；视觉定位器每次新截图）。"""
        strategy, value = self._split(locator)
        try:
            if strategy in _VISION_TYPES:
                return self._vision_bbox(strategy, value) is not None
            self._find(locator)
            return True
        except (ElementNotFoundError, StaleElementError):
            return False
        except Exception as e:
            err = self._translate_error("查找", locator, e)
            if isinstance(err, (ElementNotFoundError, StaleElementError)):
                return False
            raise err from e

    def _attempt(self, operation: str, locator: str, fn: Callable[[], Any],
                 timeout_ms: Optional[float] = None) -> Any:
        def once():
            try:
                return fn()
            except Exception as e:
                raise self._translate_error(operation, locator, e) from e

        if timeout_ms is not None:
            return once()
        _, result = _aw.run_element(
            locator, [locator], probe=lambda _l: True, act=lambda _l, _h, _d: once(),
            deadline=_aw.Deadline(self.get_auto_wait()),
            interval_s=_aw.poll_interval_for([self._split(locator)[0]]),
        )
        return result

    def set_instant_reads(self, enabled: bool) -> None:
        self._instant_reads = bool(enabled)

    # ── 定位器动作 ─────────────────────────────────────────────────

    def click_locator(self, locator: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        def do():
            if self._split(locator)[0] in _VISION_TYPES:
                self.d.click(*self._vision_center(locator))
            else:
                _, el = self._find(locator)
                el.click()
            return True
        return self._attempt("点击", locator, do, timeout_ms)

    def double_click_locator(self, locator: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        def do():
            if self._split(locator)[0] in _VISION_TYPES:
                self.d.double_click(*self._vision_center(locator))
            else:
                _, el = self._find(locator)
                el.double_click()
            return True
        return self._attempt("双击", locator, do, timeout_ms)

    def hover_locator(self, locator: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        """悬停：移动端用长按模拟（与 Android 驱动一致）。"""
        def do():
            if self._split(locator)[0] in _VISION_TYPES:
                self.d.long_click(*self._vision_center(locator))
            else:
                _, el = self._find(locator)
                el.long_click()
            return True
        return self._attempt("悬停", locator, do, timeout_ms)

    long_press = hover_locator

    def type_locator(self, locator: str, text: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        """输入文本：先点击聚焦（R-3：中文输入需焦点），再清空并输入。"""
        def do():
            if self._split(locator)[0] in _VISION_TYPES:
                x, y = self._vision_center(locator)
                self.type_text(x, y, text)
                return True
            kind, el = self._find(locator)
            if kind == "xml":
                el.input_text(text)          # _XMLElement：点击中心后向焦点输入
            else:
                el.click()
                try:
                    el.clear_text()
                except Exception as e:       # 个别控件不支持清空，不阻断输入
                    logger.debug(f"clear_text 失败（忽略）: {e}")
                el.input_text(text)
            return True
        return self._attempt("输入", locator, do, timeout_ms)

    def clear_locator(self, locator: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        def do():
            kind, el = self._find(locator)
            if kind == "xml":
                raise DriverError(f"鸿蒙 xpath 定位的元素不支持清空: {locator}", locator=locator)
            el.clear_text()
            return True
        return self._attempt("清空", locator, do, timeout_ms)

    def get_element_text_by_locator(self, locator_type: str, locator_value: str) -> str:
        """即时读取元素文本（text 优先，空时取 description），移动端 verify / get 使用。"""
        locator = f"{locator_type}={locator_value}"
        try:
            kind, el = self._find(locator)
            if kind == "xml":
                info = el.info or {}
                values = [info.get("text"), info.get("description")]
            else:
                values = [el.text]
                if not values[0]:
                    values.append(el.description)
        except Exception as e:
            raise self._translate_error("读取文本", locator, e) from e
        for val in values:
            if val:
                return str(val)
        raise ElementNotFoundError(f"元素文本为空: {locator}", locator=locator_value)

    def get_text_locator(self, locator: str, frame: Optional[str] = None,
                         timeout_ms: Optional[float] = None) -> Optional[str]:
        strategy, value = self._split(locator)
        return self._attempt("读取文本", locator,
                             lambda: self.get_element_text_by_locator(strategy, value), timeout_ms)

    def drag(self, from_locator: str, to_locator: str, timeout_ms: Optional[float] = None) -> bool:
        def do():
            k1, a = self._find(from_locator)
            k2, b = self._find(to_locator)
            x1, y1, x2, y2 = self._bbox_of(k1, a)
            u1, v1, u2, v2 = self._bbox_of(k2, b)
            self.d.swipe((x1 + x2) // 2, (y1 + y2) // 2, (u1 + u2) // 2, (v1 + v2) // 2, speed=600)
            return True
        return self._attempt("拖拽", f"{from_locator} -> {to_locator}", do, timeout_ms)

    def select(self, locator: str, value: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        raise DriverError(f"鸿蒙驱动不支持 select（下拉选择）；请改为 click 选项: {locator}", locator=locator)

    def check(self, locator: str, timeout_ms: Optional[float] = None) -> bool:
        try:
            return self._attempt("检查", locator, lambda: bool(self._find(locator)), timeout_ms)
        except (ElementNotFoundError, StaleElementError):
            return False

    # ── 坐标 / 设备级接口 ──────────────────────────────────────────

    def click(self, locator_or_x, y=None) -> bool:
        if y is None and isinstance(locator_or_x, str):
            return self.click_locator(locator_or_x)
        self.d.click(int(locator_or_x), int(y))
        return True

    def type_text(self, x: int, y: int, text: str) -> None:
        """坐标输入：点击聚焦后向当前焦点输入框输入。"""
        self.d.click(int(x), int(y))
        self.d.input_text(text)

    def double_click(self, x: int, y: int) -> None:
        self.d.double_click(int(x), int(y))

    def right_click(self, x: int, y: int) -> None:
        """移动端无右键，不做处理（与 Android 驱动一致）。"""

    def hover(self, locator_or_x, y=None) -> bool:
        if y is None and isinstance(locator_or_x, str):
            return self.hover_locator(locator_or_x)
        return True

    def tap(self, x: int, y: int) -> bool:
        self.d.click(int(x), int(y))
        return True

    def swipe(self, start_x: int, start_y: int, end_x: int, end_y: int, duration: int = 500) -> bool:
        try:
            dist = max(abs(end_x - start_x), abs(end_y - start_y), 1)
            speed = int(min(max(dist * 1000 / max(duration, 1), 200), 40000))
            self.d.swipe(start_x, start_y, end_x, end_y, speed=speed)
            return True
        except Exception as e:
            logger.warning(f"swipe 失败: {e}")
            return False

    def scroll(self, x: int, y: int) -> bool:
        """滚动：y>0 向下翻（手指上滑），x>0 向右翻（手指左滑）；位移按屏幕尺寸截断到 90%。"""
        try:
            w, h = self.d.display_size
            cx, cy = w // 2, h // 2
            if abs(y) >= abs(x):
                dy = int(min(abs(y), h * 0.9)) // 2
                sy, ey = (cy + dy, cy - dy) if y > 0 else (cy - dy, cy + dy)
                self.d.swipe(cx, sy, cx, ey, speed=2000)
            else:
                dx = int(min(abs(x), w * 0.9)) // 2
                sx, ex = (cx + dx, cx - dx) if x > 0 else (cx - dx, cx + dx)
                self.d.swipe(sx, cy, ex, cy, speed=2000)
            return True
        except Exception as e:
            logger.warning(f"scroll 失败: {e}")
            return False

    def key_press(self, key: str) -> bool:
        """按键（键名大小写不敏感）：BACK / HOME / ENTER / DELETE / TAB / ESCAPE / MENU / VOLUME_* / SPACE。"""
        name = str(key or "").strip().upper()
        code = HARMONY_KEYCODES.get(name)
        if code is None:
            if name.isdigit():
                code = int(name)
            else:
                logger.warning(f"鸿蒙未知按键: {key}，跳过")
                return False
        if code == HARMONY_KEYCODES["BACK"]:
            self.d.go_back()
        elif code == HARMONY_KEYCODES["HOME"]:
            self.d.go_home()
        else:
            self.d.press_key(code)
        return True

    def press_back(self) -> bool:
        return self.key_press("BACK")

    def press_home(self) -> bool:
        return self.key_press("HOME")

    def hide_keyboard(self) -> bool:
        """收起键盘：鸿蒙无专用接口，按 BACK（与输入法常规行为一致）。"""
        return self.key_press("BACK")

    def start_app(self, package_or_bundle: str, activity: Optional[str] = None) -> bool:
        """启动应用（C-4）：bundleName + abilityName（可空，空时用应用主 Ability）。

        应用未安装时抛 DriverError（写明 bundleName 与设备号），其他启动失败返回 False。
        """
        bundle = (package_or_bundle or "").strip()
        ability = (activity or "").strip() or None
        try:
            installed = self.d.has_app(bundle)
        except Exception as e:
            logger.warning(f"查询应用安装状态失败（继续尝试启动）: {self._brief(e)}")
            installed = True
        if not installed:
            raise DriverError(f"鸿蒙应用未安装: bundleName={bundle}，设备号={self.serial}")
        try:
            self.d.start_app(bundle, ability)
            started = self.__dict__.setdefault("_started_bundles", [])
            if bundle not in started:
                started.append(bundle)
            logger.info(f"鸿蒙应用已启动: {bundle}" + (f"/{ability}" if ability else "（主 Ability）")
                        + f" (device={self.serial})")
            return True
        except Exception as e:
            logger.error(f"启动鸿蒙应用失败: {bundle}/{ability or '主 Ability'} (device={self.serial}): "
                         f"{self._brief(e)}")
            return False

    def stop_app(self, bundle: str) -> bool:
        try:
            self.d.stop_app(bundle)
            return True
        except Exception as e:
            logger.warning(f"停止鸿蒙应用失败: {bundle}: {self._brief(e)}")
            return False

    def get_text(self, x1: int, y1: int, x2: int, y2: int) -> str:
        """区域文字（视觉定位读取用）：在控件树里找包含区域中心点的最内层有文本控件。"""
        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
        try:
            tree = self.d.dump_hierarchy() or {}
        except Exception as e:
            logger.warning(f"get_text 失败: ({x1},{y1},{x2},{y2}), {e}")
            return ""
        found = ""

        def walk(node):
            nonlocal found
            attrs = node.get("attributes", {}) or {}
            bounds = _parse_bounds(attrs.get("bounds", ""))
            if bounds and bounds[0] <= cx <= bounds[2] and bounds[1] <= cy <= bounds[3]:
                text = attrs.get("text") or attrs.get("description") or ""
                if text:
                    found = str(text)
            for child in node.get("children", []) or []:
                walk(child)

        walk(tree)
        return found

    def take_screenshot(self) -> str:
        fd, path = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        self._capture(path)
        return path

    def screenshot(self, path: Optional[str] = None) -> bool:
        try:
            if path is None:
                self.take_screenshot()
            else:
                self._capture(path)
            return True
        except Exception as e:
            logger.warning(f"鸿蒙截图失败: {e}")
            return False

    def _capture(self, path: str) -> None:
        """设备截图（snapshot_display 产物为 JPEG）；装了 Pillow 时转成与后缀一致的 PNG。"""
        self.d.screenshot(path)
        if str(path).lower().endswith(".png"):
            try:
                from PIL import Image
                with Image.open(path) as img:
                    if img.format != "PNG":
                        img.convert("RGB").save(path, format="PNG")
            except ImportError:
                pass
            except Exception as e:  # pragma: no cover - 转换失败保留原图
                logger.debug(f"截图转 PNG 失败（保留原图）: {e}")

    def get_supported_keywords(self) -> list:
        return ["click", "type", "check", "swipe", "tap", "screenshot",
                "navigate", "long_press", "hide_keyboard", "launch", "close", "locate_element"]


def _parse_bounds(raw: str) -> Optional[Tuple[int, int, int, int]]:
    """解析 ``[x1,y1][x2,y2]`` 形式的 bounds。"""
    import re
    nums = re.findall(r"-?\d+", str(raw or ""))
    if len(nums) != 4:
        return None
    return tuple(int(n) for n in nums)  # type: ignore[return-value]
