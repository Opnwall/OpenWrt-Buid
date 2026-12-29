#!/usr/bin/env bash
# 严格校验最终 .config：
#   1. 恰好启用 5 个指定 AN7581 机型
#   2. packages.config 中声明的每一项都必须命中（私有/不可用包不得写入配置）
#   3. PON 关键配置必须来自上游 PonWrt 自带源码
#   4. MaoFan 猫点饭主题与新增的动态 DNS 必须启用
# 用法：bash scripts/verify-config.sh <源码目录> <本工程根目录>
set -euo pipefail

SRC="${1:?用法: verify-config.sh <源码目录> <配置目录>}"
CFG="${2:?用法: verify-config.sh <源码目录> <配置目录>}"

cd "$SRC"
[ -f .config ] || { echo "::error::缺少 .config"; exit 1; }

# 1) 机型断言
mapfile -t WANTED < <(grep -vE '^\s*(#|$)' "$CFG/config/profiles.txt" | tr -d '\r')
for p in "${WANTED[@]}"; do
    sym="CONFIG_TARGET_DEVICE_airoha_an7581_DEVICE_${p}"
    grep -qx "${sym}=y" .config || { echo "::error::目标机型未启用：${sym}"; exit 1; }
done
enabled=$(grep -c '^CONFIG_TARGET_DEVICE_airoha_an7581_DEVICE_.*=y$' .config)
[ "$enabled" -eq "${#WANTED[@]}" ] || {
    echo "::error::启用的机型数为 ${enabled}，期望 ${#WANTED[@]}（profile 收敛层未生效）"
    exit 1
}
echo "OK: 恰好启用 ${enabled} 个 AN7581 机型：${WANTED[*]}"

# 2) 插件/主题严格核对：不允许任何失效声明
missing=()
total=0
while IFS= read -r sym; do
    [[ "$sym" =~ ^CONFIG_PACKAGE_.*=y$ ]] || continue
    total=$((total + 1))
    grep -qx "$sym" .config || missing+=("$sym")
done < "$CFG/config/packages.config"

echo "插件/主题声明 ${total} 项，实际命中 $((total - ${#missing[@]})) 项"
if [ "${#missing[@]}" -gt 0 ]; then
    echo "::error::以下 ${#missing[@]} 个声明包未命中（配置只允许公开源码可编译的包）："
    printf '%s\n' "${missing[@]}"
    {
        echo ""
        echo "### 校验失败：以下包未在公开源码中找到（${#missing[@]} 项）"
        echo ""
        echo '```text'
        printf '%s\n' "${missing[@]}"
        echo '```'
    } >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
    exit 1
fi

# 3) PON 栈：完全沿用 PonWrt 自带配置，不做自定义覆盖
for sym in \
    CONFIG_PACKAGE_kmod-airoha-xpon=y \
    CONFIG_PACKAGE_kmod-airoha-pon-frontend=y \
    CONFIG_PACKAGE_airoha-ponctl=y \
    CONFIG_PACKAGE_airoha-pond=y \
    CONFIG_PACKAGE_airoha-pon-debug=y \
    CONFIG_USE_RUST_TOOLCHAIN=y \
    CONFIG_PACKAGE_luci-app-pon=y \
    CONFIG_PACKAGE_luci-i18n-pon-zh-cn=y; do
    grep -qx "$sym" .config || { echo "::error::上游 PON 配置缺失：${sym}"; exit 1; }
done
[ -d package/maofan/luci-theme-maofan ] || {
    echo "::error::package/maofan/luci-theme-maofan 缺失，猫饭主题未从源码导入"; exit 1
}
echo "OK: PON 配置全部来自上游 pbs05/ponwrt，猫饭主题已从源码导入"

# 4) 默认主题与唯一新增插件
grep -qx 'CONFIG_PACKAGE_luci-theme-maofan=y' .config || {
    echo "::error::MaoFan 主题未启用"; exit 1
}
grep -qx 'CONFIG_PACKAGE_luci-app-ddns=y' .config || {
    echo "::error::新增的动态 DNS 插件未启用"; exit 1
}
echo "OK: 主题 MaoFan + 动态 DNS 已启用"
