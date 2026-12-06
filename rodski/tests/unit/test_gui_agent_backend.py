"""v11.13.0：perception_backend=gui_agent —— GuiAgentPerceptionBackend 与 keyword_engine 的接入。"""
import sys
import types
from unittest.mock import MagicMock

import pytest

from rodski.core import gui_agent_bridge as gb
from rodski.vision.backends.gui_agent_backend import GuiAgentPerceptionBackend
from rodski.vision.registry import EXPLICIT_ONLY_BACKENDS, PerceptionRegistry


@pytest.fixture
def sdk(monkeypatch):
    mod = types.ModuleType("gui_agent_sdk")
    mod.calls = []

    def locate(png, description, *, element_type=None, **kw):
        mod.calls.append((png, description, element_type))
        if description == "deny":
            raise PermissionError("denied")
        if description == "boom":
            raise RuntimeError("model 500")
        return None if description == "nothing" else [10, 20, 30, 60]

    mod.locate = locate
    monkeypatch.setitem(sys.modules, "gui_agent_sdk", mod)
    monkeypatch.setenv(gb.EGRESS_ENV, "1")
    return mod


def _png(tmp_path):
    p = tmp_path / "s.png"
    p.write_bytes(b"\x89PNG x")
    return str(p)


def test_locate_returns_pixel_bbox_and_center(sdk, tmp_path):
    result = GuiAgentPerceptionBackend().locate(_png(tmp_path), "登录按钮", element_type="button")
    assert result.bbox == (10, 20, 30, 60) and result.coordinates == (20, 40)
    assert result.target_description == "登录按钮"
    assert sdk.calls == [(b"\x89PNG x", "登录按钮", "button")]


def test_locate_miss_returns_none(sdk, tmp_path):
    assert GuiAgentPerceptionBackend().locate(_png(tmp_path), "nothing") is None


@pytest.mark.parametrize("desc,cause", [("deny", "no_egress"), ("boom", "model_error")])
def test_locate_errors(sdk, tmp_path, desc, cause):
    with pytest.raises(gb.GuiAgentError) as ei:
        GuiAgentPerceptionBackend().locate(_png(tmp_path), desc)
    assert ei.value.cause == cause


def test_no_egress_does_not_call_sdk(sdk, tmp_path, monkeypatch):
    monkeypatch.delenv(gb.EGRESS_ENV)
    backend = GuiAgentPerceptionBackend()
    assert backend.is_available() is False
    with pytest.raises(gb.GuiAgentError) as ei:
        backend.locate(_png(tmp_path), "x")
    assert ei.value.cause == "no_egress" and sdk.calls == []


def test_not_auto_selected():
    assert "gui_agent" in EXPLICIT_ONLY_BACKENDS


def test_entry_point_declared_in_both_pyprojects():
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    for path, target in ((root / "pyproject.toml", "rodski.vision.backends.gui_agent_backend"),
                         (root / "rodski" / "pyproject.toml", "vision.backends.gui_agent_backend")):
        text = path.read_text(encoding="utf-8")
        assert f'gui_agent = "{target}:GuiAgentPerceptionBackend"' in text
        assert 'gui-agent = ["rodski-gui-agent>=0.3,<0.5"]' in text
        assert 'harmony = ["hmdriver2==1.4.4"]' in text


def test_keyword_engine_uses_explicit_backend(sdk, tmp_path, monkeypatch):
    """globalvalue DefaultValue.perception_backend=gui_agent → vision 定位交给 gui-agent。"""
    from core.keyword_engine import KeywordEngine
    from vision.backends.gui_agent_backend import GuiAgentPerceptionBackend as Plain
    from vision.registry import PerceptionRegistry as PlainRegistry

    monkeypatch.setattr(PlainRegistry, "_cache", {"gui_agent": Plain})
    monkeypatch.delenv("RODSKI_PERCEPTION_BACKEND", raising=False)
    driver = MagicMock(spec=["take_screenshot", "screenshot", "locate_element"])
    driver.take_screenshot.return_value = _png(tmp_path)
    driver.screenshot.side_effect = lambda path, **kw: open(path, "wb").write(b"\x89PNG x") or True
    engine = KeywordEngine(driver, global_vars={"DefaultValue": {"perception_backend": "gui_agent"}})
    monkeypatch.setattr(engine, "_scale_bbox_to_viewport", lambda bbox, *a, **k: bbox)
    bbox = engine._locate_by_perception("登录按钮", {"type": "vision", "value": "登录按钮"}, driver=driver)
    assert bbox == (10, 20, 30, 60)
    assert sdk.calls and sdk.calls[0][1] == "登录按钮"


def test_keyword_engine_backend_no_egress_raises(sdk, tmp_path, monkeypatch):
    from core.keyword_engine import KeywordEngine

    monkeypatch.delenv(gb.EGRESS_ENV)
    driver = MagicMock(spec=["take_screenshot", "screenshot", "locate_element"])
    engine = KeywordEngine(driver, global_vars={"DefaultValue": {"perception_backend": "gui_agent"}})
    with pytest.raises(Exception) as ei:
        engine._locate_by_perception("x", {"type": "vision", "value": "x"}, driver=driver)
    assert gb.find_gui_error(ei.value).cause == "no_egress"
    assert sdk.calls == [] and not driver.take_screenshot.called and not driver.screenshot.called
