"""v11.14.0（REQ-019 / SREQ-010 / SSPEC-010）：鸿蒙 HarmonyOS NEXT 适配。

本机无鸿蒙设备、无 hdc：hmdriver2.Driver 与 ``hdc list targets`` 全部用假对象注入，
只验证 rodski 侧的翻译、选择、报错与调用顺序；真机行为见迭代 71 验收清单的「真机阶段」。
"""
import builtins
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from core import harmony_device as hd
from core.exceptions import (
    DriverError, DriverStoppedError, ElementNotFoundError, InvalidParameterError,
)
from drivers import harmony_driver as hmod
from drivers.harmony_driver import HARMONY_KEYCODES, HarmonyDriver


# ── 假 hmdriver2 ────────────────────────────────────────────────────

class _Bounds:
    def __init__(self, l, t, r, b):
        self.left, self.top, self.right, self.bottom = l, t, r, b


class FakeUi:
    def __init__(self, d, by, found=True, text="", description=""):
        self.d, self.by, self.found = d, by, found
        self.text, self.description = text, description
        self.bounds = _Bounds(10, 20, 30, 40)

    @property
    def count(self):
        self.d.calls.append(("count", self.by))
        return 1 if self.found else 0

    def find_component(self, retries=1, wait_time=0):
        return object() if self.found else None

    def click(self):
        self.d.calls.append(("click", self.by))

    def clear_text(self):
        self.d.calls.append(("clear_text", self.by))

    def input_text(self, text):
        self.d.calls.append(("input_text", self.by, text))

    def long_click(self):
        self.d.calls.append(("long_click", self.by))


class FakeXml:
    def __init__(self, d, xpath, found=True):
        self.d, self.xpath, self.found = d, xpath, found
        self.bounds = _Bounds(1, 2, 3, 4)
        self.info = {"text": "", "description": "描述"}

    def exists(self):
        return self.found

    def click(self):
        self.d.calls.append(("xclick", self.xpath))

    def input_text(self, text):
        self.d.calls.append(("xinput", self.xpath, text))


class FakeDriver:
    """模拟 hmdriver2.driver.Driver：按 serial 缓存单例（_instance）。"""
    _instance = {}
    created = []

    def __init__(self, serial):
        self.serial = serial
        self.calls = []
        self.present = {}          # {(key, value): FakeUi kwargs}
        self.xpaths = {}
        self.alive = True
        self.installed = {"com.demo.app"}
        self._client = MagicMock()
        FakeDriver._instance[serial] = self
        FakeDriver.created.append(serial)

    def __call__(self, **kw):
        (key, value), = kw.items()
        spec = self.present.get((key, value))
        if spec is None:
            return FakeUi(self, (key, value), found=False)
        return FakeUi(self, (key, value), **spec)

    def xpath(self, x):
        return FakeXml(self, x, found=x in self.xpaths)

    def _invoke(self, api, **kw):
        if not self.alive:
            raise ConnectionError("uitest gone")
        return 0

    def go_back(self):
        self.calls.append(("go_back",))

    def go_home(self):
        self.calls.append(("go_home",))

    def press_key(self, code):
        self.calls.append(("press_key", code))

    def has_app(self, bundle):
        return bundle in self.installed

    def start_app(self, bundle, page=None):
        self.calls.append(("start_app", bundle, page))

    def stop_app(self, bundle):
        self.calls.append(("stop_app", bundle))

    def click(self, x, y):
        self.calls.append(("dclick", x, y))

    def input_text(self, text):
        self.calls.append(("dinput", text))

    def swipe(self, *a, speed=2000):
        self.calls.append(("swipe",) + a + (speed,))

    @property
    def display_size(self):
        return (1000, 2000)


@pytest.fixture(autouse=True)
def _reset_fake():
    FakeDriver._instance = {}
    FakeDriver.created = []
    yield


def _runner(*serials):
    return lambda: "\n".join(serials) + "\n"


