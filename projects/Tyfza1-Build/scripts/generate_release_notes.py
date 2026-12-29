#!/usr/bin/env python3
"""根据 TYFZA1 编译产物 zip 生成 GitHub Release 说明（与 BE6500-Build 同格式）。

用法: python3 scripts/generate_release_notes.py <firmware_dir> <output_md>
"""
import os
import re
import sys
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

MODEL_NAME = {"4ge": "TYFZA1 4GE（四千兆）", "2p5g": "TYFZA1 2.5G"}
PRIMARY = "2p5g"


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def parse_manifest(path: Path) -> dict:
    pkgs = {}
    for line in read_text(path).splitlines():
        m = re.match(r"^([A-Za-z0-9_.+-]+)\s+-\s+(.+)$", line.strip())
        if m:
            pkgs[m.group(1)] = m.group(2)
    return pkgs


def kernel_version(pkgs: dict) -> str:
    ver = pkgs.get("kernel", "")
    return re.split(r"[~\-]", ver, maxsplit=1)[0] if ver else "未知"


def format_feeds(feeds_text: str, source_sha: str) -> list:
    lines = [f"openwrt {source_sha}"]
    for line in feeds_text.splitlines():
        m = re.match(r"^src-git\s+(\S+)\s+\S+\^([0-9a-f]+)\s*$", line.strip())
        if m:
            lines.append(f"feeds/{m.group(1)} {m.group(2)}")
    return lines


def short_sha(sha: str) -> str:
    return sha.strip()[:12] if sha.strip() else "未知"


def collect(root: Path, zip_name: str) -> dict:
    manifest = next(root.glob("*.manifest"), None)
    pkgs = parse_manifest(manifest)
    sums = read_text(root / "SHA256SUMS")
    images = []
    for img in sorted(root.glob("*.itb")):
        m = re.search(rf"^([0-9a-f]{{64}})\s+\*?(?:\./)?{re.escape(img.name)}$", sums, re.M)
        images.append((img.name, img.stat().st_size, m.group(1) if m else ""))
    return {
        "packages": pkgs,
        "kernel": kernel_version(pkgs),
        "firmware_version": read_text(root / "version.buildinfo").strip() or "未知",
        "source_sha": read_text(root / "source-version.txt").strip(),
        "config": read_text(root / "config.buildinfo"),
        "feeds": format_feeds(read_text(root / "feeds.buildinfo"),
                              read_text(root / "source-version.txt").strip()),
        "hardware_sources": read_text(root / "hardware-source-versions.txt").strip(),
        "images": images,
        "zip": zip_name,
    }


