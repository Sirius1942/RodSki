"""v11.13.1 手机用例取证修复：截图 / 录像跟随当前活跃驱动、失败步骤入 steps、显式截图入结果目录。

全部使用 Mock 驱动，不连真机：
- 纯手机用例不对 Web 驱动（未启动浏览器的 Playwright）截图 / 录像；
- 录像关闭时手机步骤截图照常；
- 第二个用例开始时在已缓存的手机驱动上启动录像；
- 停止录像失败不登记不存在的文件；timeLimit 下发（默认 1800，上限 1800）；
- AppiumDriver.close 先停录像再 quit；
- 非断言异常的失败步骤记入 steps（fail + 错误 + 失败截图），用例 screenshot_path 指向它；
- 显式 screenshot 关键字写入用例结果目录，登记在 step@screenshot 并进 result.xml。
"""
from pathlib import Path
from unittest.mock import Mock
import sys
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))

from rodski.core.config_manager import ConfigManager  # noqa: E402
from rodski.core.keyword_engine import KeywordEngine  # noqa: E402
from rodski.core.ski_executor import SKIExecutor  # noqa: E402
from rodski.core.exceptions import ElementNotFoundError  # noqa: E402


def _build_module(tmp_path: Path) -> Path:
    module_dir = tmp_path / "mod"
    for sub in ("case", "model", "data", "result"):
        (module_dir / sub).mkdir(parents=True)
    (module_dir / "model" / "model.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<models>\n'
        '  <model name="Home" type="ui" driver_type="android">\n'
        '    <element name="btn"><location type="id">btn</location></element>\n'
        '  </model>\n</models>\n', encoding="utf-8")
    (module_dir / "data" / "globalvalue.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<globalvalue>\n'
        '  <group name="DefaultValue"><var name="WaitTime" value="0"/></group>\n'
        '</globalvalue>', encoding="utf-8")
    (module_dir / "case" / "c.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<cases>\n'
        '  <case execute="是" id="TC" title="t"><test_case>'
        '<test_step action="wait" model="" data="0"/></test_case></case>\n</cases>',
        encoding="utf-8")
    return module_dir


def _write_png(path) -> bool:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(b"\x89PNG\r\n")
    return True


def _idle_web_driver() -> Mock:
    """未启动浏览器的 PlaywrightDriver（懒加载）。"""
    web = Mock()
    web.recording_backend = "playwright"
    web.browser = None
    web.page = None
    web._is_closed = False
    web.screenshot = Mock(side_effect=_write_png)
    web.start_case_recording = Mock(side_effect=lambda output_dir, case_id, target_path, video_size=None: target_path)
    web.stop_case_recording = Mock(side_effect=lambda case_id, target_path: target_path)
    web.set_monitor_step = None
    web.collect_monitor_errors = None
    return web


def _appium_driver(stop_ok: bool = True) -> Mock:
    drv = Mock()
    drv.recording_backend = "appium"
    drv._is_closed = False
    drv.start_app = Mock(return_value=True)
    drv.screenshot = Mock(side_effect=_write_png)
    drv.start_case_recording = Mock(side_effect=lambda output_dir, case_id, target_path, video_size=None: target_path)
    if stop_ok:
        def _stop(case_id, target_path):
            return target_path if _write_png(target_path) else None
        drv.stop_case_recording = Mock(side_effect=_stop)
    else:
        drv.stop_case_recording = Mock(return_value=None)
    drv.set_monitor_step = None
    drv.collect_monitor_errors = None
    return drv


def _config(tmp_path: Path, recording: bool) -> ConfigManager:
    config = ConfigManager(str(tmp_path / f"cfg_{recording}.json"))
    config.config["recording"] = dict(config.config.get("recording") or {})
    config.config["recording"].update({"enabled": recording, "mode": "auto"})
    return config