def _drv(serial=None, online=("SN1",)):
    d = HarmonyDriver(serial=serial, hdc_runner=_runner(*online), driver_cls=FakeDriver)
    d.set_auto_wait(0) if hasattr(d, "set_auto_wait") else None
    return d


# ── harmony_device：hdc 解析与 C-2 选择 ───────────────────────────────

def test_parse_hdc_targets_skips_empty_and_errors():
    out = "SN1\n127.0.0.1:5555\n\n[Empty]\n[Fail]connect failed\nSN1\n"
    assert hd.parse_hdc_targets(out) == ["SN1", "127.0.0.1:5555"]
    assert hd.parse_hdc_targets("[Empty]\n") == []


def test_select_serial_rules():
    assert hd.select_serial(None, ["SN1"]) == "SN1"
    assert hd.select_serial("SN2", ["SN1", "SN2"]) == "SN2"
    with pytest.raises(hd.HarmonyDeviceError, match="多台.*SN1、SN2"):
        hd.select_serial(None, ["SN1", "SN2"])
    with pytest.raises(hd.HarmonyDeviceError, match="SN9 不在线.*SN1"):
        hd.select_serial("SN9", ["SN1"])
    with pytest.raises(hd.HarmonyDeviceError, match="没有在线"):
        hd.select_serial(None, [])


def test_find_hdc_from_hm_sdk_home(tmp_path, monkeypatch):
    tool = tmp_path / "default" / "openharmony" / "toolchains" / "hdc"
    tool.parent.mkdir(parents=True)
    tool.write_text("#!/bin/sh\n")
    tool.chmod(0o755)
    monkeypatch.setattr(hd.shutil, "which", lambda name: None)
    monkeypatch.setenv("HDC_HOME", str(tmp_path / "empty"))
    monkeypatch.setenv("HM_SDK_HOME", str(tmp_path))
    assert hd.find_hdc() == str(tool)
    monkeypatch.delenv("HM_SDK_HOME")
    assert hd.find_hdc() is None
    with pytest.raises(hd.HarmonyDeviceError, match="install_hdc.sh"):
        hd.ensure_hdc_on_path()


def test_find_hdc_from_install_script_home(tmp_path, monkeypatch):
    """scripts/install_hdc.sh 装到 $HDC_HOME/toolchains，PATH 里没有时也能找到。"""
    tool = tmp_path / "toolchains" / "hdc"
    tool.parent.mkdir(parents=True)
    tool.write_text("#!/bin/sh\n")
    tool.chmod(0o755)
    monkeypatch.setattr(hd.shutil, "which", lambda name: None)
    monkeypatch.delenv("HM_SDK_HOME", raising=False)
    monkeypatch.setenv("HDC_HOME", str(tmp_path))
    assert hd.find_hdc() == str(tool)


# ── 依赖缺失 / 设备选择报错 ─────────────────────────────────────────

def test_missing_hmdriver2_gives_install_hint(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *a, **kw):
        if name.startswith("hmdriver2"):
            raise ImportError("No module named 'hmdriver2'")
        return real_import(name, *a, **kw)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    monkeypatch.delitem(sys.modules, "hmdriver2", raising=False)
    monkeypatch.delitem(sys.modules, "hmdriver2.driver", raising=False)
    with pytest.raises(DriverError, match=r"pip install 'rodski\[harmony\]'"):
        HarmonyDriver(serial="SN1", hdc_runner=_runner("SN1"))


def test_missing_hdc_gives_install_hint(monkeypatch):
    monkeypatch.setattr(hd, "find_hdc", lambda: None)
    with pytest.raises(DriverError, match="hdc"):
        HarmonyDriver(serial="SN1", driver_cls=FakeDriver)


def test_other_platform_imports_do_not_need_hmdriver2():
    import drivers
    src = Path(hmod.__file__).read_text(encoding="utf-8")
    head = src.split("def import_hmdriver2")[0]
    assert "import hmdriver2" not in head and "from hmdriver2" not in head
    assert "HarmonyDriver" in drivers.__all__


