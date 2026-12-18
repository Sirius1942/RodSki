"""rodski run / dry-run / plan / 目录路径：business_call 引用的业务模型浏览器判定（v11.16.0 修复）。

回归背景：`rodski run <用例>` 用的 `rodski_cli.run._needs_browser` 只扫 `test_step`，不看
`business_call` 引用的业务模型；只有 `ski_run._needs_browser` 处理了业务模型。纯业务调用
（用例里没有直接的浏览器 test_step）被判“接口 / 浏览器: 未启用”，driver 为 None，执行
`navigate` 等步骤时报 `'NoneType' object has no attribute 'navigate'`。用 `rodski run @计划`
时若 case 目录里恰好有其他浏览器步骤的用例会被掩盖（扫描整目录），纯业务模块则同样失败。

两处判定收敛到 `core/browser_need.py`，与原有 driver_type 跳过规则一致：
interface / database / 移动端（android/ios/harmony/mobile）/ 桌面端（windows/macos/other）/ gui_agent；
无 model 的 navigate 到 app://android|ios|harmony 不启用浏览器；桌面端仅 launch/type/verify/get/get_text/clear 跳过；
其他浏览器动作才需要浏览器。
"""
from pathlib import Path

import pytest

try:
    from rodski.rodski_cli.run import _needs_browser as run_needs_browser
    from rodski.ski_run import _needs_browser as ski_needs_browser
except ImportError:  # pragma: no cover
    from rodski_cli.run import _needs_browser as run_needs_browser  # type: ignore
    from ski_run import _needs_browser as ski_needs_browser  # type: ignore


def _module(tmp_path: Path, case_xml: str, model_xml: str = "<models />", business_xml: str = "") -> Path:
    module = tmp_path / "module"
    (module / "case").mkdir(parents=True)
    (module / "model").mkdir()
    (module / "data").mkdir()
    (module / "case" / "case.xml").write_text(case_xml, encoding="utf-8")
    (module / "model" / "model.xml").write_text(model_xml, encoding="utf-8")
    (module / "data" / "globalvalue.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><globalvalue>'
        '<group name="Site"><var name="URL" value="https://example.com/app"/>'
        '<var name="AppUri" value="app://android/com.example/.Main"/></group></globalvalue>',
        encoding="utf-8")
    if business_xml:
        (module / "business").mkdir()
        (module / "business" / "business.xml").write_text(business_xml, encoding="utf-8")
    return module


def _biz(model_id: str, steps: str, flow: str = "F1") -> str:
    return f"""<business_models version="0.1"><business_model id="{model_id}" name="M" version="1">
<nodes><node id="s"><steps>{steps}</steps></node><node id="e"/></nodes>
<edges><edge from="s" to="e"/></edges><flows><flow id="{flow}" type="basic" path="s&gt;e"/></flows>
</business_model></business_models>"""


UI_MODEL = """<models>
  <model name="LoginPage" type="ui">
    <element name="user" type="web"><location type="id">user</location></element>
  </model>
  <model name="AccountAPI" type="interface">
    <element name="code" type="field"><location type="field">code</location></element>
  </model>
  <model name="UserTable" type="database">
    <element name="name" type="database"><location type="field">name</location></element>
  </model>
  <model name="AppLogin" type="ui" driver_type="android"/>
  <model name="IosHome" type="ui" driver_type="ios"/>
  <model name="HarmonyHome" type="ui" driver_type="harmony"/>
  <model name="AnyMobile" type="ui" driver_type="mobile"/>
  <model name="WinCalc" type="ui" driver_type="windows"/>
  <model name="MacApp" type="ui" driver_type="macos"/>
  <model name="GuiAgentModel" type="ui" driver_type="gui_agent"/>
</models>"""


CASE_ONLY_BUSINESS = '<cases><case execute="是" id="C1" title="t"><test_case><business_call ref="checkout" flow="F1" input="I1" expect="E1"/></test_case></case></cases>'