def _executor(tmp_path, web, appium, recording=False) -> SKIExecutor:
    module_dir = _build_module(tmp_path)
    ex = SKIExecutor(str(module_dir / "case" / "c.xml"), web, _config(tmp_path, recording),
                     module_dir=str(module_dir))
    ex.keyword_engine._driver_factory = lambda driver_type, **kw: appium
    ex.result_writer._init_run_dir()
    return ex


def _case(case_id, steps):
    return {"case_id": case_id, "title": case_id, "component_type": "界面",
            "pre_process": [], "test_case": steps, "post_process": []}


NAV_APP = {"action": "navigate", "model": "", "data": "app://android/com.demo/.Main"}


# ── KeywordEngine.active_driver ──────────────────────────────────────────

class TestActiveDriver:
    def _engine(self, web):
        eng = object.__new__(KeywordEngine)
        eng.driver = web
        eng._desktop_drivers = {}
        eng._evidence_driver_type = None
        return eng

    def test_mobile_type_returns_cached_mobile_driver(self):
        web, mob = _idle_web_driver(), _appium_driver()
        eng = self._engine(web)
        eng._desktop_drivers["android"] = mob
        eng._evidence_driver_type = "android"
        assert eng.active_driver() is mob

    def test_web_type_returns_web(self):
        web, mob = _idle_web_driver(), _appium_driver()
        eng = self._engine(web)
        eng._desktop_drivers["android"] = mob
        eng._evidence_driver_type = "web"
        assert eng.active_driver() is web

    def test_no_ui_step_prefers_cached_mobile_over_idle_web(self):
        web, mob = _idle_web_driver(), _appium_driver()
        eng = self._engine(web)
        eng._desktop_drivers["android"] = mob
        assert eng.active_driver() is mob

    def test_no_ui_step_uses_web_with_page(self):
        web, mob = _idle_web_driver(), _appium_driver()
        web.page = object()
        eng = self._engine(web)
        eng._desktop_drivers["android"] = mob
        assert eng.active_driver() is web


# ── 纯手机用例：截图 / 录像都在 Appium 驱动上 ─────────────────────────────

class TestPureMobileCase:
    @pytest.mark.parametrize("web_factory", [_idle_web_driver, lambda: None])
    def test_step_screenshots_without_recording(self, tmp_path, web_factory):
        web, mob = web_factory(), _appium_driver()
        ex = _executor(tmp_path, web, mob, recording=False)
        result = ex.execute_case(_case("TC_M1", [NAV_APP, {"action": "wait", "model": "", "data": "0"}]))
        assert result["status"] == "PASS"
        # 步骤截图在 Appium 驱动上取，且登记在步骤上
        assert mob.screenshot.call_count >= 1
        steps = result["steps"]
        assert steps[0]["action"] == "navigate" and steps[0].get("screenshot")
        assert (ex.result_writer.current_run_dir / steps[0]["screenshot"]).is_file()
        if web is not None:
            web.screenshot.assert_not_called()
            web.start_case_recording.assert_not_called()

    def test_recording_on_mobile_driver_not_playwright(self, tmp_path):
        web, mob = _idle_web_driver(), _appium_driver()
        ex = _executor(tmp_path, web, mob, recording=True)
        result = ex.execute_case(_case("TC_M2", [NAV_APP]))
        assert result["status"] == "PASS"
        web.start_case_recording.assert_not_called()
        web.screenshot.assert_not_called()
        mob.start_case_recording.assert_called_once()
        mob.stop_case_recording.assert_called_once()
        assert result["recording_path"]
        assert result["recordings"][0]["backend"] == "appium"
        # timeLimit 通过驱动属性下发（默认 1800）
        assert mob.recording_time_limit == 1800

    def test_second_case_starts_recording_on_cached_driver(self, tmp_path):
        web, mob = _idle_web_driver(), _appium_driver()
        ex = _executor(tmp_path, web, mob, recording=True)
        r1 = ex.execute_case(_case("TC_A", [NAV_APP]))
        # 第二个用例不再 navigate App：驱动已缓存、不会再触发创建回调
        r2 = ex.execute_case(_case("TC_B", [{"action": "click", "model": "Home", "data": "btn"}]))
        assert r1["recording_path"] and r2["recording_path"]
        assert r1["recording_path"] != r2["recording_path"]
        assert mob.start_case_recording.call_count == 2
        assert mob.stop_case_recording.call_count == 2
        web.start_case_recording.assert_not_called()

    def test_stop_failure_registers_no_file(self, tmp_path):
        web, mob = _idle_web_driver(), _appium_driver(stop_ok=False)
        ex = _executor(tmp_path, web, mob, recording=True)
        result = ex.execute_case(_case("TC_STOPFAIL", [NAV_APP]))
        mob.start_case_recording.assert_called_once()
        assert result["recording_path"] == ""
        assert result["recordings"] == []

    def test_configured_time_limit_passed_to_driver(self, tmp_path):
        web, mob = _idle_web_driver(), _appium_driver()
        ex = _executor(tmp_path, web, mob, recording=True)
        ex.config.config["recording"]["appium_time_limit"] = 900
        ex.execute_case(_case("TC_TL", [NAV_APP]))
        assert mob.recording_time_limit == 900


