"""浮动格式条：真 QGraphicsTextItem 上色/同步，以及工具条基础约定。"""

from __future__ import annotations

import inspect
import sys
import unittest
from unittest.mock import patch

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QTextCursor, QTextFormat
from PyQt6.QtWidgets import QApplication, QGraphicsTextItem

from ui.sermon.editor.canvas import TextElementItem, _runs_need_rich_storage
from ui.sermon.editor.rich_toolbar import RichFormatToolbar
from ui.sermon.fonts import display_font_name, set_font_combo_family
from ui.sermon.styles import SermonComboBox
from ui.sermon.text_format import apply_text_content, document_to_rich_runs
from core.sermon.model import ElementStyle, new_text_element

_APP = QApplication.instance() or QApplication(sys.argv)


class RichToolbarTests(unittest.TestCase):
    def test_toolbar_focus_and_theme(self):
        tb = RichFormatToolbar()
        self.assertNotEqual(tb.font_combo.focusPolicy(), Qt.FocusPolicy.NoFocus)
        self.assertEqual(tb.bold_btn.focusPolicy(), Qt.FocusPolicy.NoFocus)
        self.assertIsInstance(tb.font_combo, SermonComboBox)
        self.assertNotIn("QAbstractItemView", tb.styleSheet())
        tb.apply_theme("dark")
        dark = tb.styleSheet()
        tb.apply_theme("light")
        light = tb.styleSheet()
        self.assertNotEqual(dark, light)
        self.assertIn("#FFFFFF", light)

    def test_sync_from_cursor_avoids_fontFamily(self):
        src = inspect.getsource(RichFormatToolbar._sync_from_cursor)
        self.assertNotIn("fmt.fontFamily()", src)
        self.assertIn("font().family()", src)

    def test_graphics_text_partial_color_and_sync(self):
        """真·画布文字项：选区上色不崩，sync 不走 fontFamily。"""
        item = QGraphicsTextItem()
        item.setPlainText("HelloWorld")
        item.setDefaultTextColor(QColor("#FFFFFF"))
        item.setFont(QFont("Arial", 20))
        item.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        cur = item.textCursor()
        cur.setPosition(0)
        cur.setPosition(5, QTextCursor.MoveMode.KeepAnchor)
        item.setTextCursor(cur)

        tb = RichFormatToolbar()
        tb.attach(item)
        ok = tb._apply_to_range(
            0, 5, lambda f: f.setForeground(QBrush(QColor("#FF0000")))
        )
        self.assertTrue(ok)
        runs = document_to_rich_runs(item.document())
        self.assertTrue(_runs_need_rich_storage(runs))
        self.assertTrue(any(r.get("c") == "#FF0000" for r in runs))
        # sync 不应崩溃
        tb._sync_from_cursor()

    def test_keep_placeholder_on_editor_item(self):
        el = new_text_element(
            "在此输入", style=ElementStyle(color="#FFFFFF", font_size=48)
        )
        item = TextElementItem(el, show_placeholder=True)
        self.assertEqual(item.toPlainText(), "在此输入")
        apply_text_content(item, "在此输入", el.style, keep_placeholder=False)
        self.assertEqual(item.toPlainText(), "")

    def test_display_font_name(self):
        self.assertEqual(display_font_name("Microsoft YaHei"), "微软雅黑")
        self.assertEqual(
            display_font_name("Alibaba PuHuiTi 3.0 65 Medium"),
            "阿里巴巴普惠体 3.0 65 Medium",
        )

    def test_set_font_combo_family_finds_index(self):
        tb = RichFormatToolbar()
        # 列表里必有一项；用当前项验证 set 后索引不变/可找
        if tb.font_combo.count() <= 0:
            self.skipTest("no fonts")
        fam = str(
            tb.font_combo.itemData(0, Qt.ItemDataRole.UserRole) or tb.font_combo.itemText(0)
        )
        set_font_combo_family(tb.font_combo, fam)
        self.assertGreaterEqual(tb.font_combo.currentIndex(), 0)

    def test_apply_size_bold_color_on_selection(self):
        item = QGraphicsTextItem()
        item.setPlainText("神爱世人阿门")
        item.setDefaultTextColor(QColor("#FFFFFF"))
        cur = item.textCursor()
        cur.setPosition(1)
        cur.setPosition(5, QTextCursor.MoveMode.KeepAnchor)
        item.setTextCursor(cur)
        tb = RichFormatToolbar()
        tb.attach(item)
        tb._on_size(72)
        tb._on_bold(True)
        tb._apply_to_selection(lambda f: f.setForeground(QColor("#FF0000")))
        check = QTextCursor(item.document())
        check.setPosition(2)
        check.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor)
        fmt = check.charFormat()
        self.assertEqual(fmt.property(QTextFormat.Property.FontPixelSize), 72)
        self.assertGreaterEqual(int(fmt.fontWeight()), int(QFont.Weight.Bold))
        self.assertEqual(fmt.foreground().color().name().upper(), "#FF0000")

    def test_color_dialog_applies_stashed_range(self):
        """模态 getColor 会清选区：必须用 stash 的起止位置上色。"""
        item = QGraphicsTextItem()
        item.setPlainText("HelloWorld")
        item.setDefaultTextColor(QColor("#FFFFFF"))
        item.setFont(QFont("Arial", 20))
        item.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        cur = item.textCursor()
        cur.setPosition(0)
        cur.setPosition(5, QTextCursor.MoveMode.KeepAnchor)
        item.setTextCursor(cur)

        tb = RichFormatToolbar()
        tb.attach(item)
        tb._stash_selection()
        # 模拟对话框抢走焦点后选区被清
        cleared = item.textCursor()
        cleared.clearSelection()
        item.setTextCursor(cleared)
        self.assertFalse(item.textCursor().hasSelection())

        with patch(
            "ui.sermon.editor.rich_toolbar.QColorDialog.getColor",
            return_value=QColor("#00AA55"),
        ):
            tb._on_color()

        runs = document_to_rich_runs(item.document())
        self.assertTrue(any(r.get("c") == "#00AA55" for r in runs))
        self.assertEqual(tb._color_override, "#00AA55")


if __name__ == "__main__":
    unittest.main()
