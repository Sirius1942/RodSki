"""Appium 移动端自动化驱动基类"""
from appium import webdriver
from appium.webdriver.common.appiumby import AppiumBy
from typing import Any, Callable, Dict, Optional, Tuple
from .base_driver import BaseDriver
try:
    from ..core import auto_wait as _aw
    from ..core.exceptions import (
        DriverError, DriverStoppedError, ElementNotFoundError, ElementNotInteractableError,
        StaleElementError, TimeoutError as DriverTimeoutError, is_critical_error,
    )
except ImportError:  # pragma: no cover - 以 rodski/ 为根运行
    from core import auto_wait as _aw
    from core.exceptions import (
        DriverError, DriverStoppedError, ElementNotFoundError, ElementNotInteractableError,
        StaleElementError, TimeoutError as DriverTimeoutError, is_critical_error,
    )
import re
import time
import logging

logger = logging.getLogger("rodski")

_VISION_TYPES = {"vision", "ocr", "vision_bbox"}

# `am start` 失败时 stderr 里的标记。用它而不是裸的 "Error" 子串：`am start` 在
# 「目标 Activity 已在最前」时会打 `Warning: Activity not started, ...` 且 exit=0，
# 那是正常情况，宽判据会把成功的启动误判成失败。
_AM_START_FAILURE_MARKERS = (
    "Error type",              # Error type 3 / Error type 1（Activity/包不存在）
    "does not exist",
    "Permission Denial",
    "SecurityException",
    "Exception occurred while executing",
)

# 录屏 videoSize 形如 "720x1560"
_VIDEO_SIZE_RE = re.compile(r"^(\d{2,5})x(\d{2,5})$")

# 定位器类型到 AppiumBy 的映射
_LOCATOR_MAP = {
    "id":    AppiumBy.ID,
    "name":  AppiumBy.ACCESSIBILITY_ID,
    "class": AppiumBy.CLASS_NAME,
    "xpath": AppiumBy.XPATH,
    "text":  None,  # 特殊处理：构造 XPath
    "css":   AppiumBy.CSS_SELECTOR,  # 仅 WebView 上下文
    "accessibility_id": AppiumBy.ACCESSIBILITY_ID,
}

# Android keycode 映射
_ANDROID_KEYCODES = {
    "BACK": 4, "HOME": 3, "ENTER": 66, "DELETE": 67,
    "MENU": 82, "SEARCH": 84, "VOLUME_UP": 24, "VOLUME_DOWN": 25,
    "TAB": 61, "ESCAPE": 111,
}


