"""移动端 launch（v11.15.0，GitLab rodski#1）

- 驱动层：AppiumDriver.launch 按包名 / Activity（iOS bundleId）启动，支持 restart / clear_data，
  失败抛 DriverError，不再是空实现；HarmonyDriver.launch 同口径。
- 关键字层：android / ios / harmony / mobile 模型的 launch 从数据行读 app_package 等字段。
"""
import subprocess
from unittest.mock import MagicMock, Mock, patch

import pytest

from core.exceptions import DriverError, InvalidParameterError
from core.keyword_engine import KeywordEngine
from core.model_parser import MODEL_TYPE_UI


def _android(udid="SER123"):
    from drivers.appium_driver import AppiumDriver
    drv = AppiumDriver.__new__(AppiumDriver)
    drv.driver = Mock()
    drv.driver.capabilities = {"platformName": "Android"}
    drv.udid = udid
    return drv


def _ios():
    from drivers.appium_driver import AppiumDriver
    drv = AppiumDriver.__new__(AppiumDriver)
    drv.driver = Mock()
    drv.driver.capabilities = {"platformName": "iOS"}
    drv.udid = None
    return drv


def _ok_run(stdout="Starting: Intent", stderr="", returncode=0):
    return Mock(returncode=returncode, stdout=stdout, stderr=stderr)


class TestAppiumLaunchAndroid:
    def test_package_only_activates_app(self):
        drv = _android()
        assert drv.launch(app_package="com.android.settings") is True
        drv.driver.activate_app.assert_called_once_with("com.android.settings")
        drv.driver.terminate_app.assert_not_called()
        drv.driver.execute_script.assert_not_called()

    def test_activity_uses_am_start_with_serial(self):
        drv = _android()
        with patch.object(subprocess, "run", return_value=_ok_run()) as run:
            drv.launch(app_package="com.android.settings", app_activity=".Settings")
        assert run.call_args[0][0][1:] == ["-s", "SER123", "shell", "am", "start",
                                           "-n", "com.android.settings/.Settings"]

    def test_full_activity_name_is_kept(self):
        """完整类名原样传给 am start（旧实现截成 .最后一段，子包里的 Activity 会找不到）。"""
        drv = _android()
        with patch.object(subprocess, "run", return_value=_ok_run()) as run:
            drv.launch(app_package="com.ks.lion", app_activity="com.ks.lion.ui.SplashActivity")
        assert run.call_args[0][0][-1] == "com.ks.lion/com.ks.lion.ui.SplashActivity"

    def test_bare_activity_name_gets_dot(self):
        drv = _android()
        with patch.object(subprocess, "run", return_value=_ok_run()) as run:
            drv.launch(app_package="com.android.settings", app_activity="Settings")
        assert run.call_args[0][0][-1] == "com.android.settings/.Settings"

    def test_restart_terminates_then_starts(self):
        drv = _android()
        calls = []
        drv.driver.terminate_app.side_effect = lambda a: calls.append(("terminate", a))
        drv.driver.activate_app.side_effect = lambda a: calls.append(("activate", a))
        drv.launch(app_package="com.android.settings", restart=True)
        assert calls == [("terminate", "com.android.settings"), ("activate", "com.android.settings")]

    def test_restart_falls_back_to_force_stop(self):
        drv = _android()
        drv.driver.terminate_app.side_effect = RuntimeError("not supported")
        with patch.object(subprocess, "run", return_value=_ok_run(stdout="")) as run:
            drv.launch(app_package="com.android.settings", restart=True)
        assert run.call_args_list[0][0][0][1:] == ["-s", "SER123", "shell", "am", "force-stop",
                                                   "com.android.settings"]
        drv.driver.activate_app.assert_called_once()

    def test_clear_data_uses_mobile_clear_app(self):
        drv = _android()
        drv.launch(app_package="com.example.demo", clear_data=True, restart=True)
        drv.driver.execute_script.assert_called_once_with("mobile: clearApp", {"appId": "com.example.demo"})
        # 清数据本身就会结束应用，不再重复 terminate
        drv.driver.terminate_app.assert_not_called()
        drv.driver.activate_app.assert_called_once_with("com.example.demo")

    def test_clear_data_falls_back_to_pm_clear(self):
        drv = _android()
        drv.driver.execute_script.side_effect = RuntimeError("unknown command")
        with patch.object(subprocess, "run", return_value=_ok_run(stdout="Success")) as run:
            drv.launch(app_package="com.example.demo", clear_data=True)
        assert run.call_args[0][0][1:] == ["-s", "SER123", "shell", "pm", "clear", "com.example.demo"]

    def test_clear_data_failure_raises(self):
        drv = _android()
        drv.driver.execute_script.side_effect = RuntimeError("unknown command")
        with patch.object(subprocess, "run", return_value=_ok_run(stdout="Failed")):
            with pytest.raises(DriverError, match="清除应用数据失败"):
                drv.launch(app_package="com.example.demo", clear_data=True)
        drv.driver.activate_app.assert_not_called()

    def test_missing_package_raises(self):
        with pytest.raises(DriverError, match="app_package"):
            _android().launch()

    def test_start_failure_raises_not_silent(self):
        drv = _android()
        with patch.object(subprocess, "run", return_value=_ok_run(stderr="Error type 3")):
            with pytest.raises(DriverError, match="启动 App 失败.*Error type 3.*exported"):
                drv.launch(app_package="com.android.settings", app_activity=".Nope")


