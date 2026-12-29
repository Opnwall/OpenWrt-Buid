#!/usr/bin/env bash
# 每次构建从 EasyTier 官方最新 Release 获取 aarch64 预编译二进制，
# 覆盖 custom-packages/luci-app-easytier 中的二进制并同步版本号。
# 用法：bash scripts/install-easytier-bin.sh <custom-packages/luci-app-easytier 目录>
set -euo pipefail

PKG_DIR="${1:?用法: install-easytier-bin.sh <custom-packages/luci-app-easytier 目录>}"
: "${GH_TOKEN:?需要 GH_TOKEN}"
: "${RUNNER_TEMP:?需要 RUNNER_TEMP}"

rel_json="$RUNNER_TEMP/easytier-release.json"
gh api repos/EasyTier/EasyTier/releases/latest > "$rel_json"
tag=$(jq -r '.tag_name' "$rel_json")
version="${tag#v}"
asset="easytier-linux-aarch64-v${version}.zip"
url=$(jq -r --arg a "$asset" \
    '.assets[] | select(.name == $a) | .browser_download_url' "$rel_json")
[ -n "$url" ] && [ "$url" != "null" ] || {
    echo "::error::EasyTier 最新 Release ${tag} 缺少 ${asset}"; exit 1
}

zip="$RUNNER_TEMP/$asset"
curl -fsSL --retry 3 "$url" -o "$zip"

files_dir="$PKG_DIR/easytier/files"
mkdir -p "$files_dir"
for bin in easytier-core easytier-cli easytier-web-embed; do
    entry=$(unzip -Z1 "$zip" | grep -E "(^|/)${bin}$" | head -n 1 || true)
    if [ -n "$entry" ]; then
        unzip -o -j "$zip" "$entry" -d "$files_dir" >/dev/null
        chmod 0755 "$files_dir/$bin"
        echo "  已解包 ${bin} ($(wc -c < "$files_dir/$bin") 字节)"
    elif [ "$bin" = "easytier-web-embed" ]; then
        echo "::warning::${tag} 未提供 ${bin}"
        rm -f "$files_dir/$bin"
    else
        echo "::error::${tag} 缺少必需二进制 ${bin}"; exit 1
    fi
done
rm -f "$zip" "$rel_json"

# 同步版本单一来源与 Makefile 中的硬编码版本
sed -i -E "s/^EASYTIER_VERSION=.*/EASYTIER_VERSION=${version}/" "$PKG_DIR/version.mk"
sed -i -E "s/^PKG_VERSION:=.*/PKG_VERSION:=${version}/" "$PKG_DIR/luci-app-easytier/Makefile"
sed -i "s/2\.7\.2/${version}/g" "$PKG_DIR/easytier/Makefile"

echo "EASYTIER_VERSION=${version}" >> "$GITHUB_ENV"
echo "EasyTier 最新官方二进制：${tag} (aarch64)"