def test_device_selection_errors_become_driver_error():
    with pytest.raises(DriverError, match="SN1、SN2"):
        HarmonyDriver(hdc_runner=_runner("SN1", "SN2"), driver_cls=FakeDriver)
    with pytest.raises(DriverError, match="SNX 不在线"):
        HarmonyDriver(udid="SNX", hdc_runner=_runner("SN1"), driver_cls=FakeDriver)
    d = HarmonyDriver(hdc_runner=_runner("SN1"), driver_cls=FakeDriver)
    assert d.serial == d.udid == "SN1"
    assert d.recording_unsupported is True


# ── 定位映射（C-3）────────────────────────────────────────────────

@pytest.mark.parametrize("locator,key", [
    ("id=login", "id"), ("text=登录", "text"), ("desc=提交", "description"),
    ("description=提交", "description"), ("type=Button", "type"), ("class=Button", "type"),
    ("login", "id"),
])
def test_locator_mapping(locator, key):
    d = _drv()
    value = locator.split("=", 1)[-1]
    d.d.present[(key, value)] = {}
    assert d.click_locator(locator, timeout_ms=0) is True
    assert ("click", (key, value)) in d.d.calls


def test_xpath_locator_and_bbox():
    d = _drv()
    d.d.xpaths["//Button[@text='OK']"] = True
    assert d.probe("//Button[@text='OK']") is True
    assert d.locate_element("xpath", "//Button[@text='OK']") == (1, 2, 3, 4)
    assert d.probe("xpath=//Nope") is False


def test_unsupported_locator_type():
    d = _drv()
    with pytest.raises(DriverError, match="鸿蒙不支持的定位类型: css"):
        d.click_locator("css=.btn", timeout_ms=0)
    with pytest.raises(DriverError, match="鸿蒙不支持的定位类型"):
        d.probe("accessibility_id=x")


def test_probe_is_instant_and_not_found_raises():
    d = _drv()
    assert d.probe("id=missing") is False
    assert d.d.calls == [("count", ("id", "missing"))]
    with pytest.raises(ElementNotFoundError):
        d.click_locator("id=missing", timeout_ms=0)


def test_type_clicks_first_then_clears_and_inputs():
    d = _drv()
    d.d.present[("id", "name")] = {}
    d.type_locator("id=name", "中文", timeout_ms=0)
    ops = [c[0] for c in d.d.calls if c[0] != "count"]
    assert ops == ["click", "clear_text", "input_text"]
    assert d.d.calls[-1] == ("input_text", ("id", "name"), "中文")


def test_get_text_falls_back_to_description():
    d = _drv()
    d.d.present[("id", "t")] = {"text": "", "description": "说明"}
    assert d.get_element_text_by_locator("id", "t") == "说明"
    d.d.xpaths["//X"] = True
    assert d.get_element_text_by_locator("xpath", "//X") == "描述"


# ── 按键 / 应用 ────────────────────────────────────────────────────

def test_keys_mapping():
    d = _drv()
    assert d.key_press("back") and d.key_press("HOME") and d.key_press("enter")
    assert d.key_press("2049")
    assert d.key_press("SEARCH") is False
    assert d.d.calls == [("go_back",), ("go_home",), ("press_key", HARMONY_KEYCODES["ENTER"]),
                         ("press_key", 2049)]
    assert HARMONY_KEYCODES["BACK"] == 2 and HARMONY_KEYCODES["HOME"] == 1


def test_start_app_installed_and_not_installed():
    d = _drv()
    assert d.start_app("com.demo.app", "EntryAbility") is True
    assert d.start_app("com.demo.app") is True
    assert d.d.calls[-2:] == [("start_app", "com.demo.app", "EntryAbility"), ("start_app", "com.demo.app", None)]
    with pytest.raises(DriverError, match="bundleName=com.not.there.*设备号=SN1"):
        d.start_app("com.not.there")


