#!/usr/bin/env python3
"""修复恢复的 dl/go-mod-cache 缓存中损坏/不完整的 Go 模块目录与 zip。

OpenWrt 构建会在 GOMODCACHE 下直接解压模块 zip 到 <module>@<version>/；
若上次构建或缓存保存时解压中断，残留的不完整目录会让 Go 误以为模块已就绪，
从而报出大量 "no required module provides package ..." 或缺失嵌入文件的错误。

策略：
1. 校验 cache/download 下的模块 zip（CRC），删除损坏的 zip 及对应 .ziphash，让 Go 重新下载；
2. 删除所有已解压的 <module>@<version>/ 目录，保留 cache/download 里的 zip，让构建阶段重新解压。
"""

import pathlib
import shutil
import sys
import zipfile


def repair(root: pathlib.Path) -> tuple[int, int]:
    if not root.is_dir():
        return 0, 0

    download = root / "cache" / "download"
    bad_zips = []
    if download.is_dir():
        for zp in sorted(download.rglob("*.zip")):
            try:
                with zipfile.ZipFile(zp) as zf:
                    if zf.testzip() is not None:
                        bad_zips.append(zp)
            except Exception:
                bad_zips.append(zp)

    for zp in bad_zips:
        print(f"remove corrupt module zip: {zp}")
        zp.unlink(missing_ok=True)
        zp.with_suffix(".ziphash").unlink(missing_ok=True)

    removed = 0
    for entry in root.iterdir():
        if entry.name == "cache":
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()
        removed += 1

    print(f"repaired Go module cache: removed {removed} extracted entries, {len(bad_zips)} corrupt zips")
    return removed, len(bad_zips)


def main() -> int:
    root = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path("gemtek-src/dl/go-mod-cache")
    repair(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
