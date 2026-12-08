"""文字就地编辑时的浮动格式工具条：选中一段字改字体/字号/颜色/粗斜体。

无新依赖，纯 Qt 控件。选中文字时浮在画布上，点按钮即对当前
QTextCursor 选区应用 QTextCharFormat；失焦/退出文字编辑时隐藏。
"""

from __future__ import annotations

import logging

from PyQt6.QtCore import QEvent, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from PyQt6.QtWidgets import (
    QColorDialog,
    QHBoxLayout,
    QPushButton,
    QSpinBox,
    QWidget,
)

from ui.sermon.fonts import (
    display_font_name,
    font_combo_family,
    populate_font_combo,
    set_font_combo_family,
)
from ui.sermon.styles import SermonComboBox

logger = logging.getLogger(__name__)


class RichFormatToolbar(QWidget):
    format_changed = pyqtSignal()  # 通知外部标记文档已改
    dialog_started = pyqtSignal()  # 弹模态对话框，期间不要清字符选区
    dialog_finished = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sermonRichToolbar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(True)
        self._color_override: str | None = None
        self._text_item = None
        self._updating = False
        self.dialog_open = False  # 弹颜色对话框期间，禁止外部 detach
        self._saved_range: tuple[int, int] | None = None

        row = QHBoxLayout(self)
        row.setContentsMargins(8, 6, 8, 6)
        row.setSpacing(6)

        # 与属性面板共用字体列表（中文显示名 + 真实族名）
        self.font_combo = SermonComboBox(searchable=True)
        self.font_combo.setObjectName("sermonRichFont")
        self.font_combo.setMinimumWidth(220)
        self.font_combo.setMaximumWidth(260)
        populate_font_combo(self.font_combo)
        self.font_combo.currentIndexChanged.connect(self._on_font_index)
        # 当前字体名可能被截断，悬停显示完整名称
        self.font_combo.currentIndexChanged.connect(lambda _i: self._update_font_tip())
        self.font_combo.popup_opened.connect(self._on_font_popup_opened)
        self.font_combo.popup_closed.connect(self._on_font_popup_closed)
        row.addWidget(self.font_combo)

        self.size_spin = QSpinBox()
        self.size_spin.setRange(8, 400)
        self.size_spin.setValue(48)
        self.size_spin.setMinimumWidth(58)
        self.size_spin.setMaximumWidth(72)
        self.size_spin.setToolTip("字号")
        self.size_spin.valueChanged.connect(self._on_size)
        row.addWidget(self.size_spin)

        self.bold_btn = QPushButton("B")
        self.bold_btn.setCheckable(True)
        self.bold_btn.setToolTip("粗体")
        self.bold_btn.setFixedWidth(30)
        self.bold_btn.toggled.connect(self._on_bold)
        row.addWidget(self.bold_btn)

        self.italic_btn = QPushButton("I")
        self.italic_btn.setCheckable(True)
        self.italic_btn.setToolTip("斜体")
        self.italic_btn.setFixedWidth(30)
        self.italic_btn.toggled.connect(self._on_italic)
        row.addWidget(self.italic_btn)

        self.color_btn = QPushButton("颜色")
        self.color_btn.setToolTip("选中文字的颜色")
        self.color_btn.setFixedWidth(48)
        self.color_btn.clicked.connect(self._on_color)
        row.addWidget(self.color_btn)

        # combo 必须有焦点才能保持下拉弹出（NoFocus 会导致一弹就关）。
        # 按钮不抢焦点，避免点 B/I 时文字项失焦清选区。
        for w in (self.bold_btn, self.italic_btn, self.color_btn):
            w.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        # 颜色键按下瞬间先记下选区（模态对话框会先抢焦点清选区）
        self.color_btn.installEventFilter(self)
        self.adjustSize()
        self.apply_theme("dark")

    def eventFilter(self, obj, event):
        if obj is self.color_btn and event.type() == QEvent.Type.MouseButtonPress:
            self._stash_selection()
        return super().eventFilter(obj, event)

    def _on_font_popup_opened(self):
        self._stash_selection()
        self.dialog_started.emit()

    def _on_font_popup_closed(self):
        self.dialog_finished.emit()

    def _stash_selection(self):
        rng = self._selection_range()
        if rng is not None:
            self._saved_range = rng

    def apply_theme(self, theme: str = "dark"):
        """跟随应用主题（亮/暗）取色，不自作主张写死配色。"""
        from ui.themes.stylesheet import theme_tokens

        # 字体下拉用经文同款弹出：同步其主题（无边框圆角浮层）
        self.font_combo.set_sermon_theme(theme or "dark")

        t = theme_tokens(theme)
        self.setStyleSheet(
            "#sermonRichToolbar {"
            f"  background: {t['surface_raised']};"
            f"  border: 1px solid {t['border_strong']};"
            "  border-radius: 6px;"
            "}"
            "#sermonRichToolbar QSpinBox {"
            f"  background: {t['control']}; color: {t['text']};"
            f"  border: 1px solid {t['border']}; border-radius: 4px;"
            "  padding: 2px 4px;"
            "}"
            "#sermonRichToolbar QPushButton {"
            f"  background: {t['control']}; color: {t['text']};"
            f"  border: 1px solid {t['border']}; border-radius: 4px;"
            "  padding: 2px 6px;"
            "}"
            "#sermonRichToolbar QPushButton:checked {"
            f"  background: {t['accent_soft']}; border-color: {t['accent']};"
            f"  color: {t['accent_text']};"
            "}"
        )
        # 主题切换后恢复颜色按钮的用户选色（若有）
        if self._color_override:
            self.color_btn.setStyleSheet(
                f"#sermonRichToolbar QPushButton {{ color: {self._color_override}; }}"
            )

    def _selection_range(self) -> tuple[int, int] | None:
        """返回当前选区的 (start, end)。"""
        cur = self._cursor()
        if cur is None or not cur.hasSelection():
            return None
        return cur.selectionStart(), cur.selectionEnd()

    def _apply_to_range(self, start: int, end: int, change_fn) -> bool:
        """按绝对起止位置改格式，不依赖当前选区是否还在。"""
        item = self._text_item
        if item is None or self._updating:
            return False
        start, end = max(0, int(start)), max(0, int(end))
        if end <= start:
            return False
        doc = item.document()
        # 超出文档长度时钳一下，避免空选区
        lim = max(0, int(doc.characterCount()) - 1)
        start = min(start, lim)
        end = min(end, lim)
        if end <= start:
            return False
        if item.textInteractionFlags() == Qt.TextInteractionFlag.NoTextInteraction:
            item.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        # 上色/改格式会触发 selectionChanged → _sync_from_cursor；
        # 先断开，避免同步里踩到崩溃 API 打断 merge。
        try:
            doc.selectionChanged.disconnect(self._sync_from_cursor)
            reconnected = True
        except Exception:
            reconnected = False
        try:
            cur = QTextCursor(doc)
            cur.setPosition(start)
            cur.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            if not cur.hasSelection():
                return False
            fmt = QTextCharFormat()
            change_fn(fmt)
            cur.mergeCharFormat(fmt)
            item.setTextCursor(cur)
            try:
                doc.markContentsDirty(start, end - start)
            except Exception:
                pass
            item.update()
            self.format_changed.emit()
            return True
        finally:
            if reconnected:
                try:
                    doc.selectionChanged.connect(self._sync_from_cursor)
                except Exception:
                    pass
                try:
                    self._sync_from_cursor()
                except Exception:
                    pass

    def attach(self, text_item):
        """绑定当前正在编辑的文字项，并同步工具条状态。"""
        if self._text_item is not None:
            try:
                self._text_item.document().selectionChanged.disconnect(
                    self._sync_from_cursor
                )
            except Exception:
                pass
        self._text_item = text_item
        if text_item is not None:
            try:
                text_item.document().selectionChanged.connect(self._sync_from_cursor)
            except Exception:
                pass
            try:
                self._sync_from_cursor()
            except Exception:
                pass
        self.show()
        self.raise_()

    def detach(self):
        if self._text_item is not None:
            try:
                self._text_item.document().selectionChanged.disconnect(
                    self._sync_from_cursor
                )
            except Exception:
                pass
        self._text_item = None
        self.hide()

    def _cursor(self):
        if self._text_item is None:
            return None
        try:
            return self._text_item.textCursor()
        except Exception:
            return None

    def _update_font_tip(self, family: str | None = None):
        """字体名太长显示不全时，悬停 tooltip 给出完整名称。"""
        fam = family or font_combo_family(self.font_combo)
        if not fam:
            self.font_combo.setToolTip("字体")
            return
        disp = display_font_name(fam)
        if disp == fam:
            self.font_combo.setToolTip(f"字体：{fam}")
        else:
            self.font_combo.setToolTip(f"字体：{disp}\n系统族名：{fam}")

    def _on_font_index(self, index: int):
        if index < 0 or self._updating:
            return
        family = font_combo_family(self.font_combo)
        if family:
            self._apply_to_selection(lambda f: f.setFontFamily(family))

    def _sync_from_cursor(self):
        cur = self._cursor()
        if cur is None:
            return
        fmt = cur.charFormat()
        self._updating = True
        try:
            # fontFamily() 在 QGraphicsTextItem 的 charFormat 上会原生崩溃；
            # 与 document_to_rich_runs 一样走 font().family()。
            fam = ""
            try:
                fam = fmt.font().family() or ""
            except Exception:
                fam = ""
            if fam:
                set_font_combo_family(self.font_combo, fam)
                self._update_font_tip(fam)
            try:
                sz = int(fmt.property(QTextFormat.Property.FontPixelSize) or 0)
            except Exception:
                sz = 0
            if sz <= 0:
                try:
                    sz = int(fmt.font().pixelSize() or 0)
                except Exception:
                    sz = 0
            if sz > 0:
                self.size_spin.setValue(sz)
            try:
                self.bold_btn.setChecked(
                    int(fmt.fontWeight()) >= int(QFont.Weight.Bold)
                )
            except Exception:
                pass
            try:
                self.italic_btn.setChecked(bool(fmt.fontItalic()))
            except Exception:
                pass
        finally:
            self._updating = False

    def _apply_to_selection(self, change_fn):
        cur = self._cursor()
        if cur is None or self._updating:
            return
        if not cur.hasSelection():
            return
        start, end = cur.selectionStart(), cur.selectionEnd()
        self._apply_to_range(start, end, change_fn)

    def _on_size(self, value):
        # PyQt6 的 QTextCharFormat 无 setFontPixelSize，用 setProperty
        px = int(value)
        self._apply_to_selection(
            lambda f: f.setProperty(QTextFormat.Property.FontPixelSize, px)
        )

    def _on_bold(self, on):
        weight = QFont.Weight.Bold if on else QFont.Weight.Normal
        self._apply_to_selection(lambda f: f.setFontWeight(int(weight)))

    def _on_italic(self, on):
        self._apply_to_selection(lambda f: f.setFontItalic(bool(on)))

    def _on_color(self):
        # 颜色对话框是模态弹窗，打开时文字项会失焦、选区被清——
        # 用按下时 stash 的起止位置，关掉对话框后按范围强制上色。
        self._stash_selection()
        rng = self._saved_range or self._selection_range()
        if rng is None:
            return
        start, end = rng
        cur = self._cursor()
        initial = QColor("#FFFFFF")
        if cur is not None:
            c = cur.charFormat().foreground().color()
            if c.isValid():
                initial = c
        self.dialog_open = True
        self.dialog_started.emit()
        try:
            color = QColorDialog.getColor(initial, self.window(), "选择文字颜色")
            if not color.isValid():
                return
            # 仍在 suppress / dialog_open 期间上色，避免焦点事件拆掉绑定
            ok = self._apply_to_range(
                start, end, lambda f: f.setForeground(QBrush(color))
            )
            if not ok:
                logger.warning(
                    "rich toolbar: 颜色写回失败 range=%s..%s color=%s",
                    start,
                    end,
                    color.name(),
                )
                return
            self._color_override = color.name().upper()
            self.color_btn.setStyleSheet(
                f"#sermonRichToolbar QPushButton {{ color: {self._color_override}; }}"
            )
            self._saved_range = None
        finally:
            self.dialog_open = False
            # 延后清 suppress，让同步 commit 跑完再允许失焦清选区
            QTimer.singleShot(0, self.dialog_finished.emit)
