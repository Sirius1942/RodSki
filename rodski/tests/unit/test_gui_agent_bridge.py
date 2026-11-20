"""v11.13.0（REQ-018）：gui_agent_bridge —— 外发授权、globalvalue→policy、run_task 结论映射、轨迹保留。"""
import sys
import types

import pytest

from core import gui_agent_bridge as gb
from core.gui_agent_bridge import GuiAgentError


def _gv(**gui):
    return {"DefaultValue": {}, "gui_agent": gui}


def test_egress_requires_exactly_1(monkeypatch):
    for value in ("", "0", "true", "yes"):
        monkeypatch.setenv(gb.EGRESS_ENV, value)
        assert not gb.egress_allowed()
    monkeypatch.setenv(gb.EGRESS_ENV, "1")
    assert gb.egress_allowed()


def test_require_egress_raises_no_egress(monkeypatch):
    monkeypatch.delenv(gb.EGRESS_ENV, raising=False)
    with pytest.raises(GuiAgentError) as ei:
        gb.require_egress("x")
    assert ei.value.status == "error" and ei.value.cause == "no_egress"
    assert gb.EGRESS_ENV in str(ei.value)


@pytest.mark.parametrize("raw,expected", [("linux", "ubuntu"), ("Ubuntu", "ubuntu"), ("darwin", "macos"),
                                          ("win", "windows"), ("android", "android")])
def test_normalize_platform(raw, expected):
    assert gb.normalize_platform(raw) == expected


def test_unknown_platform_is_config_error():
    with pytest.raises(GuiAgentError) as ei:
        gb.normalize_platform("beos")
    assert ei.value.cause == "config"


def test_capability_os():
    assert gb.capability_os(_gv(platform="ubuntu")) == "linux"
    assert gb.capability_os(_gv(platform="android")) == "android"


def test_build_policy_full_mapping(tmp_path):
    policy = gb.build_policy(_gv(
        platform="linux",
        allowed_apps="editor=gedit --new-window;calc=gnome-calculator",
        allowed_hosts="a.example.com, b.example.com",
        allowed_keys="Enter,Tab",
        max_steps="20", max_seconds="120", max_model_calls="50", max_invalid_actions="3",
        require_launch_window="是",
        keep_trace="all", perception_backend="gui_agent", serial="",
    ), module_dir=tmp_path)
    assert policy == {
        "apps": {"editor": {"ubuntu": ["gedit", "--new-window"]}, "calc": {"ubuntu": ["gnome-calculator"]}},
        "network": {"url_hosts": ["a.example.com", "b.example.com"]},
        "keys": {"allowed": ["Enter", "Tab"]},
        "budget": {"steps_per_intent": 20, "seconds_per_intent": 120.0, "model_calls_per_run": 50,
                   "invalid_actions": 3},
        "window": {"require_launch": True},
    }


def test_build_policy_empty_is_none():
    assert gb.build_policy({}) is None
    assert gb.build_policy(_gv(platform="linux", keep_trace="failed")) is None


def test_build_policy_timeout_overrides_budget():
    policy = gb.build_policy(_gv(max_seconds="300"), timeout_s=30)
    assert policy["budget"]["seconds_per_intent"] == 30.0


def test_build_policy_unknown_var_rejected():
    with pytest.raises(GuiAgentError, match="max_stepz"):
        gb.build_policy(_gv(max_stepz="3"))


def test_build_policy_bad_number_rejected():
    with pytest.raises(GuiAgentError, match="max_steps"):
        gb.build_policy(_gv(max_steps="many"))


@pytest.mark.skipif(sys.version_info < (3, 11), reason="policy_file 读取需要 tomllib（Python >= 3.11）")
def test_build_policy_file_is_base(tmp_path):
    (tmp_path / "p.toml").write_text('[keys]\nallowed = ["Escape"]\n[budget]\nsteps_per_intent = 9\n',
                                     encoding="utf-8")
    policy = gb.build_policy(_gv(policy_file="p.toml", allowed_keys="Enter"), module_dir=tmp_path)
    assert policy == {"keys": {"allowed": ["Enter"]}, "budget": {"steps_per_intent": 9}}


def test_trace_mode_default_and_invalid():
    assert gb.trace_mode({}) == "failed"
    assert gb.trace_mode(_gv(keep_trace="ALL")) == "all"
    with pytest.raises(GuiAgentError):
        gb.trace_mode(_gv(keep_trace="sometimes"))