def _path(mod: Path) -> Path:
    return mod / "case" / "case.xml"


def _assert_both(mod: Path, expected: bool):
    case = _path(mod)
    model = mod / "model" / "model.xml"
    assert run_needs_browser(case, model) is expected
    assert ski_needs_browser(case) is expected
    # 目录路径与计划路径同样走同一判定（case 目录）
    assert run_needs_browser(mod / "case", model) is expected
    assert ski_needs_browser(mod / "case") is expected


# ---------------------------------------------------------------- 核心：业务模型浏览器步骤
def test_business_only_case_with_browser_step_needs_browser(tmp_path):
    mod = _module(tmp_path, CASE_ONLY_BUSINESS, UI_MODEL, _biz("checkout", '<test_step action="navigate" model="" data="GlobalValue.Site.URL"/>'))
    _assert_both(mod, True)


def test_business_only_case_with_ui_type_step_needs_browser(tmp_path):
    mod = _module(tmp_path, CASE_ONLY_BUSINESS, UI_MODEL, _biz("checkout", '<test_step action="type" model="LoginPage" data="${Business.InputDataID}"/>'))
    _assert_both(mod, True)


def test_business_only_interface_and_database_steps_do_not_need_browser(tmp_path):
    mod = _module(tmp_path, CASE_ONLY_BUSINESS, UI_MODEL, _biz(
        "checkout",
        '<test_step action="send" model="AccountAPI" data="${Business.InputDataID}"/>'
        '<test_step action="assert" model="AccountAPI" data="E1"/>'
        '<test_step action="verify" model="AccountAPI" data="E1"/>'
        '<test_step action="DB" model="UserTable" data="D1"/>'
        '<test_step action="verify" model="UserTable" data="V1"/>'))
    _assert_both(mod, False)


@pytest.mark.parametrize("model,action", [
    ("AppLogin", "type"), ("AppLogin", "verify"), ("AppLogin", "navigate"),
    ("IosHome", "type"), ("HarmonyHome", "type"), ("AnyMobile", "type"),
    ("WinCalc", "type"), ("WinCalc", "verify"), ("WinCalc", "launch"),
    ("MacApp", "get_text"), ("MacApp", "clear"), ("MacApp", "launch"),
    ("GuiAgentModel", "type"), ("GuiAgentModel", "verify"),
])
def test_business_model_driver_type_skip_rules(tmp_path, model, action):
    mod = _module(tmp_path, CASE_ONLY_BUSINESS, UI_MODEL,
                  _biz("checkout", f'<test_step action="{action}" model="{model}" data="D1"/>'))
    _assert_both(mod, False)


def test_business_navigate_to_mobile_app_uri_does_not_need_browser(tmp_path):
    mod = _module(tmp_path, CASE_ONLY_BUSINESS, UI_MODEL, _biz(
        "checkout", '<test_step action="navigate" model="" data="GlobalValue.Site.AppUri"/>'))
    _assert_both(mod, False)


def test_business_desktop_other_browser_action_needs_browser(tmp_path):
    # 桌面端 driver_type 只跳过 launch/type/verify/get/get_text/clear；screenshot 等仍按需启用浏览器（与普通步骤一致）
    mod = _module(tmp_path, CASE_ONLY_BUSINESS, UI_MODEL, _biz(
        "checkout", '<test_step action="screenshot" model="WinCalc" data=""/>'))
    _assert_both(mod, True)


def test_business_model_send_only_is_generated_by_previous_demo_shape(tmp_path):
    # 业务模型只做接口调用（真实 demo 形态）：不启用浏览器
    mod = _module(tmp_path, CASE_ONLY_BUSINESS, UI_MODEL, _biz(
        "checkout", '<test_step action="send" model="AccountAPI" data="${Business.InputDataID}"/>'
                    '<test_step action="run" model="" data="mark.py x"/>'))
    _assert_both(mod, False)