# ── 失败步骤 ─────────────────────────────────────────────────────────────

class TestFailedStep:
    def test_non_assertion_failure_recorded_with_screenshot(self, tmp_path):
        web, mob = _idle_web_driver(), _appium_driver()
        mob.click = Mock(side_effect=ElementNotFoundError("元素未找到: id=btn"))
        ex = _executor(tmp_path, web, mob, recording=False)
        ex.auto_screenshot = True
        result = ex.execute_case(_case("TC_F", [NAV_APP, {"action": "click", "model": "Home", "data": "btn"}]))
        assert result["status"] in ("FAIL", "ERROR")
        steps = result["steps"]
        assert len(steps) == 2
        failed = steps[1]
        assert failed["status"] == "fail" and failed["action"] == "click"
        assert failed["error"]
        assert failed.get("screenshot") and "_failure" in failed["screenshot"]
        assert (ex.result_writer.current_run_dir / failed["screenshot"]).is_file()
        # 用例级 screenshot_path 指向失败步骤的截图（不另截、不对 Web 驱动截）
        assert result["screenshot_path"] == failed["screenshot"]
        web.screenshot.assert_not_called()

    def test_failed_step_in_result_xml(self, tmp_path):
        web, mob = _idle_web_driver(), _appium_driver()
        mob.click = Mock(side_effect=ElementNotFoundError("元素未找到: id=btn"))
        ex = _executor(tmp_path, web, mob, recording=False)
        ex.auto_screenshot = True
        result = ex.execute_case(_case("TC_FX", [NAV_APP, {"action": "click", "model": "Home", "data": "btn"}]))
        ex.result_writer.write_results([result])
        xml_files = list(ex.result_writer.current_run_dir.rglob("result*.xml"))
        assert xml_files
        root = ET.parse(xml_files[0]).getroot()
        case_el = root.find(".//*[@case_id='TC_FX']")
        assert case_el is not None
        assert case_el.get("screenshot_path") == result["screenshot_path"]
        step_els = case_el.findall(".//step")
        assert step_els[-1].get("status") == "FAIL" and step_els[-1].get("error_message")
        assert step_els[-1].get("screenshot") == result["screenshot_path"]


# ── 显式 screenshot 关键字 ───────────────────────────────────────────────