def test_close_stops_apps_started_by_navigate():
    """close =「关闭应用」：navigate 启动过的应用在 close 时停掉，下一条用例不会恢复到上次的页面。"""
    d = _drv()
    fake = d.d
    assert d.start_app("com.demo.app") is True
    assert d.start_app("com.demo.app", "EntryAbility") is True
    d.close()
    assert fake.calls.count(("stop_app", "com.demo.app")) == 1
    assert d.d is None
    d.close()  # 再次 close 不报错、不重复停


def test_close_without_started_app_does_not_stop_anything():
    d = _drv()
    fake = d.d
    d.close()
    assert not [c for c in fake.calls if c[0] == "stop_app"]


# ── C-7：连接失效自动重连一次 ───────────────────────────────────────

def test_ensure_connected_reconnects_once():
    d = _drv()
    first = d.d
    assert d.ensure_connected() is False and d.d is first
    first.alive = False
    assert d.ensure_connected() is True
    assert d.d is not first and FakeDriver.created == ["SN1", "SN1"]
    first._client.release.assert_called_once()


def test_ensure_connected_reconnect_failure_is_critical():
    d = _drv()
    d.d.alive = False

    def boom(serial):
        raise RuntimeError("no device")

    d._driver_cls = boom
    with pytest.raises(DriverStoppedError, match="重连失败"):
        d.ensure_connected()


def test_connection_error_translates_to_driver_stopped():
    d = _drv()

    def broken(**kw):
        raise ConnectionResetError("socket closed")

    d.d.__class__ = type("Broken", (FakeDriver,), {"__call__": lambda self, **kw: broken()})
    with pytest.raises(DriverStoppedError):
        d.click_locator("id=x", timeout_ms=0)


# ── driver_factory / keyword_engine ───────────────────────────────

def test_driver_factory_creates_harmony():
    from core.driver_factory import DriverFactory
    assert "harmony" in DriverFactory.SUPPORTED_DRIVER_TYPES
    drv = DriverFactory._create_driver("harmony", udid="SN1", app_package="com.demo.app",
                                       hdc_runner=_runner("SN1"), driver_cls=FakeDriver,
                                       appium_server="ignored")
    assert isinstance(drv, HarmonyDriver) and drv.serial == "SN1"
    with pytest.raises(ValueError, match="不支持的驱动类型"):
        DriverFactory.get_driver("symbian")


def _engine(platform="harmony", factory=None, udid="SN1"):
    from core.keyword_engine import KeywordEngine
    engine = KeywordEngine.__new__(KeywordEngine)
    engine.driver = MagicMock()
    engine._desktop_drivers = {}
    engine._global_vars = {"Mobile": {"Platform": platform, "UDID": udid, "AppPackage": "com.demo.app"}}
    engine._driver_factory = factory
    engine.model_parser = None
    engine.data_manager = None
    engine._return_values = []
    engine.store_return = MagicMock()
    engine._push_auto_wait = MagicMock()
    engine._notify_mobile_driver_created = MagicMock()
    return engine


def test_engine_creates_harmony_driver_with_mobile_caps():
    seen = {}

    def factory(driver_type, **kw):
        seen.update(kw, driver_type=driver_type)
        return HarmonyDriver(hdc_runner=_runner("SN1"), driver_cls=FakeDriver, **kw)

    engine = _engine(factory=factory)
    drv = engine._get_driver_for_type("mobile")
    assert isinstance(drv, HarmonyDriver)
    assert seen == {"driver_type": "harmony", "udid": "SN1", "app_package": "com.demo.app",
                    "app_activity": None}
    assert engine._get_driver_for_type("harmony") is drv