# ---------------------------------------------------------------- 嵌套
def test_business_call_inside_scenario_if_loop_is_found(tmp_path):
    case = """<cases><case execute="是" id="C1" title="t"><test_case>
      <scenario id="S1"><business_call ref="checkout" flow="F1" input="I1" expect="E1"/></scenario>
      <if condition="x"><then><business_call ref="checkout" flow="F1" input="I1" expect="E1"/></then></if>
      <loop var="i" range="1-2"><business_call ref="checkout" flow="F1" input="I1" expect="E1"/></loop>
    </test_case></case></cases>"""
    mod = _module(tmp_path, case, UI_MODEL, _biz("checkout", '<test_step action="navigate" model="" data="GlobalValue.Site.URL"/>'))
    _assert_both(mod, True)


def test_business_call_in_pre_and_post_process(tmp_path):
    for phase in ("pre_process", "post_process", "test_case"):
        module = _module(tmp_path / phase,
                         f'<cases><case execute="是" id="C1" title="t"><{phase}>'
                         f'<business_call ref="checkout" flow="F1" input="I1" expect="E1"/>'
                         f'</{phase}></case></cases>',
                         UI_MODEL, _biz("checkout", '<test_step action="navigate" model="" data="GlobalValue.Site.URL"/>'))
        _assert_both(module, True)


# ---------------------------------------------------------------- 兼容与边界
def test_missing_or_invalid_business_ref_does_not_raise(tmp_path):
    mod = _module(tmp_path, CASE_ONLY_BUSINESS, UI_MODEL, "")
    _assert_both(mod, False)
    mod2 = _module(tmp_path / "bad", CASE_ONLY_BUSINESS, UI_MODEL, "<business_models>")
    _assert_both(mod2, False)


def test_business_call_ref_matches_id_in_shared_business_file(tmp_path):
    biz = """<business_models version="0.1">
      <business_model id="other" name="O" version="1"><nodes><node id="s"><steps>
        <test_step action="send" model="AccountAPI" data="I1"/>
      </steps></node></nodes><edges><edge from="s" to="s"/></edges><flows><flow id="F1" type="basic" path="s"/></flows></business_model>
      <business_model id="checkout" name="C" version="1"><nodes><node id="s"><steps>
        <test_step action="navigate" model="" data="GlobalValue.Site.URL"/>
      </steps></node></nodes><edges><edge from="s" to="e"/></edges><flows><flow id="F1" type="basic" path="s&gt;e"/></flows></business_model>
    </business_models>"""
    mod = _module(tmp_path, CASE_ONLY_BUSINESS, UI_MODEL, biz)
    _assert_both(mod, True)


def test_plan_referencing_business_only_case_needs_browser(tmp_path):
    mod = _module(tmp_path, CASE_ONLY_BUSINESS, UI_MODEL, _biz("checkout", '<test_step action="navigate" model="" data="GlobalValue.Site.URL"/>'))
    (mod / "plan").mkdir()
    (mod / "plan" / "p.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><test_plan id="p" kind="suite"><case file="case.xml" id="C1"/></test_plan>',
        encoding="utf-8")
    # 计划执行与单文件/目录路径同一判定
    assert run_needs_browser(mod / "case", mod / "model" / "model.xml") is True
    assert run_needs_browser(_path(mod), mod / "model" / "model.xml") is True


def test_directory_path_with_mixed_cases_needs_browser(tmp_path):
    mod = _module(tmp_path, CASE_ONLY_BUSINESS, UI_MODEL, _biz("checkout", '<test_step action="send" model="AccountAPI" data="I1"/>'))
    (mod / "case" / "ui.xml").write_text(
        '<cases><case execute="是" id="U1" title="u"><test_case><test_step action="type" model="LoginPage" data="L1"/></test_case></case></cases>',
        encoding="utf-8")
    # 单文件是纯业务（接口）不启用；目录里还有其他 UI 用例 → 目录路径启用（与原有 _needs_browser 一致）
    assert run_needs_browser(_path(mod), mod / "model" / "model.xml") is False
    assert run_needs_browser(mod / "case", mod / "model" / "model.xml") is True


