#!/usr/bin/env bash
# 安装鸿蒙调试工具 hdc，并检查已连接的鸿蒙设备（SREQ-010 / SSPEC-010）。
#
# hdc 来源：华为云 OpenHarmony 公开镜像的 SDK（免登录），只解出其中的 toolchains。
# 用法：
#   scripts/install_hdc.sh                 # 未安装则下载安装，然后检查设备
#   scripts/install_hdc.sh --check         # 只检查 hdc 与设备，不下载
#   scripts/install_hdc.sh --force         # 重新下载安装
#   scripts/install_hdc.sh --from <文件>   # 用已下载的 SDK tar.gz 或 toolchains zip 安装（离线）
# 环境变量：
#   HDC_HOME        安装目录，默认 ~/.rodski/harmony
#   OHOS_SDK_REL    镜像版本目录，默认 7.0-Release
#   OHOS_MIRROR     镜像根地址，默认 https://repo.huaweicloud.com/openharmony/os
#   NO_PROFILE=1    不写 shell 配置文件（PATH 需自行设置）
set -euo pipefail

HDC_HOME="${HDC_HOME:-$HOME/.rodski/harmony}"
OHOS_SDK_REL="${OHOS_SDK_REL:-7.0-Release}"
OHOS_MIRROR="${OHOS_MIRROR:-https://repo.huaweicloud.com/openharmony/os}"
MODE=install
FROM=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --check) MODE=check ;;
    --force) MODE=force ;;
    --from) FROM="${2:?--from 需要文件路径}"; shift ;;
    -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 2 ;;
  esac
  shift
done

info() { printf '\033[32m[hdc]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[hdc]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31m[hdc]\033[0m %s\n' "$*" >&2; exit 1; }

# 选择镜像里对应本机的 SDK 包
sdk_package() {
  local os arch
  os="$(uname -s)"; arch="$(uname -m)"
  case "$os/$arch" in
    Darwin/arm64)  echo "L2-SDK-MAC-M1-PUBLIC.tar.gz" ;;
    Darwin/x86_64) echo "ohos-sdk-mac-public.tar.gz" ;;
    Linux/*)       echo "ohos-sdk-windows_linux-public.tar.gz" ;;
    *) die "不支持的系统: $os/$arch" ;;
  esac
}

# toolchains zip 名里的平台关键字
toolchains_pattern() {
  case "$(uname -s)" in
    Darwin) echo "*toolchains*darwin*" ;;
    Linux)  echo "*toolchains*linux*" ;;
  esac
}

find_hdc() {
  local p
  p="$(command -v hdc 2>/dev/null || true)"
  [[ -n "$p" ]] && { echo "$p"; return; }
  [[ -d "$HDC_HOME" ]] && find "$HDC_HOME" -type f -name hdc -perm -u+x 2>/dev/null | head -1
}

# 从 toolchains zip 安装到 $HDC_HOME/toolchains
install_from_zip() {
  local zip="$1" tmp
  tmp="$(mktemp -d)"
  unzip -q -o "$zip" -d "$tmp"
  local hdc_bin
  hdc_bin="$(find "$tmp" -type f -name hdc | head -1)"
  [[ -n "$hdc_bin" ]] || die "toolchains 包里没找到 hdc: $zip"
  rm -rf "$HDC_HOME/toolchains"
  mkdir -p "$HDC_HOME"
  mv "$(dirname "$hdc_bin")" "$HDC_HOME/toolchains"
  rm -rf "$tmp"
  chmod +x "$HDC_HOME/toolchains/hdc"
  [[ "$(uname -s)" == Darwin ]] && xattr -dr com.apple.quarantine "$HDC_HOME/toolchains" 2>/dev/null || true
  info "已安装: $HDC_HOME/toolchains/hdc"
}

# 从 SDK tar.gz（本地文件或流）中只解出 toolchains zip
extract_toolchains_zip() {
  local work="$1" pat
  pat="$(toolchains_pattern)"
  # 输入是一次性的流，先判断 tar 类型再解：GNU tar 用 --wildcards，bsdtar（macOS）用 --include
  if tar --version 2>/dev/null | grep -q 'GNU tar'; then
    tar -xz -C "$work" --wildcards "$pat.zip"
  else
    tar -xz -C "$work" --include "$pat.zip"
  fi
}

download_and_install() {
  local pkg url work expected actual
  pkg="$(sdk_package)"
  url="$OHOS_MIRROR/$OHOS_SDK_REL/$pkg"
  work="$(mktemp -d)"
  expected="$(curl -fsSL "$url.sha256" | awk '{print $1}')" || die "取不到校验文件: $url.sha256"
  info "下载 ${url}（约 1.3 GB，只保留 toolchains，可能需要十几分钟）"
  # 边下载边校验边解压，不落整个 SDK 包
  curl -fL --retry 3 "$url" \
    | tee >(shasum -a 256 | awk '{print $1}' > "$work/sum") \
    | extract_toolchains_zip "$work"
  # 校验值由后台子进程写出，等它落盘
  for _ in $(seq 1 30); do [[ -s "$work/sum" ]] && break; sleep 1; done
  actual="$(cat "$work/sum" 2>/dev/null || true)"
  [[ "$actual" == "$expected" ]] || die "sha256 不一致（期望 ${expected}，实际 ${actual:-空}），请重试"
  local zip
  zip="$(find "$work" -type f -name '*toolchains*.zip' | head -1)"
  [[ -n "$zip" ]] || die "SDK 包里没找到 toolchains zip（镜像结构可能变了，可用 OHOS_SDK_REL 换版本）"
  install_from_zip "$zip"
  rm -rf "$work"
}

install_from_file() {
  local f="$1" work
  [[ -f "$f" ]] || die "文件不存在: $f"
  case "$f" in
    *.zip) install_from_zip "$f" ;;
    *.tar.gz|*.tgz)
      work="$(mktemp -d)"
      extract_toolchains_zip "$work" < "$f"
      install_from_zip "$(find "$work" -type f -name '*toolchains*.zip' | head -1)"
      rm -rf "$work" ;;
    *) die "只支持 SDK tar.gz 或 toolchains zip: $f" ;;
  esac
}

# 把 toolchains 写进 shell 配置文件的 PATH
ensure_path() {
  local dir="$HDC_HOME/toolchains" rc
  [[ ":$PATH:" == *":$dir:"* ]] && return
  export PATH="$dir:$PATH"
  [[ "${NO_PROFILE:-}" == 1 ]] && { warn "未写配置文件，请把 $dir 加入 PATH"; return; }
  case "${SHELL##*/}" in zsh) rc="$HOME/.zshrc" ;; bash) rc="$HOME/.bashrc" ;; *) rc="$HOME/.profile" ;; esac
  if ! grep -qs "$dir" "$rc"; then
    printf '\n# rodski: 鸿蒙 hdc（scripts/install_hdc.sh）\nexport PATH="%s:$PATH"\n' "$dir" >> "$rc"
    info "已把 $dir 加入 ${rc}，新开终端生效（当前终端执行: source $rc）"
  fi
}