def test_resolve_perception_backend_order():
    assert gb.resolve_perception_backend({}) is None
    assert gb.resolve_perception_backend({"gui_agent": {"perception_backend": "gui_agent"}}) == "gui_agent"
    assert gb.resolve_perception_backend({"DefaultValue": {"perception_backend": "omniparser"},
                                          "gui_agent": {"perception_backend": "gui_agent"}}) == "omniparser"
    assert gb.resolve_perception_backend({"perception_backend": "x",
                                          "DefaultValue": {"perception_backend": "omniparser"}}) == "x"


def _fake_sdk(monkeypatch, outcome=None, exc=None):
    sdk = types.ModuleType("gui_agent_sdk")
    sdk.calls = []

    def run_task(text, **kw):
        sdk.calls.append((text, kw))
        if exc:
            raise exc
        return outcome

    sdk.run_task = run_task
    monkeypatch.setitem(sys.modules, "gui_agent_sdk", sdk)
    monkeypatch.setenv(gb.EGRESS_ENV, "1")
    return sdk


def test_run_gui_task_passed(monkeypatch, tmp_path):
    sdk = _fake_sdk(monkeypatch, {"status": "passed", "reason": "ok", "trace_dir": str(tmp_path)})
    info = gb.run_gui_task("做事", global_vars=_gv(platform="android", serial="emu-1"), output_dir=tmp_path,
                           run_id="r1")
    assert info["status"] == "passed"
    text, kw = sdk.calls[0]
    assert text == "做事" and kw["platform"] == "android" and kw["run_id"] == "r1" and kw["policy"] is None


@pytest.mark.parametrize("status,cause,exp_status,exp_cause", [
    ("failed", "not_achieved", "failed", "not_achieved"),
    ("error", "inconclusive", "error", "inconclusive"),
    ("error", None, "error", "execution_error"),
    ("weird", None, "error", "execution_error"),
])
def test_run_gui_task_mapping(monkeypatch, tmp_path, status, cause, exp_status, exp_cause):
    _fake_sdk(monkeypatch, types.SimpleNamespace(status=status, cause=cause, reason="r", report=None,
                                                 trace_dir=None))
    with pytest.raises(GuiAgentError) as ei:
        gb.run_gui_task("做事", global_vars={}, output_dir=tmp_path)
    assert ei.value.status == exp_status and ei.value.cause == exp_cause
    assert ei.value.trace == tmp_path


def test_run_gui_task_sdk_exception_wrapped(monkeypatch, tmp_path):
    _fake_sdk(monkeypatch, exc=ValueError("boom"))
    with pytest.raises(GuiAgentError) as ei:
        gb.run_gui_task("做事", global_vars={}, output_dir=tmp_path)
    assert ei.value.cause == "execution_error" and "boom" in str(ei.value)


def test_run_gui_task_no_egress_does_not_import_sdk(monkeypatch, tmp_path):
    sdk = _fake_sdk(monkeypatch, {"status": "passed"})
    monkeypatch.delenv(gb.EGRESS_ENV)
    with pytest.raises(GuiAgentError) as ei:
        gb.run_gui_task("做事", global_vars={}, output_dir=tmp_path)
    assert ei.value.cause == "no_egress" and sdk.calls == []


def test_finalize_trace(tmp_path):
    d = tmp_path / "t"
    d.mkdir()
    assert gb.finalize_trace(d, passed=False, mode="failed") == d
    assert gb.finalize_trace(d, passed=True, mode="all") == d
    assert gb.finalize_trace(d, passed=True, mode="failed") is None and not d.exists()
    d.mkdir()
    assert gb.finalize_trace(d, passed=False, mode="none") is None and not d.exists()


def test_find_gui_error_through_chain():
    inner = GuiAgentError("x", cause="no_egress")

    class Wrapper(Exception):
        def __init__(self, last_error):
            super().__init__("wrap")
            self.last_error = last_error

    assert gb.find_gui_error(Wrapper(inner)) is inner
    try:
        try:
            raise inner
        except GuiAgentError as e:
            raise RuntimeError("outer") from e
    except RuntimeError as outer:
        assert gb.find_gui_error(outer) is inner
    assert gb.find_gui_error(ValueError("x")) is None
