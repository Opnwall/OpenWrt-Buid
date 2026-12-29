"""Use the GL-BE6500 section order while retaining model-specific checks and warnings."""
import re
import sys
from pathlib import Path


def format_notes(notes):
    rows = ("固件版本", "内核版本", "目标平台", "构建编号", "构建时间", "集成软件包", "OpenWrt 源码")
    sections = ("全部 LuCI 组件", "源码 Feed 版本", "完整已安装软件包清单")
    blocks = re.findall(r"<details>.*?</details>", notes, flags=re.S)
    if not blocks or any(f"| {row} |" not in notes for row in rows):
        raise ValueError("Incomplete version table or package information")
    header = notes.split("<details>", 1)[0].strip()
    footer = notes.rsplit("</details>", 1)[-1].strip()
    ordered = []
    for section in sections:
        block = next((b for b in blocks if f"<summary>{section}" in b), None)
        if block:
            blocks.remove(block)
        elif section == "源码 Feed 版本":
            block = "<details>\n<summary>源码 Feed 版本</summary>\n\n本次构建未提供 Feed 版本。\n\n</details>"
        else:
            raise ValueError("Missing " + section)
        ordered.append(block)
    return "\n\n".join([header, *ordered, *blocks, footer]).rstrip() + "\n"


if __name__ == "__main__":
    path = Path(sys.argv[1])
    path.write_text(format_notes(path.read_text(encoding="utf-8")), encoding="utf-8")