def test_engine_unknown_platform_raises_not_android():
    engine = _engine(platform="symbian")
    with pytest.raises(DriverError, match="不支持的平台: symbian"):
        engine._resolve_mobile_platform()
    assert _engine(platform="")._resolve_mobile_platform() == "android"


def test_navigate_app_harmony():
    engine = _engine()
    mobile = MagicMock()
    mobile.start_app.return_value = True
    engine._desktop_drivers = {"harmony": mobile}
    engine._kw_navigate({"data": "app://harmony/com.demo.app/EntryAbility"})
    mobile.start_app.assert_called_with("com.demo.app", "EntryAbility")
    engine._kw_navigate({"data": "app://harmony/com.demo.app"})
    mobile.start_app.assert_called_with("com.demo.app", None)
    with pytest.raises(InvalidParameterError):
        engine._kw_navigate({"data": "app://harmony/"})
    mobile.start_app.return_value = False
    with pytest.raises(DriverError, match="启动 App 失败"):
        engine._kw_navigate({"data": "app://harmony/com.demo.app"})


def test_engine_reconnects_after_gui_step_once():
    engine = _engine()
    drv = MagicMock()
    drv.ensure_connected.return_value = True
    engine._desktop_drivers = {"harmony": drv}
    engine._get_driver_for_type("harmony")
    drv.ensure_connected.assert_not_called()
    engine.mark_gui_step_finished()
    engine._get_driver_for_type("harmony")
    engine._get_driver_for_type("harmony")
    drv.ensure_connected.assert_called_once()


# ── model.xsd / parser / capability ───────────────────────────────

def test_model_xsd_accepts_harmony(tmp_path):
    from core.xml_schema_validator import RodskiXmlValidator
    p = tmp_path / "model.xml"
    p.write_text('''<?xml version="1.0" encoding="UTF-8"?>
<models>
  <model name="Login" type="ui" driver_type="harmony">
    <element name="user">
      <type>input</type>
      <location type="id" platform="harmony" priority="1">user_input</location>
      <location type="desc" platform="harmony" priority="2">用户名</location>
      <location type="type" platform="harmony" priority="3">TextInput</location>
      <location type="id" platform="android" priority="4">com.demo:id/user</location>
    </element>
  </model>
</models>''', encoding="utf-8")
    RodskiXmlValidator.validate_file(str(p), RodskiXmlValidator.KIND_MODEL)
    from core.model_parser import ModelParser
    model = ModelParser(str(p)).get_model("Login")
    assert model is not None


def test_capability_harmony(tmp_path):
    from core import capability as cap
    assert cap.navigate_target_capability("app://harmony/com.demo.app") == "harmony"
    assert "harmony" in cap.MOBILE_CAPABILITIES
    (tmp_path / "data").mkdir()
    gv = tmp_path / "data" / "globalvalue.xml"
    gv.write_text('<globalvalue><group name="Mobile"><var name="Platform" value="harmony"/></group>'
                  '</globalvalue>', encoding="utf-8")
    assert cap.resolve_mobile_platform(tmp_path) == "harmony"
    with pytest.raises(cap.CapabilityError, match="不支持的平台"):
        cap.resolve_mobile_platform(tmp_path, "symbian")


# ── device_scheduler：hdc 发现 ─────────────────────────────────────

def test_scheduler_discovers_hdc_devices(tmp_path):
    from core import device_scheduler as ds
    devs = ds.discover_devices("harmony", hdc_runner=_runner("SN1", "127.0.0.1:5555"))
    assert [(d.udid, d.platform, d.kind) for d in devs] == [
        ("SN1", "harmony", "real"), ("127.0.0.1:5555", "harmony", "simulator")]
    assert ds.resolve_platform(tmp_path, None, adb_runner=lambda: "List of devices attached\n",
                               hdc_runner=_runner("SN1")) == "harmony"
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "globalvalue.xml").write_text(
        '<globalvalue><group name="Mobile"><var name="Platform" value="symbian"/></group></globalvalue>',
        encoding="utf-8")
    with pytest.raises(ValueError, match="不支持的平台"):
        ds.resolve_platform(tmp_path, None)
    assert "hdc list targets" in ds.platform_hint("harmony")
    with pytest.raises(ValueError):
        ds.discover_devices("symbian")


