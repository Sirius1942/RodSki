"""报错可读性（v11.15.0，GitLab rodski#2 / #3）

#2 xsd 报错首行给 文件:行号、元素路径、非法值，再给中文原因，原英文 Reason 与 schema 片段不丢。
#3 数据 / 模型不一致报错带模型名（表名）、DataID、列名和修复建议，并一次列出全部问题。
"""
from unittest.mock import MagicMock

import pytest

from core.data_schema_validator import DataSchemaValidator
from core.exceptions import DataParseError, InvalidParameterError, XmlSchemaValidationError
from core.keyword_engine import KeywordEngine
from core.model_parser import MODEL_TYPE_UI
from core.xml_schema_validator import RodskiXmlValidator, _translate_reason


CASE_BAD_ACTION = """<?xml version="1.0" encoding="UTF-8"?>
<cases>
  <case execute="是" id="c001" title="t">
    <test_case>
      <test_step action="klick" model="Login" data="L001"/>
    </test_case>
  </case>
</cases>
"""

MODEL_NO_LOCATION = """<?xml version="1.0" encoding="UTF-8"?>
<models>
  <model name="Login">
    <element name="username"/>
  </model>
</models>
"""


class TestXsdMessages:
    def test_case_bad_action_first_line(self, tmp_path):
        f = tmp_path / "c.xml"
        f.write_text(CASE_BAD_ACTION, encoding="utf-8")
        with pytest.raises(XmlSchemaValidationError) as ei:
            RodskiXmlValidator.validate_file(f, "case")
        e = ei.value
        first = e.details["problems"][0]
        assert first["line"] == 5
        assert first["value"] == "action='klick'"
        assert "test_step" in first["path"]
        line = e.details["validation_errors"][0].splitlines()[0]
        assert line.startswith(f"{f.resolve()}:5 ")
        assert "非法值 action='klick'" in line and "可选值" in line
        assert "Reason: attribute action='klick'" in e.details["validation_errors"][0]
        # 逐条错误只在 message 中出现一次（不再由 details 重复打印）
        assert str(e).count("非法值 action='klick'") == 1

    def test_model_missing_location_hint(self, tmp_path):
        f = tmp_path / "model.xml"
        f.write_text(MODEL_NO_LOCATION, encoding="utf-8")
        with pytest.raises(XmlSchemaValidationError) as ei:
            RodskiXmlValidator.validate_file(f, "model")
        p = ei.value.details["problems"][0]
        assert p["line"] == 4
        assert 'name="username"' in p["element"]
        assert "缺少子元素 <location>" in p["reason"]
        assert "定位器" in p["hint"]

    def test_unknown_reason_kept_verbatim(self):
        assert _translate_reason("something new") == ("", "something new")


class TestDataSchemaMessages:
    def test_all_problems_listed_with_hint(self):
        tables = {
            "Login": {"L001": {"username": "a"}, "L002": {"username": "b", "password": "x", "otp": "1"}},
            "Ghost": {"G001": {"a": "1"}},
        }
        schemas = {"Login": ["username", "password"]}
        with pytest.raises(DataParseError) as ei:
            DataSchemaValidator.check_sqlite_schema(tables, schemas)
        msg = ei.value.message
        assert "3 处" in msg
        assert "Login.L001: missing=['password']" in msg
        assert "Login.L002: extra=['otp']" in msg
        assert "对应模型 Login" in msg and "修复建议" in msg and "BLANK" in msg
        assert "Ghost" in msg and "缺少 schema" in msg
        kinds = [p["kind"] for p in ei.value.details["problems"]]
        assert kinds == ["row_fields", "row_fields", "missing_schema"]
        assert str(ei.value).count("Login.L001") == 1


class TestTypeMissingFields:
    def test_lists_model_table_and_all_missing(self):
        mp = MagicMock()
        mp.get_model.return_value = {
            "username": {"locator_type": "id", "locator_value": "u", "locations": []},
            "password": {"locator_type": "id", "locator_value": "p", "locations": []},
            "captcha": {"locator_type": "id", "locator_value": "c", "locations": []},
        }
        mp.get_model_type.return_value = MODEL_TYPE_UI
        dm = MagicMock()
        dm.get_data.return_value = {"username": "admin"}
        engine = KeywordEngine(MagicMock(), model_parser=mp, data_manager=dm)
        with pytest.raises(InvalidParameterError) as ei:
            engine.execute("type", {"model": "LoginPage", "data": "L001"})
        text = str(ei.value)
        assert "模型 LoginPage" in text and "数据表 LoginPage" in text
        assert "password, captcha" in text
        assert "修复建议" in text and "BLANK" in text
