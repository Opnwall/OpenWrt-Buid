#!/usr/bin/env bash
# 在 GitHub Actions 云端把本工程的配置叠加到最新 pbs05/ponwrt 源码上。
# 用法：bash scripts/gen-config.sh <上游源码目录> <本工程根目录>
set -euo pipefail

SRC="${1:?用法: gen-config.sh <源码目录> <配置目录>}"
CFG="${2:?用法: gen-config.sh <源码目录> <配置目录>}"
: "${RUNNER_TEMP:=/tmp}"

cd "$SRC"

# 1) 追加自定义 feeds（幂等，同时兼容 feeds.conf / feeds.conf.default）
for feedfile in feeds.conf.default feeds.conf; do
    [ -f "$feedfile" ] || continue
    while IFS= read -r line; do
        [ -z "$line" ] && continue
        case "$line" in \#*) continue ;; esac
        name=$(awk '{print $2}' <<< "$line")
        grep -q "^src-git ${name} " "$feedfile" || printf '%s\n' "$line" >> "$feedfile"
    done < "$CFG/config/feeds.append"
done

# 2) 更新 feeds 源码（此时尚未修补 Makefile，收集包信息可能告警）
./scripts/feeds update -a

# 2a) 在 feeds install / make defconfig 之前完成 Makefile 兼容修补，
#     否则 feeds 元数据收集会失败，导致 PON 等包不进入 Kconfig/.config
#     PON 用户态沿用 PonWrt 自带源码与 Rust 构建支持（仅做构建系统兼容，不改 PON 功能）：
#     - 上游已将 rust-package.mk 从 packages feed 移入 include/
#     - rust/host 已由上游 tools/rust + CONFIG_USE_RUST_TOOLCHAIN 提供
#     - Rust 二进制动态链接 libstd-rust，需显式补齐运行依赖
#     - 无 vendor tarball，需允许 cargo 在线拉取 Cargo.lock 锁定的 crates
find feeds/pon_userspace -name Makefile -print0 2>/dev/null | xargs -0 -r sed -i \
    -e 's|\$(TOPDIR)/feeds/packages/lang/rust/rust-package.mk|$(INCLUDE_DIR)/rust-package.mk|g' \
    -e 's|PKG_BUILD_DEPENDS:=rust/host|PKG_BUILD_DEPENDS:=|g' \
    -e 's|\$(RUST_ARCH_DEPENDS)|$(RUST_PKG_DEPENDS)|g'
if [ -f include/rust-package.mk ]; then
    sed -i 's|^CARGO_PKG_ARGS = \$(if \$(PKG_SKIP_DOWNLOAD),,--offline)$|CARGO_PKG_ARGS =|' \
        include/rust-package.mk
fi
# 强制 Rust 包构建依赖为上游自带的 libstd-rust，杜绝 !USE_RUST_TOOLCHAIN:rust/host 分支
if [ -f include/rust-values.mk ]; then
    sed -i 's|^RUST_PKG_BUILD_DEPENDS:=.*|RUST_PKG_BUILD_DEPENDS:=libstd-rust|' \
        include/rust-values.mk
fi

# 2b) 修复 kenzo/luci-theme-design 版本号（OpenWrt apk 不接受 upstream 中含 '-'）
if [ -f feeds/kenzo/luci-theme-design/Makefile ]; then
    sed -i -E 's/^(PKG_VERSION:=[0-9]+\.[0-9]+\.[0-9]+)-([0-9]{8})$/\1.\2/' \
        feeds/kenzo/luci-theme-design/Makefile
fi

# 2b2) 修复 kenzok8/small 的 shadowsocksr-libev 在 GCC 15 下的信号函数签名不兼容
#      signal() 要求 void (*)(int)，上游旧代码写成 void alarm_func()
if [ -f feeds/small/shadowsocksr-libev/src/server/check.c ]; then
    sed -i 's/^static void alarm_func()$/static void alarm_func(int sig)/' \
        feeds/small/shadowsocksr-libev/src/server/check.c
    grep -n 'alarm_func' feeds/small/shadowsocksr-libev/src/server/check.c
