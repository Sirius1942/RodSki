"""GuiAgentPerceptionBackend —— 经 rodski-gui-agent SDK ``locate`` 看图定位（v11.13.0，SSPEC-001-D C-4）。

用法：globalvalue ``DefaultValue.perception_backend=gui_agent``（或 ``gui_agent`` 组 / 环境变量
``RODSKI_PERCEPTION_BACKEND=gui_agent``），``<location type="vision">登录按钮</location>`` 即交给 gui-agent 定位。

- 截图外发须 ``GUI_AGENT_ALLOW_SCREENSHOT_EGRESS=1``；未授权 → GuiAgentError(no_egress)，用例判 ERROR。
- SDK 未安装时 ``is_available()`` 为 False（不抛异常）；显式选用时由 keyword_engine 给出安装提示。
- 返回的 bbox 是截图像素坐标（rodski 再按视口缩放）。
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Mapping, Optional

try:
    from ...core import gui_agent_bridge as _gb
    from ..perception_interface import PerceptionBackend, PerceptionResult
except ImportError:  # 以 vision.backends.* 顶层包名导入（rodski/ 在 sys.path 上）
    from core import gui_agent_bridge as _gb  # type: ignore[no-redef]
    from vision.perception_interface import PerceptionBackend, PerceptionResult  # type: ignore[no-redef]

logger = logging.getLogger("rodski")


class GuiAgentPerceptionBackend(PerceptionBackend):
    name = _gb.BACKEND_NAME
    capabilities = {"locate"}

    def __init__(self, global_vars: Optional[Mapping[str, Any]] = None, **kwargs: Any):
        self.global_vars = dict(global_vars or {})

    def is_available(self) -> bool:
        return _gb.sdk_available() and _gb.egress_allowed()

    def locate(self, image_path: str, description: str,
               element_type: Optional[str] = None) -> Optional[PerceptionResult]:
        _gb.require_egress("vision 定位（perception_backend=gui_agent）")
        sdk = _gb.import_sdk()
        png = Path(image_path).read_bytes()
        try:
            bbox = sdk.locate(png, description, element_type=element_type)
        except PermissionError as exc:  # SDK EgressDenied
            raise _gb.GuiAgentError(str(exc), status="error", cause="no_egress") from exc
        except ValueError as exc:
            raise _gb.GuiAgentError(f"gui-agent locate 参数错误: {exc}", status="error", cause="config") from exc
        except Exception as exc:
            raise _gb.GuiAgentError(f"gui-agent locate 失败: {type(exc).__name__}: {exc}", status="error",
                                    cause="model_error") from exc
        if not bbox:
            logger.debug("gui-agent 未定位到 %r", description)
            return None
        x1, y1, x2, y2 = (int(v) for v in bbox)
        return PerceptionResult(bbox=(x1, y1, x2, y2), coordinates=((x1 + x2) // 2, (y1 + y2) // 2),
                                target_description=description)