class TestExplicitScreenshot:
    def test_written_to_result_dir_and_registered(self, tmp_path):
        web, mob = _idle_web_driver(), _appium_driver()
        ex = _executor(tmp_path, web, mob, recording=False)
        result = ex.execute_case(_case("TC_S", [NAV_APP, {"action": "screenshot", "model": "", "data": "home.png"}]))
        assert result["status"] == "PASS"
        shot_step = result["steps"][1]
        assert shot_step["action"] == "screenshot"
        assert shot_step["screenshot"].endswith("screenshots/home.png")
        assert (ex.result_writer.current_run_dir / shot_step["screenshot"]).is_file()
        # 截的是手机，不是空白浏览器；且不在模块目录下乱写文件
        web.screenshot.assert_not_called()
        assert not (Path(ex.module_dir) / "home.png").exists()
        ex.result_writer.write_results([result])
        xml_file = next(ex.result_writer.current_run_dir.rglob("result*.xml"))
        steps = ET.parse(xml_file).getroot().findall(".//*[@case_id='TC_S']//step")
        assert steps[1].get("screenshot") == shot_step["screenshot"]

    def test_path_escape_falls_back_to_filename(self, tmp_path):
        eng = object.__new__(KeywordEngine)
        eng.evidence_dir = tmp_path / "res" / "screenshots"
        out = Path(eng._screenshot_output_path("../../evil.png"))
        assert out == eng.evidence_dir / "evil.png"
        default = Path(eng._screenshot_output_path(""))
        assert default.parent == eng.evidence_dir and default.name.startswith("screenshot_")


# ── AppiumDriver：timeLimit / close 顺序 / stop 失败 ─────────────────────

class TestAppiumDriverRecording:
    def _driver(self, tmp_path):
        from rodski.drivers.appium_driver import AppiumDriver
        drv = object.__new__(AppiumDriver)
        drv.driver = Mock()
        drv._recording_active = False
        drv._recording_target_path = None
        drv._recording_saved_path = None
        drv.recording_time_limit = AppiumDriver.DEFAULT_RECORDING_TIME_LIMIT
        drv._is_closed = False
        return drv

    def test_start_passes_time_limit_default_and_capped(self, tmp_path):
        drv = self._driver(tmp_path)
        drv.start_case_recording(str(tmp_path), "C1", str(tmp_path / "a.mp4"))
        opts = drv.driver.start_recording_screen.call_args.kwargs
        assert opts.get("timeLimit") == 1800
        drv._recording_active = False
        drv.recording_time_limit = 99999
        drv.start_case_recording(str(tmp_path), "C1", str(tmp_path / "b.mp4"))
        assert drv.driver.start_recording_screen.call_args.kwargs.get("timeLimit") == 1800
        drv._recording_active = False
        drv.recording_time_limit = "bad"
        drv.start_case_recording(str(tmp_path), "C1", str(tmp_path / "c.mp4"))
        assert drv.driver.start_recording_screen.call_args.kwargs.get("timeLimit") == 1800

    def test_stop_failure_returns_none(self, tmp_path):
        drv = self._driver(tmp_path)
        drv.start_case_recording(str(tmp_path), "C1", str(tmp_path / "a.mp4"))
        drv.driver.stop_recording_screen.side_effect = RuntimeError("session gone")
        assert drv.stop_case_recording("C1", str(tmp_path / "a.mp4")) is None
        assert not (tmp_path / "a.mp4").exists()

    def test_close_stops_recording_before_quit(self, tmp_path):
        import base64
        drv = self._driver(tmp_path)
        order = []
        drv.driver.stop_recording_screen.side_effect = lambda: order.append("stop") or base64.b64encode(b"mp4").decode()
        drv.driver.quit.side_effect = lambda: order.append("quit")
        target = tmp_path / "a.mp4"
        drv.start_case_recording(str(tmp_path), "C1", str(target))
        drv.close()
        assert order[:2] == ["stop", "quit"]
        assert target.is_file()
        # close 已停录并落盘：之后执行器 finalize 拿到的是已保存文件
        assert drv.stop_case_recording("C1", str(target)) == str(target)


# ── Appium 录屏分辨率回退（真机：荣耀 NTH-AN00 原生 1080x2340 编码器失败）─────────

