#!/usr/bin/env bash
# 收集 5 个 AN7581 机型的全部镜像并生成校验和。
# 用法：bash scripts/collect-artifacts.sh <源码目录> <输出目录> <本工程根目录>
set -euo pipefail

SRC="${1:?用法: collect-artifacts.sh <源码目录> <输出目录> <配置目录>}"
OUT="${2:?用法: collect-artifacts.sh <源码目录> <输出目录> <配置目录>}"
CFG="${3:?用法: collect-artifacts.sh <源码目录> <输出目录> <配置目录>}"
BIN="$SRC/bin/targets/airoha/an7581"

[ -d "$BIN" ] || { echo "::error::找不到产物目录 $BIN"; exit 1; }
mkdir -p "$OUT"

WANTED=()
while IFS= read -r line; do
    [ -z "$line" ] && continue
    case "$line" in \#*) continue ;; esac
    WANTED+=("$line")
done < <(tr -d '\r' < "$CFG/config/profiles.txt")

# 严格校验 profiles.json：必须恰好是这 5 个机型
python3 - "$BIN/profiles.json" "${WANTED[@]}" <<'PY' || exit 1
import json, sys
with open(sys.argv[1]) as fh:
    got = sorted(json.load(fh).get("profiles", {}).keys())
want = sorted(sys.argv[2:])
if got != want:
    print(f"::error::profiles.json 机型不匹配：实际 {got}，期望 {want}", file=sys.stderr)
    sys.exit(1)
print(f"OK: profiles.json 恰好包含 {len(got)} 个目标机型")
PY

# 严格校验关键包已实际打包成 .apk（防止上游空操作或静默跳过导致固件缺功能）
python3 - "$SRC/bin/packages" <<'PY' || exit 1
import glob, os, sys
root = sys.argv[1]
apk_files = [os.path.basename(p) for p in glob.glob(root + '/*/*/*.apk')]
# 只按「包名-」前缀匹配，兼容版本号中含 '-' 或 '~' 以及子包（如 shadowsocksr-libev-ssr-redir）
required = [
    'airoha-ponctl', 'airoha-pond', 'airoha-pon-debug', 'luci-app-pon',
    'luci-theme-maofan', 'luci-app-maofan', 'maofan-data', 'maofan-stun',
    'luci-app-ddns', 'ddns-scripts',
    'luci-app-ssr-plus', 'shadowsocksr-libev', 'xray-core', 'chinadns-ng',
    'easytier', 'luci-app-easytier', 'luci-i18n-easytier-zh-cn',
]
missing = [pkg for pkg in required
           if not any(f.startswith(pkg + '-') for f in apk_files)]
if missing:
    print('::error::关键包未产出 apk：' + ', '.join(missing), file=sys.stderr)
    sys.exit(1)
print(f'OK: {len(required)} 个关键包均已产出 apk（共 {len(apk_files)} 个 apk 文件）')
PY

# 以 profiles.json 中每个机型的 images 清单为权威依据复制镜像
# （OpenWrt 镜像名形如 openwrt-airoha_an7581-<profile>-sysupgrade.itb，不能按 profile 前缀匹配）
python3 - "$BIN/profiles.json" "$OUT" "${WANTED[@]}" <<'PY' || exit 1
import json, os, shutil, sys
bin_dir, out_dir = sys.argv[1], sys.argv[2]
want = sys.argv[3:]
with open(bin_dir) as fh:
    profiles = json.load(fh).get("profiles", {})
for p in want:
    entry = profiles.get(p)
    if not entry:
        print(f"::error::profiles.json 缺少机型 {p}", file=sys.stderr)
        sys.exit(1)
    images = entry.get("images", [])
    names = [img["name"] for img in images if img.get("name")]
    if not any("sysupgrade" in (img.get("type", "") + img.get("name", "")) for img in images):
        print(f"::error::机型 {p} 缺少 sysupgrade 镜像", file=sys.stderr)
        sys.exit(1)
    if not names:
        print(f"::error::机型 {p} 的 images 清单为空", file=sys.stderr)
        sys.exit(1)
    for name in sorted(set(names)):
        src = os.path.join(os.path.dirname(bin_dir), name)
        if not os.path.isfile(src):
            print(f"::error::找不到镜像文件 {src}", file=sys.stderr)
            sys.exit(1)
        shutil.copy2(src, os.path.join(out_dir, name))
        print(f"  + {name} ({os.path.getsize(src)} 字节)")
PY

for extra in profiles.json config.buildinfo feeds.buildinfo version.buildinfo; do
    [ -f "$BIN/$extra" ] && cp -f "$BIN/$extra" "$OUT/"
done
for manifest in "$BIN"/*.manifest; do
    [ -f "$manifest" ] && cp -f "$manifest" "$OUT/"
done
[ -f "$SRC/.config" ] && cp -f "$SRC/.config" "$OUT/config.full"

(cd "$OUT" && sha256sum ./* 2>/dev/null | grep -v 'sha256sums.txt' > sha256sums.txt)
echo "收集完成：$(ls -1 "$OUT" | wc -l) 个文件 -> $OUT"
