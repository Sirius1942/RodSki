"""v11.13.0：driver_type=gui_agent —— GuiAgentDriver（SDK open_io / locate 用假实现）与登记。"""
import sys
import types

import pytest

from rodski.core import gui_agent_bridge as gb
from rodski.core.exceptions import DriverError, InvalidParameterError, ModelParseError
from rodski.drivers.gui_agent_driver import GuiAgentDriver

PNG = b"\x89PNG fake"


class FakeIO:
    def __init__(self):
        self.calls = []

    def screenshot(self):
        self.calls.append(("screenshot",))
        return PNG

    def screen_size(self):
        return (1920, 1080)

    def __getattr__(self, name):
        if name in ("tap", "double_tap", "long_press", "swipe", "scroll", "type_text", "key", "launch", "close"):
            return lambda *a: self.calls.append((name,) + a)
        raise AttributeError(name)


@pytest.fixture
def sdk(monkeypatch):
    mod = types.ModuleType("gui_agent_sdk")
    mod.io = FakeIO()
    mod.opened = []
    mod.located = []

    def open_io(platform, *, serial=None):
        mod.opened.append((platform, serial))
        return mod.io

    def locate(png, description, *, element_type=None, **kw):
        mod.located.append((png, description, element_type))
        if description == "deny":
            raise PermissionError("egress denied")
        if description == "bad":
            raise ValueError("bad png")
        return None if description == "nothing" else (10, 20, 30, 40)

    mod.open_io, mod.locate = open_io, locate
    monkeypatch.setitem(sys.modules, "gui_agent_sdk", mod)
    monkeypatch.setenv(gb.EGRESS_ENV, "1")
    return mod


def test_io_opened_lazily_with_platform_and_serial(sdk):
    drv = GuiAgentDriver({"gui_agent": {"platform": "android", "serial": "emu-1"}})
    assert sdk.opened == []
    assert drv.get_viewport_size() == (1920, 1080)
    assert sdk.opened == [("android", "emu-1")]


def test_vision_locate_and_click_center(sdk):
    drv = GuiAgentDriver({"gui_agent": {"platform": "linux"}})
    assert drv.click_locator("vision=登录按钮")
    assert sdk.located[0][:2] == (PNG, "登录按钮")
    assert ("tap", 20, 30) in sdk.io.calls


def test_vision_bbox_needs_no_model(sdk):
    drv = GuiAgentDriver({})
    drv.type_locator("vision_bbox=0,0,10,10", "abc")
    assert sdk.located == []
    assert sdk.io.calls[-2:] == [("tap", 5, 5), ("type_text", "abc")]


def test_non_gui_locator_is_unsupported(sdk):
    drv = GuiAgentDriver({})
    with pytest.raises(NotImplementedError):
        drv.probe("id=login")


def test_probe_miss_returns_false(sdk):
    assert GuiAgentDriver({}).probe("vision=nothing") is False


def test_locate_without_egress_is_no_egress_and_no_screenshot(sdk, monkeypatch):
    monkeypatch.delenv(gb.EGRESS_ENV)
    drv = GuiAgentDriver({})
    with pytest.raises(gb.GuiAgentError) as ei:
        drv.locate_element("vision", "x")
    assert ei.value.cause == "no_egress"
    assert sdk.located == [] and sdk.io.calls == []


@pytest.mark.parametrize("desc,cause", [("deny", "no_egress"), ("bad", "config")])
def test_locate_sdk_errors_mapped(sdk, desc, cause):
    with pytest.raises(gb.GuiAgentError) as ei:
        GuiAgentDriver({}).locate_element("vision", desc)
    assert ei.value.cause == cause


def test_sdk_missing_is_config_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "gui_agent_sdk", None)
    with pytest.raises(gb.GuiAgentError) as ei:
        GuiAgentDriver({}).screenshot("/tmp/x.png")
    assert ei.value.cause == "config" and "rodski[gui-agent]" in str(ei.value)


def test_io_open_failure_is_io_error(sdk):
    def boom(platform, *, serial=None):
        raise RuntimeError("no DISPLAY")

    sdk.open_io = boom
    with pytest.raises(gb.GuiAgentError) as ei:
        GuiAgentDriver({}).key_press("Enter")
    assert ei.value.cause == "io_error"


