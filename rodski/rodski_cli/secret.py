"""secret 子命令（v11.15.0，SREQ-012）- rodski 密文工具

- rodski secret gen-key            生成一把新密钥（Fernet，44 位 urlsafe base64）
- rodski secret encrypt            从 stdin（管道）或交互输入（不回显、输两次）读明文，输出 ENC:v1:... 密文
- rodski secret check <module>     用当前密钥逐个试解模块里的密文，只报位置和结果，不输出明文

密钥读取顺序见 rodski.core.secret_store（RODSKI_SECRET_KEY → RODSKI_SECRET_KEY_FILE → ~/.rodski/secret.key）。
"""
import getpass
import sys
from pathlib import Path

try:
    from rodski.core import secret_store
    from rodski.core.exceptions import SecretDecryptError
except ImportError:  # pragma: no cover
    from core import secret_store  # type: ignore
    from core.exceptions import SecretDecryptError  # type: ignore


def setup_parser(subparsers):
    parser = subparsers.add_parser(
        "secret",
        help="密文工具：生成密钥、加密密码、检查模块密文能否解密（SREQ-012）",
    )
    sub = parser.add_subparsers(dest="secret_action")
    sub.add_parser("gen-key", help="生成一把新密钥（输出到 stdout）")
    sub.add_parser("encrypt", help="加密明文：管道输入读 stdin，终端下交互输入（不回显）")
    check = sub.add_parser("check", help="检查模块内全部 ENC:v1: 密文能否用当前密钥解密（不输出明文）")
    check.add_argument("module", help="测试模块目录（含 data/globalvalue.xml 与 CSV 数据表或 data/data.sqlite）")


def _read_plaintext() -> str:
    if not sys.stdin.isatty():
        text = sys.stdin.read()
        # 管道 / here-string 末尾自带的一个换行不算密码内容
        if text.endswith("\r\n"):
            text = text[:-2]
        elif text.endswith("\n"):
            text = text[:-1]
        return text
    first = getpass.getpass("输入要加密的明文（不回显）: ")
    second = getpass.getpass("再输入一次确认: ")
    if first != second:
        raise SecretDecryptError("两次输入不一致，未加密")
    return first


def handle(args):
    action = getattr(args, "secret_action", None)
    if action == "gen-key":
        print(secret_store.generate_key())
        print(f"提示：把密钥配置到执行机的环境变量 {secret_store.ENV_KEY}，或保存到 "
              f"{secret_store.default_key_file()}（建议权限 600）；密钥不要提交进仓库", file=sys.stderr)
        return 0
    if action == "encrypt":
        try:
            plain = _read_plaintext()
            if not plain:
                print("错误: 明文为空，未加密", file=sys.stderr)
                return 1
            print(secret_store.encrypt(plain))
        except SecretDecryptError as e:
            print(f"错误: {e.message}", file=sys.stderr)
            return 1
        return 0
    if action == "check":
        module_dir = Path(args.module).expanduser()
        if not module_dir.is_dir():
            print(f"错误: 模块目录不存在: {module_dir}", file=sys.stderr)
            return 1
        try:
            items = list(secret_store.iter_module_secrets(module_dir))
        except Exception as e:  # noqa: BLE001
            print(f"错误: 读取模块数据失败: {e}", file=sys.stderr)
            return 1
        if not items:
            print(f"{module_dir}: 未发现 {secret_store.PREFIX} 密文")
            return 0
        failed = 0
        for where, value in items:
            try:
                secret_store.decrypt(value, where)
                print(f"OK    {where}")
            except SecretDecryptError as e:
                failed += 1
                print(f"失败  {where}: {e.message}")
        print(f"共 {len(items)} 处密文，{len(items) - failed} 处可解密，{failed} 处失败")
        return 1 if failed else 0
    print("用法: rodski secret {gen-key|encrypt|check <module>}", file=sys.stderr)
    return 1