class TestAppiumLaunchIOS:
    def test_bundle_restart(self):
        drv = _ios()
        drv.launch(bundle_id="com.apple.Preferences", restart=True)
        drv.driver.terminate_app.assert_called_once_with("com.apple.Preferences")
        drv.driver.activate_app.assert_called_once_with("com.apple.Preferences")

    def test_clear_data_not_supported(self):
        drv = _ios()
        with pytest.raises(DriverError, match="iOS 不支持"):
            drv.launch(bundle_id="com.apple.Preferences", clear_data=True)
        drv.driver.activate_app.assert_not_called()

    def test_missing_bundle_raises(self):
        with pytest.raises(DriverError, match="bundle_id"):
            _ios().launch(app_package="com.android.settings")


class TestHarmonyLaunch:
    def _drv(self):
        from drivers.harmony_driver import HarmonyDriver
        drv = HarmonyDriver.__new__(HarmonyDriver)
        drv.d = Mock()
        drv.d.has_app.return_value = True
        drv.serial = "H1"
        return drv

    def test_restart(self):
        drv = self._drv()
        drv.launch(bundle_name="com.example.app", restart=True)
        drv.d.stop_app.assert_called_once_with("com.example.app")
        drv.d.start_app.assert_called_once_with("com.example.app", None)

    def test_clear_data(self):
        drv = self._drv()
        drv.launch(bundle_name="com.example.app", ability_name="EntryAbility", clear_data=True)
        drv.d.clear_app.assert_called_once_with("com.example.app")
        drv.d.start_app.assert_called_once_with("com.example.app", "EntryAbility")

    def test_missing_bundle(self):
        with pytest.raises(DriverError, match="bundle_name"):
            self._drv().launch()


class TestLaunchKeywordMobile:
    def _engine(self, driver_type, row, platform="android"):
        engine = KeywordEngine(driver=MagicMock())
        mp = MagicMock()
        mp.get_model_type.return_value = MODEL_TYPE_UI
        mp.get_model_driver_type.return_value = driver_type
        engine.model_parser = mp
        engine.data_manager = MagicMock()
        engine.data_manager.get_data.return_value = row
        mobile = MagicMock()
        mobile.launch.return_value = True
        engine._get_driver_for_type = MagicMock(return_value=mobile)
        engine._global_vars = {"Mobile": {"Platform": platform}}
        return engine, mobile

    def test_android_row(self):
        engine, mobile = self._engine("android", {
            "app_package": "com.android.settings", "app_activity": ".Settings",
            "restart": "true", "clear_data": "否"})
        assert engine.execute("launch", {"model": "SettingsApp", "data": "A001"}) is True
        mobile.launch.assert_called_once_with(app_package="com.android.settings", app_activity=".Settings",
                                              restart=True, clear_data=False)

    def test_android_optional_fields_omitted(self):
        engine, mobile = self._engine("android", {"app_package": "com.android.settings"})
        engine.execute("launch", {"model": "SettingsApp", "data": "A001"})
        mobile.launch.assert_called_once_with(app_package="com.android.settings", app_activity=None,
                                              restart=False, clear_data=False)

    def test_blank_activity(self):
        engine, mobile = self._engine("android", {"app_package": "p", "app_activity": "BLANK",
                                                  "restart": "NONE", "clear_data": ""})
        engine.execute("launch", {"model": "M", "data": "A001"})
        assert mobile.launch.call_args.kwargs["app_activity"] is None

    def test_mobile_resolves_platform_ios(self):
        engine, mobile = self._engine("mobile", {
            "app_package": "com.x", "bundle_id": "com.apple.Preferences", "restart": "1"}, platform="ios")
        engine.execute("launch", {"model": "M", "data": "A001"})
        mobile.launch.assert_called_once_with(bundle_id="com.apple.Preferences", restart=True, clear_data=False)

    def test_harmony_fields(self):
        engine, mobile = self._engine("harmony", {"bundle_name": "com.h.app", "ability_name": "EntryAbility"})
        engine.execute("launch", {"model": "M", "data": "A001"})
        mobile.launch.assert_called_once_with(bundle_name="com.h.app", ability_name="EntryAbility",
                                              restart=False, clear_data=False)

    def test_missing_package_reports_field(self):
        engine, _ = self._engine("android", {"app_activity": ".Main"})
        with pytest.raises(InvalidParameterError, match="app_package"):
            engine.execute("launch", {"model": "M", "data": "A001"})

    def test_missing_row(self):
        engine, _ = self._engine("android", {})
        with pytest.raises(InvalidParameterError, match="找不到 DataID"):
            engine.execute("launch", {"model": "M", "data": "A404"})

    def test_bad_flag(self):
        engine, _ = self._engine("android", {"app_package": "p", "restart": "maybe"})
        with pytest.raises(InvalidParameterError, match="restart"):
            engine.execute("launch", {"model": "M", "data": "A001"})
