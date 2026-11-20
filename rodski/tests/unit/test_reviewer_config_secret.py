"""v11.13.0（R0-1）：reviewer 配置不含明文 Key，Key 从环境变量读取。"""
import re
from pathlib import Path

import pytest

CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"


def test_no_plaintext_api_key_in_config_files():
    for path in CONFIG_DIR.glob("*.y*ml"):
        for line in path.read_text(encoding="utf-8").splitlines():
            m = re.match(r'\s*api_key\s*:\s*"?([^"#\s]*)', line)
            if m:
                assert m.group(1) in ("", "your-api-key-here"), f"{path.name} 含明文 api_key"
            assert not re.search(r"\bsk-[A-Za-z0-9]{16,}", line), f"{path.name} 含疑似 Key"


def test_resolve_reviewer_api_key_order(monkeypatch):
    pytest.importorskip("openai")
    from reviewers.llm_reviewer import resolve_reviewer_api_key

    monkeypatch.delenv("RODSKI_REVIEWER_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert resolve_reviewer_api_key({"api_key": ""}) is None
    assert resolve_reviewer_api_key({"api_key": "your-api-key-here"}) is None
    monkeypatch.setenv("OPENAI_API_KEY", "from-openai")
    assert resolve_reviewer_api_key({"api_key": ""}) == "from-openai"
    monkeypatch.setenv("RODSKI_REVIEWER_API_KEY", "from-rodski")
    assert resolve_reviewer_api_key({"api_key": "legacy"}) == "from-rodski"
    monkeypatch.delenv("RODSKI_REVIEWER_API_KEY")
    monkeypatch.delenv("OPENAI_API_KEY")
    assert resolve_reviewer_api_key({"api_key": "legacy"}) == "legacy"
