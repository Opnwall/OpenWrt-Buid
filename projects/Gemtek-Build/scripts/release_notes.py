#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""根据编译产物 zip 生成 GitHub Release 说明（与 BE6500-Build 同格式）。

用法: python3 scripts/release_notes.py <artifacts-dir> <output-md>
"""
import datetime
import os
import pathlib
import re
import sys
import tempfile
import zipfile
from urllib.parse import quote

ORDER = ("xr1710g", "xg2010g")
MODEL_NAME = {"xr1710g": "Gemtek XR1710G", "xg2010g": "Gemtek XG2010G"}
WARNING = {
    "xr1710g": "仅适用于原厂 U-Boot + chainloader，切勿刷写 UBI 布局镜像。",
    "xg2010g": "需配合 naoki66/uboot-an758x 引导。",
}


def read_text(path, default=""):
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return default


def parse_manifest(path):
    pkgs = {}
    for line in read_text(path).splitlines():
        m = re.match(r"^([A-Za-z0-9_.+-]+)\s+-\s+(.+)$", line.strip())
        if m:
            pkgs[m.group(1)] = m.group(2)
    return pkgs


def kernel_version(pkgs):
    ver = pkgs.get("kernel", "")
    return re.split(r"[~\-]", ver, maxsplit=1)[0] if ver else "未知"


def target_name(config):
    m = re.search(r"^CONFIG_TARGET_(\w+)_(\w+)=y$", config, re.M)
    return f"{m.group(1)}/{m.group(2)}" if m else "airoha/an7581"


def short_sha(sha):
    return sha.strip()[:12] if sha.strip() else "未知"


def format_feeds(text, source_sha):
    lines = [f"openwrt {source_sha}"]
    for line in text.splitlines():
        m = re.match(r"^src-git\s+(\S+)\s+(\S+?)(?:\^([0-9a-f]+))?\s*$", line.strip())
        if m:
            feed, uri, rev = m.groups()
            lines.append(f"feeds/{feed} {rev or uri}")
    return lines


def collect(root, zip_name):
    pkgs = parse_manifest(next(root.glob("*.manifest"), pathlib.Path()))
    config = read_text(root / "config.buildinfo")
    version_info = read_text(root / "version.buildinfo").strip()
    source_sha = read_text(root / "source-version.txt").strip()
    sums = read_text(root / "SHA256SUMS")
    images = []
    for img in sorted(root.glob("*.itb")):
        m = re.search(rf"^([0-9a-f]{{64}})\s+\*?(?:\./)?{re.escape(img.name)}$", sums, re.M)
        images.append((img.name, img.stat().st_size, m.group(1) if m else ""))
    dist = re.search(r'^CONFIG_VERSION_DIST="([^"]*)"', config, re.M)
    return {
        "packages": pkgs,
        "kernel": kernel_version(pkgs),
        "firmware_version": version_info or "未知",
        "target": target_name(config),
        "dist": dist.group(1) if dist else "",
        "feeds": format_feeds(read_text(root / "feeds.buildinfo"), source_sha),
        "source_sha": source_sha,
        "images": images,
        "zip": zip_name,
    }


def render(records, repo, server, tag, build_no, run_number="", run_id=""):
    lines = []
    for device in ORDER:
        if device not in records:
            continue
        r = records[device]
        pkgs = r["packages"]
        luci = {k: v for k, v in pkgs.items() if k.startswith("luci-")}
        now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
        build_time = now.strftime("%Y-%m-%d %H:%M:%S UTC+8")
        fw = r["firmware_version"]
        if r["dist"]:
            fw = f"{r['dist']} {fw}"
        download = f"{server}/{repo}/releases/download/{quote(tag, safe='')}/{quote(r['zip'], safe='')}"
        lines += [
            f"## {MODEL_NAME[device]} OpenWrt 固件",
            "",
            "### 版本信息",
            "",
            "| 项目 | 信息 |",
            "| --- | --- |",
            f"| 固件版本 | `{fw}` |",
            f"| 内核版本 | `{r['kernel']}` |",
            f"| 目标平台 | `{r['target']}`（{MODEL_NAME[device]}） |",
            f"| 构建编号 | `{build_no}` |",
            f"| 构建时间 | {build_time} |",
            f"| 集成软件包 | {len(pkgs)} 个（含 {len(luci)} 个 LuCI 组件） |",
            f"| OpenWrt 源码 | `{short_sha(r['source_sha'])}` |",
            "",
            "<details>",
            "<summary>固件镜像与校验记录</summary>",
            "",
            "| 镜像 | 大小 | SHA256 |",
            "| --- | --- | --- |",
        ]
        for name, size, digest in r["images"]:
            lines.append(f"| `{name}` | {size / 1024 / 1024:.2f} MB | `{digest}` |")
        lines += [
            "",
            f"- 固件包下载：[{r['zip']}]({download})",
            "- 校验：解压后运行 `sha256sum -c SHA256SUMS`。",
        ]
        if r["source_sha"]:
            lines.append(f"- 上游源码：[{r['source_sha'][:8]}](https://github.com/naoki66/ImmortalWrt-for-Gemtek-brightspeed/commit/{r['source_sha']})")
        if run_id:
            lines.append(f"- 构建记录：[#{run_number or run_id}]({server}/{repo}/actions/runs/{run_id})")
        lines += [
            "",
            "</details>",
            "",
            "<details>",
            f"<summary>全部 LuCI 组件（{len(luci)} 个）</summary>",
            "",
            "```text",
        ]
        lines += [f"{name} - {ver}" for name, ver in sorted(luci.items())]
        lines += ["```", "", "</details>", ""]

        lines += [
            "<details>",
            "<summary>源码 Feed 版本（SSR 与猫饭主题每次编译自动拉取最新）</summary>",
            "",
            "```text",
        ]
        lines += r["feeds"]
        lines += ["```", "", "</details>", ""]

        lines += [
            "<details>",
            f"<summary>完整已安装软件包清单（{len(pkgs)} 个）</summary>",
            "",
            "```text",
        ]
        lines += [f"{name} - {ver}" for name, ver in sorted(pkgs.items())]
        lines += ["```", "", "</details>", ""]

        lines += [
            "---",
            "",
            "包含 `squashfs-sysupgrade` 镜像、`SHA256SUMS`、镜像校验记录与 `menu-plan.json`。",
            "默认主题为猫饭原版（保留原生 Bootstrap 可切换），LAN 地址 `192.168.1.1`，root 初始密码为空。",
            "",
            f"> ⚠️ {WARNING.get(device, '')}刷机前请备份原厂分区。",
            "",
        ]
    return "\n".join(lines)


def main():
    if len(sys.argv) != 3:
        sys.exit("用法: python3 scripts/release_notes.py <artifacts-dir> <output-md>")
    artifacts = pathlib.Path(sys.argv[1]).resolve()
    output = pathlib.Path(sys.argv[2])
    zips = sorted(artifacts.glob("GEMTEK-*.zip"))
    if not zips:
        sys.exit(f"未找到固件压缩包: {artifacts}/GEMTEK-*.zip")

    records = {}
    with tempfile.TemporaryDirectory(prefix="gemtek-notes-") as tmp:
        for zp in zips:
            m = re.match(r"GEMTEK-(\w+)-", zp.name)
            device = m.group(1).lower() if m else zp.stem.lower()
            dest = pathlib.Path(tmp) / device
            with zipfile.ZipFile(zp) as zf:
                zf.extractall(dest)
            folder = next((p for p in dest.iterdir() if p.is_dir()), dest)
            records[device] = collect(folder, zp.name)

    run_number = os.environ.get("GITHUB_RUN_NUMBER", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    run_attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    repo = os.environ.get("GITHUB_REPOSITORY", "Opnwall/Gemtek-Build")
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    tag = os.environ.get("RELEASE_TAG") or (
        f"gemtek-{now.strftime('%Y%m%d')}-{run_number}" if run_number
        else f"gemtek-{now.strftime('%Y%m%d')}")
    build_no = f"{run_id}-{run_attempt}" if run_id else (run_number or "本地构建")
    notes = render(records, repo, server, tag, build_no, run_number, run_id)

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(notes, encoding="utf-8")
    print(f"已生成 Release 说明: {output} ({len(notes.splitlines())} 行, {len(records)} 个机型)")


if __name__ == "__main__":
    main()
