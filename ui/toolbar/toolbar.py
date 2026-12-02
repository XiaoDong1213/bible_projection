# 顶部工具栏：分组布局 + 速度档位按钮（档位略窄，利一行排布）

import math

from PyQt6.QtWidgets import (
    QToolBar, QPushButton, QLabel, QDialog, QFormLayout,
    QHBoxLayout, QVBoxLayout, QSpinBox, QColorDialog,
    QFileDialog, QLineEdit, QDialogButtonBox, QWidget, QSizePolicy,
    QTabWidget, QGroupBox, QFrame, QGridLayout, QComboBox, QCompleter,
    QToolButton, QStyledItemDelegate, QStyle, QCheckBox,
    QAbstractButton, QButtonGroup,
)
from PyQt6.QtCore import (
    Qt, QSize, QStringListModel, QTimer, QPointF, QPoint, QEvent, QRectF, pyqtSignal,
)
from PyQt6.QtGui import (
    QFont, QFontDatabase, QColor, QPainter, QPen, QFontMetrics, QFontMetricsF,
    QPainterPath,
)

from app.version import APP_VERSION
from core.bible_versions import available_bible_versions
from ui.themes import theme_tokens, DwmBorderlessCard


# 全进程共用一份字体列表，避免打开设置时扫 5 遍
_FONT_FAMILIES_CACHE: list[str] | None = None

_BLOCKED_FONT_FAMILIES = {
    "ms sans serif",
    "ms serif",
    "ms shell dlg",
    "ms shell dlg 2",
    "system",
    "fixedsys",
    "terminal",
    "small fonts",
    "roman",
    "script",
    "modern",
    "8514oem",
    "system bold",
}


def _font_families() -> list[str]:
    global _FONT_FAMILIES_CACHE
    if _FONT_FAMILIES_CACHE is None:
        blocked = _BLOCKED_FONT_FAMILIES
        _FONT_FAMILIES_CACHE = [
            name
            for name in QFontDatabase.families()
            if (name or "").strip().casefold() not in blocked
        ]
    return _FONT_FAMILIES_CACHE


class ColorPreview(QWidget):
    """显示设置里的整条颜色预览条，仅显示 HEX 色号。"""

    clicked = pyqtSignal()

    def __init__(self, color="#FFFFFF", parent=None):
        super().__init__(parent)
        self._color = QColor(color)
        if not self._color.isValid():
            self._color = QColor("#FFFFFF")
        self.setMinimumHeight(34)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("点击选择颜色")

    def set_color(self, color):
        qcolor = QColor(color)
        if not qcolor.isValid():
            qcolor = QColor("#FFFFFF")
        self._color = qcolor
        self.update()

    def color(self):
        return self._color

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(1, 1, -1, -1)

        painter.setPen(QPen(self._color.darker(115), 1))
        painter.setBrush(self._color)
        painter.drawRoundedRect(rect, 5, 5)

        hex_value = self._color.name().upper()
        text_color = QColor("#000000" if self._color.lightness() > 160 else "#FFFFFF")
        painter.setPen(text_color)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, hex_value)


class ColorPreviewSlot(QWidget):
    """固定高度占位框：内部颜色条隐藏时布局高度不变，也不会挡字体下拉。"""

    HEIGHT = 34

    def __init__(self, preview: ColorPreview, parent=None):
        super().__init__(parent)
        self.preview = preview
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(preview)


class ProjectionBadge(QWidget):
    """投影状态胶囊：圆点 + 状态文字，颜色即信息——
    灰 = 未投影；黄 = 投影中但此刻翻页/速度档按键无效（焦点在输入框等）；
    绿 = 按键生效；红 = 本软件窗口未激活（切到别的软件，按键必然无效）。"""

    HEIGHT = 30
    MODES = (
        "idle",
        "scripture",
        "scripture_focus",
        "app_lost",
        "sermon",
        "sermon_hold",
    )
    # 宽度按最长状态文本算，所有状态同宽——切换不跳长度
    STATE_TEXTS = (
        "未投影",
        "投影中 · 经文",
        "投影中 · 讲篇",
        "投影中 · 未激活",
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("projectionBadge")
        self.theme = "dark"
        self._mode = "idle"
        self._text = "未投影"
        # 度量结果按字体缓存：QFontMetricsF 首次构造要初始化字体引擎（实测 ~1s），
        # 构造期 FontChange/StyleChange 会触发多次重算，不缓存会重复付这笔钱
        # shortcut: 缓存键不含屏幕 DPI——跨不同缩放比例的显示器拖动主窗口时
        # 宽度可能不准；出现实际反馈时把 DPI 加进缓存键
        self._width_cache = {}
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._recalc_width()

    def set_theme(self, theme):
        self.theme = str(theme or "dark")
        self.update()

    def set_state(self, mode, text):
        """完整状态由主窗口判定：五态直接传入。"""
        self._mode = mode if mode in self.MODES else "idle"
        self._text = str(text or "")
        self._recalc_width()
        self._sync_tooltip()
        self.update()

    def _sync_tooltip(self):
        tips = {
            "idle": "未投影",
            "scripture": "投影中 · 经文（黄=焦点在输入框，速度档按键暂不生效）",
            "scripture_focus": "投影中 · 经文（速度档按键生效）",
            "app_lost": "本窗口未激活——点击本软件窗口后才能用键盘控制投影",
            "sermon": "投影中 · 讲篇（翻页按键生效）",
            "sermon_hold": "投影中 · 讲篇（黄=焦点在输入框等，翻页按键暂不生效）",
        }
        self.setToolTip(tips.get(self._mode, ""))

    def _palette(self):
        """返回 (底色, 点/文字色)。淡底 = 实色令牌加 alpha，画在工具栏底上即柔和胶囊。"""
        tokens = theme_tokens(self.theme)
        if self._mode == "idle":
            # 未投影是低强调态，但文字仍须可读：text_muted 比 text_faint 亮一档
            # （dark 的 text_faint 与工具栏底几乎同色，用户反馈看不清）
            return (
                QColor(tokens.get("control", "#1A1F2A")),
                QColor(tokens.get("text_muted", "#93A0B4")),
            )
        if self._mode in ("scripture", "sermon_hold"):
            return self._soft(tokens.get("warning", "#EAB308")), QColor(
                tokens.get("warning", "#EAB308")
            )
        if self._mode == "app_lost":
            return self._soft(tokens.get("danger", "#EF4444")), QColor(
                tokens.get("danger", "#EF4444")
            )
        return self._soft(tokens.get("success", "#22C55E")), QColor(
            tokens.get("success", "#22C55E")
        )

    @staticmethod
    def _soft(color):
        c = QColor(color)
        c.setAlpha(46)
        return c

    def _needed_width(self):
        f = self.font()
        key = (f.family(), f.pixelSize(), f.pointSize(), f.bold(), f.italic())
        cached = self._width_cache.get(key)
        if cached is not None:
            return cached
        fm = QFontMetricsF(f)
        # 先用 height() 预热字体引擎（走 ascent/descent，不触发文本 shaping）；
        # 引擎冷时单次 horizontalAdvance 实测可达 2s+，预热后每条文本 ~2ms
        fm.height()
        # 按最长状态文本算宽：所有状态同宽，切换不跳；CJK 字体 advance 与
        # 实际渲染在不同 hinting 下有偏差，加 15% 余量防截断
        longest = max(fm.horizontalAdvance(t) for t in self.STATE_TEXTS)
        width = max(88, int(math.ceil(16 + 8 + 8 + longest * 1.15 + 16)))
        self._width_cache[key] = width
        return width

    def _recalc_width(self):
        self.setFixedWidth(self._needed_width())

    def event(self, ev):
        # QSS/主题切换改字体度量：FontChange/StyleChange 即时重算，
        # 不依赖 paintEvent 的绘制时机
        if ev.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._recalc_width()
            self.update()
        return super().event(ev)

    def paintEvent(self, event):
        # 兜底校准：即使事件路径漏掉，绘制前也按当前字体核对宽度
        need = self._needed_width()
        if need != self.width():
            self.setFixedWidth(need)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(1, 1, -1, -1)
        bg, fg = self._palette()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, rect.height() / 2.0, rect.height() / 2.0)
        fm = QFontMetricsF(self.font())
        # 文字按汉字墨迹视觉中心对齐（drawText 的 AlignVCenter 走 metrics 中心，
        # 与几何中心有偏差，点跟着墨迹中心走才真正居中）
        ink = fm.boundingRect("永")
        center_y = rect.center().y()
        baseline = center_y - (ink.top() + ink.height() / 2.0)
        # 点 + 文字整体水平居中：固定宽度是按最长状态文本算的，
        # 短文本（如「未投影」）不居中会右侧空一大块
        content_w = 8 + 8 + fm.horizontalAdvance(self._text)
        start_x = rect.left() + (rect.width() - content_w) / 2.0
        painter.setBrush(fg)
        painter.drawEllipse(QPointF(start_x + 4, center_y), 4.0, 4.0)
        painter.setPen(fg)
        painter.drawText(QPointF(start_x + 8 + 8, baseline), self._text)