class AppiumDriver(BaseDriver):
    """Appium 驱动基类，支持 Android 和 iOS"""

    def __init__(self, capabilities: dict = None, server_url: str = "http://localhost:4723", options=None,
                 udid: str = None):
        logger.info(f"初始化 Appium 驱动: server={server_url}")
        if options is not None:
            self.driver = webdriver.Remote(server_url, options=options)
        else:
            self.driver = webdriver.Remote(server_url, capabilities)
        # v11.7.0: 元素等待统一由 DefaultValue.AutoWait（公共层 core/auto_wait.py）控制。
        # 显式关闭 implicit wait，避免与自动等待叠加（每次查找都额外阻塞）。
        try:
            self.driver.implicitly_wait(0)
        except Exception as e:  # pragma: no cover - 个别 server 不支持
            logger.debug(f"implicitly_wait(0) 设置失败（忽略）: {e}")
        # 目标设备标识（Android = adb serial，iOS = UDID）。Appium 自己用它选设备，
        # 但驱动内的 adb 直调（start_app）必须自己带上，否则多设备时 adb 直接拒绝执行。
        self.udid = udid
        # 录像后端标识：供 SKIExecutor._select_recording_backend 区分驱动类型
        self.recording_backend = "appium"
        # 录像状态
        self._recording_active = False
        self._recording_target_path: Optional[str] = None
        # close() 时补停录像落盘的文件（执行器随后 stop 时据此登记）
        self._recording_saved_path: Optional[str] = None
        # start_recording_screen 的 timeLimit（秒）。Appium 默认 180s 会截断长用例；
        # 执行器按 recording.appium_time_limit 设置，Android 上限 1800。
        self.recording_time_limit: int = self.DEFAULT_RECORDING_TIME_LIMIT
        # 录屏分辨率（执行器按 recording.appium_video_size 设置）：auto=Android 首次录屏前探测，
        # native=原生不探测，"720x1560" 等=显式指定
        self.recording_video_size: str = "auto"
        # 探测结论（每个驱动实例只探测一次）：None=未探测，""=原生可用，"WxH"=降分辨率
        self._recording_size_decision: Optional[str] = None
        logger.info("Appium 驱动初始化成功")

    # Appium Android screenrecord 的 timeLimit 上限为 1800 秒
    DEFAULT_RECORDING_TIME_LIMIT = 1800
    MAX_RECORDING_TIME_LIMIT = 1800
    # 部分 Android 设备原生分辨率录屏编码器直接失败（screenrecord Encoder failed err=-38，
    # 停止时无数据），回退为短边 720、按屏幕比例取偶数的分辨率
    RECORDING_FALLBACK_SHORT_SIDE = 720
    RECORDING_PROBE_SECONDS = 1.0

    def launch(self, app_package: Optional[str] = None, app_activity: Optional[str] = None,
               bundle_id: Optional[str] = None, restart: bool = False, clear_data: bool = False,
               **kwargs) -> bool:
        """启动 / 激活 App（v11.15.0，GitLab rodski#1）。

        Android：``app_package`` 必填，``app_activity`` 可选（省略时启动应用的入口 Activity）。
        iOS：``bundle_id`` 必填。
        ``restart``：先结束应用再启动（冷启动）；``clear_data``：先清除应用数据再启动
        （Android ``mobile: clearApp``，失败时退回 ``adb shell pm clear``；清数据本身会结束应用）。
        iOS 不支持清数据（XCUITest 没有该能力），``clear_data`` 为真时直接报错。

        失败一律抛 :class:`DriverError`，不静默成功。
        """
        if self._is_android():
            package = (app_package or "").strip()
            if not package:
                raise DriverError("Android launch 缺少 app_package（应用包名，如 com.android.settings）")
            activity = (app_activity or "").strip() or None
            if clear_data:
                self._clear_android_app_data(package)
            elif restart:
                self._terminate_app(package)
            self._last_start_error = ""
            if not self.start_app(package, activity):
                reason = (getattr(self, "_last_start_error", "") or "").rstrip("。. ")
                raise DriverError(
                    f"启动 App 失败: {package}" + (f"/{activity}" if activity else "")
                    + (f" (device={self.udid})" if self.udid else "")
                    + (f"：{reason}" if reason else "")
                    + ("。请确认包已安装、Activity 名正确且已导出（exported），"
                       "不确定时 app_activity 留空（BLANK）只按包名启动" if activity else "。请确认包已安装"))
            return True
        bundle = (bundle_id or "").strip()
        if not bundle:
            raise DriverError("iOS launch 缺少 bundle_id（应用 Bundle ID，如 com.apple.Preferences）")
        if clear_data:
            raise DriverError(
                "iOS 不支持 launch 清除应用数据（XCUITest 没有清数据能力）：请把 clear_data 改为 false；"
                "需要干净环境时用 capabilities 的 fullReset，或卸载重装应用")
        if restart:
            self._terminate_app(bundle)
        try:
            self.driver.activate_app(bundle)
        except Exception as e:
            raise DriverError(f"启动 App 失败: {bundle}: {e}") from e
        logger.info(f"App 已启动: {bundle}" + (f" (device={self.udid})" if self.udid else ""))
        return True

    def _adb_cmd(self, *args: str) -> list:
        import shutil
        cmd = [shutil.which("adb") or "adb"]
        if self.udid:
            cmd += ["-s", self.udid]
        return cmd + list(args)

    def _terminate_app(self, app_id: str) -> None:
        """结束应用（restart 用）。应用本来就没运行不算失败。"""
        try:
            self.driver.terminate_app(app_id)
            logger.info(f"已结束应用: {app_id}")
            return
        except Exception as e:
            if not self._is_android():
                raise DriverError(f"结束应用失败: {app_id}: {e}") from e
            logger.warning(f"terminate_app 失败，改用 adb am force-stop: {app_id}: {e}")
        import subprocess
        result = subprocess.run(self._adb_cmd("shell", "am", "force-stop", app_id),
                                capture_output=True, text=True, timeout=15)
        if result.returncode != 0:
            raise DriverError(f"结束应用失败: {app_id}: {(result.stderr or '').strip() or result.returncode}")
        logger.info(f"已结束应用（adb am force-stop）: {app_id}")

    def _clear_android_app_data(self, package: str) -> None:
        """清除 Android 应用数据（同时结束应用）。先走 Appium ``mobile: clearApp``，失败再用 adb pm clear。"""
        try:
            self.driver.execute_script("mobile: clearApp", {"appId": package})
            logger.info(f"已清除应用数据: {package}")
            return
        except Exception as e:
            logger.warning(f"mobile: clearApp 失败，改用 adb pm clear: {package}: {e}")
        import subprocess
        result = subprocess.run(self._adb_cmd("shell", "pm", "clear", package),
                                capture_output=True, text=True, timeout=30)
        out = ((result.stdout or "") + (result.stderr or "")).strip()
        if result.returncode != 0 or "Success" not in out:
            raise DriverError(f"清除应用数据失败: {package}: {out or result.returncode}"
                              + (f" (device={self.udid})" if self.udid else ""))
        logger.info(f"已清除应用数据（adb pm clear）: {package}")

    def close(self) -> None:
        if self.driver:
            # 录像未停止就 quit 会丢失整段录像：先停止并落盘（执行器随后 stop 时登记该文件）
            if getattr(self, "_recording_active", False):
                saved = self.stop_case_recording()
                self._recording_saved_path = saved
            logger.info("关闭 Appium 驱动")
            self.driver.quit()

    def locate_element(self, locator_type: str, locator_value: str) -> Optional[Tuple[int, int, int, int]]:
        """定位元素，按 locator_type 映射到正确的 AppiumBy"""
        if locator_type.lower() in _VISION_TYPES:
            return self._locate_with_vision(locator_type, locator_value)
        try:
            by, value = self._resolve_locator(locator_type, locator_value)
            element = self.driver.find_element(by, value)
            rect = element.rect
            bbox = (rect['x'], rect['y'], rect['x'] + rect['width'], rect['y'] + rect['height'])
            logger.debug(f"元素定位成功: {locator_type}={locator_value}, bbox={bbox}")
            return bbox
        except Exception as e:
            logger.warning(f"元素定位失败: {locator_type}={locator_value}, error={e}")
            return None

    def _locate_with_vision(self, locator_type: str, locator_value: str) -> Optional[Tuple[int, int, int, int]]:
        """视觉定位：优先 Accessibility Tree 匹配，降级到 PerceptionBackend / OCR / bbox。

        v7.1.0 起：``vision`` 通过 ``PerceptionRegistry`` 取 backend；
        backend 不可用时抛 ``PerceptionUnavailableError``（含安装指引），
        不再被 except 吞掉。
        """
        import tempfile, os
        # 先尝试 Accessibility Tree 文本匹配（快速路径，仅对自然语言描述类有意义）
        if locator_type.lower() == "vision":
            tree_bbox = self._locate_by_accessibility_tree(locator_value)
            if tree_bbox:
                return tree_bbox
        # 降级到截图 + VisionLocator（vision 经 PerceptionBackend；ocr / vision_bbox 走内置实现）
        from rodski.vision.locator import VisionLocator
        from rodski.vision.perception_interface import PerceptionUnavailableError
        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        tmp.close()
        try:
            self.driver.save_screenshot(tmp.name)
            locator = VisionLocator(getattr(self, '_cfg', None))
            return locator.locate(locator_type.lower(), locator_value, tmp.name)
        except PerceptionUnavailableError:
            # 明确的 perception 不可用错误必须向上传播，让用例失败信息清晰
            raise
        except Exception as e:
            logger.warning(f"视觉定位失败: {locator_type}={locator_value}, error={e}")
            return None
        finally:
            os.unlink(tmp.name)

    def _locate_by_accessibility_tree(self, semantic_label: str) -> Optional[Tuple[int, int, int, int]]:
        """通过 Accessibility Tree 文本匹配定位元素"""
        try:
            tree_text, index_map = self.get_accessibility_tree()
        except Exception as e:
            logger.debug(f"获取 Accessibility Tree 失败: {e}")
            return None
        if len(index_map) < 10:
            logger.debug("Tree 节点不足 10 个，跳过 Tree 匹配")
            return None
        # 精确文本匹配
        label = semantic_label.strip().lower()
        for idx, line in enumerate(tree_text.split('\n')):
            content = line.split('>')[-1].replace('</>', '').strip().lower()
            if label in content or content in label:
                if idx in index_map:
                    logger.info(f"Accessibility Tree 匹配成功: '{semantic_label}' -> index {idx}")
                    return index_map[idx]
        return None

    def get_accessibility_tree(self) -> Tuple[str, dict]:
        """序列化 View Hierarchy，返回 (文本, {index: (x1,y1,x2,y2)})"""
        import xml.etree.ElementTree as ET
        import re
        root = ET.fromstring(self.driver.page_source)
        lines, index_map, idx = [], {}, 0
        for elem in root.iter():
            text = (elem.get('text') or elem.get('label') or
                    elem.get('content-desc') or '').strip()
            rid = (elem.get('resource-id') or elem.get('name') or '').strip()
            cls = (elem.get('class') or elem.get('type') or '').split('.')[-1]
            clickable = elem.get('clickable') == 'true'
            bounds = elem.get('bounds', '')
            if not (text or (clickable and rid)):
                continue
            nums = re.findall(r'\d+', bounds)
            if len(nums) == 4:
                index_map[idx] = tuple(int(v) for v in nums)
            lines.append(f"[{idx}]<{cls} clickable={clickable}>{text or rid}</>")
            idx += 1
        return '\n'.join(lines), index_map

    def _text_xpath(self, value):
        """text 定位器转 XPath，子类可重写（Android: @text，iOS: @label/@name）"""
        return f"//*[@text='{value}']"

    def _get_locator_map(self):
        """返回定位器类型映射，子类可重写（如 iOS: id->ACCESSIBILITY_ID）"""
        return _LOCATOR_MAP

    def _resolve_locator(self, locator_type: str, locator_value: str) -> tuple:
        """将 locator_type/locator_value 解析为 (AppiumBy, value) 元组"""
        lt = locator_type.lower()
        if lt == "text":
            xpath = self._text_xpath(locator_value)
            return AppiumBy.XPATH, xpath
        by = self._get_locator_map().get(lt)
        if by is None:
            # 未知类型回退到 ID
            logger.debug(f"未知定位器类型 '{locator_type}'，回退到 AppiumBy.ID")
            return AppiumBy.ID, locator_value
        return by, locator_value

    def get_element_text_by_locator(self, locator_type: str, locator_value: str) -> str:
        """通过定位器找到元素（即时，不等待），按优先级读取文本属性（移动端 verify / get 读取）"""
        locator = f"{locator_type}={locator_value}"
        try:
            element = self._find(locator)
        except Exception as e:
            raise self._translate_error("读取文本", locator, e) from e

        # 按优先级读取文本属性（Android: text/content-desc，iOS: label/value/name）
        for attr in ["text", "value", "label", "name", "content-desc"]:
            val = element.text if attr == "text" else element.get_attribute(attr)
            if val:
                return val

        raise ElementNotFoundError(
            f"元素文本为空: {locator_type}={locator_value}",
            locator=locator_value
        )

    # ── v11.7.0 自动等待（AutoWait）驱动契约 ─────────────────────────
    # 公共层（core/auto_wait.py）负责 "try 查找+执行 → catch 未找到/不可操作 → 等待 → 再执行"；
    # 本驱动每次调用只做一次即时查找 + 一次动作，失败按 _translate_error 抛异常（不返回 False，
    # 不内部等待，不设 implicit wait）。外部代码直接调用（未传 timeout_ms）时，驱动自己按
    # AutoWait 走同一个公共循环。

    def _split(self, locator: str) -> Tuple[str, str]:
        if "=" in locator:
            strategy, value = locator.split("=", 1)
            return strategy.strip().lower(), value
        return "id", locator

    def _translate_error(self, operation: str, locator: str, error: Exception) -> Exception:
        """Selenium / Appium 原生异常 → rodski 异常（决定自动等待是否重试）。"""
        if isinstance(error, DriverError):
            return error
        name = type(error).__name__
        msg = str(error).strip().splitlines()[0] if str(error).strip() else name
        if is_critical_error(error) or "session" in msg.lower() and ("terminated" in msg.lower()
                                                                     or "not started" in msg.lower()):
            return DriverStoppedError(f"{operation}失败: {msg}", driver_type="Appium")
        if name == "NoSuchElementException":
            return ElementNotFoundError(f"{operation}: 元素 {locator} 未找到", locator=locator, cause=error)
        if name == "StaleElementReferenceException":
            return StaleElementError(f"{operation}: 元素 {locator} 已失效", locator=locator, cause=error)
        if name in ("ElementNotInteractableException", "ElementClickInterceptedException",
                    "InvalidElementStateException", "ElementNotVisibleException"):
            return ElementNotInteractableError(f"{operation}: 元素 {locator} 不可操作: {msg}",
                                               locator=locator, cause=error)
        if name == "TimeoutException":
            return DriverTimeoutError(f"{operation}: {locator} 超时: {msg}", locator=locator, cause=error)
        return DriverError(f"{operation}失败: {locator}: {msg}", locator=locator, cause=error)

    def _find(self, locator: str):
        """即时查找一次（不等待）；未找到抛 ElementNotFoundError。"""
        strategy, value = self._split(locator)
        by, val = self._resolve_locator(strategy, value)
        elements = self.driver.find_elements(by, val)
        if not elements:
            raise ElementNotFoundError(f"元素 {locator} 未找到", locator=locator)
        return elements[0]

    def _vision_center(self, locator: str) -> Tuple[int, int]:
        strategy, value = self._split(locator)
        bbox = self._locate_with_vision(strategy, value)
        if not bbox:
            raise ElementNotFoundError(f"视觉定位未匹配: {locator}", locator=locator)
        return (bbox[0] + bbox[2]) // 2, (bbox[1] + bbox[3]) // 2

    def _attempt(self, operation: str, locator: str, fn: Callable[[], Any],
                 timeout_ms: Optional[float] = None) -> Any:
        """执行一次 fn()（原生异常转换后抛出）。

        timeout_ms 为 None（外部直接调用、未经关键字层）时，按 AutoWait 走公共自动等待循环。
        """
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

    def probe(self, locator: str, frame: Optional[str] = None) -> bool:
        """即时探测元素当前是否存在（find_elements，不等待；视觉定位器每次新截图）。"""
        strategy, value = self._split(locator)
        try:
            if strategy in _VISION_TYPES:
                return self._locate_with_vision(strategy, value) is not None
            by, val = self._resolve_locator(strategy, value)
            return len(self.driver.find_elements(by, val)) > 0
        except Exception as e:
            err = self._translate_error("查找", locator, e)
            if isinstance(err, (ElementNotFoundError, StaleElementError)):
                return False
            raise err from e

    def set_instant_reads(self, enabled: bool) -> None:
        """verify 轮询期间的无等待读取开关（本驱动读取本就不等待，仅记录状态）。"""
        self._instant_reads = bool(enabled)

    def type_locator(self, locator: str, text: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        """输入文本（通过定位器）：一次查找 + clear + send_keys；失败抛异常。"""
        def do():
            if self._split(locator)[0] in _VISION_TYPES:
                x, y = self._vision_center(locator)
                self.type_text(x, y, text)
            else:
                element = self._find(locator)
                element.clear()
                element.send_keys(text)
            logger.debug(f"type_locator 成功: {locator} <- '{text}'")
            return True
        return self._attempt("输入", locator, do, timeout_ms)



    def clear_locator(self, locator: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        """清空输入框（通过定位器）。"""
        def do():
            self._find(locator).clear()
            return True
        return self._attempt("清空", locator, do, timeout_ms)

    def get_text_locator(self, locator: str, frame: Optional[str] = None,
                         timeout_ms: Optional[float] = None) -> Optional[str]:
        """读取元素文本（text / value / label / name / content-desc 依次取第一个非空）。"""
        strategy, value = self._split(locator)
        return self._attempt("读取文本", locator,
                             lambda: self.get_element_text_by_locator(strategy, value), timeout_ms)

    def click_locator(self, locator: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        """点击元素（通过定位器）：一次查找 + click；失败抛异常。"""
        def do():
            if self._split(locator)[0] in _VISION_TYPES:
                x, y = self._vision_center(locator)
                self.driver.tap([(x, y)])
            else:
                self._find(locator).click()
            logger.debug(f"click_locator 成功: {locator}")
            return True
        return self._attempt("点击", locator, do, timeout_ms)

    # ── BaseDriver 坐标接口（两阶段 API）───────────────────────────

    def click(self, locator_or_x, y=None) -> bool:
        """点击元素

        支持两种调用方式：
        - click(locator_str)     → 旧 API，定位器点击
        - click(x, y)            → BaseDriver 坐标 API
        """
        if y is None and isinstance(locator_or_x, str):
            # 旧 API: click("id=test") → 定位器点击（按 AutoWait 自动等待）
            return self.click_locator(locator_or_x)
        else:
            # BaseDriver API: click(x, y) → 坐标点击
            x = locator_or_x
            logger.debug(f"点击坐标: ({x}, {y})")
            self.driver.tap([(x, y)])

    def type_text(self, x: int, y: int, text: str) -> None:
        """输入文字（先 tap 获取焦点，再通过 active_element.send_keys 输入）"""
        logger.debug(f"输入文字: ({x}, {y}), text={text}")
        self.driver.tap([(x, y)])
        time.sleep(0.3)
        try:
            active = self.driver.switch_to.active_element
            if active is not None:
                try:
                    active.clear()
                except Exception:
                    pass
                active.send_keys(text)
                return
        except Exception:
            pass
        self.driver.execute_script("mobile: type", {"text": text})

    def key_press(self, key: str) -> bool:
        """按下按键，支持 Android keycode 名称（大小写不敏感）"""
        keycode = _ANDROID_KEYCODES.get(key.upper())
        if keycode is not None:
            self.driver.press_keycode(keycode)
            return True
        logger.warning(f"未知按键: {key}，跳过")
        return False

    def start_app(self, package_or_bundle: str, activity: str = None) -> bool:
        """启动 App（Appium 2.x）

        Android: adb am start 强制跳转到指定 Activity（noReset 场景下也生效）
        iOS:     activate_app(bundle_id)

        并发约束：本类持有 Appium session，但 adb 是**独立于 session 的第二条通道**，
        它不知道 session 绑定的是哪台设备。多设备（真机 + 模拟器）同时在线时，
        不带 -s 的 adb 会直接报 `more than one device/emulator` 而拒绝执行 ——
        于是 Appium 那边会话建得好好的，只有这一个跳转静默失效。
        故必须用驱动自己的 udid 显式指定设备（self.udid 由各平台驱动写入）。
        """
        try:
            if activity:
                import subprocess
                # Activity 写法（与 am start -n 一致）：以 . 开头 = 相对包名；含 . = 完整类名
                # （原样传，v11.15.0 前会被截成 .最后一段，com.x.ui.Main 变成 .Main 导致找不到）；
                # 不含 . 的裸类名补成 .Name
                if activity.startswith(".") or "." in activity:
                    short = activity
                else:
                    short = f".{activity}"
                cmd = self._adb_cmd("shell", "am", "start", "-n", f"{package_or_bundle}/{short}")
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
                # am start 的退出码不可靠：Activity 不存在时它照样返回 0，只在 stderr
                # 打印 `Error type 3`。故两条都查。判据取具体标记而非裸的 "Error"
                # ——「已在最前的 Activity 再 start」会打 `Warning: ...` 且 exit=0，
                # 那是正常情况，不能因此判失败。
                stderr = (result.stderr or "").strip()
                failed = result.returncode != 0 or any(
                    marker in stderr for marker in _AM_START_FAILURE_MARKERS
                )
                if failed:
                    logger.error(f"adb am start 失败: {stderr or result.returncode}")
                    self._last_start_error = " ".join((stderr or f"exit={result.returncode}").split())[:300]
                    return False
                logger.info(f"adb am start 成功: {package_or_bundle}/{short}"
                            + (f" (device={self.udid})" if self.udid else ""))
                return True
            else:
                self.driver.activate_app(package_or_bundle)
                return True
        except Exception as e:
            logger.error(f"启动 App 失败: {package_or_bundle}/{activity}, {e}")
            self._last_start_error = str(e)[:300]
            return False

    def get_text(self, x1: int, y1: int, x2: int, y2: int) -> str:
        """获取指定区域内元素的文字"""
        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
        try:
            elems = self.driver.find_elements(
                AppiumBy.XPATH, '//*[@text!="" or @content-desc!=""]'
            )
            for e in elems:
                r = e.rect
                if (r['x'] <= cx <= r['x'] + r['width'] and
                        r['y'] <= cy <= r['y'] + r['height']):
                    return e.text or e.get_attribute('content-desc') or ''
        except Exception as ex:
            logger.warning(f"get_text 失败: ({x1},{y1},{x2},{y2}), {ex}")
        return ''

    def take_screenshot(self) -> str:
        """截图"""
        import tempfile
        path = tempfile.mktemp(suffix='.png')
        self.driver.save_screenshot(path)
        return path

    def double_click(self, x: int, y: int) -> None:
        """双击"""
        self.driver.tap([(x, y)], 2)

    def right_click(self, x: int, y: int) -> None:
        """右键点击（移动端不支持）"""
        pass

    def hover(self, locator_or_x, y=None) -> bool:
        """悬停

        支持两种调用方式：
        - hover(locator_str)  → 旧 API，定位器悬停
        - hover(x, y)         → BaseDriver 坐标 API（移动端不支持，直接 pass）
        """
        if y is None and isinstance(locator_or_x, str):
            return self.hover_locator(locator_or_x)
        # 移动端悬停不支持，直接 pass

    def scroll(self, x: int, y: int) -> bool:
        """滚动（Appium 2.x W3C Actions — mobile: scrollGesture）"""
        try:
            size = self.driver.get_window_size()
            w, h = size['width'], size['height']
            cx, cy = w // 2, h // 2

            if abs(y) >= abs(x):
                direction = "down" if y > 0 else "up"
                percent = min(abs(y) / h, 0.9)
            else:
                direction = "right" if x > 0 else "left"
                percent = min(abs(x) / w, 0.9)

            self.driver.execute_script("mobile: scrollGesture", {
                "left": cx - 100, "top": cy - 200,
                "width": 200, "height": 400,
                "direction": direction,
                "percent": max(percent, 0.1)
            })
            return True
        except Exception as e:
            logger.warning(f"scroll 失败: {e}")
            return False

    # ── 旧 API（定位器接口，保留用于兼容性和测试）───────────────────

    def _parse_locator(self, locator: str) -> tuple:
        """解析 "type=value" 定位符（v11.7.0 起与 _resolve_locator 同一套映射）"""
        strategy, value = self._split(locator)
        return self._resolve_locator(strategy, value)

    def hover_locator(self, locator: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        """通过定位器悬停（移动端用 longClick 模拟）"""
        def do():
            element = self._find(locator)
            self.driver.execute_script("mobile: longClick", {"elementId": element.id})
            return True
        return self._attempt("悬停", locator, do, timeout_ms)

    def drag(self, from_locator: str, to_locator: str, timeout_ms: Optional[float] = None) -> bool:
        """拖拽（Appium 2.x W3C Actions — mobile: dragGesture）；两端元素一次查找，失败抛异常"""
        def do():
            fr = self._find(from_locator).rect
            to = self._find(to_locator).rect
            self.driver.execute_script("mobile: dragGesture", {
                "startX": fr['x'] + fr['width'] // 2, "startY": fr['y'] + fr['height'] // 2,
                "endX": to['x'] + to['width'] // 2, "endY": to['y'] + to['height'] // 2,
            })
            return True
        return self._attempt("拖拽", f"{from_locator} -> {to_locator}", do, timeout_ms)

    def assert_element(self, locator: str, expected: str, timeout_ms: Optional[float] = None) -> bool:
        """断言元素文本（旧 API；元素出现等待上限 AutoWait）"""
        text = self._attempt("断言", locator, lambda: self._find(locator).text or "", timeout_ms)
        return expected in text

    def click_element(self, locator: str) -> bool:
        """通过定位器点击元素（旧 API）"""
        return self.click_locator(locator)

    def type(self, locator: str, text: str) -> bool:
        """通过定位器输入文字（旧 API）"""
        return self.type_locator(locator, text)

    def check(self, locator: str, timeout_ms: Optional[float] = None) -> bool:
        """检查元素是否可见（旧 API；等待上限 AutoWait）"""
        def do():
            if not self._find(locator).is_displayed():
                raise ElementNotInteractableError(f"元素 {locator} 不可见", locator=locator)
            return True
        try:
            return self._attempt("检查", locator, do, timeout_ms)
        except (ElementNotFoundError, ElementNotInteractableError, StaleElementError):
            return False

    def swipe(self, start_x: int, start_y: int, end_x: int, end_y: int, duration: int = 500) -> bool:
        """滑动操作（旧 API）"""
        try:
            self.driver.swipe(start_x, start_y, end_x, end_y, duration)
            return True
        except Exception:
            return False

    def tap(self, x: int, y: int) -> bool:
        """点击坐标（旧 API）"""
        try:
            self.driver.tap([(x, y)])
            return True
        except Exception:
            return False

    def screenshot(self, path: str = None) -> bool:
        """截图（旧 API）"""
        try:
            if path is None:
                self.take_screenshot()
            else:
                self.driver.save_screenshot(path)
            return True
        except Exception:
            return False

    def navigate(self, url: str) -> bool:
        """导航到 URL（旧 API）"""
        try:
            self.driver.get(url)
            return True
        except Exception:
            return False

    def select(self, locator: str, value: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        """下拉选择（仅 WebView 上下文的 <select>）"""
        def do():
            from selenium.webdriver.support.ui import Select
            Select(self._find(locator)).select_by_value(value)
            return True
        return self._attempt("选择", locator, do, timeout_ms)

    def long_press(self, locator: str, timeout_ms: Optional[float] = None) -> bool:
        """长按元素（旧 API）"""
        def do():
            element = self._find(locator)
            self.driver.execute_script("mobile: longClick", {"elementId": element.id})
            return True
        return self._attempt("长按", locator, do, timeout_ms)

    def hide_keyboard(self) -> bool:
        """隐藏键盘（旧 API）"""
        try:
            self.driver.hide_keyboard()
            return True
        except Exception:
            return False

    def get_supported_keywords(self) -> list:
        """返回支持的关键字列表（旧 API）"""
        return ["click", "type", "check", "swipe", "tap", "screenshot",
                "navigate", "select", "long_press", "hide_keyboard",
                "launch", "close", "locate_element"]

    # ── 用例级录屏（Appium 原生 screenrecord）─────────────────────
    # 与 PlaywrightDriver.start_case_recording / stop_case_recording 同契约，
    # SKIExecutor 的录像分段机器对二者通用（仅 recording_backend 标识不同）。

    def start_case_recording(self, output_dir: str, case_id: str,
                             target_path: str, video_size: str = None) -> Optional[str]:
        """开始用例录屏，调用 Appium 原生 start_recording_screen。

        Args:
            output_dir: 录像输出目录
            case_id: 用例 ID（仅日志）
            target_path: 目标文件路径（建议 .mp4）
            video_size: 分辨率（如 "1280x720"），None 用设备默认

        Returns:
            目标文件路径；启动失败返回 None
        """
        try:
            from pathlib import Path as _Path
            _Path(output_dir).mkdir(parents=True, exist_ok=True)
            target = target_path
            # Appium Android 原生录屏产物为 mp4，统一后缀
            if target and not str(target).lower().endswith(".mp4"):
                target = str(_Path(target).with_suffix(".mp4"))
            self._recording_target_path = target
            self._recording_saved_path = None

            options: Dict[str, Any] = {"timeLimit": self._recording_time_limit_seconds()}
            size = self._resolve_recording_video_size(video_size)
            if size:
                options["videoSize"] = size
            self.driver.start_recording_screen(**options)
            self._recording_active = True
            logger.info(f"Appium 原生录屏已启动: {target}（timeLimit={options['timeLimit']}s，"
                        f"videoSize={options.get('videoSize', '原生')}）")
            return target
        except Exception as e:
            logger.warning(f"Appium 录屏启动失败: {e}")
            self._recording_active = False
            self._recording_target_path = None
            return None

    @staticmethod
    def _parse_wxh(value: Any) -> Optional[Tuple[int, int]]:
        m = _VIDEO_SIZE_RE.match(str(value or "").strip().lower())
        if not m:
            return None
        w, h = int(m.group(1)), int(m.group(2))
        return (w, h) if w > 0 and h > 0 else None

    def _is_android(self) -> bool:
        try:
            caps = getattr(self.driver, "capabilities", None) or {}
            name = str(caps.get("platformName") or caps.get("platform_name") or "").lower()
        except Exception:  # noqa: BLE001
            name = ""
        if name:
            return name == "android"
        return "android" in type(self).__name__.lower()

    def _resolve_recording_video_size(self, video_size: Any = None) -> Optional[str]:
        """本次录屏的 videoSize：显式配置 > 执行器传入的 WxH > Android 探测结论 > 原生（None）。"""
        configured = str(getattr(self, "recording_video_size", "auto") or "auto").strip().lower()
        if self._parse_wxh(configured):
            return configured
        if configured in ("native", "screen"):
            return None
        if self._parse_wxh(video_size):
            return str(video_size).strip().lower()
        if not self._is_android():
            return None  # iOS 等：保持原生，不探测
        if getattr(self, "_recording_size_decision", None) is None:
            self._recording_size_decision = self._probe_recording_size()
        return self._recording_size_decision or None

    def _probe_recording_size(self) -> str:
        """首次录屏前短探测：原生分辨率录约 1s，有数据→""（原生），无数据 / 报错→降分辨率。"""
        data = None
        try:
            self.driver.start_recording_screen(timeLimit=5)
            time.sleep(self.RECORDING_PROBE_SECONDS)
            data = self.driver.stop_recording_screen()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"Appium 录屏探测失败（按降分辨率处理）: {e}")
            try:
                self.driver.stop_recording_screen()
            except Exception:  # noqa: BLE001
                pass
        if data:
            logger.info("Appium 录屏探测：原生分辨率可用")
            return ""
        fallback = self._fallback_video_size()
        if fallback:
            logger.warning(f"Appium 录屏探测：原生分辨率无录像数据，改用 videoSize={fallback}")
            return fallback
        logger.warning("Appium 录屏探测：原生分辨率无录像数据，且取不到屏幕尺寸，仍按原生录制")
        return ""

    def _fallback_video_size(self) -> Optional[str]:
        """短边 720、长边按屏幕比例取偶数；屏幕短边不超过 720 时无需降分辨率（返回 None）。"""
        size = None
        try:
            caps = getattr(self.driver, "capabilities", None) or {}
            size = self._parse_wxh(caps.get("deviceScreenSize"))
        except Exception:  # noqa: BLE001
            size = None
        if size is None:
            try:
                win = self.driver.get_window_size()
                size = (int(win["width"]), int(win["height"]))
            except Exception:  # noqa: BLE001
                return None
        w, h = size
        short = self.RECORDING_FALLBACK_SHORT_SIDE
        if w <= 0 or h <= 0 or min(w, h) <= short:
            return None
        if w <= h:
            long_side = int(round(h * short / w))
            long_side -= long_side % 2
            return f"{short}x{long_side}"
        long_side = int(round(w * short / h))
        long_side -= long_side % 2
        return f"{long_side}x{short}"

    def _recording_time_limit_seconds(self) -> int:
        """录屏 timeLimit：取 recording_time_limit，非法值回落默认，超过上限截到上限。"""
        try:
            value = int(getattr(self, "recording_time_limit", self.DEFAULT_RECORDING_TIME_LIMIT))
        except (TypeError, ValueError):
            value = self.DEFAULT_RECORDING_TIME_LIMIT
        if value <= 0:
            value = self.DEFAULT_RECORDING_TIME_LIMIT
        return min(value, self.MAX_RECORDING_TIME_LIMIT)

    def stop_case_recording(self, case_id: str = "",
                            target_path: Optional[str] = None) -> Optional[str]:
        """停止用例录屏，base64 解码落盘为 mp4。

        Returns:
            实际保存的文件路径；失败（含 stop_recording_screen 报错、无录像数据）返回 None，
            不返回未写盘的目标路径。录像已在 close() 时停止并保存的，返回该文件。
        """
        if not getattr(self, "_recording_active", False):
            saved = getattr(self, "_recording_saved_path", None)
            self._recording_saved_path = None
            if saved:
                from pathlib import Path as _Path
                if _Path(saved).is_file():
                    return saved
            return None
        target = target_path or self._recording_target_path
        try:
            import base64
            from pathlib import Path as _Path
            b64 = self.driver.stop_recording_screen()
            self._recording_active = False
            if not target:
                logger.warning("Appium 录屏停止：无目标路径")
                return None
            if not b64:
                logger.warning("Appium 录屏停止：未返回录像数据，不保存")
                return None
            target = str(target)
            if not target.lower().endswith(".mp4"):
                target = str(_Path(target).with_suffix(".mp4"))
            _Path(target).parent.mkdir(parents=True, exist_ok=True)
            with open(target, "wb") as f:
                f.write(base64.b64decode(b64))
            logger.info(f"Appium 录屏已保存: {target}")
            return target
        except Exception as e:
            logger.warning(f"Appium 录屏停止失败（不登记录像文件）: {e}")
            self._recording_active = False
            return None
        finally:
            self._recording_target_path = None

