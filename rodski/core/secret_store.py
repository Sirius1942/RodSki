"""rodski 密文（v11.15.0，SREQ-012 / SSPEC-012 契约 C-1 ~ C-3）

- C-1 密文格式：整个值以 ``ENC:v1:`` 开头，后接 Fernet token（cryptography 库）；只认整值前缀。
- C-2 密钥读取顺序：
  1. 环境变量 ``RODSKI_SECRET_KEY``（可逗号分隔多把：第一把加密，全部可解密，MultiFernet 轮换）
  2. ``RODSKI_SECRET_KEY_FILE`` 指向的文件（多把用逗号或换行分隔）
  3. ``~/.rodski/secret.key``
- C-3 执行时解密：在用到该值时才解密；缺密钥 / 解密失败抛 :class:`SecretDecryptError`
  （中文、不含密文）。解密得到的明文按值登记为敏感值，日志 / 结果 XML / 报告 / 返回值历史
  输出时一律替换为 ``***``（:func:`mask_text` / :func:`mask_value`）。

敏感值登记表是进程级单例：rodski 既可能以 ``core.secret_store`` 也可能以
``rodski.core.secret_store`` 被导入（两份模块对象），登记表放在 ``sys.modules`` 的固定键下，
两份模块共用同一份。
"""
from __future__ import annotations

import html
import json
import logging
import os
import sys
import threading
import types
from pathlib import Path
from typing import Any, Iterable, List, Optional, Tuple

try:
    from .exceptions import DataFormatMixedError, SecretDecryptError
    from .data_format import detect_data_format
except ImportError:  # pragma: no cover
    from core.exceptions import DataFormatMixedError, SecretDecryptError  # type: ignore
    from core.data_format import detect_data_format  # type: ignore

PREFIX = "ENC:v1:"
ENV_KEY = "RODSKI_SECRET_KEY"
ENV_KEY_FILE = "RODSKI_SECRET_KEY_FILE"
MASK = "***"
# 短于该长度的明文不做按值替换：像 "1" / "ab" 这样的值会把日志和结果里的数字、单词一起抹掉，
# 结果文件反而不可读（见 CORE §4.8）
MIN_MASK_LENGTH = 4

KEY_HINT = (f"请设置环境变量 {ENV_KEY}（多把用逗号分隔），或 {ENV_KEY_FILE} 指向密钥文件，"
            f"或放置 ~/.rodski/secret.key；新密钥用 `rodski secret gen-key` 生成")


def default_key_file() -> Path:
    return Path.home() / ".rodski" / "secret.key"


# ---------------------------------------------------------------- 进程级登记表
def _holder() -> types.ModuleType:
    holder = sys.modules.get("_rodski_secret_registry")
    if holder is None:
        holder = types.ModuleType("_rodski_secret_registry")
        holder.values = set()          # type: ignore[attr-defined]
        holder.lock = threading.Lock()  # type: ignore[attr-defined]
        holder.factory_installed = False  # type: ignore[attr-defined]
        sys.modules["_rodski_secret_registry"] = holder
    return holder


def is_encrypted(value: Any) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


# ---------------------------------------------------------------- 密钥
def _split_keys(raw: str) -> List[str]:
    return [k.strip() for k in raw.replace("\n", ",").split(",") if k.strip()]


def load_keys() -> Tuple[List[str], str]:
    """按 C-2 顺序取密钥，返回 (密钥列表, 来源说明)；都没有时返回 ([], "")。"""
    env = os.environ.get(ENV_KEY, "")
    if env.strip():
        keys = _split_keys(env)
        return keys, f"环境变量 {ENV_KEY}（{len(keys)} 把）"
    path_raw = os.environ.get(ENV_KEY_FILE, "").strip()
    if path_raw:
        path = Path(path_raw).expanduser()
        try:
            keys = _split_keys(path.read_text(encoding="utf-8"))
        except OSError as e:
            raise SecretDecryptError(f"{ENV_KEY_FILE} 指向的密钥文件无法读取: {path}（{e.strerror or e}）")
        return keys, f"{ENV_KEY_FILE}={path}（{len(keys)} 把）"
    path = default_key_file()
    if path.is_file():
        try:
            keys = _split_keys(path.read_text(encoding="utf-8"))
        except OSError as e:
            raise SecretDecryptError(f"密钥文件无法读取: {path}（{e.strerror or e}）")
        return keys, f"{path}（{len(keys)} 把）"
    return [], ""


def _multi_fernet(keys: List[str], source: str):
    try:
        from cryptography.fernet import Fernet, MultiFernet
    except ImportError as e:  # pragma: no cover - 依赖已写入 pyproject
        raise SecretDecryptError("缺少依赖 cryptography，无法处理 rodski 密文。请执行: pip install cryptography") from e
    fernets = []
    for idx, key in enumerate(keys, 1):
        try:
            fernets.append(Fernet(key.encode("ascii")))
        except Exception:  # noqa: BLE001 - 不回显密钥内容
            raise SecretDecryptError(f"第 {idx} 把密钥格式不正确（来源: {source}）；"
                                     f"密钥应为 `rodski secret gen-key` 生成的 44 位 urlsafe base64") from None
    return MultiFernet(fernets)


def generate_key() -> str:
    from cryptography.fernet import Fernet
    return Fernet.generate_key().decode("ascii")


