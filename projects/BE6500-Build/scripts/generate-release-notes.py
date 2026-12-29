#!/usr/bin/env python3
"""Generate GitHub Release notes from OpenWrt build artifacts."""

import argparse
import os
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def parse_manifest(path: Path) -> dict[str, str]:
    packages = {}
    for line in read_text(path).splitlines():
        m = re.match(r"^([A-Za-z0-9_.+-]+)\s+-\s+(.+)$", line.strip())
        if m:
            packages[m.group(1)] = m.group(2)
    return packages


def parse_revisions(path: Path) -> dict[str, str]:
    revisions = {}
    for line in read_text(path).splitlines():
        parts = line.split()
        if len(parts) == 2:
            revisions[parts[0]] = parts[1]
    return revisions


def kernel_version(packages: dict[str, str]) -> str:
    ver = packages.get("kernel", "")
    # e.g. 6.18.66~5271fa2fc4cc82d32423faaf503478b4-r1 -> 6.18.66
    return re.split(r"[~\-]", ver, maxsplit=1)[0] if ver else "未知"


def target_name(config_buildinfo: str) -> str:
    m = re.search(r"^CONFIG_TARGET_([a-z0-9]+)_([a-z0-9]+)=y$", config_buildinfo, re.M)
    if m:
        return f"{m.group(1)}/{m.group(2)}"
    return "qualcommbe/ipq53xx"


def short_sha(sha: str) -> str:
    return sha[:12] if sha else "未知"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("images_dir", nargs="?", default="output/images")
    parser.add_argument("--output", help="输出文件路径，默认 <images_dir>/release-notes.md")
    args = parser.parse_args()

    images = Path(args.images_dir)
    if not images.is_dir():
        print(f"目录不存在: {images}", file=sys.stderr)
        return 1

    manifests = sorted(images.glob("*.manifest"))
    if not manifests:
        print(f"未找到 manifest 文件: {images}", file=sys.stderr)
        return 1

    packages = parse_manifest(manifests[0])
    revisions = parse_revisions(images / "feed-revisions.txt")
    buildinfo = read_text(images / "version.buildinfo").strip()
    config_buildinfo = read_text(images / "config.buildinfo")

    if buildinfo.startswith("r0-"):
        firmware_version = f"OpenWrt SNAPSHOT {buildinfo}"
    elif buildinfo:
        firmware_version = f"OpenWrt {buildinfo}"
    else:
        firmware_version = "未知"
    kernel = kernel_version(packages)
    target = target_name(config_buildinfo)
    total_packages = len(packages)
    luci_packages = {k: v for k, v in packages.items() if k.startswith("luci-")}

    tz = timezone(timedelta(hours=8))
    build_time = datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S UTC+8")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    run_attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    build_no = f"{run_id}-{run_attempt}" if run_id else "本地构建"

    lines = [
        "## GL-BE6500 OpenWrt 固件",
        "",
        "### 版本信息",
        "",
        "| 项目 | 信息 |",
        "| --- | --- |",
        f"| 固件版本 | `{firmware_version}` |",
        f"| 内核版本 | `{kernel}` |",
        f"| 目标平台 | `{target}`（GL-BE6500） |",
        f"| 构建编号 | `{build_no}` |",
        f"| 构建时间 | {build_time} |",
        f"| 集成软件包 | {total_packages} 个（含 {len(luci_packages)} 个 LuCI 组件） |",
        f"| OpenWrt 源码 | `{short_sha(revisions.get('openwrt', ''))}` |",
        "",
        "<details>",
        f"<summary>全部 LuCI 组件（{len(luci_packages)} 个）</summary>",
        "",
        "```text",
    ]
    lines += [f"{name} - {ver}" for name, ver in sorted(luci_packages.items())]
    lines += ["```", "", "</details>", ""]

    lines += [
        "<details>",
        "<summary>源码 Feed 版本（SSR 与猫饭主题每次编译自动拉取最新）</summary>",
        "",
        "```text",
    ]
    lines += read_text(images / "feed-revisions.txt").strip().splitlines()
    lines += ["```", "", "</details>", ""]

    lines += [
        "<details>",
        f"<summary>完整已安装软件包清单（{total_packages} 个）</summary>",
        "",
        "```text",
    ]
    lines += [f"{name} - {ver}" for name, ver in sorted(packages.items())]
    lines += ["```", "", "</details>", ""]

    lines += [
        "---",
        "",
        "包含 `factory`、`sysupgrade` 镜像、`SHA256SUMS` 与镜像校验记录。",
        "默认主题为猫饭原版（保留原生 Bootstrap 可切换），LAN 地址 `192.168.1.1`，root 初始密码为空。",
        "",
    ]

    out = Path(args.output) if args.output else images / "release-notes.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"已生成 Release 说明: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
