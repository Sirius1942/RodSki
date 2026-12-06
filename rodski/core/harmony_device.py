"""鸿蒙（HarmonyOS NEXT）设备工具：hdc 查找、设备枚举、设备号选择（SSPEC-010 C-2）。

本模块**不 import hmdriver2**，只依赖标准库，供 HarmonyDriver、device_scheduler、
gui_agent_bridge 共用，其他平台导入不受影响。

设备号 = ``hdc list targets`` 输出里的连接键（真机为序列号，模拟器 / 网络连接为
``ip:port``）。选择规则（C-2）：

- 指定了设备号：必须在线，否则报错并列出在线设备号，不自动换设备；
- 没指定且只有一台在线：用这台；
- 没指定且多台在线：报错并列出在线设备号；
- 没有设备在线：报错。
"""
from __future__ import annotations

import glob
import logging
import os
import shutil
import subprocess
from typing import Callable, List, Optional

logger = logging.getLogger("rodski")

HARMONY = "harmony"

HDC_HINT = "  排查: hdc list targets       （确认设备已连接、已开启开发者模式与 USB 调试）"

HDC_INSTALL_HINT = (
    "未找到 hdc（鸿蒙设备调试工具）。可执行 rodski 仓库的 scripts/install_hdc.sh 自动下载安装"
    "（默认装到 ~/.rodski/harmony），或安装 DevEco Studio / command-line-tools 后"
    "把 hdc 所在目录（通常是 <SDK>/default/openharmony/toolchains）加入 PATH，"
    "或设置环境变量 HM_SDK_HOME 指向 SDK 根目录"
)

HMDRIVER2_INSTALL_HINT = (
    "未安装鸿蒙驱动依赖 hmdriver2。请执行: pip install 'rodski[harmony]'"
    "（或 pip install hmdriver2==1.4.4）"
)

# HM_SDK_HOME 下 hdc 的常见相对位置（DevEco Studio / command-line-tools 不同版本的布局）
_SDK_HDC_PATTERNS = (
    "toolchains/hdc",
    "default/openharmony/toolchains/hdc",
    "openharmony/toolchains/hdc",
    "sdk/default/openharmony/toolchains/hdc",
    "*/toolchains/hdc",
    "*/openharmony/toolchains/hdc",
    "*/*/openharmony/toolchains/hdc",
)


# scripts/install_hdc.sh 的默认安装目录（可用 HDC_HOME 改），服务方式启动时 PATH 里可能没有它
DEFAULT_HDC_HOME = os.path.join("~", ".rodski", "harmony")


class HarmonyDeviceError(Exception):
    """鸿蒙设备选择失败（hdc 缺失、无设备、设备不在线、多台未指定）。"""


def find_hdc() -> Optional[str]:
    """返回 hdc 可执行文件路径：先 PATH，再 ``$HM_SDK_HOME``，最后 install_hdc.sh 的安装目录
    （``$HDC_HOME``，默认 ``~/.rodski/harmony``）下的 toolchains；找不到返回 None。"""
    found = shutil.which("hdc")
    if found:
        return found
    homes = [
        os.environ.get("HM_SDK_HOME", "").strip(),
        os.path.expanduser(os.environ.get("HDC_HOME", "").strip() or DEFAULT_HDC_HOME),
    ]
    for sdk_home in filter(None, homes):
        for pattern in _SDK_HDC_PATTERNS:
            for name in ("hdc", "hdc.exe"):
                pat = pattern[:-len("hdc")] + name
                for candidate in sorted(glob.glob(os.path.join(sdk_home, pat))):
                    if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                        return candidate
    return None


def ensure_hdc_on_path() -> str:
    """确保 hdc 可被子进程以 ``hdc ...`` 调用（hmdriver2 经 shell 调用 hdc，只认 PATH）。

    找到但不在 PATH 时，把所在目录追加到当前进程的 PATH。找不到抛 HarmonyDeviceError（含安装提示）。
    """
    hdc = find_hdc()
    if not hdc:
        raise HarmonyDeviceError(HDC_INSTALL_HINT)
    if not shutil.which("hdc"):
        hdc_dir = os.path.dirname(hdc)
        os.environ["PATH"] = os.environ.get("PATH", "") + os.pathsep + hdc_dir
        logger.info(f"hdc 不在 PATH，已追加 {hdc_dir}")
    return hdc


def parse_hdc_targets(stdout: str) -> List[str]:
    """解析 ``hdc list targets`` 输出为设备号列表。

    无设备时 hdc 输出 ``[Empty]``；也跳过空行与 ``[Fail]`` 一类的错误行。
    """
    serials: List[str] = []
    for line in (stdout or "").splitlines():
        token = line.strip()
        if not token or "Empty" in token or token.startswith("[") or " " in token:
            continue
        if token not in serials:
            serials.append(token)
    return serials


def default_hdc_runner() -> str:
    """执行 ``hdc list targets``，返回 stdout；hdc 缺失抛 HarmonyDeviceError。"""
    hdc = ensure_hdc_on_path()
    cmd = [hdc]
    host, port = os.environ.get("HDC_SERVER_HOST"), os.environ.get("HDC_SERVER_PORT")
    if host and port:
        cmd += ["-s", f"{host}:{port}"]
    cmd += ["list", "targets"]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as e:
        raise HarmonyDeviceError(f"hdc list targets 执行失败: {e}") from e
    if result.returncode != 0:
        raise HarmonyDeviceError(
            f"hdc list targets 执行失败（exit={result.returncode}）: {(result.stderr or '').strip()}")
    return result.stdout or ""


def list_targets(runner: Optional[Callable[[], str]] = None) -> List[str]:
    """列出在线鸿蒙设备号。"""
    return parse_hdc_targets((runner or default_hdc_runner)())


def _format_online(online: List[str]) -> str:
    return "、".join(online) if online else "（无）"


def select_serial(requested: Optional[str], online: List[str]) -> str:
    """按 SSPEC-010 C-2 从在线设备里选出设备号（纯函数，便于单测）。"""
    requested = (requested or "").strip() or None
    if requested:
        if requested in online:
            return requested
        raise HarmonyDeviceError(
            f"指定的鸿蒙设备 {requested} 不在线；在线设备号: {_format_online(online)}\n{HDC_HINT}")
    if not online:
        raise HarmonyDeviceError(f"没有在线的鸿蒙设备\n{HDC_HINT}")
    if len(online) > 1:
        raise HarmonyDeviceError(
            f"有多台鸿蒙设备在线但未指定设备号，请用 --udid 或 Mobile.UDID 指定；"
            f"在线设备号: {_format_online(online)}")
    return online[0]


def resolve_serial(requested: Optional[str] = None,
                   runner: Optional[Callable[[], str]] = None) -> str:
    """枚举在线设备并按 C-2 选出设备号。"""
    return select_serial(requested, list_targets(runner))