# ── CLI ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("module", ["run", "queue", "plan", "roam"])
def test_cli_platform_choices_include_harmony(module):
    src = (Path(__file__).resolve().parents[2] / "rodski_cli" / f"{module}.py").read_text(encoding="utf-8")
    assert '"harmony"' in src or "'harmony'" in src


def test_run_cli_detects_harmony_app_target():
    from rodski_cli import run as run_cli
    assert run_cli._is_mobile_app_target("app://harmony/com.demo.app")


# ── gui_agent_bridge：平台与设备号透传（C-2 / C-5）─────────────────

def test_bridge_platform_and_serial():
    from core import gui_agent_bridge as gb
    assert gb.normalize_platform("harmony") == "harmony"
    assert gb.capability_os({"gui_agent": {"platform": "harmony"}}) == "harmony"
    gv = {"gui_agent": {"platform": "harmony"}, "Mobile": {"UDID": "SN1"}}
    assert gb.resolve_serial(gv) == "SN1"
    gv["gui_agent"]["serial"] = "SN2"
    assert gb.resolve_serial(gv) == "SN2"
    assert gb.resolve_serial({"gui_agent": {"platform": "linux"}, "Mobile": {"UDID": "SN1"}}) is None


def _sdk(monkeypatch, with_serial):
    from core import gui_agent_bridge as gb
    sdk = types.ModuleType("gui_agent_sdk")
    sdk.calls, sdk.opened = [], []

    if with_serial:
        def run_task(text, *, platform=None, policy=None, output_dir=None, run_id=None, io=None,
                     serial=None):
            sdk.calls.append(dict(platform=platform, io=io, serial=serial))
            return {"status": "passed"}
    else:
        def run_task(text, *, platform=None, policy=None, output_dir=None, run_id=None, io=None):
            sdk.calls.append(dict(platform=platform, io=io))
            return {"status": "passed"}

    def open_io(platform, *, serial=None):
        io = MagicMock(name=f"io-{serial}")
        sdk.opened.append((platform, serial, io))
        return io

    sdk.run_task, sdk.open_io = run_task, open_io
    monkeypatch.setitem(sys.modules, "gui_agent_sdk", sdk)
    monkeypatch.setenv(gb.EGRESS_ENV, "1")
    return sdk


def test_bridge_passes_serial_to_new_sdk(monkeypatch, tmp_path):
    from core import gui_agent_bridge as gb
    sdk = _sdk(monkeypatch, with_serial=True)
    gb.run_gui_task("打开设置", global_vars={"gui_agent": {"platform": "harmony"}, "Mobile": {"UDID": "SN1"}},
                    output_dir=tmp_path)
    assert sdk.calls == [{"platform": "harmony", "io": None, "serial": "SN1"}]
    assert sdk.opened == []


def test_bridge_opens_io_for_old_sdk(monkeypatch, tmp_path):
    from core import gui_agent_bridge as gb
    sdk = _sdk(monkeypatch, with_serial=False)
    gb.run_gui_task("打开设置", global_vars={"gui_agent": {"platform": "android", "serial": "emu-1"}},
                    output_dir=tmp_path)
    (platform, serial, io), = sdk.opened
    assert (platform, serial) == ("android", "emu-1")
    assert sdk.calls[0]["io"] is io
    io.close.assert_called_once()


def test_gui_agent_driver_inherits_mobile_udid():
    from drivers.gui_agent_driver import GuiAgentDriver
    drv = GuiAgentDriver(global_vars={"gui_agent": {"platform": "harmony"}, "Mobile": {"UDID": "SN1"}})
    assert drv.platform == "harmony" and drv.serial == "SN1"