class TestAppiumVideoSizeFallback:
    def _driver(self, platform="Android", screen="1080x2340", probe_data=""):
        from rodski.drivers.appium_driver import AppiumDriver
        drv = object.__new__(AppiumDriver)
        drv.driver = Mock()
        drv.driver.capabilities = {"platformName": platform, "deviceScreenSize": screen}
        drv.driver.get_window_size = Mock(return_value={"width": 1080, "height": 2336})
        # 第一次 stop 是探测，之后是正式录像
        drv.driver.stop_recording_screen = Mock(side_effect=[probe_data, "bXA0"])
        drv._recording_active = False
        drv._recording_target_path = None
        drv._recording_saved_path = None
        drv._recording_size_decision = None
        drv.recording_time_limit = 1800
        drv.recording_video_size = "auto"
        drv.RECORDING_PROBE_SECONDS = 0
        return drv

    def _start_kwargs(self, drv):
        return [c.kwargs for c in drv.driver.start_recording_screen.call_args_list]

    def test_probe_no_data_falls_back_to_720(self, tmp_path):
        drv = self._driver(probe_data="")
        assert drv.start_case_recording(str(tmp_path), "C1", str(tmp_path / "a.mp4"))
        calls = self._start_kwargs(drv)
        assert len(calls) == 2  # 探测一次 + 正式一次
        assert "videoSize" not in calls[0]
        assert calls[1]["videoSize"] == "720x1560" and calls[1]["timeLimit"] == 1800
        assert drv.stop_case_recording("C1") == str(tmp_path / "a.mp4")
        assert (tmp_path / "a.mp4").is_file()

    def test_probe_cached_per_driver(self, tmp_path):
        drv = self._driver(probe_data="")
        drv.driver.stop_recording_screen = Mock(side_effect=["", "bXA0", "bXA0"])
        drv.start_case_recording(str(tmp_path), "C1", str(tmp_path / "a.mp4"))
        drv.stop_case_recording("C1")
        drv.start_case_recording(str(tmp_path), "C2", str(tmp_path / "b.mp4"))
        calls = self._start_kwargs(drv)
        assert len(calls) == 3  # 第二个用例不再探测
        assert calls[2]["videoSize"] == "720x1560"

    def test_probe_with_data_keeps_native(self, tmp_path):
        drv = self._driver(probe_data="bXA0")
        drv.start_case_recording(str(tmp_path), "C1", str(tmp_path / "a.mp4"))
        calls = self._start_kwargs(drv)
        assert len(calls) == 2 and "videoSize" not in calls[1]
        assert drv._recording_size_decision == ""

    def test_probe_error_falls_back_using_window_size(self, tmp_path):
        drv = self._driver(screen="")
        drv.driver.stop_recording_screen = Mock(side_effect=[RuntimeError("encoder"), None, "bXA0"])
        drv.start_case_recording(str(tmp_path), "C1", str(tmp_path / "a.mp4"))
        # deviceScreenSize 缺失 → 用 window size 1080x2336 → 720x1557.3 → 偶数 1556
        assert self._start_kwargs(drv)[-1]["videoSize"] == "720x1556"

    def test_explicit_config_skips_probe(self, tmp_path):
        drv = self._driver()
        drv.recording_video_size = "720x1280"
        drv.driver.stop_recording_screen = Mock(return_value="bXA0")
        drv.start_case_recording(str(tmp_path), "C1", str(tmp_path / "a.mp4"))
        calls = self._start_kwargs(drv)
        assert len(calls) == 1 and calls[0]["videoSize"] == "720x1280"

    def test_native_config_skips_probe(self, tmp_path):
        drv = self._driver()
        drv.recording_video_size = "native"
        drv.start_case_recording(str(tmp_path), "C1", str(tmp_path / "a.mp4"))
        calls = self._start_kwargs(drv)
        assert len(calls) == 1 and "videoSize" not in calls[0]

    def test_ios_not_probed(self, tmp_path):
        drv = self._driver(platform="iOS", screen="1170x2532")
        drv.start_case_recording(str(tmp_path), "C1", str(tmp_path / "a.mp4"))
        calls = self._start_kwargs(drv)
        assert len(calls) == 1 and "videoSize" not in calls[0]

    def test_small_screen_no_fallback_and_landscape(self):
        drv = self._driver(screen="720x1280")
        assert drv._fallback_video_size() is None
        drv.driver.capabilities["deviceScreenSize"] = "2340x1080"
        assert drv._fallback_video_size() == "1560x720"

    def test_executor_passes_configured_video_size(self, tmp_path):
        web, mob = _idle_web_driver(), _appium_driver()
        ex = _executor(tmp_path, web, mob, recording=True)
        ex.execute_case(_case("TC_VS0", [NAV_APP]))
        assert mob.recording_video_size == "auto"
        ex.config.config["recording"]["appium_video_size"] = "720x1560"
        ex.execute_case(_case("TC_VS1", [NAV_APP]))
        assert mob.recording_video_size == "720x1560"


