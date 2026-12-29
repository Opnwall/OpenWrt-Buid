import unittest
from retain import FAMILIES, expired
from notes import format_notes


class ReleaseTests(unittest.TestCase):
    def test_three_per_family(self):
        rows = [dict(tag_name=f"{family}-20261229-{n}-1", id=n,
                     published_at=f"2026-12-29T00:00:0{n}Z", draft=False,
                     prerelease=False, assets=[dict(state="uploaded")])
                for family in FAMILIES for n in (2, 5, 1, 3, 4)]
        for family in FAMILIES:
            extra = [dict(rows[0], tag_name=f"{family}-20261229-9-1", **fields)
                     for fields in (dict(draft=True), dict(prerelease=True))]
            extra.append(dict(rows[0], tag_name="an7581-toolchain-cache"))
            self.assertEqual(expired(rows + extra, family, "5", "1"),
                             [f"{family}-20261229-{n}-1" for n in (2, 1)])
            with self.assertRaises(RuntimeError):
                expired(rows, family, "6", "1")
            with self.assertRaises(RuntimeError):
                expired([dict(r, assets=[]) for r in rows], family, "5", "1")
            self.assertEqual(expired([r for r in rows if r['id'] >= 3], family, "5", "1"), [])

    def test_template(self):
        fields = "固件版本 内核版本 目标平台 构建编号 构建时间 集成软件包".split() + ["OpenWrt 源码"]
        header = "\n".join(f"| {field} | value |" for field in fields)
        sections = ["镜像", "全部 LuCI 组件", "源码 Feed 版本", "完整已安装软件包清单"]
        body = "".join(f"<details><summary>{s}</summary></details>" for s in sections)
        result = format_notes(header + body + "刷机提示")
        self.assertEqual(sorted(sections, key=result.index), sections[1:] + sections[:1])
        self.assertTrue(result.endswith("刷机提示\n"))


if __name__ == "__main__":
    unittest.main()
