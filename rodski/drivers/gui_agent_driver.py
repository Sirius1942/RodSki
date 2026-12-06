"""GuiAgentDriver —— 经 rodski-gui-agent 的 I/O 通道驱动任意 GUI（v11.13.0，REQ-018 / SSPEC-001-D C-3）。

模型 ``driver_type="gui_agent"`` 时使用。截图与坐标动作走 SDK ``open_io(platform, serial=...)``，
``vision`` 定位走 SDK ``locate``（需 ``GUI_AGENT_ALLOW_SCREENSHOT_EGRESS=1``），``vision_bbox`` 直接用坐标。

- 平台、设备取 globalvalue ``gui_agent`` 组的 ``platform`` / ``serial``；缺省按本机。
  android / harmony 未填 serial 时继承 ``Mobile.UDID``（v11.14.0，SSPEC-010 C-2）。
- 坐标一律是截图物理像素（与 SDK 一致）。
- SDK 只在首次使用时 import；未安装 → ERROR（ai_cause=config），提示 ``pip install "rodski[gui-agent]"``。
"""
from __future__ import annotations

import logging
import tempfile
import time
from pathlib import Path
from typing import Any, Mapping, Optional, Tuple

from .base_driver import BaseDriver
from ..core import gui_agent_bridge as _gb
from ..core.exceptions import DriverError, ElementNotFoundError, InvalidParameterError

logger = logging.getLogger("rodski")

BBox = Tuple[int, int, int, int]


