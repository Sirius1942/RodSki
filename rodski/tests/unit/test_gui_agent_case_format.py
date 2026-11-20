"""v11.13.0（REQ-018）：case.xsd 的 <description> 元素与 <gui_step> 步骤元素。"""
from pathlib import Path

import pytest

from rodski.core.case_parser import CaseParser
from rodski.core.exceptions import CaseParseError
from rodski.core.xml_schema_validator import RodskiXmlValidator


def _write(tmp_path: Path, body: str) -> Path:
    case_dir = tmp_path / "mod" / "case"
    case_dir.mkdir(parents=True)
    path = case_dir / "c.xml"
    path.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<cases>\n' + body + "\n</cases>\n", encoding="utf-8")
    return path


def test_description_only_case_parses(tmp_path):
    path = _write(tmp_path, """
<case execute="是" id="d1" title="纯描述">
  <metadata created_by="x"/>
  <description format="markdown">打开登录页，输入账号后登录，看到首页。</description>
  <test_case/>
</case>""")
    cases = CaseParser(str(path)).parse_cases()
    assert cases[0]["description_doc"] == {"format": "markdown", "text": "打开登录页，输入账号后登录，看到首页。"}
    assert cases[0]["test_case"] == []


def test_description_format_defaults_to_markdown(tmp_path):
    path = _write(tmp_path, """
<case execute="是" id="d1" title="纯描述">
  <description>做点什么</description>
  <test_case></test_case>
</case>""")
    assert CaseParser(str(path)).parse_cases()[0]["description_doc"]["format"] == "markdown"


def test_case_without_steps_and_description_rejected(tmp_path):
    path = _write(tmp_path, """
<case execute="是" id="e1" title="空">
  <test_case/>
</case>""")
    with pytest.raises(CaseParseError, match="description"):
        CaseParser(str(path)).parse_cases()


def test_blank_description_counts_as_missing(tmp_path):
    path = _write(tmp_path, """
<case execute="否" id="e1" title="空">
  <description>   </description>
  <test_case/>
</case>""")
    with pytest.raises(CaseParseError):
        CaseParser(str(path)).parse_cases()


def test_description_must_follow_metadata_and_precede_pre_process(tmp_path):
    path = _write(tmp_path, """
<case execute="是" id="d1" title="错位">
  <pre_process><test_step action="wait" data="1"/></pre_process>
  <description>x</description>
  <test_case><test_step action="wait" data="1"/></test_case>
</case>""")
    with pytest.raises(Exception):
        RodskiXmlValidator.validate_file(path, RodskiXmlValidator.KIND_CASE)


def test_case_without_description_unchanged(tmp_path):
    path = _write(tmp_path, """
<case execute="是" id="c1" title="旧用例" description="属性形式的说明">
  <test_case><test_step action="wait" data="1"/></test_case>
</case>""")
    case = CaseParser(str(path)).parse_cases()[0]
    assert case["description_doc"] is None
    assert case["description"] == "属性形式的说明"


def test_gui_step_in_every_container(tmp_path):
    path = _write(tmp_path, """
<case execute="是" id="g1" title="混合">
  <pre_process><gui_step>打开应用</gui_step></pre_process>
  <test_case>
    <test_step action="wait" data="1"/>
    <gui_step title="登录" timeout="90">输入账号密码并登录</gui_step>
    <if condition="1 == 1">
      <gui_step>if 分支</gui_step>
      <if condition="2 == 2"><gui_step>嵌套 if</gui_step><else><gui_step>嵌套 else</gui_step></else></if>
    </if>
    <elif condition="1 == 2"><gui_step>elif 分支</gui_step></elif>
    <else><gui_step>else 分支</gui_step></else>
    <loop range="1..2"><gui_step>循环体</gui_step></loop>
    <scenario id="s1"><gui_step>场景内</gui_step></scenario>
  </test_case>
  <post_process><gui_step>关闭应用</gui_step></post_process>
</case>""")
    case = CaseParser(str(path)).parse_cases()[0]
    assert case["pre_process"] == [{"type": "gui_step", "title": "", "text": "打开应用"}]
    tc = case["test_case"]
    assert tc[1] == {"type": "gui_step", "title": "登录", "text": "输入账号密码并登录", "timeout": "90"}
    if_block = tc[2]
    assert if_block["steps"][0]["text"] == "if 分支"
    assert if_block["steps"][1]["steps"][0]["text"] == "嵌套 if"
    assert if_block["steps"][1]["else_steps"][0]["text"] == "嵌套 else"
    assert if_block["elif_chain"][0]["steps"][0]["text"] == "elif 分支"
    assert if_block["else_steps"][0]["text"] == "else 分支"
    assert tc[3]["steps"][0]["text"] == "循环体"
    assert tc[4]["steps"][0]["text"] == "场景内"
    assert case["post_process"][0]["text"] == "关闭应用"


@pytest.mark.parametrize("bad", ['<gui_step timeout="0">x</gui_step>', "<gui_step>  </gui_step>",
                                 '<gui_step action="type">x</gui_step>'])
def test_gui_step_invalid_rejected_by_xsd(tmp_path, bad):
    path = _write(tmp_path, f"""
<case execute="是" id="g1" title="坏">
  <test_case>{bad}</test_case>
</case>""")
    with pytest.raises(Exception):
        CaseParser(str(path)).parse_cases()


def test_gui_step_is_not_a_keyword():
    """17 个关键字不变：ActionType 不含 gui_step。"""
    import xml.etree.ElementTree as ET

    from rodski.core.keyword_engine import KeywordEngine

    xsd = Path(__file__).resolve().parents[2] / "schemas" / "case.xsd"
    ns = {"xs": "http://www.w3.org/2001/XMLSchema"}
    root = ET.parse(xsd).getroot()
    action_type = root.find("xs:simpleType[@name='ActionType']", ns)
    values = [e.get("value") for e in action_type.iter("{http://www.w3.org/2001/XMLSchema}enumeration")]
    assert "gui_step" not in values
    assert len(values) == 18
    assert "gui_step" not in KeywordEngine.SUPPORTED
    assert len(KeywordEngine.SUPPORTED) == 17