# USB 上是否有华为设备（厂商号 0x12d1），用来区分「没插」和「插了但没开调试」
usb_huawei_present() {
  case "$(uname -s)" in
    Darwin) ioreg -p IOUSB -l -w0 2>/dev/null | grep -q '"idVendor" = 4817' ;;
    Linux)  grep -qs '^12d1$' /sys/bus/usb/devices/*/idVendor ;;
    *) return 1 ;;
  esac
}

check_devices() {
  local hdc="$1" targets
  info "hdc: ${hdc}（$("$hdc" -v 2>/dev/null || echo 版本未知)）"
  targets="$("$hdc" list targets 2>&1 || true)"
  if [[ -z "$targets" || "$targets" == *"[Empty]"* ]]; then
    if usb_huawei_present; then
      warn "USB 上有华为设备，但没有 HDC 调试接口：手机的 USB 调试没开或没授权。"
    fi
    warn "没有检测到鸿蒙设备。手机上请确认："
    warn "  1. 设置 → 关于手机 → 连续点「版本号」7 次，开启开发者模式"
    warn "  2. 设置 → 系统 → 开发者选项 → 打开「USB 调试」"
    warn "  3. 用数据线连接电脑，手机弹窗选「允许」（换线 / 换 USB 口再试）"
    return 1
  fi
  printf '\n%-28s %-20s %-24s %s\n' 设备号 型号 系统版本 API
  while read -r sn; do
    [[ -z "$sn" ]] && continue
    local model ver api
    model="$("$hdc" -t "$sn" shell param get const.product.model 2>/dev/null | tr -d '\r')"
    ver="$("$hdc" -t "$sn" shell param get const.product.software.version 2>/dev/null | tr -d '\r')"
    api="$("$hdc" -t "$sn" shell param get const.ohos.apiversion 2>/dev/null | tr -d '\r')"
    printf '%-28s %-20s %-24s %s\n' "$sn" "${model:--}" "${ver:--}" "${api:--}"
  done <<< "$targets"
  echo
  info "rodski 用法: rodski run <用例目录> --platform harmony --udid <设备号>"
}

main() {
  local hdc
  if [[ -n "$FROM" ]]; then
    install_from_file "$FROM"
  elif [[ "$MODE" == force ]] || { [[ "$MODE" == install ]] && [[ -z "$(find_hdc)" ]]; }; then
    download_and_install
  fi
  hdc="$(find_hdc)"
  [[ -n "$hdc" ]] || die "未找到 hdc。去掉 --check 运行以自动安装，或用 --from 指定已下载的 SDK"
  [[ "$hdc" == "$HDC_HOME"/* ]] && ensure_path
  check_devices "$hdc"
}

main