class GuiAgentDriver(BaseDriver):
    """BaseDriver 实现：截图 / 点击 / 输入 / 按键 / 启动应用都经 gui-agent I/O 通道。"""

    SUPPORTED_LOCATORS = {"vision", "vision_bbox"}

    def __init__(self, global_vars: Optional[Mapping[str, Any]] = None, *, platform: Optional[str] = None,
                 serial: Optional[str] = None, io: Any = None):
        super().__init__()
        group = _gb.gui_group(global_vars)
        self.platform = _gb.normalize_platform(platform or group.get("platform"))
        # v11.14.0（SSPEC-010 C-2）：android / harmony 未填 gui_agent.serial 时继承 Mobile.UDID
        self.serial = (serial if serial is not None else _gb.resolve_serial(global_vars, self.platform)) or None
        self._io = io
        self._sdk = None
        self._closed = False
        self._last_shot: Optional[bytes] = None

    # ── SDK / I/O ────────────────────────────────────────────────

    def _sdk_module(self):
        if self._sdk is None:
            self._sdk = _gb.import_sdk()
        return self._sdk

    @property
    def io(self):
        if self._closed:
            raise DriverError("GuiAgentDriver 已关闭")
        if self._io is None:
            sdk = self._sdk_module()
            try:
                self._io = sdk.open_io(self.platform, serial=self.serial)
            except Exception as exc:  # IOFailure / 平台不可用（如 Linux 无 DISPLAY）
                raise _gb.GuiAgentError(f"gui-agent 打开 {self.platform} I/O 通道失败: {exc}",
                                        status="error", cause="io_error") from exc
            logger.info(f"GuiAgentDriver 已打开 I/O 通道: platform={self.platform} serial={self.serial or '-'}")
        return self._io

    def _call(self, what: str, fn, *args):
        try:
            return fn(*args)
        except _gb.GuiAgentError:
            raise
        except Exception as exc:
            raise DriverError(f"gui-agent {what} 失败: {exc}", cause=exc) from exc

    # ── 截图 ────────────────────────────────────────────────────

    def _screenshot_bytes(self) -> bytes:
        png = self._call("截图", self.io.screenshot)
        if not png:
            raise DriverError("gui-agent 截图为空")
        self._last_shot = bytes(png)
        return self._last_shot

    def take_screenshot(self) -> str:
        path = Path(tempfile.gettempdir()) / f"rodski_gui_agent_{int(time.time() * 1000)}.png"
        path.write_bytes(self._screenshot_bytes())
        return str(path)

    def screenshot(self, path: str, **kwargs) -> bool:
        try:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_bytes(self._screenshot_bytes())
            return True
        except _gb.GuiAgentError:
            raise
        except Exception as exc:
            logger.error(f"截图失败: {exc}")
            return False

    def get_viewport_size(self) -> Tuple[int, int]:
        return tuple(self._call("读取屏幕尺寸", self.io.screen_size))  # type: ignore[return-value]

    # ── 定位 ────────────────────────────────────────────────────

    def locate_vision(self, description: str, element_type: Optional[str] = None) -> Optional[BBox]:
        """新截图 + SDK locate；未授权外发 → GuiAgentError(no_egress)，模型异常 → GuiAgentError(model_error)。"""
        _gb.require_egress("vision 定位（gui_agent 驱动）")
        sdk = self._sdk_module()
        png = self._screenshot_bytes()
        try:
            bbox = sdk.locate(png, description, element_type=element_type)
        except PermissionError as exc:  # EgressDenied
            raise _gb.GuiAgentError(str(exc), status="error", cause="no_egress") from exc
        except ValueError as exc:
            raise _gb.GuiAgentError(f"gui-agent locate 参数错误: {exc}", status="error", cause="config") from exc
        except Exception as exc:
            raise _gb.GuiAgentError(f"gui-agent locate 失败: {type(exc).__name__}: {exc}", status="error",
                                    cause="model_error") from exc
        return tuple(int(v) for v in bbox) if bbox else None  # type: ignore[return-value]

    @staticmethod
    def _parse_bbox(value: str) -> BBox:
        parts = [p.strip() for p in str(value).split(",")]
        if len(parts) != 4:
            raise InvalidParameterError(keyword="locate", param_name="vision_bbox",
                                        reason=f"vision_bbox 应为 x1,y1,x2,y2: {value}")
        return tuple(int(float(p)) for p in parts)  # type: ignore[return-value]

    def locate_element(self, locator_type: str, locator_value: str) -> Optional[BBox]:
        if locator_type == "vision_bbox":
            return self._parse_bbox(locator_value)
        if locator_type == "vision":
            return self.locate_vision(locator_value)
        raise NotImplementedError(f"GuiAgentDriver 不支持定位器类型: {locator_type}（支持 vision / vision_bbox）")

    def _parse_locator(self, locator: str) -> Tuple[str, str]:
        if "=" not in str(locator):
            raise DriverError(f"无法解析 locator 格式: {locator}")
        loc_type, value = str(locator).split("=", 1)
        return loc_type.strip(), value.strip()

    def probe(self, locator: str, frame: Optional[str] = None) -> bool:
        loc_type, value = self._parse_locator(locator)
        if loc_type not in self.SUPPORTED_LOCATORS:
            raise NotImplementedError(f"GuiAgentDriver 不支持定位器类型: {loc_type}")
        return self.locate_element(loc_type, value) is not None

    def _center(self, locator: str) -> Tuple[int, int]:
        loc_type, value = self._parse_locator(locator)
        bbox = self.locate_element(loc_type, value)
        if not bbox:
            raise ElementNotFoundError(f"视觉定位未匹配: {locator}", locator=locator)
        x1, y1, x2, y2 = bbox
        return (x1 + x2) // 2, (y1 + y2) // 2

    # ── 坐标动作 ────────────────────────────────────────────────

    def click(self, x: int, y: int) -> None:
        self._call("点击", self.io.tap, int(x), int(y))

    def double_click(self, x: int, y: int) -> None:
        self._call("双击", self.io.double_tap, int(x), int(y))

    def right_click(self, x: int, y: int) -> None:
        # 触屏 / 统一 I/O 没有右键：长按等价（桌面上多为上下文菜单）
        self._call("长按", self.io.long_press, int(x), int(y), 800)

    def hover(self, x: int, y: int) -> None:
        raise InvalidParameterError(keyword="hover", param_name="driver",
                                    reason="gui_agent 驱动的 I/O 通道没有悬停操作")

    def scroll(self, x: int, y: int) -> None:
        self._call("滚动", self.io.scroll, int(x), int(y), "down", 3)

    def type_text(self, x: int, y: int, text: str) -> None:
        self._call("点击聚焦", self.io.tap, int(x), int(y))
        self._call("输入", self.io.type_text, str(text))

    def get_text(self, x1: int, y1: int, x2: int, y2: int) -> str:
        raise InvalidParameterError(keyword="get", param_name="driver",
                                    reason="gui_agent 驱动不支持读取文本；请用 <gui_step> 让 gui-agent 判断画面")

    def key_press(self, key: str) -> bool:
        self._call("按键", self.io.key, str(key).strip())
        return True

    def press_key(self, key: str) -> None:
        self.key_press(key)

    # ── locator 桥接（keyword_engine 调用）──────────────────────

    def click_locator(self, locator: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        self.click(*self._center(locator))
        return True

    def double_click_locator(self, locator: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        self.double_click(*self._center(locator))
        return True

    def right_click_locator(self, locator: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        self.right_click(*self._center(locator))
        return True

    def hover_locator(self, locator: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        self.hover(0, 0)
        return True

    def type_locator(self, locator: str, text: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        self.type_text(*self._center(locator), text)
        return True

    def get_text_locator(self, locator: str, frame: Optional[str] = None,
                         timeout_ms: Optional[float] = None) -> Optional[str]:
        return self.get_text(0, 0, 0, 0)

    def select(self, locator: str, value: str, timeout_ms: Optional[float] = None, **kwargs) -> bool:
        raise InvalidParameterError(keyword="type", param_name=locator,
                                    reason="gui_agent 驱动不支持 select【值】：请改为 click 展开后再 click 目标选项")

    # ── 生命周期 ────────────────────────────────────────────────

    def launch(self, **kwargs) -> None:
        """launch：``app_path`` / ``app_name`` / ``command``（字符串按空白拆分或 argv 列表），可选 ``arg``（android 为 Activity 等）。"""
        command = (kwargs.get("command") or kwargs.get("app") or kwargs.get("app_path")
                   or kwargs.get("app_name") or kwargs.get("url"))
        if not command:
            return
        argv = list(command) if isinstance(command, (list, tuple)) else str(command).split()
        self._call("启动应用", self.io.launch, argv, kwargs.get("arg"))

    def navigate(self, url: str, **kwargs) -> bool:
        raise DriverError("gui_agent 驱动不支持 navigate：请用 launch 启动应用，或写 <gui_step>")

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._io is not None:
            try:
                self._io.close()
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"关闭 gui-agent I/O 通道失败（忽略）: {exc}")
            self._io = None

