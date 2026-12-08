"""2026-12-08 三项修复回归：富文本样式同步 / 动画排序 / 字体缓存。"""

from __future__ import annotations

import unittest
from pathlib import Path

from PyQt6.QtWidgets import QApplication

from core.sermon.model import Element, Slide, new_anim_step
from ui.sermon import fonts, text_format as tf
from ui.sermon.text_format import (
    encode_rich_runs_ex,
    parse_rich_runs_ex,
    restyle_rich_runs,
)

_app = QApplication.instance() or QApplication([])


class RichRestyleTests(unittest.TestCase):
    def setUp(self):
        self.content = encode_rich_runs_ex([
            {"t": "神爱", "c": "#FF0000", "f": "微软雅黑", "s": 60, "b": True, "i": False},
            {"t": "世人", "c": "#0000FF", "f": "黑体", "s": 50, "b": False, "i": True},
        ])

    def test_all_style_fields_sync(self):
        out = restyle_rich_runs(self.content, f="阿里巴巴普惠体 3.0", s=72, b=False, i=True)
        runs = parse_rich_runs_ex(out)
        self.assertTrue(all(r.get("f") == "阿里巴巴普惠体 3.0" for r in runs))
        self.assertTrue(all(r.get("s") == 72 for r in runs))
        self.assertTrue(all(r.get("b") is False for r in runs))
        self.assertTrue(all(r.get("i") is True for r in runs))
        self.assertEqual("".join(r["t"] for r in runs), "神爱世人")

    def test_single_field_does_not_touch_others(self):
        runs = parse_rich_runs_ex(restyle_rich_runs(self.content, f="微软雅黑"))
        self.assertEqual(runs[0]["s"], 60)
        self.assertEqual(runs[0]["c"], "#FF0000")
        self.assertIs(runs[1]["i"], True)

    def test_non_rich_returns_none(self):
        self.assertIsNone(restyle_rich_runs("普通文字", f="X"))


class AnimationOrderTests(unittest.TestCase):
    def setUp(self):
        self.slide = Slide(id="s1")
        self.slide.elements = [
            Element(id="e1", type="text", x=0, y=0, w=100, h=40, z=1, content="编号01"),
            Element(id="e2", type="text", x=0, y=0, w=100, h=40, z=2, content="文字"),
            Element(id="e3", type="text", x=0, y=0, w=100, h=40, z=3, content="编号02"),
            Element(id="e4", type="text", x=0, y=0, w=100, h=40, z=4, content="文字2"),
        ]

    def test_on_click_before_with_previous(self):
        self.slide.animations = [
            new_anim_step("e2", order=0, trigger="with_previous"),
            new_anim_step("e1", order=0, trigger="on_click"),
        ]
        ordered = self.slide.sorted_animations()
        self.assertEqual([a.element_id for a in ordered], ["e1", "e2"])

    def test_same_trigger_sorts_by_z(self):
        self.slide.animations = [
            new_anim_step("e4", order=1, trigger="on_click"),
            new_anim_step("e3", order=1, trigger="on_click"),
        ]
        self.assertEqual([a.element_id for a in self.slide.sorted_animations()], ["e3", "e4"])

    def test_different_order_sorts_by_order(self):
        self.slide.animations = [
            new_anim_step("e1", order=2),
            new_anim_step("e2", order=1),
        ]
        self.assertEqual(self.slide.sorted_animations()[0].order, 1)


class FontCacheTests(unittest.TestCase):
    def test_clear_and_reset(self):
        tf.clear_font_cache()
        self.assertIsNone(tf._INSTALLED_CACHE)
        tf.clear_font_cache()
        fonts.clear_font_list_cache()
        self.assertIsNone(fonts._families_cache)

    def test_partial_list_not_cached(self):
        """空/残缺字体列表不缓存，留待字体就绪后重查。"""
        from PyQt6.QtGui import QFontDatabase

        tf.clear_font_cache()
        fams = tf._installed_families()
        # 有足够字体才缓存；环境字体为空时不应缓存
        if len(fams) >= 3:
            self.assertIsNotNone(tf._INSTALLED_CACHE)
        else:
            self.assertIsNone(tf._INSTALLED_CACHE)


if __name__ == "__main__":
    unittest.main()