fi

# 2c) 与 192.168.18.1 保持一致：第三方 LuCI 应用默认依赖 MaoFan 主题
#     （luci-theme-bootstrap 包本身仍保留，可在界面切换）
grep -rl '+luci-theme-bootstrap' feeds/ 2>/dev/null | while read -r f; do
    sed -i 's/+luci-theme-bootstrap/+luci-theme-maofan/g' "$f"
done

# 清除 feeds update 阶段生成的不完整包信息缓存，强制 make defconfig 重新扫描
rm -f tmp/.packageinfo
./scripts/feeds install -a

# 2d) 猫饭主题：每次构建强制使用从官方源码仓库拉取的最新版本
#     移除 kenzo feed 中的同名包链接，避免与 package/maofan 重复定义
[ -n "${MAOFAN_SRC:-}" ] && [ -d "$MAOFAN_SRC/packages/luci-theme-maofan" ] || {
    echo "::error::未获取到最新猫饭主题源码（MAOFAN_SRC 无效）"; exit 1
}
for pkg in luci-theme-maofan luci-app-maofan maofan-data maofan-stun; do
    find package/feeds -maxdepth 2 -type l -name "$pkg" -delete 2>/dev/null || true
done
rm -rf package/maofan
mkdir -p package/maofan
cp -a "$MAOFAN_SRC/packages/." package/maofan/
echo "猫饭主题源码：$(cat "$MAOFAN_SRC/.maofan-commit" 2>/dev/null || echo unknown)"
grep -h '^PKG_VERSION:=' package/maofan/*/Makefile | sort -u

# 3) 把自定义包（含集成最新官方二进制的 EasyTier）和 rootfs overlay 合入源码树
#    移除 feeds 中的同名包链接，避免与 package/custom 重复定义
for pkg in easytier luci-app-easytier; do
    find package/feeds -maxdepth 2 -type l -name "$pkg" -delete 2>/dev/null || true
done
if [ -d "$CFG/custom-packages" ] && [ -n "$(ls -A "$CFG/custom-packages" 2>/dev/null)" ]; then
    mkdir -p "$SRC/package/custom"
    cp -a "$CFG/custom-packages/." "$SRC/package/custom/"
    ./scripts/feeds install -a -p custom 2>/dev/null || true
fi
if [ -d "$CFG/files" ]; then
    mkdir -p "$SRC/files"
    cp -a "$CFG/files/." "$SRC/files/"
fi

# 4) 生成 profile 收敛层：先关闭上游所有 an7581 device，再只打开指定的 5 个
#    上游 pbs05/ponwrt 无独立 HG5582A profile；HG5582A 与 HG5382A 通刷，
#    此处注入复用 HG5382A 设备树/分区/镜像定义的别名，产出独立命名的 HG5582A 固件
if ! grep -q '^TARGET_DEVICES += fiberhome_hg5582a$' target/linux/airoha/image/an7581.mk; then
    cat >> target/linux/airoha/image/an7581.mk <<'EOF'

define Device/fiberhome_hg5582a
  $(call Device/fiberhome_hg5382a)
  DEVICE_MODEL := HG5582A
endef
TARGET_DEVICES += fiberhome_hg5582a
EOF
fi
PROFILES_TMP="$(mktemp)"
mapfile -t WANTED < <(grep -vE '^\s*(#|$)' "$CFG/config/profiles.txt" | tr -d '\r')
grep -oE 'CONFIG_TARGET_DEVICE_airoha_an7581_DEVICE_[A-Za-z0-9_.-]+' \
    configs/an7581.config | sort -u | while read -r sym; do
    printf '# %s is not set\n' "$sym" >> "$PROFILES_TMP"
done
for p in "${WANTED[@]}"; do
    sym="CONFIG_TARGET_DEVICE_airoha_an7581_DEVICE_${p}"
    sed -i "/^# ${sym} is not set$/d" "$PROFILES_TMP"
    printf '%s=y\nCONFIG_TARGET_DEVICE_PACKAGES_airoha_an7581_DEVICE_%s=""\n' "$sym" "$p" >> "$PROFILES_TMP"
done

# 5) kconfig.pl 链式合并（后者覆盖前者）
./scripts/kconfig.pl + + + + \
    configs/an7581.config \
    configs/release.config \
    "$PROFILES_TMP" \
    "$CFG/config/build.config" \
    "$CFG/config/packages.config" > .config

echo "===== 修补后的 airoha-ponctl/Makefile 关键行 ====="
grep -nE 'PKG_BUILD_DEPENDS|rust-package.mk|DEPENDS:=' feeds/pon_userspace/airoha-ponctl/Makefile 2>/dev/null || true
echo "===== 合并后 .config 中的 PON 项（defconfig 前）====="
grep -E '^CONFIG_PACKAGE_(airoha-ponctl|airoha-pond|luci-app-pon)=y' .config || true

rm -f tmp/.packageinfo
make defconfig

echo "===== tmp/.config-package.in 中的 PACKAGE_airoha-ponctl ====="
grep -A 8 '^config PACKAGE_airoha-ponctl$' tmp/.config-package.in 2>/dev/null || echo "未找到该符号"

# 6) 默认 LAN 固定为 192.168.1.1（覆盖 config_generate 与 failsafe 默认值）
sed -i \
    -e 's/192\.168\.18\.1/192.168.1.1/g' \
    -e 's/192\.168\.18\.255/192.168.1.255/g' \
    -e 's|lan) ipad=${ipaddr:-"[^"]*"} ;;|lan) ipad=${ipaddr:-"192.168.1.1"} ;;|' \
    package/base-files/files/bin/config_generate

# 6a) root 帐号密码留空：
#     - 规范化 base-files 的 /etc/shadow root 行（上游为 8 字段，补为标准 9 字段空密码）
#     - 禁用上游 50-root-passwd（避免 board.json 中的 credentials 写入默认密码）
if [ -f package/base-files/files/etc/shadow ]; then
    sed -i 's|^root:[^:]*:.*|root::0:0:99999:7:::|' package/base-files/files/etc/shadow
fi
if [ -f package/base-files/files/etc/uci-defaults/50-root-passwd ]; then
    cat > package/base-files/files/etc/uci-defaults/50-root-passwd <<'EOF'
# 本工程要求 root 密码留空：禁用上游按 board.json 设置默认密码的逻辑
exit 0
EOF
fi

# 7) 再次应用编译开关以防 defconfig 重算（仅本次构建生效）
./scripts/kconfig.pl + .config "$CFG/config/build.config" > .config.new
mv .config.new .config

# 8) LuCI 菜单按中文标题字数升序排列（参考 Opnwall/Gemtek-Build）
python3 "$CFG/scripts/menu.py" "$SRC" | tee "$RUNNER_TEMP/menu-sort.log"
cp -f "$SRC/menu-plan.json" "$RUNNER_TEMP/menu-plan.json" 2>/dev/null || true

echo "===== 配置生成完成：启用机型 ====="
grep '^CONFIG_TARGET_DEVICE_airoha_an7581_DEVICE_.*=y$' .config
echo "===== 主题 ====="
grep '^CONFIG_PACKAGE_luci-theme-.*=y$' .config
echo "===== 动态 DNS / SSR / EasyTier ====="
grep -E '^CONFIG_PACKAGE_(luci-app-ddns|ddns-scripts|luci-app-ssr-plus|easytier|luci-app-easytier)' .config
echo "===== 上游 PON / Rust ====="
grep -E '^CONFIG_(PACKAGE_(airoha-ponctl|airoha-pond|kmod-airoha-xpon|kmod-airoha-pon-frontend|luci-app-pon)|USE_RUST_(TOOLCHAIN|PREBUILT))=' .config

cp -f .config "$RUNNER_TEMP/config.full"
rm -f "$PROFILES_TMP"
