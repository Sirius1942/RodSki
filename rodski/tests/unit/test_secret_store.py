"""SREQ-012 / SSPEC-012 C-1 ~ C-3（v11.15.0）：rodski 密文、密钥来源、使用时解密、输出脱敏、lint R-4、CLI。"""
import argparse
import io
import json
import logging
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

try:
    from rodski.core import secret_store as ss
    from rodski.data.data_resolver import DataResolver
    from rodski.core.result_writer import ResultWriter, write_execution_summary
    from rodski.core.keyword_engine import _mask_passwords
    from rodski.core.sqlite_schema import SQLITE_DDL
    from rodski.rodski_cli import case as case_cli
    from rodski.rodski_cli import secret as secret_cli
except ImportError:  # pragma: no cover
    from core import secret_store as ss
    from data.data_resolver import DataResolver
    from core.result_writer import ResultWriter, write_execution_summary
    from core.keyword_engine import _mask_passwords
    from core.sqlite_schema import SQLITE_DDL
    from rodski_cli import case as case_cli
    from rodski_cli import secret as secret_cli

PLAIN = "S3cret!Pw#2026"


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    """每个用例：无密钥环境、独立 HOME、清空敏感值登记表。"""
    monkeypatch.delenv(ss.ENV_KEY, raising=False)
    monkeypatch.delenv(ss.ENV_KEY_FILE, raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    ss.clear_sensitive()
    yield
    ss.clear_sensitive()


@pytest.fixture
def key(monkeypatch):
    k = Fernet.generate_key().decode()
    monkeypatch.setenv(ss.ENV_KEY, k)
    return k


def _is_secret_error(exc) -> bool:
    return type(exc).__name__ == "SecretDecryptError" and getattr(exc, "error_code", "") == "SKI103"


# ---------------------------------------------------------------- C-1 加解密
class TestEncryptDecrypt:
    def test_roundtrip_and_prefix(self, key):
        enc = ss.encrypt(PLAIN)
        assert enc.startswith("ENC:v1:") and PLAIN not in enc
        assert ss.decrypt(enc) == PLAIN

    def test_only_whole_value_prefix(self, key):
        enc = ss.encrypt(PLAIN)
        assert ss.is_encrypted(enc)
        assert not ss.is_encrypted("x" + enc)
        assert ss.reveal("abc " + enc) == "abc " + enc  # 中间出现不算密文

    def test_wrong_key_error_has_no_ciphertext(self, key, monkeypatch):
        enc = ss.encrypt(PLAIN)
        monkeypatch.setenv(ss.ENV_KEY, Fernet.generate_key().decode())
        with pytest.raises(Exception) as ei:
            ss.decrypt(enc, "GlobalValue.Account.Password")
        assert _is_secret_error(ei.value)
        msg = str(ei.value)
        assert "GlobalValue.Account.Password" in msg and "密钥不匹配" in msg
        assert enc[7:] not in msg and PLAIN not in msg

    def test_bad_key_format_not_echoed(self, monkeypatch):
        monkeypatch.setenv(ss.ENV_KEY, "not-a-valid-key-123")
        with pytest.raises(Exception) as ei:
            ss.encrypt(PLAIN)
        assert "第 1 把密钥格式不正确" in str(ei.value)
        assert "not-a-valid-key-123" not in str(ei.value)


# ---------------------------------------------------------------- C-2 密钥来源与轮换
class TestKeySources:
    def test_multifernet_rotation(self, monkeypatch):
        old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
        enc_old = ss.encrypt(PLAIN, keys=[old])
        monkeypatch.setenv(ss.ENV_KEY, f"{new}, {old}")
        assert ss.decrypt(enc_old) == PLAIN  # 旧密文仍可解
        enc_new = ss.encrypt(PLAIN)  # 第一把加密
        assert Fernet(new.encode()).decrypt(enc_new[7:].encode()).decode() == PLAIN
        with pytest.raises(Exception):
            Fernet(old.encode()).decrypt(enc_new[7:].encode())

    def test_env_beats_file_and_home(self, monkeypatch, tmp_path):
        env_k, file_k, home_k = (Fernet.generate_key().decode() for _ in range(3))
        f = tmp_path / "k.txt"
        f.write_text(file_k + "\n")
        monkeypatch.setenv(ss.ENV_KEY_FILE, str(f))
        ss.default_key_file().parent.mkdir(parents=True)
        ss.default_key_file().write_text(home_k)
        monkeypatch.setenv(ss.ENV_KEY, env_k)
        assert ss.load_keys()[0] == [env_k]
        monkeypatch.delenv(ss.ENV_KEY)
        assert ss.load_keys()[0] == [file_k]
        monkeypatch.delenv(ss.ENV_KEY_FILE)
        keys, source = ss.load_keys()
        assert keys == [home_k] and "secret.key" in source

    def test_key_file_multiple_lines(self, monkeypatch, tmp_path):
        k1, k2 = Fernet.generate_key().decode(), Fernet.generate_key().decode()
        f = tmp_path / "keys"
        f.write_text(f"{k1}\n{k2}\n")
        monkeypatch.setenv(ss.ENV_KEY_FILE, str(f))
        assert ss.decrypt(ss.encrypt(PLAIN, keys=[k2])) == PLAIN

    def test_missing_key_file_reports_path(self, monkeypatch, tmp_path):
        monkeypatch.setenv(ss.ENV_KEY_FILE, str(tmp_path / "nope.key"))
        with pytest.raises(Exception) as ei:
            ss.load_keys()
        assert "nope.key" in str(ei.value)

    def test_no_key_message_lists_sources(self):
        with pytest.raises(Exception) as ei:
            ss.decrypt("ENC:v1:abc", "GlobalValue.A.Password")
        msg = str(ei.value)
        assert _is_secret_error(ei.value)
        assert "未找到 rodski 密钥" in msg and ss.ENV_KEY in msg and "secret.key" in msg


# ---------------------------------------------------------------- C-3 使用时解密
class TestResolveAtUse:
    def _resolver(self, enc, data_manager=None):
        return DataResolver(global_vars={"Account": {"User": "qa", "Password": enc}},
                            data_manager=data_manager)

    def test_globalvalue_reference_decrypted(self, key):
        r = self._resolver(ss.encrypt(PLAIN))
        assert r.resolve("GlobalValue.Account.Password") == PLAIN
        assert r.resolve_with_return("GlobalValue.Account.Password") == PLAIN
        assert PLAIN in ss.sensitive_values()

    def test_direct_ciphertext_in_cell(self, key):
        r = self._resolver("x")
        assert r.resolve_with_return(ss.encrypt(PLAIN)) == PLAIN

    def test_cell_reference_to_other_table(self, key):
        class DM:
            def get_data(self, table, data_id):
                return {"pwd": ss.encrypt(PLAIN)}
        r = self._resolver("x", data_manager=DM())
        assert r.resolve_with_return("Login.L001.pwd") == PLAIN

    def test_missing_key_fails_only_on_use(self, key, monkeypatch):
        enc = ss.encrypt(PLAIN)
        monkeypatch.delenv(ss.ENV_KEY)
        r = self._resolver(enc)  # 加载阶段不解密、不报错
        assert r.resolve("GlobalValue.Account.User") == "qa"  # 其他值照常
        with pytest.raises(Exception) as ei:
            r.resolve("GlobalValue.Account.Password")
        assert _is_secret_error(ei.value)
        assert "GlobalValue.Account.Password" in str(ei.value) and enc not in str(ei.value)


# ---------------------------------------------------------------- 脱敏
class TestMasking:
    def test_mask_text_and_value(self, key):
        ss.decrypt(ss.encrypt(PLAIN))
        assert ss.mask_text(f"login {PLAIN} ok") == "login *** ok"
        assert ss.mask_value({"a": [PLAIN, 1], "b": (f"x{PLAIN}",)}) == {"a": ["***", 1], "b": ("x***",)}
        assert _mask_passwords({"data": PLAIN, "ref": "GlobalValue.A.Password"}) == {"data": "***", "ref": "***"}

    def test_short_values_not_registered(self):
        ss.register_sensitive("123")
        assert ss.mask_text("a123b") == "a123b"

    def test_log_records_masked(self, key, caplog):
        ss.decrypt(ss.encrypt(PLAIN))
        logger = logging.getLogger("rodski.test_secret")
        with caplog.at_level(logging.INFO, logger="rodski.test_secret"):
            logger.info("输入密码 %s 完成", PLAIN)
            logger.info(f"f-string {PLAIN}")
        text = "\n".join(r.getMessage() for r in caplog.records)
        assert PLAIN not in text and text.count("***") == 2

    def test_result_xml_and_summary_masked(self, key, tmp_path):
        ss.decrypt(ss.encrypt(PLAIN))
        writer = ResultWriter(str(tmp_path / "result"))
        writer.write_results([{
            "case_id": "TC001", "title": "登录", "status": "FAIL", "execution_time": 1.0,
            "error": f"期望 {PLAIN} & <x>",
            "steps": [{"keyword": "type", "status": "FAIL", "error": f"值 {PLAIN}", "data": PLAIN}],
        }])
        result_xml = next((tmp_path / "result").glob("rodski_*/result.xml"))
        raw = result_xml.read_text(encoding="utf-8")
        assert PLAIN not in raw and "***" in raw
        ET.parse(result_xml)  # 仍是合法 XML
        write_execution_summary(tmp_path / "s", "TC001", [{"data": PLAIN}], {"pw": PLAIN})
        summary = (tmp_path / "s" / "execution_summary.json").read_text(encoding="utf-8")
        assert PLAIN not in summary and json.loads(summary)["context_snapshot"]["named"]["pw"] == "***"

    def test_html_escaped_variant_masked(self, key):
        plain = 'a<b>&"c'
        ss.decrypt(ss.encrypt(plain))
        assert ss.mask_text("x a&lt;b&gt;&amp;&quot;c y") == "x *** y"


# ---------------------------------------------------------------- lint R-4
def _lint_module(tmp_path: Path, gv_vars: dict, rows: dict) -> Path:
    mod = tmp_path / "mod"
    for d in ("case", "model", "data"):
        (mod / d).mkdir(parents=True)
    (mod / "case" / "c.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<cases><case execute="是" id="TC001" title="t">'
        '<test_case><test_step action="wait" model="" data="0"/></test_case></case></cases>', encoding="utf-8")
    (mod / "model" / "model.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<models><model name="Login" type="ui">'
        '<element name="user" type="web"><location type="id">u</location></element></model></models>',
        encoding="utf-8")
    gv = "".join(f'<var name="{k}" value="{v}"/>' for k, v in gv_vars.items())
    (mod / "data" / "globalvalue.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<globalvalue><group name="Account">{gv}</group></globalvalue>',
        encoding="utf-8")
    conn = sqlite3.connect(str(mod / "data" / "data.sqlite"))
    conn.executescript(SQLITE_DDL)
    fields = sorted({f for r in rows.values() for f in r})
    conn.execute("INSERT INTO rs_datatable (table_name, model_name, table_kind, row_mode) "
                 "VALUES ('Login', 'Login', 'data', 'standard')")
    for i, f in enumerate(fields):
        conn.execute("INSERT INTO rs_datatable_field VALUES ('Login', ?, ?)", (f, i))
    for data_id, row in rows.items():
        conn.execute("INSERT INTO rs_row (table_name, data_id) VALUES ('Login', ?)", (data_id,))
        for f, v in row.items():
            conn.execute("INSERT INTO rs_field VALUES ('Login', ?, ?, ?)", (data_id, f, v))
    conn.commit()
    conn.close()
    return mod


class TestLintPlaintextPassword:
    def test_warns_plaintext_only(self, tmp_path, capsys, key):
        enc = ss.encrypt(PLAIN)
        mod = _lint_module(tmp_path, {"Password": "hunter22", "AdminPwd": enc, "User": "qa", "DbPasswd": "BLANK"}, {
            "L001": {"user": "qa", "password": "plain123", "登录密码": "GlobalValue.Account.Password"},
            "L002": {"user": "qa", "password": enc, "登录密码": "${pw}"},
            "L003": {"user": "qa", "password": "", "登录密码": "明文密码1"},
        })
        case_cli._lint(str(mod))
        out = capsys.readouterr()
        text = out.out + out.err
        warns = [line for line in text.splitlines() if "明文密码" in line and "[WARNING]" in line]
        assert any("GlobalValue.Account.Password " in w for w in warns)
        assert any("Login.L001.password" in w for w in warns)
        assert any("Login.L003.登录密码" in w for w in warns)
        assert len(warns) == 3, warns
        assert all("rodski secret encrypt" in w for w in warns)
        assert "hunter22" not in text and "plain123" not in text  # 不回显值


# ---------------------------------------------------------------- CLI
class TestSecretCli:
    def test_gen_key(self, capsys):
        assert secret_cli.handle(argparse.Namespace(secret_action="gen-key")) == 0
        k = capsys.readouterr().out.strip()
        Fernet(k.encode())

    def test_encrypt_from_stdin(self, key, monkeypatch, capsys):
        monkeypatch.setattr("sys.stdin", io.StringIO(PLAIN + "\n"))
        assert secret_cli.handle(argparse.Namespace(secret_action="encrypt")) == 0
        out = capsys.readouterr().out.strip()
        assert out.startswith("ENC:v1:") and ss.decrypt(out) == PLAIN

    def test_encrypt_without_key_fails(self, monkeypatch, capsys):
        monkeypatch.setattr("sys.stdin", io.StringIO(PLAIN))
        assert secret_cli.handle(argparse.Namespace(secret_action="encrypt")) == 1
        assert "未找到 rodski 密钥" in capsys.readouterr().err

    def test_check_reports_positions_not_plaintext(self, key, tmp_path, capsys, monkeypatch):
        good = ss.encrypt(PLAIN)
        bad = ss.encrypt(PLAIN, keys=[Fernet.generate_key().decode()])
        mod = _lint_module(tmp_path, {"Password": good}, {"L001": {"user": "qa", "password": bad}})
        rc = secret_cli.handle(argparse.Namespace(secret_action="check", module=str(mod)))
        out = capsys.readouterr().out
        assert rc == 1
        assert "OK    globalvalue.xml GlobalValue.Account.Password" in out
        assert "失败  data.sqlite Login.L001.password" in out
        assert PLAIN not in out and good not in out and bad not in out