# ── v11.14.0 鸿蒙驱动适配 v11.13.1 取证机制（Mock，真机未验）─────────────────

NAV_HARMONY = {"action": "navigate", "model": "", "data": "app://harmony/com.huawei.hmos.settings"}


def _harmony_driver() -> Mock:
    """HarmonyDriver 形态：可截图、声明不支持驱动级录屏（无 start_case_recording）。"""
    drv = Mock(spec=["screenshot", "start_app", "close", "recording_backend",
                     "recording_unsupported", "_is_closed", "serial"])
    drv.recording_backend = None
    drv.recording_unsupported = True
    drv._is_closed = False
    drv.serial = "HM-TEST-0001"
    drv.start_app = Mock(return_value=True)
    drv.screenshot = Mock(side_effect=_write_png)
    return drv


class TestHarmonyEvidence:
    def test_scan_recognizes_navigate_app_harmony(self, tmp_path):
        ex = _executor(tmp_path, _idle_web_driver(), _harmony_driver())
        assert ex._case_nonweb_driver_types(_case("TC_H0", [NAV_HARMONY])) == ["harmony"]

    def test_active_driver_returns_cached_harmony(self):
        web, hm = _idle_web_driver(), _harmony_driver()
        eng = object.__new__(KeywordEngine)
        eng.driver = web
        eng._desktop_drivers = {"harmony": hm}
        eng._evidence_driver_type = "harmony"
        assert eng.active_driver() is hm

    @pytest.mark.parametrize("recording", [False, True])
    def test_step_screenshots_on_harmony_no_recording(self, tmp_path, recording):
        web, hm = _idle_web_driver(), _harmony_driver()
        ex = _executor(tmp_path, web, hm, recording=recording)
        result = ex.execute_case(_case("TC_H1", [NAV_HARMONY, {"action": "wait", "model": "", "data": "0"}]))
        assert result["status"] == "PASS"
        hm.start_app.assert_called_once()
        # 步骤截图在鸿蒙驱动上取并登记；不对空白浏览器截图 / 录像
        assert hm.screenshot.call_count >= 1
        step0 = result["steps"][0]
        assert step0["action"] == "navigate" and step0.get("screenshot")
        assert (ex.result_writer.current_run_dir / step0["screenshot"]).is_file()
        web.screenshot.assert_not_called()
        web.start_case_recording.assert_not_called()
        # 鸿蒙不录像，auto 下也不退回 screen 录本机桌面
        assert result["recording_path"] == ""
        assert getattr(ex, "_screen_recorder", None) is None
        assert ex._active_recording_backend is None

    def test_explicit_screenshot_written_to_result_dir(self, tmp_path):
        web, hm = _idle_web_driver(), _harmony_driver()
        ex = _executor(tmp_path, web, hm, recording=False)
        result = ex.execute_case(_case("TC_H2", [NAV_HARMONY,
                                                  {"action": "screenshot", "model": "", "data": "hm.png"}]))
        assert result["status"] == "PASS"
        shot = result["steps"][1].get("screenshot")
        assert shot and shot.endswith("hm.png")
        assert (ex.result_writer.current_run_dir / shot).is_file()
        web.screenshot.assert_not_called()