def test_ordinary_test_step_rules_unchanged(tmp_path):
    """普通 test_step 保持原有 driver_type 跳过规则（不是所有 _BROWSER_ACTIONS 都无条件返回 True）。"""
    mod = _module(tmp_path, '<cases><case execute="是" id="C1" title="t"><test_case>'
                             '<test_step action="navigate" model="AccountAPI" data="/api/x"/>'
                             '</test_case></case></cases>', UI_MODEL)
    _assert_both(mod, False)  # interface 模型跳过
    mod2 = _module(tmp_path / "ui", '<cases><case execute="是" id="C1" title="t"><test_case>'
                                     '<test_step action="verify" model="LoginPage" data="V1"/>'
                                     '</test_case></case></cases>', UI_MODEL)
    _assert_both(mod2, True)


def test_neither_entry_raises_on_bad_xml(tmp_path):
    mod = _module(tmp_path, "<cases><case>", UI_MODEL, _biz("checkout", '<test_step action="navigate" model="" data="https://x"/>'))
    _assert_both(mod, False)


# ---------------------------------------------------------------- handle 入口（dry-run 打印浏览器判定）
def _run_handle(module, argv, capsys, monkeypatch):
    import argparse
    try:
        from rodski.rodski_cli import run as run_cli
    except ImportError:  # pragma: no cover
        from rodski_cli import run as run_cli  # type: ignore
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command")
    run_cli.setup_parser(sub)
    args = parser.parse_args(["run", *argv])
    if argv and argv[0].startswith("@"):
        monkeypatch.chdir(module)
    rc = run_cli.handle(args)
    return rc, capsys.readouterr().out


def test_run_handle_dry_run_single_case_business_only_enables_browser(tmp_path, capsys, monkeypatch):
    mod = _module(tmp_path, CASE_ONLY_BUSINESS, UI_MODEL,
                  _biz("checkout", '<test_step action="navigate" model="" data="GlobalValue.Site.URL"/>'))
    rc, out = _run_handle(mod, [str(_path(mod)), "--dry-run"], capsys, monkeypatch)
    assert rc == 0, out
    assert "浏览器: chromium" in out
    assert "接口 / 浏览器: 未启用" not in out


def test_run_handle_dry_run_single_case_business_interface_only_disables_browser(tmp_path, capsys, monkeypatch):
    mod = _module(tmp_path, CASE_ONLY_BUSINESS, UI_MODEL,
                  _biz("checkout", '<test_step action="send" model="AccountAPI" data="${Business.InputDataID}"/>'))
    rc, out = _run_handle(mod, [str(_path(mod)), "--dry-run"], capsys, monkeypatch)
    assert rc == 0, out
    assert "接口 / 浏览器: 未启用" in out


def test_run_handle_dry_run_plan_path_business_only_enables_browser(tmp_path, capsys, monkeypatch):
    mod = _module(tmp_path, CASE_ONLY_BUSINESS, UI_MODEL,
                  _biz("checkout", '<test_step action="navigate" model="" data="GlobalValue.Site.URL"/>'))
    (mod / "plan").mkdir()
    (mod / "plan" / "p.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><test_plan id="p" kind="suite"><case file="case.xml" id="C1"/></test_plan>',
        encoding="utf-8")
    rc, out = _run_handle(mod, ["@p", "--dry-run"], capsys, monkeypatch)
    assert rc == 0, out
    assert "浏览器: chromium" in out


def test_run_handle_dry_run_directory_path_business_only_enables_browser(tmp_path, capsys, monkeypatch):
    mod = _module(tmp_path, CASE_ONLY_BUSINESS, UI_MODEL,
                  _biz("checkout", '<test_step action="navigate" model="" data="GlobalValue.Site.URL"/>'))
    rc, out = _run_handle(mod, [str(mod / "case"), "--dry-run"], capsys, monkeypatch)
    assert rc == 0, out
    assert "浏览器: chromium" in out