def encrypt(plaintext: str, keys: Optional[List[str]] = None) -> str:
    """用第一把密钥加密，返回 ``ENC:v1:<token>``。"""
    source = "调用方传入"
    if keys is None:
        keys, source = load_keys()
    if not keys:
        raise SecretDecryptError(f"未找到 rodski 密钥，无法加密。{KEY_HINT}")
    token = _multi_fernet(keys, source).encrypt(plaintext.encode("utf-8")).decode("ascii")
    return PREFIX + token


def decrypt(value: str, where: str = "") -> str:
    """解密 ``ENC:v1:`` 值并登记明文为敏感值；错误信息不含密文。"""
    label = f"{where} 的" if where else ""
    keys, source = load_keys()
    if not keys:
        raise SecretDecryptError(f"{label}密文无法解密：未找到 rodski 密钥。{KEY_HINT}")
    token = value[len(PREFIX):].strip()
    try:
        from cryptography.fernet import InvalidToken
        plain = _multi_fernet(keys, source).decrypt(token.encode("ascii")).decode("utf-8")
    except SecretDecryptError:
        raise
    except (InvalidToken, UnicodeError, ValueError):
        raise SecretDecryptError(
            f"{label}密文无法解密：密钥不匹配或密文已损坏（当前密钥来源: {source}）。"
            f"请确认执行机密钥与加密时一致；轮换密钥时把旧密钥追加在 {ENV_KEY} 逗号后面") from None
    register_sensitive(plain)
    return plain


def reveal(value: Any, where: str = "") -> Any:
    """是 ``ENC:v1:`` 密文就解密，否则原样返回。"""
    if is_encrypted(value):
        return decrypt(value, where)
    return value


# ---------------------------------------------------------------- 脱敏
def register_sensitive(value: str) -> None:
    if not isinstance(value, str) or len(value) < MIN_MASK_LENGTH:
        return
    holder = _holder()
    variants = {value, html.escape(value, quote=True), html.escape(value, quote=False),
                json.dumps(value, ensure_ascii=False)[1:-1], json.dumps(value)[1:-1]}
    with holder.lock:
        holder.values.update(v for v in variants if len(v) >= MIN_MASK_LENGTH)
    _install_log_masking()


def sensitive_values() -> List[str]:
    holder = _holder()
    with holder.lock:
        return sorted(holder.values, key=len, reverse=True)


def clear_sensitive() -> None:
    """单测用：清空登记表。"""
    holder = _holder()
    with holder.lock:
        holder.values.clear()


def mask_text(text: Any) -> Any:
    """把字符串里出现的已登记明文替换为 ``***``（非字符串原样返回）。"""
    if not isinstance(text, str) or not text:
        return text
    values = sensitive_values()
    if not values:
        return text
    for v in values:
        if v in text:
            text = text.replace(v, MASK)
    return text


def mask_value(value: Any) -> Any:
    """递归脱敏 dict / list / tuple 中的字符串。"""
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, dict):
        return {k: mask_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(mask_value(v) for v in value)
    return value


def _install_log_masking() -> None:
    """登记第一个敏感值时包一层 LogRecord 工厂：所有 logger 的消息在生成记录时即脱敏。"""
    holder = _holder()
    if holder.factory_installed:
        return
    with holder.lock:
        if holder.factory_installed:
            return
        previous = logging.getLogRecordFactory()

        def factory(*args, **kwargs):
            record = previous(*args, **kwargs)
            try:
                msg = record.getMessage()
            except Exception:  # noqa: BLE001 - 格式化失败交给 logging 自己报
                return record
            masked = mask_text(msg)
            if masked != msg:
                record.msg, record.args = masked, None
            return record

        logging.setLogRecordFactory(factory)
        holder.factory_installed = True


def iter_module_secrets(module_dir: Path) -> Iterable[Tuple[str, str]]:
    """列出模块内全部 ``ENC:v1:`` 值的位置：(位置说明, 密文)。供 ``rodski secret check`` 使用。"""
    import xml.etree.ElementTree as ET

    gv = module_dir / "data" / "globalvalue.xml"
    if gv.is_file():
        root = ET.parse(gv).getroot()
        for group in root.iter("group"):
            for var in group.iter("var"):
                val = (var.get("value") or "").strip()
                if is_encrypted(val):
                    yield f"globalvalue.xml GlobalValue.{group.get('name')}.{var.get('name')}", val
    module_data_dir = module_dir / "data"
    fmt = detect_data_format(module_dir)
    if fmt == "mixed":
        raise DataFormatMixedError(module_dir)
    if fmt == "sqlite":
        sqlite = module_data_dir / "data.sqlite"
        import sqlite3
        conn = sqlite3.connect(str(sqlite))
        try:
            rows = conn.execute(
                "SELECT table_name, data_id, field_name, field_value FROM rs_field "
                "WHERE field_value LIKE ? ORDER BY table_name, data_id, field_name", (PREFIX + "%",)).fetchall()
        finally:
            conn.close()
        for table, data_id, field, value in rows:
            if is_encrypted(value):
                yield f"data.sqlite {table}.{data_id}.{field}", value
    elif fmt == "csv":
        try:
            from .csv_data_source import CsvDataSource
        except ImportError:  # pragma: no cover
            from rodski.core.csv_data_source import CsvDataSource  # type: ignore
        parsed = CsvDataSource(str(module_data_dir)).load_all()
        for m in parsed["meta"]:
            table = m["table_name"]
            info = parsed["tables"][table]
            for data_id in info["order"]:
                row_data = info["rows"][data_id]
                for field in sorted(row_data):
                    value = row_data[field]
                    if is_encrypted(value):
                        yield f"{table}.csv {table}.{data_id}.{field}", value