def test_launch_keys_and_unsupported_actions(sdk, tmp_path):
    drv = GuiAgentDriver({})
    drv.launch(app_path="gedit --new-window")
    drv.launch(command=["com.example"], arg=".Main")
    drv.press_key("Enter")
    assert ("launch", ["gedit", "--new-window"], None) in sdk.io.calls
    assert ("launch", ["com.example"], ".Main") in sdk.io.calls
    assert ("key", "Enter") in sdk.io.calls
    assert drv.screenshot(str(tmp_path / "s.png")) and (tmp_path / "s.png").read_bytes() == PNG
    with pytest.raises(InvalidParameterError):
        drv.get_text_locator("vision_bbox=0,0,1,1")
    with pytest.raises(DriverError):
        drv.navigate("https://example.com")
    drv.close()
    assert ("close",) in sdk.io.calls


def test_driver_factory_and_model_registration(tmp_path):
    from rodski.core.driver_factory import DriverFactory
    from rodski.core.model_parser import LEGACY_DRIVER_TYPES, ModelParser

    assert "gui_agent" in DriverFactory.SUPPORTED_DRIVER_TYPES
    drv = DriverFactory._create_driver("gui_agent", global_vars={"gui_agent": {"platform": "macos"}})
    assert isinstance(drv, GuiAgentDriver) and drv.platform == "macos"
    assert "gui_agent" in LEGACY_DRIVER_TYPES

    model = tmp_path / "model.xml"
    model.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<models>\n'
                     '  <model name="App" driver_type="gui_agent">'
                     '<element name="登录"><location type="vision">登录按钮</location></element></model>\n'
                     '</models>', encoding="utf-8")
    assert ModelParser(str(model)).get_model_driver_type("App") == "gui_agent"


def test_unknown_driver_type_is_rejected(tmp_path):
    from rodski.core.model_parser import ModelParser

    model = tmp_path / "model.xml"
    model.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<models>\n'
                     '  <model name="App" driver_type="guiagent">'
                     '<element name="x"><location type="id">x</location></element></model>\n'
                     '</models>', encoding="utf-8")
    with pytest.raises(Exception, match="guiagent"):
        ModelParser(str(model))


def test_capability_gui(tmp_path):
    import xml.etree.ElementTree as ET

    from rodski.core.capability import CapabilityResolver

    mod = tmp_path / "m"
    (mod / "model").mkdir(parents=True)
    (mod / "data").mkdir()
    (mod / "model" / "model.xml").write_text(
        '<models><model name="App" driver_type="gui_agent"/><model name="W"/>'
        '<model name="Api" type="interface"/></models>', encoding="utf-8")
    r = CapabilityResolver(mod)

    def req(xml):
        return r.case_requires(ET.fromstring(xml))["requires"]

    assert req('<case id="a"><test_case><test_step action="click" model="App" data="x"/></test_case></case>') \
        == ["gui-linux"]
    assert req('<case id="b"><test_case><gui_step>做事</gui_step></test_case></case>') == ["gui-linux"]
    assert req('<case id="c"><description>做事</description><test_case/></case>') == ["gui-linux"]
    assert req('<case id="d"><test_case><test_step action="click" model="W" data="x"/></test_case></case>') \
        == ["web"]

    (mod / "data" / "globalvalue.xml").write_text(
        '<globalvalue><group name="DefaultValue"><var name="perception_backend" value="gui_agent"/></group>'
        '<group name="gui_agent"><var name="platform" value="android"/></group></globalvalue>', encoding="utf-8")
    r = CapabilityResolver(mod)
    assert r.case_requires(ET.fromstring(
        '<case id="e"><test_case><test_step action="click" model="W" data="x"/></test_case></case>'))["requires"] \
        == ["gui-android", "web"]
    assert r.case_requires(ET.fromstring(
        '<case id="f"><test_case><test_step action="send" model="Api" data="x"/></test_case></case>'))["requires"] \
        == ["web"]
