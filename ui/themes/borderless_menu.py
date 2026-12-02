"""无框圆角菜单：与经文侧「扩展显示 / 搜索历史」同一套 DwmBorderlessCard。

不用 QMenu——Qt6 会给 Popup 套直角投影层，圆角外就是那圈框。
"""

from __future__ import annotations

from PyQt6.QtCore import QPoint, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QFontMetrics, QKeySequence
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ui.themes.stylesheet import theme_tokens
from ui.themes import DwmBorderlessCard


class BorderlessMenu(DwmBorderlessCard):
    """自绘动作菜单：条目 / 分隔线 / 快捷键提示。"""

    closed = pyqtSignal()

    def __init__(self, parent=None, *, theme: str = "dark", min_width: int = 200):
        super().__init__(parent, radius=10)
        self.set_theme(theme or "dark")
        self.setMinimumWidth(max(120, int(min_width)))
        self._col = QVBoxLayout(self)
        self._col.setContentsMargins(6, 6, 6, 6)
        self._col.setSpacing(2)
        self._apply_item_qss()

    def _apply_item_qss(self):
        t = theme_tokens(self._theme)
        self.setStyleSheet(
            f"""
            QPushButton#menuPopupItem {{
                background: transparent;
                color: {t['text']};
                border: none;
                border-radius: 6px;
                padding: 7px 14px;
                min-height: 28px;
                text-align: left;
                font-size: 13px;
            }}
            QPushButton#menuPopupItem:hover:enabled {{
                background: {t['accent_soft']};
                color: {t['accent_text']};
            }}
            QPushButton#menuPopupItem:disabled {{
                color: {t['text_faint']};
            }}
            QLabel#menuPopupShortcut {{
                color: {t['text_faint']};
                font-size: 12px;
                padding-right: 4px;
                background: transparent;
            }}
            QFrame#menuPopupSeparator {{
                background: {t['border']};
                border: none;
                max-height: 1px;
                margin: 4px 8px;
            }}
            """
        )

    def set_theme(self, theme: str):
        super().set_theme(theme)
        if hasattr(self, "_col"):
            self._apply_item_qss()

    def clear_items(self):
        while self._col.count():
            it = self._col.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

    def add_separator(self):
        line = QFrame()
        line.setObjectName("menuPopupSeparator")
        line.setFixedHeight(1)
        self._col.addWidget(line)

    def add_item(
        self,
        text: str,
        callback=None,
        *,
        shortcut: str = "",
        enabled: bool = True,
        tooltip: str = "",
    ):
        row = QWidget()
        row.setObjectName("menuPopupRow")
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        btn = QPushButton(str(text))
        btn.setObjectName("menuPopupItem")
        btn.setEnabled(bool(enabled))
        btn.setFlat(True)
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if enabled:
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            btn.setToolTip(str(tooltip))
        lay.addWidget(btn, 1)

        if shortcut:
            tip = QLabel(str(shortcut))
            tip.setObjectName("menuPopupShortcut")
            tip.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            lay.addWidget(tip)

        if callback is not None and enabled:

            def _go(_checked=False, cb=callback):
                self.close()
                cb()

            btn.clicked.connect(_go)
        else:
            btn.clicked.connect(self.close)

        self._col.addWidget(row)
        return btn

    def add_action(self, action: QAction):
        if action is None:
            return None
        sc = action.shortcut()
        sc_text = sc.toString(QKeySequence.SequenceFormat.NativeText) if sc else ""
        return self.add_item(
            action.text().replace("&", ""),
            action.trigger if action.isEnabled() else None,
            shortcut=sc_text,
            enabled=action.isEnabled(),
            tooltip=action.toolTip() or "",
        )

    def popup_at(self, global_pos: QPoint):
        self.adjustSize()
        pos = QPoint(global_pos)
        screen = None
        win = self.parentWidget().window() if self.parentWidget() else None
        if win is not None:
            screen = win.screen()
        if screen is None:
            screen = QApplication.screenAt(pos)
        if screen is not None:
            avail = screen.availableGeometry()
            if pos.x() + self.width() > avail.right():
                pos.setX(max(avail.left(), avail.right() - self.width()))
            if pos.y() + self.height() > avail.bottom():
                pos.setY(max(avail.top(), avail.bottom() - self.height()))
        self.move(pos)
        self.show()
        self.raise_()

    def popup_under(self, widget: QWidget, *, align_left: bool = True):
        if widget is None:
            return
        br = widget.rect()
        origin = widget.mapToGlobal(br.bottomLeft() if align_left else br.bottomRight())
        if not align_left:
            self.adjustSize()
            origin.setX(origin.x() - self.width())
        self.popup_at(origin)

    def closeEvent(self, event):
        super().closeEvent(event)
        self.closed.emit()


def shortcut_text(action: QAction) -> str:
    if action is None:
        return ""
    sc = action.shortcut()
    if sc is None or sc.isEmpty():
        return ""
    return sc.toString(QKeySequence.SequenceFormat.NativeText)


def estimate_menu_width(texts: list[str], shortcuts: list[str] | None = None) -> int:
    """按内容估最小宽度，避免条目被裁切。"""
    fm = QFontMetrics(QApplication.font())
    w = 160
    shortcuts = shortcuts or []
    for i, text in enumerate(texts):
        tw = fm.horizontalAdvance(str(text).replace("&", "")) + 40
        if i < len(shortcuts) and shortcuts[i]:
            tw += fm.horizontalAdvance(str(shortcuts[i])) + 24
        w = max(w, tw)
    return min(420, w)
