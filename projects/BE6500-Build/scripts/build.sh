#!/usr/bin/env bash
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
source_dir="$repo/openwrt"
output="$repo/output"
jobs="${BUILD_JOBS:-$(nproc)}"
mkdir -p "$output"
test ! -e "$source_dir"
mapfile -t upstream < "$repo/configs/source-revisions.txt"
git init "$source_dir"
cd "$source_dir"
git remote add origin "${upstream[0]}"
git fetch --depth 1 origin "${upstream[1]}"
git checkout --detach FETCH_HEAD
test "$(git rev-parse HEAD)" = "${upstream[1]}"
cp "$repo/configs/feeds.conf" feeds.conf
cp -a "$repo/overlay/." .
./scripts/feeds update -a
{
  echo "openwrt $(git rev-parse HEAD)"
} > "$output/feed-revisions.txt"
while read -r kind feed uri; do
  test "$kind" = src-git
  rev=$(git -C "feeds/$feed" rev-parse HEAD)
  if [[ "$uri" == *^* ]]; then
    test "$rev" = "${uri##*^}"
    echo "[$feed] 锁定版本 $rev"
  else
    echo "[$feed] 自动拉取最新版本 $rev"
  fi
  echo "feeds/$feed $rev" >> "$output/feed-revisions.txt"
  if [[ "$feed" != extras ]]; then
    ./scripts/feeds install -a -p "$feed"
  fi
done < feeds.conf
./scripts/feeds install -p extras luci-app-autoreboot luci-app-cpufreq luci-app-diskman luci-app-ramfree
cp "$repo/configs/be6500.config" .config
make defconfig
for symbol in TARGET_qualcommbe_ipq53xx_DEVICE_glinet_gl-be6500 PACKAGE_kmod-nft-fullcone PACKAGE_luci-app-ddns PACKAGE_ddns-scripts-cloudflare PACKAGE_luci-app-ssr-plus PACKAGE_luci-theme-maofan PACKAGE_luci-theme-bootstrap; do
  grep -Fxq "CONFIG_${symbol}=y" .config
done
make download -j "$jobs"
make -j "$jobs" V=w
target=bin/targets/qualcommbe/ipq53xx
mkdir -p "$output/images"
cp "$target"/*gl-be6500-squashfs-{factory,sysupgrade}.bin "$target"/*gl-be6500.manifest "$target"/{config,feeds,version}.buildinfo "$target"/profiles.json "$output/images/"
for pkg in kmod-nft-fullcone ddns-scripts-cloudflare luci-app-ddns luci-app-ssr-plus luci-theme-maofan luci-theme-bootstrap; do
  grep -q "^$pkg - " "$output"/images/*.manifest
done
if grep -Eq '^luci-app-online-hosts([[:space:]]|$)' "$output"/images/*.manifest; then
  echo 'Unexpected online hosts package in BE6500 image' >&2
  exit 1
fi
python3 "$repo/scripts/verify-image.py" "$output"
cp "$output/image-verification.json" "$output/images/"
cp "$output/feed-revisions.txt" "$output/images/"
(cd "$output/images" && sha256sum ./*.bin > SHA256SUMS)
python3 "$repo/scripts/generate-release-notes.py" "$output/images"
