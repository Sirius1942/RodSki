"""v11.13.0（REQ-018）：执行器 gui_step / 用例描述 / --by-description / ERROR 与 judged_by。

gui-agent SDK 用假模块替换（sys.modules['gui_agent_sdk']），不访问网络、不需要 Python 3.11。
"""
import sys
import types
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import Mock

import pytest

from core.config_manager import ConfigManager
from core.ski_executor import SKIExecutor
from drivers.base_driver import BaseDriver

EGRESS = "GUI_AGENT_ALLOW_SCREENSHOT_EGRESS"


class _Outcome:
    def __init__(self, status, cause=None, reason="", trace_dir=None):
        self.status = status
        self.cause = cause
        self.reason = reason
        self.trace_dir = trace_dir
        self.report = {"summary": reason}


@pytest.fixture
def fake_sdk(monkeypatch):
    """假 gui_agent_sdk：按任务文本中的关键词返回 passed / failed / error，并写一个轨迹文件。"""
    sdk = types.ModuleType("gui_agent_sdk")
    sdk.calls = []

    def run_task(task_text, *, platform, policy=None, output_dir=None, run_id=None, **kw):
        sdk.calls.append({"text": task_text, "platform": platform, "policy": policy,
                          "output_dir": output_dir, "run_id": run_id})
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        (Path(output_dir) / "trace.jsonl").write_text("{}\n", encoding="utf-8")
        if "FAILME" in task_text:
            return _Outcome("failed", cause="not_achieved", reason="没看到首页", trace_dir=output_dir)
        if "ERRME" in task_text:
            return _Outcome("error", cause="inconclusive", reason="看不清", trace_dir=output_dir)
        return _Outcome("passed", reason="ok", trace_dir=output_dir)

    sdk.run_task = run_task
    monkeypatch.setitem(sys.modules, "gui_agent_sdk", sdk)
    monkeypatch.setenv(EGRESS, "1")
    return sdk


