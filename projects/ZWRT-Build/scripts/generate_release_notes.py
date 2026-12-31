#!/usr/bin/env python3
"""根据 ZWRT 发布产物生成 GitHub Release 说明（与 BE6500-Build 同格式）。

用法: python3 scripts/generate_release_notes.py <release-final-dir> <output-md>
可选环境变量: SOURCE_SHA（OpenWrt 上游短 SHA，未找到 version.buildinfo 时使用）
"""
import datetime
import os
import re
import sys
from pathlib import Path

DEVICES = ("SG350H", "F7005MV3", "G7615AV5", "G7715V5", "G7615V1", "HX5-FM1Pro")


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
    return re.split(r"[~\-]", ver, maxsplit=1)[0] if ver else ""


def short_sha(sha: str) -> str:
    return sha.strip()[:12] if sha.strip() else "未知"


def format_feeds(text: str, source_sha: str) -> list:
    lines = [f"openwrt {source_sha}"] if source_sha else []
    for line in text.splitlines():
        m = re.match(r"^src-git\s+(\S+)\s+(\S+?)(?:\^([0-9a-f]+))?\s*$", line.strip())
        if m:
            feed, uri, rev = m.groups()
            lines.append(f"feeds/{feed} {rev or uri}")
    return lines


def main():
    if len(sys.argv) != 3:
        sys.exit("用法: python3 scripts/generate_release_notes.py <release-final-dir> <output-md>")
    final = Path(sys.argv[1]).resolve()
    output = Path(sys.argv[2])
    if not final.is_dir():
        sys.exit(f"目录不存在: {final}")

    manifests = sorted(final.glob("*.manifest"))
    pkgs = parse_manifest(manifests[0]) if manifests else {}
    has_manifest = bool(pkgs)
    luci = {k: v for k, v in pkgs.items() if k.startswith("luci-")} if has_manifest else {}

    version_info = read_text(final / "version.buildinfo").strip()
    source_sha = os.environ.get("SOURCE_SHA", "").strip() or version_info
    kernel = kernel_version(pkgs) or "未提供（下轮自动收录）"
    firmware_version = f"OpenWrt SNAPSHOT {version_info}" if version_info else (
        f"OpenWrt SNAPSHOT {source_sha}" if source_sha else "未知")
    feeds = format_feeds(read_text(final / "feeds.buildinfo"), source_sha)

    # 从各设备 SHA256_MANIFEST-*.txt 提取镜像与哈希
    checksums = {}
    for line in read_text(final / "SHA256SUMS").splitlines():
        m = re.fullmatch(r"([0-9a-f]{64})\s+\*?(.+)", line.strip())
        if m:
            checksums[m.group(2)] = m.group(1)
    sizes_file = final / "asset-sizes.json"
    asset_sizes = {}
    if sizes_file.is_file():
        import json
        asset_sizes = json.loads(read_text(sizes_file))
    device_rows = []
    for device in DEVICES:
        mf = final / f"SHA256_MANIFEST-{device}.txt"
        if not mf.is_file():
            continue
        for line in read_text(mf).splitlines():
            m = re.fullmatch(r"([0-9a-f]{64})\s+\*?(.+)", line.strip())
            if not m:
                continue
            digest, name = m.groups()
            if name.startswith("zwrt-") and ("squashfs-sysupgrade" in name or "initramfs" in name):
                p = final / name
                bytes_size = p.stat().st_size if p.is_file() else asset_sizes.get(name)
                size = f"{bytes_size / 1024 / 1024:.2f} MB" if bytes_size else "-"
                device_rows.append((device, name, size, checksums.get(name, digest)))

    run_id = os.environ.get("GITHUB_RUN_ID", "")
    run_attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    build_no = os.environ.get("BUILD_NO", "") or (f"{run_id}-{run_attempt}" if run_id else "未提供")
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    build_time = now.strftime("%Y-%m-%d %H:%M:%S UTC+8")

    lines = [
        "## ZWRT 自动编译固件（6 设备）",
        "",
        "### 版本信息",
        "",
        "| 项目 | 信息 |",
        "| --- | --- |",
        f"| 固件版本 | `{firmware_version}` |",
        f"| 内核版本 | `{kernel}` |",
        "| 目标平台 | `zte/zx279133`、`zte/zx279132`（SG350H / F7005MV3 / G7615AV5 / G7715V5 / G7615V1 / HX5-FM1Pro） |",
        f"| 构建编号 | `{build_no}` |",
        f"| 构建时间 | {build_time} |",
        (f"| 集成软件包 | {len(pkgs)} 个（含 {len(luci)} 个 LuCI 组件） |" if has_manifest
         else "| 集成软件包 | 待收录（下轮编译自动补全 `.manifest`） |"),
        f"| OpenWrt 源码 | `{short_sha(source_sha)}` |",
        "",
        "<details>",
        "<summary>六设备镜像与校验记录</summary>",
        "",
        "| 设备 | 镜像 | 大小 | SHA256 |",
        "| --- | --- | --- | --- |",
    ]
    lines += [f"| {d} | `{n}` | {s} | `{h}` |" for d, n, s, h in device_rows]
    lines += [
        "",
        "总校验文件为 `SHA256SUMS`，各设备另有 `SHA256_MANIFEST-机型.txt` 与 `sha256sums-<profile>.txt`，刷机前请运行 `sha256sum -c SHA256SUMS` 校验。",
        "",
        "</details>",
        "",
        "<details>",
        (f"<summary>全部 LuCI 组件（{len(luci)} 个）</summary>" if has_manifest
         else "<summary>全部 LuCI 组件（待收录）</summary>"),
        "",
    ]
    if has_manifest:
        lines += ["```text"] + [f"{k} - {v}" for k, v in sorted(luci.items())] + ["```"]
    else:
        lines += ["本次 Release 产物未附带 `.manifest`，已调整编译流程在后续版本自动收录完整软件包清单。"]
    lines += ["", "</details>", ""]

    if feeds:
        lines += [
            "<details>",
            "<summary>源码 Feed 版本（猫饭主题每次编译拉取上游最新 Release）</summary>",
            "",
            "```text",
        ] + feeds + ["```", "", "</details>", ""]

    lines += [
        "<details>",
        (f"<summary>完整已安装软件包清单（{len(pkgs)} 个）</summary>" if has_manifest
         else "<summary>完整已安装软件包清单（待收录）</summary>"),
        "",
    ]
    if has_manifest:
        lines += ["```text"] + [f"{k} - {v}" for k, v in sorted(pkgs.items())] + ["```"]
    else:
        lines += ["本次 Release 产物未附带 `.manifest`，已调整编译流程在后续版本自动收录完整软件包清单。"]
    lines += ["", "</details>", ""]

    lines += [
        "---",
        "",
        "源码：`fxfall/ZWRT@master`；插件：prism（mihomo + sing-box ZXSEC 双核）、easytier 2.7.2（官方内置二进制）、猫饭主题（上游最新 Release）、ZTE NPU 硬件 SQM v5、ZMesh 跨平台组网、CPU 调频、ACME、DDNS、UPnP。",
        "默认主题为猫饭原版（保留原生 Bootstrap 可切换），LAN 地址 `192.168.1.1`，root 初始密码为空。",
        "",
        "> 仅保留最近 3 次编译成果。",
        "",
    ]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines), encoding="utf-8")
    print(f"已生成 Release 说明: {output} ({len(lines)} 行, {len(device_rows)} 条镜像记录, manifest={'有' if has_manifest else '无'})")


if __name__ == "__main__":
    main()