def render(records: dict, build_no: str) -> str:
    main = records.get(PRIMARY) or next(iter(records.values()))
    pkgs = main["packages"]
    luci = {k: v for k, v in pkgs.items() if k.startswith("luci-")}
    firmware_version = main["firmware_version"]
    if firmware_version.startswith("r0-"):
        firmware_version = f"OpenWrt SNAPSHOT {firmware_version}"
    elif not firmware_version.startswith("OpenWrt"):
        firmware_version = f"OpenWrt {firmware_version}"
    config = main["config"]
    m = re.search(r"^CONFIG_TARGET_(\w+)_(\w+)=y$", config, re.M)
    target = f"{m.group(1)}/{m.group(2)}" if m else "taurus/generic"
    models = " / ".join(MODEL_NAME.get(k, k) for k in sorted(records, reverse=True))
    counts = "、".join(f"{MODEL_NAME.get(k, k)} {len(v['packages'])} 个"
                      for k, v in sorted(records.items(), key=lambda x: x[0], reverse=True))
    now = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S UTC+8")

    lines = [
        "## TYFZA1 OpenWrt 固件",
        "",
        "### 版本信息",
        "",
        "| 项目 | 信息 |",
        "| --- | --- |",
        f"| 固件版本 | `{firmware_version}` |",
        f"| 内核版本 | `{main['kernel']}` |",
        f"| 目标平台 | `{target}`（{models}） |",
        f"| 构建编号 | `{build_no}` |",
        f"| 构建时间 | {now} |",
        f"| 集成软件包 | {len(pkgs)} 个（含 {len(luci)} 个 LuCI 组件）；{counts} |",
        f"| OpenWrt 源码 | `{short_sha(main['source_sha'])}` |",
        "",
        "<details>",
        "<summary>机型、镜像与校验记录</summary>",
        "",
        "| 机型 | 镜像 | 大小 | SHA256 |",
        "| --- | --- | --- | --- |",
    ]
    for key in sorted(records, reverse=True):
        r = records[key]
        for name, size, digest in r["images"]:
            lines.append(f"| {MODEL_NAME.get(key, key)} | `{name}` | {size / 1024 / 1024:.2f} MB | `{digest}` |")
    lines += [
        "",
        f"每个 `TYFZA1-*.zip` 内含对应机型的镜像、`SHA256SUMS`、`.manifest`、`config.buildinfo`、"
        "`feeds.buildinfo`、`version.buildinfo`、`final.config` 与 `menu-plan.json`。",
        "解压后运行 `sha256sum -c SHA256SUMS` 校验。",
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
        "<summary>源码 Feed 版本（各源码按锁定版本构建，猫饭主题每次编译拉取上游最新 Release）</summary>",
        "",
        "```text",
    ]
    lines += main["feeds"]
    lines += ["```", "", "</details>", ""]

    if main["hardware_sources"]:
        lines += [
            "<details>",
            "<summary>硬件定制源码版本</summary>",
            "",
            "```text",
        ]
        lines += main["hardware_sources"].splitlines()
        lines += ["```", "", "</details>", ""]

    lines += [
        "<details>",
        f"<summary>完整已安装软件包清单（{len(pkgs)} 个，以 {MODEL_NAME.get(PRIMARY, PRIMARY)} 为例）</summary>",
        "",
        "```text",
    ]
    lines += [f"{name} - {ver}" for name, ver in sorted(pkgs.items())]
    lines += ["```", "", "</details>", ""]

    lines += [
        "---",
        "",
        "包含 4GE 与 2.5G 两款机型的 `initramfs-recovery`、`squashfs-sysupgrade` 镜像、`SHA256SUMS` 与镜像校验记录。",
        "默认主题为猫饭原版（保留原生 Bootstrap 可切换），LAN 地址 `192.168.1.1`，root 初始密码为空。",
        "已移除指定 RTL9617C 页面与「系统 > 插件」；二级菜单按中文标题字数升序排列（详见 zip 内 `menu-plan.json`）。",
        "需要论坛 rtl9617c/taurus 对应引导及独立 factory 卷布局，刷机前请备份原厂分区。",
        "",
    ]
    return "\n".join(lines)


def main():
    if len(sys.argv) != 3:
        sys.exit("用法: python3 scripts/generate_release_notes.py <firmware_dir> <output_md>")
    firmware_dir = Path(sys.argv[1]).resolve()
    output = Path(sys.argv[2])
    zips = sorted(firmware_dir.glob("TYFZA1-*.zip"))
    if not zips:
        sys.exit(f"未找到固件压缩包: {firmware_dir}/TYFZA1-*.zip")

    records = {}
    with tempfile.TemporaryDirectory(prefix="tyfza1-notes-") as tmp:
        for zp in zips:
            m = re.match(r"TYFZA1-(\w+)-", zp.name)
            key = m.group(1).lower() if m else zp.stem.lower()
            dest = Path(tmp) / key
            with zipfile.ZipFile(zp) as zf:
                zf.extractall(dest)
            records[key] = collect(dest, zp.name)

    run_id = os.environ.get("GITHUB_RUN_ID", "")
    run_attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    run_number = os.environ.get("GITHUB_RUN_NUMBER", "")
    zip_run = re.search(r"-(\d+)\.zip$", zips[0].name)
    build_no = (f"{run_id}-{run_attempt}" if run_id else
                (run_number or (zip_run.group(1) if zip_run else "本地构建")))
    notes = render(records, build_no)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(notes, encoding="utf-8")
    print(f"已生成 Release 说明: {output} ({len(notes.splitlines())} 行, {len(records)} 个机型)")


if __name__ == "__main__":
    main()