def _module(tmp_path: Path, cases_xml: str, gui_vars: dict = None) -> Path:
    module_dir = tmp_path / "mod"
    for sub in ("case", "model", "data", "result"):
        (module_dir / sub).mkdir(parents=True)
    (module_dir / "model" / "model.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<models>\n'
        '  <model name="m"><element name="input"><location type="id">u</location></element></model>\n'
        '</models>', encoding="utf-8")
    gui = ""
    if gui_vars:
        gui = '  <group name="gui_agent">\n' + "".join(
            f'    <var name="{k}" value="{v}"/>\n' for k, v in gui_vars.items()) + "  </group>\n"
    (module_dir / "data" / "globalvalue.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<globalvalue>\n'
        '  <group name="DefaultValue">\n    <var name="WaitTime" value="0"/>\n  </group>\n'
        f'{gui}</globalvalue>', encoding="utf-8")
    (module_dir / "case" / "c.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<cases>\n' + cases_xml + "\n</cases>\n", encoding="utf-8")
    return module_dir


def _run(tmp_path, cases_xml, gui_vars=None, by_description=False):
    module_dir = _module(tmp_path, cases_xml, gui_vars)
    cfg = ConfigManager(str(tmp_path / "no_such_config.json"))
    cfg.config["recording"] = {"enabled": False}
    driver = Mock(spec=BaseDriver)
    driver.screenshot = Mock(return_value=True)
    driver.close = Mock(return_value=True)
    ex = SKIExecutor(str(module_dir / "case" / "c.xml"), driver, cfg)
    ex.auto_screenshot = False
    ex.by_description = by_description
    results = ex.execute_all_cases()
    root = ET.parse(ex.result_writer.current_run_dir / "result.xml").getroot()
    return ex, {r["case_id"]: r for r in results}, root


def _result_elem(root, case_id):
    for elem in root.iter("result"):
        if elem.get("case_id") == case_id:
            return elem
    raise AssertionError(case_id)


DESC_ONLY = """
<case execute="是" id="D1" title="纯描述">
  <description>打开登录页，登录后看到首页。</description>
  <test_case/>
</case>"""


def test_description_only_case_passes_and_marks_ai(tmp_path, fake_sdk):
    ex, results, root = _run(tmp_path, DESC_ONLY)
    assert results["D1"]["status"] == "PASS"
    assert results["D1"]["judged_by"] == "ai"
    assert fake_sdk.calls[0]["text"] == "打开登录页，登录后看到首页。"
    elem = _result_elem(root, "D1")
    assert elem.get("judged_by") == "ai"
    step = elem.find("steps/step")
    assert step.get("action") == "gui_step" and step.get("judged_by") == "ai" and step.get("status") == "PASS"
    # 默认只保留失败步骤的轨迹：通过时删除
    assert not (ex.result_writer.current_run_dir / "case" / "c" / "gui_agent" / "D1-description").exists()
    assert elem.get("agent_trace") is None


def test_description_failed_is_fail_with_trace(tmp_path, fake_sdk):
    ex, results, root = _run(tmp_path, DESC_ONLY.replace("看到首页", "FAILME"))
    r = results["D1"]
    assert r["status"] == "FAIL" and r["judged_by"] == "ai" and r["ai_cause"] == "not_achieved"
    assert r["agent_trace"] == "case/c/gui_agent/D1-description"
    assert (ex.result_writer.current_run_dir / r["agent_trace"] / "trace.jsonl").is_file()
    elem = _result_elem(root, "D1")
    assert elem.get("status") == "FAIL" and elem.get("agent_trace") == r["agent_trace"]
    assert elem.find("steps/step").get("status") == "FAIL"


def test_description_error_is_error_even_with_expect_fail(tmp_path, fake_sdk):
    xml = DESC_ONLY.replace("看到首页", "ERRME").replace('title="纯描述"', 'title="纯描述" expect_fail="是"')
    _, results, root = _run(tmp_path, xml)
    r = results["D1"]
    assert r["status"] == "ERROR" and r["ai_cause"] == "inconclusive" and r["judged_by"] == "ai"
    elem = _result_elem(root, "D1")
    assert elem.get("status") == "ERROR" and elem.find("steps/step").get("status") == "ERROR"


def test_no_egress_is_error_without_calling_sdk(tmp_path, fake_sdk, monkeypatch):
    monkeypatch.delenv(EGRESS, raising=False)
    _, results, root = _run(tmp_path, DESC_ONLY)
    r = results["D1"]
    assert r["status"] == "ERROR" and r["ai_cause"] == "no_egress"
    assert fake_sdk.calls == []
    assert _result_elem(root, "D1").get("ai_cause") == "no_egress"


def test_sdk_not_installed_is_error_config(tmp_path, monkeypatch):
    monkeypatch.setenv(EGRESS, "1")
    monkeypatch.setitem(sys.modules, "gui_agent_sdk", None)  # import 失败
    _, results, _ = _run(tmp_path, DESC_ONLY)
    assert results["D1"]["status"] == "ERROR" and results["D1"]["ai_cause"] == "config"
    assert "rodski[gui-agent]" in results["D1"]["error"]


MIXED = """
<case execute="是" id="M1" title="混合">
  <test_case>
    <test_step action="set" model="" data="who=admin"/>
    <gui_step title="登录" timeout="90">用 ${who} 登录</gui_step>
    <test_step action="wait" model="" data="0"/>
  </test_case>
</case>"""


def test_mixed_gui_step(tmp_path, fake_sdk):
    _, results, root = _run(tmp_path, MIXED, gui_vars={"platform": "linux", "allowed_keys": "Enter,Tab"})
    assert results["M1"]["status"] == "PASS" and results["M1"]["judged_by"] == "ai"
    call = fake_sdk.calls[0]
    assert call["text"] == "用 admin 登录"
    assert call["platform"] == "ubuntu"
    assert call["policy"] == {"keys": {"allowed": ["Enter", "Tab"]}, "budget": {"seconds_per_intent": 90.0}}
    assert call["run_id"] == "M1-test-1"
    steps = _result_elem(root, "M1").findall("steps/step")
    gui = [s for s in steps if s.get("action") == "gui_step"]
    assert len(gui) == 1 and gui[0].get("judged_by") == "ai" and gui[0].get("model") == "登录"
    assert all(s.get("judged_by") is None for s in steps if s.get("action") != "gui_step")


def test_rule_failure_after_gui_step_is_judged_by_rule(tmp_path, fake_sdk):
    xml = MIXED.replace('<test_step action="wait" model="" data="0"/>',
                        '<test_step action="assert" model="" data="1 == 2"/>')
    _, results, _ = _run(tmp_path, xml)
    assert results["M1"]["status"] in ("FAIL", "ERROR")
    assert results["M1"]["judged_by"] == "rule"
    assert "ai_cause" not in results["M1"]


def test_gui_step_failed_stops_case(tmp_path, fake_sdk):
    xml = MIXED.replace("用 ${who} 登录", "FAILME")
    _, results, root = _run(tmp_path, xml)
    assert results["M1"]["status"] == "FAIL" and results["M1"]["judged_by"] == "ai"
    actions = [s.get("action") for s in _result_elem(root, "M1").findall("steps/step")]
    assert actions[-1] == "gui_step" and "wait" not in actions


def test_case_without_gui_has_no_ai_attrs(tmp_path, fake_sdk):
    xml = """
<case execute="是" id="R1" title="旧">
  <test_case><test_step action="wait" model="" data="0"/></test_case>
</case>"""
    _, results, root = _run(tmp_path, xml)
    assert "judged_by" not in results["R1"]
    assert _result_elem(root, "R1").get("judged_by") is None
    assert fake_sdk.calls == []


BOTH = """
<case execute="是" id="B1" title="有步骤有描述">
  <description>按描述执行</description>
  <test_case><test_step action="wait" model="" data="0"/></test_case>
</case>
<case execute="是" id="B2" title="只有步骤">
  <test_case><test_step action="wait" model="" data="0"/></test_case>
</case>"""


def test_steps_win_without_by_description(tmp_path, fake_sdk):
    _, results, _ = _run(tmp_path, BOTH)
    assert fake_sdk.calls == []
    assert "judged_by" not in results["B1"]


def test_by_description_forces_description(tmp_path, fake_sdk):
    _, results, _ = _run(tmp_path, BOTH, by_description=True)
    assert [c["text"] for c in fake_sdk.calls] == ["按描述执行"]
    assert results["B1"]["judged_by"] == "ai" and results["B1"]["status"] == "PASS"
    assert results["B2"]["status"] == "PASS" and "judged_by" not in results["B2"]


def test_keep_trace_all_keeps_passed_trace(tmp_path, fake_sdk):
    ex, results, root = _run(tmp_path, DESC_ONLY, gui_vars={"keep_trace": "all"})
    assert results["D1"]["status"] == "PASS"
    step = _result_elem(root, "D1").find("steps/step")
    assert step.get("agent_trace") == "case/c/gui_agent/D1-description"
    assert (ex.result_writer.current_run_dir / step.get("agent_trace")).is_dir()


def test_invalid_gui_group_rejected_before_driver(tmp_path, fake_sdk):
    from core.gui_agent_bridge import GuiAgentError

    module_dir = _module(tmp_path, DESC_ONLY, gui_vars={"platform": "beos"})
    cfg = ConfigManager(str(tmp_path / "no_such_config.json"))
    with pytest.raises(GuiAgentError, match="beos"):
        SKIExecutor(str(module_dir / "case" / "c.xml"), Mock(spec=BaseDriver), cfg)


def test_json_formatter_error_counts_as_failure():
    from core.json_formatter import JSONFormatter

    out = JSONFormatter.format_success([{"case_id": "a", "status": "PASS"}, {"case_id": "b", "status": "ERROR"}], 1.0)
    assert out["exit_code"] == 1 and out["summary"]["errors"] == 1
    assert JSONFormatter.format_success([{"case_id": "a", "status": "PASS"}], 1.0)["exit_code"] == 0


def test_cli_has_by_description_flag():
    import argparse

    from rodski_cli import run as run_cli

    parser = argparse.ArgumentParser()
    run_cli.setup_parser(parser.add_subparsers())
    assert parser.parse_args(["run", "x", "--by-description"]).by_description is True
    assert parser.parse_args(["run", "x"]).by_description is False
