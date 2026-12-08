"""右侧属性面板样式同步：单选改样式必须同步到富文本 run。"""

from __future__ import annotations

import unittest

from PyQt6.QtGui import QTextCursor, QTextFormat
from PyQt6.QtWidgets import QApplication, QGraphicsTextItem
from unittest.mock import patch

from core.sermon.model import Element, ElementStyle
from ui.sermon.editor.property_panel import PropertyPanel
from ui.sermon.text_format import (
    apply_text_content,
    encode_rich_runs_ex,
    parse_rich_runs_ex,
)

_app = QApplication.instance() or QApplication([])


def _make_el() -> Element:
    content = encode_rich_runs_ex([
        {"t": "神爱", "c": "#FF0000", "f": "微软雅黑", "s": 60, "b": True, "i": False},
        {"t": "世人", "c": "#0000FF", "f": "黑体", "s": 50, "b": False, "i": True},
    ])
    return Element(
        id="e1", type="text", x=0, y=0, w=100, h=40, content=content,
        style=ElementStyle(font_family="微软雅黑", font_size=60, color="#FF0000",
                           bold=True, italic=False),
    )


class PanelStyleSyncTests(unittest.TestCase):
    def setUp(self):
        self.panel = PropertyPanel()
        self.el = _make_el()
        self.panel.set_selection([self.el])

    def _runs(self, el=None):
        return parse_rich_runs_ex((el or self.el).content)

    def test_sender_key_mapping(self):
        for widget, expect in [
            (self.panel.font_family, "font_family"),
            (self.panel.font_size, "font_size"),
            (self.panel.bold_btn, "bold"),
            (self.panel.italic_btn, "italic"),
        ]:
            self.assertEqual(self.panel._keys_for_sender(widget), (expect,))

    def test_font_size_syncs_all_runs(self):
        self.panel.font_size.setValue(99)
        self.panel._write_all_from_ui(self.el, ("font_size",))
        runs = self._runs()
        self.assertTrue(all(r.get("s") == 99 for r in runs))
        self.assertEqual(runs[0]["f"], "微软雅黑")
        self.assertIs(runs[0]["b"], True)
        self.assertEqual(runs[0]["c"], "#FF0000")

    def test_font_family_syncs_all_runs(self):
        self.panel._write_all_from_ui(self.el, ("font_family",))
        self.assertTrue(all(r.get("f") == "微软雅黑" for r in self._runs()))

    def test_bold_syncs_all_runs(self):
        self.panel._write_all_from_ui(self.el, ("bold",))
        self.assertTrue(all(r.get("b") is True for r in self._runs()))

    def test_italic_syncs_all_runs(self):
        self.panel._write_all_from_ui(self.el, ("italic",))
        self.assertTrue(all(r.get("i") is False for r in self._runs()))

    def test_color_syncs_all_runs(self):
        self.panel._font_color = "#00FF00"
        self.panel._write_all_from_ui(self.el, ("font_color",))
        self.assertTrue(all(r.get("c") == "#00FF00" for r in self._runs()))

    def test_geometry_change_keeps_multistyle(self):
        before = self.el.content
        self.panel._write_all_from_ui(self.el, ("x",))
        self.assertEqual(self.el.content, before)

    def test_multi_selection_syncs(self):
        el2 = _make_el()
        self.panel.set_selection([self.el, el2])
        self.panel.font_size.setValue(77)
        self.panel._write_keys(self.el, ("font_size",))
        self.panel._write_keys(el2, ("font_size",))
        self.assertTrue(all(r.get("s") == 77 for r in self._runs()))
        self.assertTrue(all(r.get("s") == 77 for r in self._runs(el2)))


class EndToEndRenderTests(unittest.TestCase):
    """选中整个文本框改属性 → 画布文字项渲染格式立即更新。"""

    def setUp(self):
        self.el = _make_el()
        # 初始为非粗体、红、48
        c = encode_rich_runs_ex([
            {"t": "神爱世人", "c": "#FF0000", "f": "微软雅黑", "s": 48, "b": False, "i": False},
        ])
        self.el.content = c
        self.el.style = ElementStyle(font_family="微软雅黑", font_size=48,
                                     color="#FF0000", bold=False)
        self.panel = PropertyPanel()
        self.panel.set_selection([self.el])
        self.item = QGraphicsTextItem()

    def _render(self):
        apply_text_content(self.item, self.el.content, self.el.style)

    def _fmt(self):
        cur = QTextCursor(self.item.document())
        cur.setPosition(1)
        cur.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor)
        return cur.charFormat()

    def test_bold_click_renders_immediately(self):
        self._render()
        self.assertLess(self._fmt().fontWeight(), 600)
        self.panel.bold_btn.click()  # 真实信号路径
        self._render()
        self.assertGreaterEqual(self._fmt().fontWeight(), 600)

    def test_color_change_renders_immediately(self):
        self._render()
        self.assertEqual(self._fmt().foreground().color().name().upper(), "#FF0000")
        self.panel._font_color = "#00FF00"
        self.panel._emit_keys(("font_color",))
        self._render()
        self.assertEqual(self._fmt().foreground().color().name().upper(), "#00FF00")

    def test_font_size_change_renders_immediately(self):
        self._render()
        self.panel.font_size.setValue(66)
        with patch.object(self.panel, "sender", return_value=self.panel.font_size):
            self.panel._emit_element()  # 单选路径
        self._render()
        self.assertEqual(self._fmt().property(QTextFormat.Property.FontPixelSize), 66)


class WindowUpdateOrderTests(unittest.TestCase):
    """属性面板改样式后，必须先更新画布再存历史快照。

    _push_history 会调 canvas.commit_geometry()，它从画布 item 的
    QTextDocument 提取样式写回 model。若画布还是旧样式，会把刚改的覆盖掉。
    """

    def test_canvas_updated_before_history(self):
        import inspect

        from ui.sermon.editor.window import SermonEditorWindow

        src = inspect.getsource(SermonEditorWindow._on_element_changed)
        pos_update = src.find("canvas.update_elements_from_model(els)")
        pos_hist = src.find("self._push_history()")
        self.assertGreaterEqual(pos_update, 0, "未调用 update_elements_from_model")
        self.assertGreaterEqual(pos_hist, 0, "未调用 _push_history")
        self.assertLess(pos_update, pos_hist, "画布更新必须在历史快照之前")


if __name__ == "__main__":
    unittest.main()