class ExtendScreenPopup(DwmBorderlessCard):
    """「扩展显示」屏幕选择浮层：自绘列表替代 QMenu。
    Qt6 会给 QMenu/Popup 窗口套一层带直角边框的投影层，圆角外就是那圈框；
    DwmBorderlessCard 无此问题，点击外部关闭由它自带的 popup 语义处理。"""

    item_picked = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent, radius=10)
        self._list = QVBoxLayout(self)
        self._list.setContentsMargins(6, 6, 6, 6)
        self._list.setSpacing(2)
        self.setMinimumWidth(180)

    def clear_items(self):
        while self._list.count():
            it = self._list.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

    def add_item(self, text, *, data=None, checked=False, enabled=True, tooltip=""):
        """加一项；data 非空即为可选屏幕（可勾选，点击发 item_picked）。"""
        btn = QPushButton(str(text))
        btn.setObjectName("menuPopupItem")
        btn.setCheckable(data is not None)
        btn.setChecked(checked)
        btn.setEnabled(enabled)
        if enabled:
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(str(tooltip))
        if data is not None:
            btn.clicked.connect(
                lambda _checked=False, name=str(data): self.item_picked.emit(name)
            )
        self._list.addWidget(btn)


class ToolbarButton(QPushButton):
    """顶栏按钮：高度接近原版；速度档位略窄以利一行排布。"""

    HEIGHT = 40
    ACTION_MIN_WIDTH = 56
    SPEED_WIDTH = 38

    def __init__(self, text="", parent=None, *, kind="action"):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        if kind == "speed":
            self.setFixedWidth(self.SPEED_WIDTH)
        else:
            self.setMinimumWidth(self.ACTION_MIN_WIDTH)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.clearFocus()
        self.update()


