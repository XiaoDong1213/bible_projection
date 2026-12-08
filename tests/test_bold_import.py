"""加粗继承：段落 defRPr b=1 的加粗必须导入保留。

PPT 常把整段加粗写在 pPr/defRPr 的 b="1"，run 的 rPr 不写 b（表示继承）。
python-pptx 的 run.font.bold 读不到这个继承值，导入器必须显式读 defRPr。
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PyQt6.QtWidgets import QApplication

from core.sermon.pptx_io import import_pptx
from core.sermon.store import SermonStore

_app = QApplication.instance() or QApplication([])

A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _build_bold_pptx(path: Path) -> None:
    """生成一页：标题段 defRPr b=1、经文段 defRPr b=0 但 run 显式 b=1。"""
    from lxml import etree
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    blank = prs.slide_layouts[6]
    slide = prs.slides.add_slide(blank)

    # 段1：defRPr b=1（继承加粗），run 不写 b
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(10), Inches(1))
    p = box.text_frame.paragraphs[0]
    r = p.add_run()
    r.text = "整段加粗标题"
    p_pr = p._p.get_or_add_pPr()
    def_rpr = etree.SubElement(p_pr, f"{A_NS}defRPr")
    def_rpr.set("b", "1")

    # 段2：defRPr b=0，但 run 显式 b=1（显式优先）
    box2 = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(10), Inches(1))
    p2 = box2.text_frame.paragraphs[0]
    r2 = p2.add_run()
    r2.text = "显式加粗经文"
    r2.font.bold = True
    p_pr2 = p2._p.get_or_add_pPr()
    def_rpr2 = etree.SubElement(p_pr2, f"{A_NS}defRPr")
    def_rpr2.set("b", "0")

    prs.save(str(path))


class BoldImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.pptx = Path(cls._tmp.name) / "bold.pptx"
        _build_bold_pptx(cls.pptx)
        store = SermonStore(Path(cls._tmp.name))
        cls.doc = import_pptx(cls.pptx, store, title="bold")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    @staticmethod
    def _runs(el):
        if el.content.startswith("<!--bp-runs-->"):
            return json.loads(el.content[14:])
        return []

    @staticmethod
    def _plain_text(el) -> str:
        runs = BoldImportTests._runs(el)
        if runs:
            return "".join(r.get("t", "") for r in runs)
        return el.content or ""

    @staticmethod
    def _effective_bold(el) -> list[bool]:
        runs = BoldImportTests._runs(el)
        if not runs:
            return [el.style.bold]
        return [bool(r.get("b", el.style.bold)) for r in runs]

    def test_inherited_bold_preserved(self):
        """段落 defRPr b=1 的文字导入后必须加粗。"""
        found = False
        for el in self.doc.slides[0].elements:
            if el.type == "text" and "整段加粗标题" in self._plain_text(el):
                found = True
                self.assertTrue(all(self._effective_bold(el)), "继承加粗丢失")
        self.assertTrue(found, "未找到继承加粗的文本框")

    def test_explicit_bold_preserved(self):
        """run 显式 b=1（即使段落 defRPr b=0）导入后必须加粗。"""
        found = False
        for el in self.doc.slides[0].elements:
            if el.type == "text" and "显式加粗经文" in self._plain_text(el):
                found = True
                self.assertTrue(all(self._effective_bold(el)), "显式加粗丢失")
        self.assertTrue(found, "未找到显式加粗的文本框")


if __name__ == "__main__":
    unittest.main()
