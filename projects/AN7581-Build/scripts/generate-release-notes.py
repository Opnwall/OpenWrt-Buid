#!/usr/bin/env python3
"""根据 AN7581 编译产物生成 GitHub Release 说明（与 BE6500-Build 同格式）。

用法: python3 scripts/generate-release-notes.py <artifacts-dir> <output-md>
"""
import datetime
import json
import os
import re
import sys
from pathlib import Path


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def parse_manifest(path: Path) -> dict:
    pkgs = {}
    for line in read_text(path).splitlines():
        m = re.match(r"^([A-Za-z0-9_.+-]+)\s+-\s+(.+)$", line.strip())
        if m:
            pkgs[m.group(1)] = m.group(2)
    return pkgs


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
        sys.exit("用法: python3 scripts/generate-release-notes.py <artifacts-dir> <output-md>")
    out = Path(sys.argv[1]).resolve()
    target = Path(sys.argv[2])

    profiles_file = out / "profiles.json"
    if not profiles_file.is_file():
        sys.exit(f"未找到 profiles.json: {out}")
    profiles = json.loads(read_text(profiles_file))
    manifests = sorted(out.glob("*.manifest"))
    pkgs = parse_manifest(manifests[0]) if manifests else {}
    has_manifest = bool(pkgs)

    version_info = read_text(out / "version.buildinfo").strip()
    git_commit = profiles.get("git_commit", "")
    source_sha = git_commit or version_info
    kernel = profiles.get("linux_kernel", {}).get("version", "")
    if not kernel:
        kernel = re.split(r"[~\-]", pkgs.get("kernel", ""), maxsplit=1)[0] or "未知"
    target_name = profiles.get("target", "airoha/an7581")
    version_code = profiles.get("version_code") or version_info or "未知"
    firmware_version = f"PonWrt OpenWrt SNAPSHOT {version_code}" if not version_code.startswith("PonWrt") else version_code

    # profiles.json 中的默认包与机型专属包（无 manifest 时作为包清单兜底）
    profile_pkgs = set(profiles.get("default_packages", []))
    devices = []
    for key, entry in sorted(profiles.get("profiles", {}).items()):
        title = entry.get("titles", [{}])[0]
        label = " ".join(str(title.get(k, "")) for k in ("vendor", "model", "variant") if title.get(k))
        device_pkgs = set(entry.get("device_packages", []))
        profile_pkgs |= device_pkgs
        images = [(img.get("name", ""), img.get("size", 0), img.get("sha256", ""))
                  for img in entry.get("images", []) if img.get("name")]
        devices.append((label or key, sorted(device_pkgs), images))

    if has_manifest:
        luci = {k: v for k, v in pkgs.items() if k.startswith("luci-")}
    else:
        luci = {k: "见 profiles.json" for k in sorted(profile_pkgs) if k.startswith("luci-")}

    run_id = os.environ.get("GITHUB_RUN_ID", "")
    run_attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    build_no = f"{run_id}-{run_attempt}" if run_id else (os.environ.get("RELEASE_TAG") or "本地构建")
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    build_time = now.strftime("%Y-%m-%d %H:%M:%S UTC+8")
    pkg_count = len(pkgs) if has_manifest else len(profile_pkgs)

    lines = [
        "## PonWrt AN7581 OpenWrt 固件（5 机型）",
        "",
        "### 版本信息",
        "",
        "| 项目 | 信息 |",
        "| --- | --- |",
        f"| 固件版本 | `{firmware_version}` |",
        f"| 内核版本 | `{kernel}` |",
        f"| 目标平台 | `{target_name}`（HG5382A / HG5582A / HG5585F CT / XG-040G-MD UBI / ZN515XG-D） |",
        f"| 构建编号 | `{build_no}` |",
        f"| 构建时间 | {build_time} |",
        (f"| 集成软件包 | {pkg_count} 个（含 {len(luci)} 个 LuCI 组件） |" if has_manifest
         else f"| 集成软件包 | {pkg_count} 个基础与机型包（取自 `profiles.json`；完整清单待 `.manifest` 收录） |"),
        f"| OpenWrt 源码 | `{short_sha(source_sha)}` |",
        "",
        "<details>",
        "<summary>机型、镜像与校验记录</summary>",
        "",
        "| 机型 | 镜像 | 大小 | SHA256 |",
        "| --- | --- | --- | --- |",
    ]
    for label, _, images in devices:
        for name, size, digest in images:
            lines.append(f"| {label} | `{name}` | {size / 1024 / 1024:.2f} MB | `{digest}` |")
    lines += [
        "",
        "校验：在产物目录运行 `sha256sum -c sha256sums.txt`。",
        "",
        "</details>",
        "",
        "<details>",
        (f"<summary>全部 LuCI 组件（{len(luci)} 个）</summary>" if has_manifest
         else "<summary>全部 LuCI 组件（待收录）</summary>"),
        "",
    ]
    if has_manifest:
        lines += ["```text"]
        lines += [f"{name} - {ver}" for name, ver in sorted(luci.items())]
        lines += ["```"]
    else:
        lines += ["本次 Release 产物未附带 `.manifest`，已调整编译流程在后续版本自动收录完整软件包清单。"]
    lines += ["", "</details>", ""]

    feeds = format_feeds(read_text(out / "feeds.buildinfo"), source_sha)
    if feeds:
        lines += [
            "<details>",
            "<summary>源码 Feed 版本（猫饭主题与 EasyTier 每次编译自动拉取最新）</summary>",
            "",
            "```text",
        ]
        lines += feeds
        lines += ["```", "", "</details>", ""]

    lines += [
        "<details>",
        f"<summary>完整已安装软件包清单（{pkg_count} 个"
        + ("" if has_manifest else "，来自 profiles.json 汇总") + "）</summary>",
        "",
        "```text",
    ]
    if has_manifest:
        lines += [f"{name} - {ver}" for name, ver in sorted(pkgs.items())]
    else:
        lines += sorted(profile_pkgs)
    lines += ["```", "", "</details>", ""]

    lines += [
        "<details>",
        "<summary>各机型专属包</summary>",
        "",
        "```text",
    ]
    for label, dpkgs, _ in devices:
        lines.append(f"# {label}")
        lines += dpkgs
    lines += ["```", "", "</details>", ""]

    lines += [
        "---",
        "",
        f"上游源码：`pbs05/ponwrt@{short_sha(source_sha)}`；PON 配置与驱动沿用上游 PonWrt 自带源码。",
        "猫饭主题与 EasyTier 2.7.2 官方 aarch64 二进制每次编译自动拉取最新；SSR Plus+ 与动态 DNS 已集成。",
        "菜单按中文标题字数升序（无线置于路由上面，不含系统下「插件」）；无线国家代码 US、5G 频宽 160MHz。",
        "默认 LAN 地址 `192.168.1.1`，root 初始密码为空，cpufreq 最大频率 1000000。",
        "",
        "> 仅保留最近 3 次编译成果。",
        "",
    ]
    target.write_text("\n".join(lines), encoding="utf-8")
    print(f"已生成 Release 说明: {target} ({len(lines)} 行, {len(devices)} 个机型, manifest={'有' if has_manifest else '无'})")


if __name__ == "__main__":
    main()