class HelpShortcutsDialog(QDialog):
    """快捷键说明（两列卡片，一屏显示无需滚动）。"""

    SECTIONS = (
        (
            "🔍 找经文",
            (
                ("Enter", "打开 / 关闭快速定位"),
                ("Ctrl + F", "打开 / 关闭全文搜索"),
                ("↑ / ↓", "搜索时切换候选项"),
                ("Space", "选定候选项"),
            ),
        ),
        (
            "📖 投影经文",
            (
                ("F12", "开 / 关扩展屏"),
                ("Esc", "结束放映 / 关扩展屏"),
                ("← / →", "减少 / 增加结束节"),
                ("Ctrl + ← / →", "增加 / 减少起始节"),
            ),
        ),
        (
            "🎬 控制滚动",
            (
                ("1 ～ 9", "设置自动滚动速度"),
                ("0", "暂停（再按可继续）"),
                ("Space", "暂停 / 继续自动滚动"),
                ("↑ / ↓", "手动向上 / 向下滚动"),
                ("Home / End", "滚到顶部 / 底部"),
            ),
        ),
        (
            "🎤 放映讲篇",
            (
                ("F5", "开始放映当前讲篇"),
                ("空格 / → / ↓", "下一步或下一页"),
                ("← / ↑ / 滚轮", "上一步 / 上一页"),
                ("底栏", "切经文、切讲篇、结束放映"),
            ),
        ),
        (
            "✏️ 编辑讲篇",
            (
                ("Ctrl + S", "保存讲篇"),
                ("Ctrl + Z / Y", "撤销 / 重做"),
                ("Ctrl + X / C / V", "剪切 / 复制 / 粘贴"),
                ("Delete", "删除所选图层"),
                ("Ctrl + A", "左侧列表上全选页，画布上全选图层"),
                ("Ctrl + Shift + A", "始终全选幻灯片"),
                ("Esc", "取消画框 / 退出格式刷"),
            ),
        ),
        (
            "💡 状态胶囊（工具栏最左）",
            (
                ('<span style="color:#9CA3AF;">●</span> 灰', "未投影"),
                ('<span style="color:#22C55E;">●</span> 绿', "速度档按键生效"),
                ('<span style="color:#EAB308;">●</span> 黄', "焦点在输入框，按键暂不生效"),
                ('<span style="color:#EF4444;">●</span> 红', "窗口未激活，点回本窗口后生效"),
            ),
        ),
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("帮助")
        self.setObjectName("helpShortcutsDialog")
        self.setMinimumWidth(640)
        self._wrap_desc_labels = []
        self._build_ui()
        self.adjustSize()

        # 初始宽度先定住；高度在 showEvent 里按真实几何精调
        # （未显示的窗口布局不生效，sizeHint 在真实字体下也虚高，预显示阶段无法算准）
        self.setFixedWidth(720)
        self.adjustSize()

    def showEvent(self, event):
        super().showEvent(event)
        if getattr(self, "_sized_once", False):
            return
        self._sized_once = True
        # 同关于对话框：sizeHint 有缓存虚高，定高用布局自己的 heightForWidth
        for lab in self._wrap_desc_labels:
            lab.ensurePolished()
            lab.updateGeometry()
        lay = self.layout()
        lay.invalidate()
        width = self.width()
        height = lay.heightForWidth(width) if lay.hasHeightForWidth() else self.sizeHint().height()
        screen = self.screen()
        if screen:
            height = min(screen.availableGeometry().height() - 80, height)
        self.setFixedSize(width, height)
        frame = self.frameGeometry()
        if screen:
            frame.moveCenter(screen.availableGeometry().center())
        self.move(frame.topLeft())

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        header = QWidget()
        header.setObjectName("helpHeader")
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(2)

        title = QLabel("快捷键")
        title.setObjectName("helpTitle")
        header_layout.addWidget(title)

        subtitle = QLabel("常用操作一览 · 随时按 F1 打开")
        subtitle.setObjectName("helpSubtitle")
        header_layout.addWidget(subtitle)
        root.addWidget(header)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)

        sections = []
        for section_title, rows in self.SECTIONS:
            sections.append((section_title, rows))
        positions = (
            (0, 0, 1, 1),
            (0, 1, 1, 1),
            (1, 0, 1, 1),
            (1, 1, 1, 1),
            (2, 0, 1, 1),
            (2, 1, 1, 1),
        )
        for (row, col, row_span, col_span), (section_title, rows) in zip(
            positions, sections
        ):
            grid.addWidget(
                self._make_section(section_title, rows),
                row,
                col,
                row_span,
                col_span,
            )

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        root.addLayout(grid)

        footer = QWidget()
        footer.setObjectName("helpFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(0, 2, 0, 0)
        footer_layout.setSpacing(12)

        tip_text = (
            f"当前版本 {APP_VERSION} · F1 随时打开本帮助。"
            "输入框内按键先交给当前控件；放映中空格和方向键用于步进 / 翻页。"
        )
        tip = QLabel(tip_text)
        tip.setObjectName("helpTip")
        tip.setWordWrap(True)
        footer_layout.addWidget(tip, 1)

        update_btn = QPushButton("检查更新")
        update_btn.setObjectName("helpUpdateBtn")
        update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        update_btn.setFixedHeight(34)
        update_btn.setMinimumWidth(90)
        update_btn.clicked.connect(self._check_update)
        footer_layout.addWidget(update_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        close_btn = QPushButton("知道了")
        close_btn.setObjectName("helpCloseBtn")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setFixedHeight(34)
        close_btn.setMinimumWidth(90)
        close_btn.clicked.connect(self.accept)
        footer_layout.addWidget(
            close_btn, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        root.addWidget(footer)

    def _check_update(self):
        from ui.update_prompt import run_update_check

        run_update_check(self, quiet=False)

    def _make_section(self, title, rows):
        section = QFrame()
        section.setObjectName("helpSection")
        layout = QVBoxLayout(section)
        layout.setContentsMargins(12, 10, 12, 8)
        layout.setSpacing(2)

        heading = QLabel(title)
        heading.setObjectName("helpSectionTitle")
        layout.addWidget(heading)

        for key, desc in rows:
            layout.addWidget(self._make_row(key, desc))
        return section

    def _make_row(self, key, desc):
        row = QWidget()
        row.setObjectName("helpRow")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(10)

        keycap = QLabel(key)
        keycap.setObjectName("helpKeycap")
        keycap.setAlignment(Qt.AlignmentFlag.AlignCenter)
        keycap.setMinimumWidth(90)
        keycap.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        layout.addWidget(keycap, 0, Qt.AlignmentFlag.AlignVCenter)

        description = QLabel(desc)
        description.setObjectName("helpDesc")
        description.setWordWrap(True)
        self._wrap_desc_labels.append(description)
        layout.addWidget(description, 1, Qt.AlignmentFlag.AlignVCenter)
        return row


class SettingsFontComboBox(QComboBox):
    """字体下拉：延迟加载共用列表；弹出前锁宽高，弹出后不再改几何（防闪）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(0)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setMaxVisibleItems(14)
        self.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.setMinimumContentsLength(10)
        self._populated = False
        self._pending_family = "微软雅黑"

        view = self.view()
        view.setTextElideMode(Qt.TextElideMode.ElideRight)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        view.setUniformItemSizes(True)

        self._completer = QCompleter(self)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self._completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.setCompleter(self._completer)

        self.clear()
        self.addItem(self._pending_family)
        self.setCurrentIndex(0)
        self.setEditText(self._pending_family)

    def currentFont(self) -> QFont:
        family = (self.currentText() or self._pending_family or "微软雅黑").strip()
        return QFont(family)

    def setCurrentFont(self, font: QFont):
        family = (font.family() if font is not None else "") or "微软雅黑"
        family = family.strip() or "微软雅黑"
        self._pending_family = family
        if self._populated:
            self._select_family(family)
            return
        blocked = self.blockSignals(True)
        self.clear()
        self.addItem(family)
        self.setCurrentIndex(0)
        self.setEditText(family)
        self.blockSignals(blocked)

    def _select_family(self, family: str):
        blocked = self.blockSignals(True)
        idx = self.findText(family, Qt.MatchFlag.MatchFixedString)
        if idx < 0:
            self.setEditText(family)
        else:
            self.setCurrentIndex(idx)
            self.setEditText(family)
        self.blockSignals(blocked)

    def _ensure_populated(self):
        if self._populated:
            return
        families = _font_families()
        current = (self.currentText() or self._pending_family or "").strip()
        blocked = self.blockSignals(True)
        was_updating = self.updatesEnabled()
        self.setUpdatesEnabled(False)
        self.clear()
        self.addItems(families)
        self._completer.setModel(QStringListModel(families, self._completer))
        self._populated = True
        self.setUpdatesEnabled(was_updating)
        self.blockSignals(blocked)
        if current:
            self._select_family(current)
        elif self._pending_family:
            self._select_family(self._pending_family)

    def _target_width(self) -> int:
        return max(int(self.width()), 160)

    def _prepare_popup_geometry(self):
        """仅在弹出前设置列表宽高；弹出后不再改，避免空白大框闪一下。"""
        width = self._target_width()
        view = self.view()
        row = view.sizeHintForRow(0)
        if row <= 0:
            row = max(24, self.fontMetrics().height() + 8)
        visible = min(self.maxVisibleItems(), max(1, self.count()))
        height = row * visible + 4
        view.setMinimumSize(width, 0)
        view.setMaximumSize(width, height)
        view.setFixedSize(width, height)
        container = view.parentWidget()
        if container is not None:
            container.setMinimumSize(0, 0)
            container.setMaximumSize(width, height)
            container.setFixedSize(width, height)

    def _color_bars(self):
        dialog = self.window()
        if dialog is None:
            return []
        return list(dialog.findChildren(ColorPreview))

    def _set_color_bars_suppressed(self, suppressed: bool):
        # 只藏内部颜色条；外层 ColorPreviewSlot 保持高度，标签不跳
        visible = not suppressed
        for bar in self._color_bars():
            bar.setVisible(visible)

    def showPopup(self):
        # 避免和输入补全弹层叠在一起
        completer = self.completer()
        if completer is not None and completer.popup() is not None:
            completer.popup().hide()

        self._ensure_populated()
        self._prepare_popup_geometry()

        # 占位保留、不绘制颜色条，避免挡菜单且不挤动「正文颜色」标签
        self._set_color_bars_suppressed(True)

        view = self.view()
        view.setAutoFillBackground(True)
        super().showPopup()

        popup = view.window()
        if popup is not None and popup is not self.window():
            popup.setAutoFillBackground(True)
            popup.raise_()

    def hidePopup(self):
        super().hidePopup()
        self._set_color_bars_suppressed(False)


class ThemePreviewCard(QAbstractButton):
    """设置对话框的主题预览卡片：用真实主题令牌色自绘迷你界面缩略图。"""

    THUMB_H = 104  # 缩略图高度，余下是底部标签行

    def __init__(self, mode, label, parent=None):
        super().__init__(parent)
        self._mode = str(mode)
        self._label = str(label)
        self._tokens = theme_tokens(self._mode)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(176, 134)
        self.setText(label)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self._tokens
        checked = self.isChecked()
        w, h = self.width(), self.height()
        thumb_h = float(self.THUMB_H)

        def round_bar(x, y, bw, bh, color, alpha=255):
            sub = QPainterPath()
            sub.addRoundedRect(QRectF(x, y, bw, bh), bh / 2, bh / 2)
            c = QColor(color)
            c.setAlpha(alpha)
            p.fillPath(sub, c)

        # 缩略图：canvas 底 + 状态边框（选中 accent / 悬停加深 / 平常浅灰）
        rect = QRectF(1.0, 1.0, w - 2, thumb_h - 2)
        path = QPainterPath()
        path.addRoundedRect(rect, 10, 10)
        p.fillPath(path, QColor(t["canvas"]))
        if checked:
            border, pen_w = QColor(t["accent"]), 2.0
        elif self.underMouse():
            border, pen_w = QColor(t["border_strong"]), 1.5
        else:
            border, pen_w = QColor(t["border"]), 1.0
        p.setPen(QPen(border, pen_w))
        p.drawPath(path)

        # 迷你工具栏：surface 条 + 左侧胶囊（accent）+ 右侧两个小按钮
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t["surface"]))
        p.drawRoundedRect(QRectF(10, 8, w - 20, 18), 6, 6)
        round_bar(16, 13, 28, 8, t["accent"])
        round_bar(w - 40, 13, 12, 8, t["border_strong"])
        round_bar(w - 24, 13, 12, 8, t["border_strong"])

        # 迷你经文内容：标题行 + 三行正文
        round_bar(16, 38, 74, 8, t["text"], 100)
        round_bar(16, 54, w - 32, 7, t["text"], 60)
        round_bar(16, 66, w - 32, 7, t["text"], 60)
        round_bar(16, 78, 96, 7, t["text"], 60)

        # 选中标记：右上角圆点对勾
        if checked:
            cx, cy = w - 14.0, 14.0
            p.setBrush(QColor(t["accent"]))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx, cy), 8, 8)
            p.setPen(QPen(QColor("#FFFFFF"), 2.0))
            p.drawLine(QPointF(cx - 3.5, cy + 0.5), QPointF(cx - 1.0, cy + 3.0))
            p.drawLine(QPointF(cx - 1.0, cy + 3.0), QPointF(cx + 3.5, cy - 2.5))

        # 底部标签：选中 accent 加粗，平常灰
        f = QFont(self.font())
        f.setBold(checked)
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(QColor(t["accent"] if checked else t["text_muted"]))
        p.drawText(
            QRectF(0, thumb_h, w, h - thumb_h),
            Qt.AlignmentFlag.AlignCenter,
            self._label,
        )


class DisplaySettingsDialog(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setObjectName("settingsDialog")
        self.setMinimumSize(680, 560)
        self.resize(760, 620)
        self.settings = dict(settings)
        self._fonts_warmed = False
        self._build_ui()
        self._load_settings()
        self._center_on_screen()

    def reload(self, settings):
        """复用对话框时刷新当前设置。"""
        self.settings = dict(settings)
        self._load_settings()
        self._center_on_screen()

    def showEvent(self, event):
        super().showEvent(event)
        # 先只暖缓存；稍后再静默灌列表，避免打开瞬间 clear() 闪空白
        QTimer.singleShot(0, self._warmup_font_cache)
        QTimer.singleShot(50, self._populate_font_combos_quietly)

    def _font_combos(self):
        return (
            self.font_combo,
            self.title_font_combo,
            self.scripture_title_font_combo,
            self.verse_font_combo,
            self.caption_font_combo,
            self.footer_font_combo,
        )

    def _warmup_font_cache(self):
        _font_families()

    def _populate_font_combos_quietly(self):
        if self._fonts_warmed:
            return
        self._fonts_warmed = True
        for combo in self._font_combos():
            combo.setUpdatesEnabled(False)
            combo._ensure_populated()
            combo.setUpdatesEnabled(True)

    def _center_on_screen(self):
        screen = self.screen()
        if screen is None:
            return
        available = screen.availableGeometry()
        width = min(760, max(680, available.width() - 80))
        height = min(620, max(560, available.height() - 80))
        self.resize(width, height)
        self.move(
            available.x() + (available.width() - width) // 2,
            available.y() + (available.height() - height) // 2,
        )

    @staticmethod
    def _make_settings_form(page):
        form = QFormLayout(page)
        form.setContentsMargins(20, 20, 20, 20)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(12)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return form

    @staticmethod
    def _make_spin(lo, hi):
        spin = QSpinBox()
        spin.setRange(lo, hi)
        spin.setSuffix(" px")
        spin.setMinimumWidth(0)
        spin.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        return spin

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 12)
        root.setSpacing(12)

        tabs = QTabWidget()
        tabs.setObjectName("settingsTabs")
        tabs.setDocumentMode(True)

        text_page = QWidget()
        text_root = QVBoxLayout(text_page)
        text_root.setContentsMargins(8, 8, 8, 8)
        text_root.setSpacing(8)

        text_tabs = QTabWidget()
        text_tabs.setObjectName("settingsSubTabs")
        text_tabs.setDocumentMode(True)

        body_page = QWidget()
        body_form = self._make_settings_form(body_page)
        self.font_combo = SettingsFontComboBox()
        self.font_size = self._make_spin(12, 300)
        self.font_color_btn = ColorPreview("#FFFFFF")
        body_form.addRow("正文字体", self.font_combo)
        body_form.addRow("正文字号", self.font_size)
        body_form.addRow("正文颜色", ColorPreviewSlot(self.font_color_btn))
        self.punct_compact_cb = QCheckBox("标点紧凑（半角标点）")
        self.punct_compact_cb.setToolTip(
            "开启：逗号、句号、括号、引号等标点用半角字形，行内更紧凑；\n"
            "关闭：保留全角标点原字形（旧行为）"
        )
        body_form.addRow("标点样式", self.punct_compact_cb)
        text_tabs.addTab(body_page, "正文")

        title_page = QWidget()
        title_form = self._make_settings_form(title_page)
        self.title_font_combo = SettingsFontComboBox()
        self.title_size = self._make_spin(12, 300)
        self.title_color_btn = ColorPreview("#FFFFFF")
        title_form.addRow("标题字体", self.title_font_combo)
        title_form.addRow("标题字号", self.title_size)
        title_form.addRow("标题颜色", ColorPreviewSlot(self.title_color_btn))
        self.title_gap = self._make_spin(0, 200)
        self.title_gap.setSuffix(" px")
        self.title_gap.setToolTip("标题底部与正文区之间的额外间距")
        title_form.addRow("标题与正文间距", self.title_gap)
        text_tabs.addTab(title_page, "标题")

        scripture_title_page = QWidget()
        scripture_title_form = self._make_settings_form(scripture_title_page)
        self.scripture_title_font_combo = SettingsFontComboBox()
        self.scripture_title_size = self._make_spin(10, 200)
        self.scripture_title_color_btn = ColorPreview("#87CEEB")
        scripture_title_form.addRow("小标题字体", self.scripture_title_font_combo)
        scripture_title_form.addRow("小标题字号", self.scripture_title_size)
        scripture_title_form.addRow("小标题颜色", ColorPreviewSlot(self.scripture_title_color_btn))
        self.scripture_title_gap = self._make_spin(0, 200)
        self.scripture_title_gap.setSuffix(" px")
        self.scripture_title_gap.setToolTip("小标题底部与后续内容（题注/正文）的间距；0 = 紧贴正文（同大标题），1 起按像素增加")
        scripture_title_form.addRow("小标题与正文间距", self.scripture_title_gap)
        text_tabs.addTab(scripture_title_page, "小标题")

        verse_page = QWidget()
        verse_form = self._make_settings_form(verse_page)
        self.verse_font_combo = SettingsFontComboBox()
        self.verse_size = self._make_spin(10, 200)
        self.verse_color_btn = ColorPreview("#FFFFFF")
        verse_form.addRow("节号字体", self.verse_font_combo)
        verse_form.addRow("节号字号", self.verse_size)
        verse_form.addRow("节号颜色", ColorPreviewSlot(self.verse_color_btn))
        self.verse_gap_left = self._make_spin(0, 50)
        self.verse_gap_left.setSuffix(" px")
        self.verse_gap_left.setSpecialValueText("自动")
        self.verse_gap_left.setToolTip("节号左侧间距；0 = 自动（随节号字号）")
        verse_form.addRow("节号前间距", self.verse_gap_left)
        self.verse_gap_right = self._make_spin(0, 50)
        self.verse_gap_right.setSuffix(" px")
        self.verse_gap_right.setSpecialValueText("自动")
        self.verse_gap_right.setToolTip("节号右侧间距；0 = 自动（随节号字号）")
        verse_form.addRow("节号后间距", self.verse_gap_right)
        text_tabs.addTab(verse_page, "节号")

        caption_page = QWidget()
        caption_form = self._make_settings_form(caption_page)
        self.show_captions_cb = QCheckBox("显示题注（篇首注/说话人标签/细拉）")
        self.show_captions_cb.setToolTip(
            "开启：放映时显示题注表内容（需要译本数据库带题注表）；\n"
            "细拉跟随所在经节的末尾内联显示，其余题注显示在经节上方"
        )
        caption_form.addRow("显示题注", self.show_captions_cb)
        self.caption_font_combo = SettingsFontComboBox()
        self.caption_size = self._make_spin(10, 200)
        self.caption_color_btn = ColorPreview("#87CEEB")
        caption_form.addRow("题注字体", self.caption_font_combo)
        caption_form.addRow("题注字号", self.caption_size)
        caption_form.addRow("题注颜色", ColorPreviewSlot(self.caption_color_btn))
        self.caption_italic_cb = QCheckBox("斜体（区别于小标题）")
        self.caption_italic_cb.setToolTip(
            "开启：题注以斜体显示，与小标题的粗体形成层级；\n"
            "关闭：题注用正常字形"
        )
        caption_form.addRow("题注样式", self.caption_italic_cb)
        text_tabs.addTab(caption_page, "题注")

        footer_page = QWidget()
        footer_form = self._make_settings_form(footer_page)
        self.footer_font_combo = SettingsFontComboBox()
        self.footer_size = self._make_spin(10, 100)
        self.footer_color_btn = ColorPreview("#FFFFFF")
        footer_form.addRow("底注字体", self.footer_font_combo)
        footer_form.addRow("底注字号", self.footer_size)
        footer_form.addRow("底注颜色", ColorPreviewSlot(self.footer_color_btn))
        text_tabs.addTab(footer_page, "底注")

        text_root.addWidget(text_tabs)
        tabs.addTab(text_page, "文字设置")

        layout_page = QWidget()
        lf = QFormLayout(layout_page)
        lf.setContentsMargins(20, 20, 20, 20)
        lf.setHorizontalSpacing(18)
        lf.setVerticalSpacing(14)
        self.line_spacing = QSpinBox()
        self.line_spacing.setRange(100, 300)
        self.line_spacing.setSuffix("%")
        self.margin = QSpinBox()
        self.margin.setRange(0, 300)
        self.margin.setSuffix(" px")
        self.footer_height = QSpinBox()
        self.footer_height.setRange(20, 300)
        self.footer_height.setSuffix(" px")
        self.footer_text = QLineEdit()
        self.footer_text.setPlaceholderText("留空则不显示底注")
        self.channel_fade_ms = QSpinBox()
        self.channel_fade_ms.setRange(0, 2000)
        self.channel_fade_ms.setSingleStep(50)
        self.channel_fade_ms.setSuffix(" ms")
        self.channel_fade_ms.setToolTip("底栏「显示经文 / 显示讲篇」交叉淡化；0 为立刻切换")
        lf.addRow("行距", self.line_spacing)
        lf.addRow("左右边距", self.margin)
        lf.addRow("底注区域高度", self.footer_height)
        lf.addRow("底注文字", self.footer_text)
        lf.addRow("讲篇/经文切换", self.channel_fade_ms)
        tabs.addTab(layout_page, "布局与底注")

        bg_page = QWidget()
        bg_layout = QFormLayout(bg_page)
        bg_layout.setContentsMargins(20, 20, 20, 20)
        bg_layout.setHorizontalSpacing(18)
        bg_layout.setVerticalSpacing(14)
        self.bg_color_btn = ColorPreview("#FFFFFF")
        self.bg_image = QLineEdit()
        self.bg_image.setReadOnly(True)
        self.bg_image.setPlaceholderText("未选择背景图片")
        bg_choose = QPushButton("选择图片")
        bg_clear = QPushButton("清除")
        bg_row = QHBoxLayout()
        bg_row.setSpacing(8)
        bg_row.addWidget(self.bg_image, 1)
        bg_row.addWidget(bg_choose)
        bg_row.addWidget(bg_clear)
        bg_layout.addRow("背景颜色", ColorPreviewSlot(self.bg_color_btn))
        bg_layout.addRow("背景图片", bg_row)
        tabs.addTab(bg_page, "背景")

        bible_page = QWidget()
        bible_root = QVBoxLayout(bible_page)
        bible_root.setContentsMargins(20, 20, 20, 20)
        bible_root.setSpacing(12)
        # 译本名卡片网格：只能选择，不能在此新增（新译本 = 放入 .db 数据库文件）
        self.bible_version_grid = QWidget()
        self.bible_version_grid.setObjectName("versionCardGrid")
        self.bible_grid = QGridLayout(self.bible_version_grid)
        self.bible_grid.setSpacing(10)
        bible_root.addWidget(self.bible_version_grid)
        bible_root.addStretch(1)
        self._version_cards = {}
        self._selected_bible_file = ""
        tabs.addTab(bible_page, "圣经版本")

        theme_page = QWidget()
        theme_root = QVBoxLayout(theme_page)
        theme_root.setContentsMargins(20, 20, 20, 20)
        theme_root.setSpacing(12)
        cards_row = QHBoxLayout()
        cards_row.setContentsMargins(0, 0, 0, 0)
        cards_row.setSpacing(12)
        self.theme_light_card = ThemePreviewCard("light", "亮色")
        self.theme_dark_card = ThemePreviewCard("dark", "暗色")
        self._theme_group = QButtonGroup(self)  # 两卡互斥
        for card in (self.theme_light_card, self.theme_dark_card):
            self._theme_group.addButton(card)
            cards_row.addWidget(card)
        self.theme_light_card.clicked.connect(lambda: self._pick_theme("light"))
        self.theme_dark_card.clicked.connect(lambda: self._pick_theme("dark"))
        cards_row.addStretch(1)
        theme_root.addLayout(cards_row)
        theme_hint = QLabel("界面与控制台的亮色 / 暗色外观，投影画面的颜色不受影响")
        theme_root.addWidget(theme_hint)
        theme_root.addStretch(1)
        tabs.addTab(theme_page, "主题")

        root.addWidget(tabs, 1)
        bg_choose.clicked.connect(self._choose_bg)
        bg_clear.clicked.connect(self._clear_bg)

        for key, attr in [
            ("font_color", "font_color_btn"),
            ("title_color", "title_color_btn"),
            ("scripture_title_color", "scripture_title_color_btn"),
            ("verse_num_color", "verse_color_btn"),
            ("caption_color", "caption_color_btn"),
            ("footer_color", "footer_color_btn"),
            ("bg_color", "bg_color_btn"),
        ]:
            getattr(self, attr).clicked.connect(
                lambda k=key, a=attr: self._choose_color(k, getattr(self, a))
            )

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("确定")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)


    def _localize_color_dialog(self, dialog):
        translations = {
            "ok": "确定", "cancel": "取消", "reset": "重置",
            "add to custom colors": "添加到自定义颜色",
            "pick screen color": "拾取屏幕颜色",
            "color name": "颜色名称", "basic colors": "基本颜色",
            "custom colors": "自定义颜色", "hue": "色相",
            "saturation": "饱和度", "value": "明度", "red": "红",
            "green": "绿", "blue": "蓝", "alpha": "透明度",
        }
        for widget in dialog.findChildren(QWidget):
            candidates = []
            if isinstance(widget, QPushButton):
                candidates.append(("text", widget.text()))
            elif isinstance(widget, QLabel):
                candidates.append(("text", widget.text()))
            elif isinstance(widget, QGroupBox):
                candidates.append(("title", widget.title()))
            for attr, raw in candidates:
                key = raw.strip().rstrip(":").lower()
                translated = translations.get(key)
                if not translated:
                    continue
                if attr == "text":
                    widget.setText(translated)
                else:
                    widget.setTitle(translated)

    def _choose_color(self, key, button):
        current = self.settings.get(key, "#FFFFFF")
        if isinstance(current, QColor):
            start = current if current.isValid() else QColor("#FFFFFF")
        else:
            start = QColor(str(current))
            if not start.isValid():
                start = QColor("#FFFFFF")
        dialog = QColorDialog(start, self)
        dialog.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)
        dialog.setWindowTitle("选择颜色")
        QTimer.singleShot(0, lambda: self._localize_color_dialog(dialog))
        if dialog.exec() == QDialog.DialogCode.Accepted:
            color = dialog.currentColor()
            if color.isValid():
                value = color.name().upper()
                self.settings[key] = value
                self._set_color_button(button, value)

    def _set_color_button(self, button, color):
        if isinstance(color, QColor):
            value = color.name().upper() if color.isValid() else "#FFFFFF"
        else:
            q = QColor(str(color) if color is not None else "#FFFFFF")
            value = q.name().upper() if q.isValid() else "#FFFFFF"
        button.set_color(value)
        button.setToolTip(f"当前颜色：{value}，点击修改")

    def _choose_bg(self):
        dialog = QFileDialog(self, "选择背景图片")
        dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
        dialog.setNameFilter("图片文件 (*.png *.jpg *.jpeg *.bmp *.webp)")
        dialog.setWindowTitle("选择背景图片")
        buttons = dialog.findChildren(QPushButton)
        for button in buttons:
            text = button.text().strip().lower()
            if text in {"open", "&open"}:
                button.setText("打开")
            elif text in {"cancel", "&cancel"}:
                button.setText("取消")
        if dialog.exec() == QDialog.DialogCode.Accepted:
            paths = dialog.selectedFiles()
            if paths:
                self.bg_image.setText(paths[0])

    def _clear_bg(self):
        self.bg_image.clear()

    def _reload_bible_versions(self):
        """扫描可用译本重建卡片网格（每次打开对话框时刷新）。"""
        while self.bible_grid.count():
            item = self.bible_grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._version_cards = {}
        versions = available_bible_versions()
        cols = 4
        for i, version in enumerate(versions):
            card = QPushButton(version["name"])
            card.setObjectName("versionCard")
            card.setCheckable(True)
            card.setAutoExclusive(True)
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            card.setFixedSize(160, 52)
            card.setToolTip("点击选择该译本")
            card.clicked.connect(
                lambda checked=False, f=version["file"]: self._pick_bible_file(f)
            )
            self.bible_grid.addWidget(card, i // cols, i % cols)
            self._version_cards[str(version["file"])] = card
        for c in range(cols):
            self.bible_grid.setColumnStretch(c, 0)
        self.bible_grid.setColumnStretch(cols, 1)

    def _pick_bible_file(self, bible_file):
        self._selected_bible_file = str(bible_file)

    def _select_bible_file(self, bible_file):
        target = str(bible_file or "")
        if target not in self._version_cards and self._version_cards:
            target = next(iter(self._version_cards))  # 缺省 = 第一个内置译本
        self._selected_bible_file = target
        for file, card in self._version_cards.items():
            card.setChecked(file == target)

    def _pick_theme(self, theme):
        self._selected_theme = str(theme or "dark")

    def _select_theme(self, theme):
        target = "light" if str(theme or "").lower() == "light" else "dark"
        self._selected_theme = target
        self.theme_light_card.setChecked(target == "light")
        self.theme_dark_card.setChecked(target == "dark")

    def _load_settings(self):
        s = self.settings
        self._reload_bible_versions()
        self._select_bible_file(s.get("bible_file", ""))
        self._select_theme(s.get("theme", "dark"))
        self.font_combo.setCurrentFont(QFont(s.get("font_family", "微软雅黑")))
        self.font_size.setValue(int(s.get("font_size", 24)))
        self.title_font_combo.setCurrentFont(QFont(s.get("title_font_family", "微软雅黑")))
        self.title_size.setValue(int(s.get("title_size", 36)))
        self.title_gap.setValue(max(0, int(s.get("title_gap", 30) or 0)))
        self.scripture_title_gap.setValue(max(0, int(s.get("scripture_title_gap", 30) or 0)))
        self.scripture_title_font_combo.setCurrentFont(
            QFont(s.get("scripture_title_font_family", "微软雅黑"))
        )
        self.scripture_title_size.setValue(int(s.get("scripture_title_size", 30)))
        self.verse_font_combo.setCurrentFont(QFont(s.get("verse_num_font_family", "微软雅黑")))
        self.verse_size.setValue(int(s.get("verse_num_size", 24)))
        self.verse_gap_left.setValue(max(0, int(s.get("verse_num_gap_left", 0) or 0)))
        self.verse_gap_right.setValue(max(0, int(s.get("verse_num_gap_right", 0) or 0)))
        self.caption_font_combo.setCurrentFont(QFont(s.get("caption_font_family", "微软雅黑")))
        self.caption_size.setValue(int(s.get("caption_size", 24)))
        self.show_captions_cb.setChecked(
            str(s.get("show_captions", "True")).strip().lower()
            in ("true", "1", "yes", "on")
        )
        self.caption_italic_cb.setChecked(
            str(s.get("caption_italic", "True")).strip().lower()
            in ("true", "1", "yes", "on")
        )
        self.punct_compact_cb.setChecked(
            str(s.get("punct_halfwidth", "True")).strip().lower()
            in ("true", "1", "yes", "on")
        )
        self.footer_font_combo.setCurrentFont(QFont(s.get("footer_font_family", "微软雅黑")))
        self.footer_size.setValue(int(s.get("footer_size", 14)))
        self.line_spacing.setValue(int(s.get("line_spacing", 160)))
        self.margin.setValue(int(s.get("margin", 60)))
        self.footer_height.setValue(int(s.get("footer_height", 45)))
        self.footer_text.setText(str(s.get("footer_text", "")))
        try:
            fade_ms = int(s.get("channel_fade_ms", 400) or 400)
        except (TypeError, ValueError):
            fade_ms = 400
        self.channel_fade_ms.setValue(max(0, min(2000, fade_ms)))
        self.bg_image.setText(str(s.get("bg_image", "") or ""))
        for key, attr, fallback in [
            ("font_color", "font_color_btn", "#FFFFFF"),
            ("title_color", "title_color_btn", "#87CEEB"),
            ("scripture_title_color", "scripture_title_color_btn", "#87CEEB"),
            ("verse_num_color", "verse_color_btn", "#FFD700"),
            ("caption_color", "caption_color_btn", "#87CEEB"),
            ("footer_color", "footer_color_btn", "#AAAAAA"),
            ("bg_color", "bg_color_btn", "#000000"),
        ]:
            self._set_color_button(getattr(self, attr), s.get(key, fallback))

    def _color_hex(self, key, fallback="#FFFFFF"):
        value = self.settings.get(key, fallback)
        if isinstance(value, QColor):
            return value.name().upper() if value.isValid() else fallback
        color = QColor(str(value) if value is not None else fallback)
        return color.name().upper() if color.isValid() else fallback

    def get_settings(self):
        s = dict(self.settings)
        s.update({
            "bible_file": str(getattr(self, "_selected_bible_file", "") or ""),
            "theme": str(getattr(self, "_selected_theme", "") or "dark"),
            "font_family": self.font_combo.currentFont().family(),
            "font_size": self.font_size.value(),
            "font_color": self._color_hex("font_color", "#FFFFFF"),
            "title_font_family": self.title_font_combo.currentFont().family(),
            "title_size": self.title_size.value(),
            "title_gap": int(self.title_gap.value()),
            "scripture_title_gap": int(self.scripture_title_gap.value()),
            "title_color": self._color_hex("title_color", "#87CEEB"),
            "scripture_title_font_family": self.scripture_title_font_combo.currentFont().family(),
            "scripture_title_size": self.scripture_title_size.value(),
            "scripture_title_color": self._color_hex("scripture_title_color", "#87CEEB"),
            "verse_num_font_family": self.verse_font_combo.currentFont().family(),
            "verse_num_size": self.verse_size.value(),
            "verse_num_gap_left": int(self.verse_gap_left.value()),
            "verse_num_gap_right": int(self.verse_gap_right.value()),
            "punct_halfwidth": self.punct_compact_cb.isChecked(),
            "verse_num_color": self._color_hex("verse_num_color", "#FFD700"),
            "caption_font_family": self.caption_font_combo.currentFont().family(),
            "caption_size": self.caption_size.value(),
            "caption_color": self._color_hex("caption_color", "#87CEEB"),
            "caption_italic": self.caption_italic_cb.isChecked(),
            "show_captions": self.show_captions_cb.isChecked(),
            "footer_font_family": self.footer_font_combo.currentFont().family(),
            "footer_size": self.footer_size.value(),
            "footer_color": self._color_hex("footer_color", "#AAAAAA"),
            "line_spacing": self.line_spacing.value(),
            "margin": self.margin.value(),
            "footer_height": self.footer_height.value(),
            "footer_text": self.footer_text.text(),
            "bg_color": self._color_hex("bg_color", "#000000"),
            "bg_image": self.bg_image.text(),
            "channel_fade_ms": int(self.channel_fade_ms.value()),
        })
        return s


class ToolBarWidget(QWidget):
    """主工具栏：自适应双行流式布局——窗口窄时按钮折到第二行，不再折叠进 » 菜单。

    兼容旧 QToolBar 调用：addWidget / addSeparator / insertWidget(before, w)。
    """

    settings_changed = pyqtSignal(dict)
    scroll_speed_changed = pyqtSignal(int)
    extend_toggled = pyqtSignal()
    prepare_extend_menu = pyqtSignal(object)
    extend_screen_picked = pyqtSignal(str)
    footer_triggered = pyqtSignal()
    topmost_toggled = pyqtSignal(bool)
    scroll_up = pyqtSignal()
    scroll_down = pyqtSignal()
    clear_requested = pyqtSignal()

    SPEED_LABELS = ["暂停"] + [f"{i}档" for i in range(1, 10)]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("mainToolBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._items = []          # 按顺序收集全部条目（按钮/分隔符/容器）
        self._rows_ready = False  # 双行布局就绪前只收集不装配
        self.theme = "dark"
        self.settings = {}
        self._speed = 0
        self._settings_dialog = None
        self._single_screen = False
        self._extend_active = False

        # 投影状态胶囊：主窗口经 _update_mode_badge 驱动
        self.mode_badge = ProjectionBadge()
        self.mode_badge.set_theme(self.theme)
        self.addWidget(self.mode_badge)

        # —— 输出 ——
        extend_wrap = QWidget()
        extend_wrap.setObjectName("extendBtnWrap")
        extend_wrap.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        extend_wrap.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        extend_row = QHBoxLayout(extend_wrap)
        extend_row.setContentsMargins(0, 0, 0, 0)
        extend_row.setSpacing(0)
        self.extend_btn = ToolbarButton("扩展显示")
        self.extend_btn.setObjectName("extendBtn")
        self.extend_btn.setToolTip("开启 / 关闭扩展显示  F12")
        self.extend_btn.clicked.connect(self.extend_toggled)
        self.extend_arrow = QToolButton()
        self.extend_arrow.setObjectName("extendArrowBtn")
        self.extend_arrow.setCursor(Qt.CursorShape.PointingHandCursor)
        self.extend_arrow.setAutoRaise(False)
        self.extend_arrow.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.extend_arrow.setFixedHeight(ToolbarButton.HEIGHT)
        self.extend_arrow.setFixedWidth(28)
        self.extend_arrow.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.extend_arrow.setArrowType(Qt.ArrowType.NoArrow)
        self.extend_arrow.setText("▾")
        self.extend_arrow.setToolTip("选择投影屏幕")
        # 自绘下拉浮层：不用 QMenu——Qt6 给 QMenu/Popup 套直角投影层（黑框来源）
        self.extend_popup = ExtendScreenPopup(self.extend_arrow)
        self.extend_popup.item_picked.connect(self.extend_screen_picked.emit)
        self.extend_arrow.clicked.connect(self.popup_extend_screen_menu)
        extend_row.addWidget(self.extend_btn)
        extend_row.addWidget(self.extend_arrow)
        self.extend_wrap = extend_wrap
        self.addWidget(extend_wrap)

        self.topmost_btn = ToolbarButton("置顶")
        self.topmost_btn.setObjectName("topmostBtn")
        self.topmost_btn.setCheckable(True)
        self.topmost_btn.setChecked(True)
        self.topmost_btn.setEnabled(False)
        self.topmost_btn.setToolTip("扩展窗口始终置顶")
        self.topmost_btn.toggled.connect(self.topmost_toggled)
        self.addWidget(self.topmost_btn)

        self.clear_btn = ToolbarButton("清屏")
        self.clear_btn.setObjectName("clearBtn")
        self.clear_btn.setToolTip("清空预览与扩展屏经文")
        self.clear_btn.clicked.connect(self.clear_requested)
        self.addWidget(self.clear_btn)

        self.addSeparator()

        # —— 显示 / 讲篇入口锚点 ——
        self.show_titles_btn = ToolbarButton("小标题")
        self.show_titles_btn.setObjectName("showTitlesBtn")
        self.show_titles_btn.setCheckable(True)
        self.show_titles_btn.setToolTip("显示 / 隐藏经文小标题")
        self.show_titles_btn.toggled.connect(self._toggle_scripture_titles)
        self.addWidget(self.show_titles_btn)

        # 讲篇 / 全文搜索插到此分隔符之前
        self._search_anchor_action = self.addSeparator()

        # —— 滚动 ——
        scroll_wrap = QWidget()
        scroll_wrap.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        scroll_layout = QHBoxLayout(scroll_wrap)
        scroll_layout.setContentsMargins(0, 0, 0, 0)
        scroll_layout.setSpacing(3)
        scroll_layout.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.speed_buttons = []
        for speed, text in [(0, "暂停")] + [(i, f"{i}档") for i in range(1, 10)]:
            btn = ToolbarButton(text, kind="speed")
            btn.setObjectName("speedBtn")
            btn.setCheckable(True)
            btn.setAutoExclusive(False)
            btn.setToolTip("暂停自动滚动" if speed == 0 else f"自动滚动 {speed} 档")
            btn.setProperty("speedValue", speed)
            btn.clicked.connect(lambda checked=False, s=speed: self._set_speed(s))
            self.speed_buttons.append(btn)
            scroll_layout.addWidget(btn)
        self.addWidget(scroll_wrap)
        self._set_speed(0)
        self._finish_rows_build()

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.addWidget(spacer)
        self._spacer = spacer  # 弹性占位：单行时把「更多」组顶到右侧，折行时隐藏
        self.addSeparator()

        # —— 更多 ——
        self.settings_btn = ToolbarButton("设置")
        self.settings_btn.setObjectName("settingsBtn")
        self.settings_btn.clicked.connect(self._open_settings)
        self.addWidget(self.settings_btn)

        self.help_btn = ToolbarButton("帮助")
        self.help_btn.setObjectName("helpBtn")
        self.help_btn.setToolTip("查看快捷键说明  F1")
        self.help_btn.clicked.connect(self._open_help)
        self.addWidget(self.help_btn)

        self.update_btn = ToolbarButton("关于")
        self.update_btn.setObjectName("aboutBtn")
        self.update_btn.setToolTip("软件简介、联系方式与检查更新")
        self.update_btn.clicked.connect(self._open_about)
        self.addWidget(self.update_btn)

    def _open_about(self):
        from ui.about_dialog import AboutDialog

        AboutDialog(self.window()).exec()

    def set_mode_badge(self, text: str, *, tip: str | None = None, mode: str = "idle"):
        """更新投影状态胶囊；mode 见 ProjectionBadge.MODES（经文/讲篇均有绿·黄）。"""
        if self.mode_badge is None:
            return
        self.mode_badge.set_state(mode, text)
        if tip:
            self.mode_badge.setToolTip(tip)

    def set_theme(self, theme):
        """主题切换时同步胶囊/浮层配色（全局 QSS 重载不会通知自绘控件）。"""
        self.theme = str(theme or "dark")
        if self.mode_badge is not None:
            self.mode_badge.set_theme(self.theme)
        self.extend_popup.set_theme(self.theme)

    def load_settings(self, settings):
        self.settings = dict(settings)
        self.set_theme(settings.get("theme", "dark"))  # 同步自绘胶囊的主题
        blocked = self.topmost_btn.blockSignals(True)
        self.topmost_btn.setChecked(settings.get("extension_topmost", True))
        self.topmost_btn.blockSignals(blocked)

        raw_titles = settings.get("show_scripture_titles", False)
        if isinstance(raw_titles, str):
            show_titles = raw_titles.strip().lower() in {"true", "1", "yes", "on"}
        else:
            show_titles = bool(raw_titles)
        self.settings["show_scripture_titles"] = show_titles

        blocked = self.show_titles_btn.blockSignals(True)
        self.show_titles_btn.setChecked(show_titles)
        self.show_titles_btn.blockSignals(blocked)

    def _toggle_scripture_titles(self, checked):
        self.settings["show_scripture_titles"] = bool(checked)
        self.settings_changed.emit(dict(self.settings))

    def _open_settings(self):
        parent = self.window()
        if self._settings_dialog is None:
            self._settings_dialog = DisplaySettingsDialog(self.settings, parent)
        else:
            self._settings_dialog.reload(self.settings)
        if self._settings_dialog.exec() == QDialog.DialogCode.Accepted:
            self.settings = self._settings_dialog.get_settings()
            self.settings_changed.emit(self.settings)

    def _open_help(self):
        HelpShortcutsDialog(self.window()).exec()

    # ---- 双行流式布局（替代 QToolBar 的折叠行为） ----
    def _finish_rows_build(self):
        """按钮全部创建后挂双行布局，之后按窗口宽度分流。"""
        self._items = list(self._items)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 8)
        root.setSpacing(0)
        self._row1 = QHBoxLayout()
        self._row1.setSpacing(6)
        self._row1.setContentsMargins(0, 0, 0, 0)
        self._row1.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self._row2 = QHBoxLayout()
        self._row2.setSpacing(6)
        self._row2.setContentsMargins(0, 0, 0, 0)
        self._row2.setAlignment(Qt.AlignmentFlag.AlignLeft)
        root.addLayout(self._row1)
        root.addLayout(self._row2)
        self._split_cache = None
        # 初始全部装第一行；首次 show/resize 后按实际宽度分流
        for it in self._items:
            self._row1.addWidget(it)
        self._rows_ready = True

    def addWidget(self, w):  # noqa: N802（兼容 QToolBar 调用名）
        self._items.append(w)
        if self._rows_ready:
            self._repack()
        return w

    def addSeparator(self):  # noqa: N802
        sep = QFrame()
        sep.setObjectName("mainToolBarSep")
        sep.setFixedWidth(1)
        sep.setFixedHeight(40)
        self.addWidget(sep)
        return sep

    def insertWidget(self, before, w):  # noqa: N802
        try:
            idx = self._items.index(before)
        except ValueError:
            self.addWidget(w)
            return w
        self._items.insert(idx, w)
        if self._rows_ready:
            self._repack()
        return w

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._relayout()

    def minimumSizeHint(self):
        # 允许窗口变窄由折行接管；若不重写，布局最小宽=单行内容总宽（~1200px），
        # 窄窗口下顶住不放导致整行溢出被裁（速度档按钮被切一半的根因）
        return QSize(360, 56)

    def showEvent(self, event):
        super().showEvent(event)
        self._relayout()

    def _repack(self):
        """条目顺序变化后重建两行。"""
        for row in (self._row1, self._row2):
            while row.count():
                w = row.takeAt(0).widget()
                if w is not None:
                    w.setParent(self)
        self._split_cache = None
        self._relayout()

    def _relayout(self):
        """按当前宽度分两行：第一行放不下的条目折到第二行。"""
        if not self._items:
            return
        avail = max(160, self.width() - 24)
        sp = 6
        split = len(self._items)
        total = 0
        for i, it in enumerate(self._items):
            # 隐藏条目（如单屏模式的状态胶囊）不占折行宽度
            wd = it.sizeHint().width()
            if wd < 0:
                # 自绘条目（状态胶囊）/分隔线无 sizeHint，用固定尺寸兜底
                wd = it.minimumSize().width()
            if not it.isVisibleTo(self):
                wd = 0
            if total + wd > avail and i > 0:
                split = i
                break
            total += wd + sp
        if split == self._split_cache:
            return
        self._split_cache = split
        for row in (self._row1, self._row2):
            while row.count():
                w = row.takeAt(0).widget()
                if w is not None:
                    w.setParent(self)
        spacer = getattr(self, "_spacer", None)
        wrapped = split < len(self._items)
        for i, it in enumerate(self._items):
            if it is spacer:
                # 弹性占位：单行时加 stretch 顶右；折行时隐藏（两行左对齐）
                if i < split:
                    self._row1.addStretch(1)
                spacer.hide()
                continue
            if i < split:
                self._row1.addWidget(it)
            else:
                self._row2.addWidget(it)
        self._row2.setContentsMargins(0, 6 if wrapped else 0, 0, 0)

    def _set_speed(self, speed):
        speed = max(0, min(9, int(speed)))
        self._speed = speed
        for i, btn in enumerate(self.speed_buttons):
            btn.setChecked(i == speed)
        self.scroll_speed_changed.emit(speed)

    def current_speed(self):
        return self._speed

    def popup_extend_screen_menu(self):
        """弹出屏幕选择浮层（非阻塞）：左对齐「扩展显示」按钮下缘，屏幕防溢出。"""
        popup = self.extend_popup
        if popup.isVisible():
            popup.close()  # 点箭头 toggle：开着就收
            return
        popup.clear_items()
        self.prepare_extend_menu.emit(popup)
        popup.adjustSize()
        origin = self.extend_wrap.mapToGlobal(self.extend_wrap.rect().bottomLeft())
        pos = QPoint(origin)
        screen = self.window().screen()
        if screen is not None:
            avail = screen.availableGeometry()
            if pos.x() + popup.width() > avail.right():
                pos.setX(avail.right() - popup.width())
            if pos.y() + popup.height() > avail.bottom():
                # 下方放不下翻到按钮上方；工具栏贴顶时也别翻出屏幕
                pos.setY(max(avail.top(), origin.y() - popup.height() - 6))
        popup.move(pos)
        popup.show()

    def set_extend_active(self, active):
        self._extend_active = bool(active)
        if self._extend_active:
            if getattr(self, "_single_screen", False):
                self.extend_btn.setText("退出全屏")
                self.extend_btn.setToolTip("退出全屏显示  Esc / F12")
            else:
                self.extend_btn.setText("关闭扩展")
                self.extend_btn.setToolTip("关闭扩展显示  Esc")
                self.topmost_btn.setEnabled(True)
        else:
            if getattr(self, "_single_screen", False):
                self.extend_btn.setText("全屏显示")
                self.extend_btn.setToolTip("全屏显示  F12")
            else:
                self.extend_btn.setText("扩展显示")
                self.extend_btn.setToolTip("开启 / 关闭扩展显示  F12")
                self.topmost_btn.setEnabled(False)

    def set_screen_mode(self, single):
        """按屏幕数切换形态：单屏时按钮变「全屏显示」，无屏幕选择菜单；
        状态胶囊整个隐藏（单屏没有「投影中」可言）。"""
        self._single_screen = bool(single)
        self.extend_arrow.setVisible(not self._single_screen)
        if self.mode_badge is not None:
            self.mode_badge.setVisible(not self._single_screen)
        self._relayout()
        # 三角隐藏后胶囊右侧圆角改由主按钮承担（QSS [solo="true"]）
        self.extend_btn.setProperty("solo", self._single_screen)
        style = self.extend_btn.style()
        style.unpolish(self.extend_btn)
        style.polish(self.extend_btn)
        self.set_extend_active(getattr(self, "_extend_active", False))
