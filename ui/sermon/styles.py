"""讲篇模块样式：沿用主应用令牌与蓝系 accent。"""

from __future__ import annotations

from core.paths import styles_dir as default_styles_dir
from ui.themes.stylesheet import RADIUS, SPACE, FONT_FAMILY, theme_tokens


def sermon_accent(theme: str = "dark") -> dict[str, str]:
    """讲篇强调色：与主界面蓝系 accent 一致，避免暖金跳色。"""
    t = theme_tokens(theme)
    return {
        "sermon": t["accent"],
        "sermon_hover": t["accent_hover"],
        "sermon_pressed": t["accent_pressed"],
        "sermon_soft": t["accent_soft"],
        "sermon_text": t["accent_text"],
        "sermon_on": "#FFFFFF",
    }


def _arrow_down(theme: str) -> str:
    suffix = "dark" if theme == "dark" else "light"
    return (default_styles_dir() / f"arrow-down-{suffix}.svg").as_posix()


def build_sermon_stylesheet(theme: str = "dark", arrow_down: str | None = None) -> str:
    """讲篇编辑器 / 演讲者视图 / 会话底栏 QSS。"""
    t = theme_tokens(theme)
    a = sermon_accent(theme)
    r = RADIUS
    s = SPACE
    arrow = arrow_down or _arrow_down(theme)
    return f"""
/* —— 讲篇编辑器 —— */
QWidget#sermonEditorWindow {{
    background: {t['canvas']};
    color: {t['text']};
    font-family: {FONT_FAMILY};
    font-size: 13px;
}}
QWidget#sermonEditorWindow QMenuBar {{
    background: {t['surface']};
    color: {t['text']};
    border-bottom: 1px solid {t['border']};
    padding: 2px 8px;
}}
QWidget#sermonEditorWindow QMenuBar::item {{
    background: transparent;
    color: {t['text']};
    padding: 6px 10px;
    border-radius: {r['sm']}px;
}}
QWidget#sermonEditorWindow QMenuBar::item:selected {{
    background: {t['control_hover']};
    color: {t['text']};
}}
QWidget#sermonEditorWindow QMenuBar::item:pressed {{
    background: {t['accent_soft']};
    color: {t['accent_text']};
}}
QWidget#sermonEditorWindow QMenu {{
    background: {t['surface_raised']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: {r['sm']}px;
    padding: 4px;
}}
QWidget#sermonEditorWindow QMenu::item {{
    background: transparent;
    color: {t['text']};
    padding: 7px 22px 7px 14px;
    border-radius: {r['sm']}px;
    min-height: 28px;
}}
QWidget#sermonEditorWindow QMenu::item:selected {{
    background: {t['accent_soft']};
    color: {t['accent_text']};
}}
QWidget#sermonEditorWindow QMenu::item:disabled {{
    color: {t['text_faint']};
}}
QWidget#sermonEditorWindow QMenu::separator {{
    height: 1px;
    background: {t['border']};
    margin: 4px 8px;
}}
QWidget#sermonEditorWindow QStatusBar {{
    background: {t['surface']};
    color: {t['text_muted']};
    border-top: 1px solid {t['border']};
}}
QLabel#sermonConsoleTitle {{
    font-size: 18px;
    font-weight: 600;
    color: {t['text']};
}}
QLabel#sermonConsoleHint {{
    color: {t['text_muted']};
    font-size: 15px;
    padding: 24px;
}}
QLabel#sermonConsoleStatus {{
    color: {t['text_muted']};
    font-size: 12px;
}}
QWidget#sermonEditorWindow QTextEdit {{
    background: {t['surface']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: {r['sm']}px;
    padding: 12px;
    font-size: 16px;
}}
QTabWidget#sermonSideTabs {{
    background: transparent;
    border: none;
}}
QTabWidget#sermonSideTabs::pane {{
    background: transparent;
    border: none;
    top: 0;
    margin: 0;
    padding: 0;
}}
QTabWidget#sermonSideTabs QTabBar {{
    background: transparent;
    border: none;
    alignment: center;
}}
QTabWidget#sermonSideTabs QTabBar::tab {{
    background: transparent;
    color: {t['text_muted']};
    border: none;
    border-bottom: 2px solid transparent;
    padding: 10px 6px 8px 6px;
    margin: 0;
    min-width: 56px;
    font-size: 13px;
    font-weight: 500;
}}
QTabWidget#sermonSideTabs QTabBar::tab:selected {{
    background: transparent;
    color: {a['sermon_text']};
    font-weight: 600;
    border-bottom: 2px solid {a['sermon']};
}}
QTabWidget#sermonSideTabs QTabBar::tab:hover:!selected {{
    color: {t['text']};
    background: transparent;
}}
QPushButton#sermonBackBtn {{
    background: {t['control']};
    color: {t['text']};
    border: 1px solid {t['border']};
}}
QPushButton#sermonBackBtn:hover {{
    background: {t['control_hover']};
}}
QLabel#sermonSectionLabel {{
    color: {t['text']};
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 0.04em;
    padding: 2px 0 4px 0;
}}
QPushButton#sermonToggleBtn {{
    background: {t['control']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: {r['sm']}px;
    padding: 2px 10px;
    min-height: 26px;
    max-height: 28px;
    font-size: 12px;
}}
QPushButton#sermonToggleBtn:hover {{
    background: {t['control_hover']};
    border-color: {t['border_strong']};
}}
QPushButton#sermonToggleBtn:checked {{
    background: {a['sermon_soft']};
    color: {a['sermon_text']};
    border: 1px solid {a['sermon']};
    font-weight: 600;
}}
QPushButton#sermonToggleBtn:checked:hover {{
    background: {a['sermon']};
    color: {a['sermon_on']};
}}
QWidget#sermonBackgroundPanel,
QWidget#sermonPropertyPanel,
QWidget#sermonAnimPanel,
QWidget#sermonTransitionPanel {{
    background: transparent;
}}
QScrollArea#sermonPropertyScroll {{
    background: transparent;
    border: none;
}}
QScrollArea#sermonPropertyScroll > QWidget > QWidget {{
    background: transparent;
}}
QLabel#sermonHint {{
    color: {t['text_faint']};
    font-size: 11px;
    line-height: 1.35;
}}
QPushButton#sermonTransitionBtn {{
    background: {t['control']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: {r['sm']}px;
    padding: 4px 6px;
    min-height: 36px;
    max-height: 42px;
    font-size: 12px;
}}
QPushButton#sermonTransitionBtn:hover {{
    background: {t['control_hover']};
}}
QPushButton#sermonTransitionBtn:checked {{
    background: {a['sermon']};
    color: {a['sermon_on']};
    border-color: {a['sermon']};
}}
QWidget#sermonBackgroundPanel QPushButton,
QWidget#sermonPropertyPanel QPushButton,
QWidget#sermonAnimPanel QPushButton {{
    background: {t['control']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: {r['sm']}px;
    padding: 2px 8px;
    min-height: 26px;
    max-height: 28px;
}}
QWidget#sermonBackgroundPanel QPushButton:hover,
QWidget#sermonPropertyPanel QPushButton:hover,
QWidget#sermonAnimPanel QPushButton:hover {{
    background: {t['control_hover']};
}}
QWidget#sermonPropertyPanel QPushButton#sermonToggleBtn {{
    background: {t['control']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: {r['sm']}px;
    padding: 2px 10px;
    min-height: 26px;
    max-height: 28px;
    font-size: 12px;
    font-weight: 400;
}}
QWidget#sermonPropertyPanel QPushButton#sermonToggleBtn:hover {{
    background: {t['control_hover']};
    border-color: {t['border_strong']};
}}
QWidget#sermonPropertyPanel QPushButton#sermonToggleBtn:checked {{
    background: {a['sermon_soft']};
    color: {a['sermon_text']};
    border: 1px solid {a['sermon']};
    font-weight: 600;
}}
QWidget#sermonPropertyPanel QPushButton#sermonToggleBtn:checked:hover {{
    background: {a['sermon']};
    color: {a['sermon_on']};
}}
QWidget#sermonBackgroundPanel QComboBox,
QWidget#sermonBackgroundPanel QSpinBox,
QWidget#sermonPropertyPanel QComboBox,
QWidget#sermonPropertyPanel QSpinBox,
QWidget#sermonAnimPanel QComboBox,
QWidget#sermonAnimPanel QSpinBox {{
    background: {t['control']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: {r['sm']}px;
    padding: 4px 28px 4px 10px;
    min-height: 28px;
}}
QWidget#sermonBackgroundPanel QComboBox QLineEdit,
QWidget#sermonPropertyPanel QComboBox QLineEdit,
QWidget#sermonAnimPanel QComboBox QLineEdit,
QToolBar#sermonToolBar QComboBox QLineEdit {{
    background: transparent;
    color: {t['text']};
    border: none;
    padding: 0;
    margin: 0;
    selection-background-color: {t['accent']};
    selection-color: #FFFFFF;
}}
QWidget#sermonBackgroundPanel QComboBox:hover,
QWidget#sermonPropertyPanel QComboBox:hover,
QWidget#sermonAnimPanel QComboBox:hover,
QWidget#sermonBackgroundPanel QSpinBox:hover,
QWidget#sermonPropertyPanel QSpinBox:hover,
QWidget#sermonAnimPanel QSpinBox:hover {{
    border-color: {t['border_strong']};
}}
QWidget#sermonBackgroundPanel QComboBox:focus,
QWidget#sermonPropertyPanel QComboBox:focus,
QWidget#sermonAnimPanel QComboBox:focus,
QWidget#sermonBackgroundPanel QSpinBox:focus,
QWidget#sermonPropertyPanel QSpinBox:focus,
QWidget#sermonAnimPanel QSpinBox:focus {{
    border: 2px solid {t['focus_ring']};
}}
QWidget#sermonBackgroundPanel QComboBox::drop-down,
QWidget#sermonPropertyPanel QComboBox::drop-down,
QWidget#sermonAnimPanel QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 28px;
    border: none;
}}
QWidget#sermonBackgroundPanel QComboBox::down-arrow,
QWidget#sermonPropertyPanel QComboBox::down-arrow,
QWidget#sermonAnimPanel QComboBox::down-arrow {{
    image: url({arrow});
    width: 12px;
    height: 8px;
}}
QWidget#sermonBackgroundPanel QComboBox QAbstractItemView,
QWidget#sermonPropertyPanel QComboBox QAbstractItemView,
QWidget#sermonAnimPanel QComboBox QAbstractItemView {{
    background: {t['surface_raised']};
    color: {t['text']};
    border: none;
    border-radius: {r['sm']}px;
    selection-background-color: {t['accent']};
    selection-color: #FFFFFF;
    outline: none;
    padding: 4px;
}}
QWidget#sermonBackgroundPanel QComboBox QAbstractItemView::item,
QWidget#sermonPropertyPanel QComboBox QAbstractItemView::item,
QWidget#sermonAnimPanel QComboBox QAbstractItemView::item,
QToolBar#sermonToolBar QComboBox QAbstractItemView::item {{
    min-height: 30px;
    padding: 6px 12px;
}}
QWidget#sermonBackgroundPanel QComboBox QAbstractItemView::item:hover,
QWidget#sermonPropertyPanel QComboBox QAbstractItemView::item:hover,
QWidget#sermonAnimPanel QComboBox QAbstractItemView::item:hover,
QToolBar#sermonToolBar QComboBox QAbstractItemView::item:hover {{
    background: {t['control_hover']};
    color: {t['text']};
}}
QWidget#sermonBackgroundPanel QComboBox QAbstractItemView::item:selected,
QWidget#sermonPropertyPanel QComboBox QAbstractItemView::item:selected,
QWidget#sermonAnimPanel QComboBox QAbstractItemView::item:selected,
QToolBar#sermonToolBar QComboBox QAbstractItemView::item:selected {{
    background: {t['accent']};
    color: #FFFFFF;
}}
QWidget#sermonBackgroundPanel QLabel,
QWidget#sermonPropertyPanel QLabel {{
    color: {t['text_muted']};
    font-size: 12px;
}}
QWidget#sermonBackgroundPanel QLabel#sermonSectionLabel,
QWidget#sermonPropertyPanel QLabel#sermonSectionLabel {{
    color: {t['text']};
    font-size: 12px;
    font-weight: 600;
}}
QWidget#sermonBackgroundPanel QLabel#sermonHint,
QWidget#sermonPropertyPanel QLabel#sermonHint,
QWidget#sermonAnimPanel QLabel#sermonHint {{
    color: {t['text_faint']};
    font-size: 11px;
}}
QWidget#sermonAnimPanel QListWidget {{
    background: {t['control']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: {r['sm']}px;
    padding: 4px;
    outline: none;
}}
QWidget#sermonAnimPanel QListWidget::item {{
    color: {t['text']};
    padding: 6px 8px;
    border-radius: {r['sm']}px;
}}
QWidget#sermonAnimPanel QListWidget::item:hover {{
    background: {t['control_hover']};
}}
QWidget#sermonAnimPanel QListWidget::item:selected {{
    background: {t['accent_soft']};
    color: {t['accent_text']};
}}

/* 工具栏 */
QToolBar#sermonToolBar {{
    background: {t['surface']};
    border-bottom: 1px solid {t['border']};
    spacing: {s['sm']}px;
    padding: {s['sm']}px {s['md']}px;
    min-height: 52px;
}}
QToolBar#sermonToolBar::separator {{
    background: {t['border']};
    width: 1px;
    margin: 8px 6px;
}}
QLabel#sermonTitleLabel {{
    color: {t['text']};
    font-size: 15px;
    font-weight: 600;
    padding: 0 8px 0 2px;
    min-width: 120px;
}}
QLabel#sermonToolSection {{
    color: {t['text_faint']};
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.04em;
    padding: 0 4px;
}}
QToolBar#sermonToolBar QPushButton {{
    background: {t['control']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: {r['sm']}px;
    padding: 6px 12px;
    min-height: 32px;
    font-size: 13px;
}}
QToolBar#sermonToolBar QPushButton:hover {{
    background: {t['control_hover']};
    border-color: {t['border_strong']};
}}
QToolBar#sermonToolBar QPushButton:pressed {{
    background: {t['control_pressed']};
}}
QToolBar#sermonToolBar QPushButton:disabled {{
    color: {t['text_faint']};
    background: {t['surface_sunken']};
}}
QToolBar#sermonToolBar QPushButton:focus {{
    border: 2px solid {t['focus_ring']};
}}
QPushButton#sermonPlayBtn {{
    background: {a['sermon']};
    color: {a['sermon_on']};
    border: 1px solid {a['sermon']};
    font-weight: 700;
    padding: 0 16px;
}}
QPushButton#sermonPlayBtn:hover {{
    background: {a['sermon_hover']};
    border-color: {a['sermon_hover']};
}}
QPushButton#sermonPlayBtn:pressed {{
    background: {a['sermon_pressed']};
}}
QPushButton#sermonPlayBtn:disabled {{
    background: {t['surface_sunken']};
    color: {t['text_faint']};
    border-color: {t['border']};
}}
QPushButton#sermonStopBtn {{
    background: transparent;
    color: {t['danger_text']};
    border: 1px solid {t['danger']};
    font-weight: 600;
    padding: 0 14px;
}}
QPushButton#sermonStopBtn:hover {{
    background: {t['danger']};
    color: #FFFFFF;
}}
QPushButton#sermonStopBtn:disabled {{
    color: {t['text_faint']};
    border-color: {t['border']};
    background: transparent;
}}
QToolBar#sermonToolBar QComboBox {{
    background: {t['control']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: {r['sm']}px;
    padding: 4px 28px 4px 10px;
    min-height: 32px;
    min-width: 80px;
}}
QToolBar#sermonToolBar QComboBox:hover {{
    border-color: {t['border_strong']};
}}
QToolBar#sermonToolBar QComboBox:focus {{
    border: 2px solid {t['focus_ring']};
}}
QToolBar#sermonToolBar QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 28px;
    border: none;
}}
QToolBar#sermonToolBar QComboBox::down-arrow {{
    image: url({arrow});
    width: 12px;
    height: 8px;
}}
QToolBar#sermonToolBar QComboBox QAbstractItemView {{
    background: {t['surface_raised']};
    color: {t['text']};
    border: none;
    border-radius: {r['sm']}px;
    selection-background-color: {t['accent']};
    selection-color: #FFFFFF;
    outline: none;
    padding: 4px;
}}

/* 左侧幻灯片列 */
QWidget#sermonSlideList {{
    background: {t['surface']};
    border-right: 1px solid {t['border']};
}}
QLabel#sermonPanelTitle {{
    color: {t['text']};
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    padding: 2px 0 6px 0;
}}
QListWidget#sermonSlideListView {{
    background: {t['surface']};
    border: none;
    outline: none;
    padding: 2px;
}}
/* PPT 式缩略图：浅底细边、页码小字、选中细蓝框（不要粗圆角大蓝底） */
QListWidget#sermonSlideListView::item {{
    background: {t['surface_raised']};
    color: {t['text_muted']};
    border: 1px solid {t['border']};
    border-radius: 3px;
    padding: 4px 4px 2px 4px;
    margin: 0 0 4px 0;
}}
QListWidget#sermonSlideListView::item:hover {{
    background: {t['control_hover']};
    border-color: {t['border_strong']};
    color: {t['text']};
}}
QListWidget#sermonSlideListView::item:selected {{
    background: {t['surface_raised']};
    border: 2px solid {a['sermon']};
    color: {a['sermon_text']};
    font-weight: 600;
}}
QWidget#sermonSlideList QPushButton {{
    background: {t['control']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: {r['sm']}px;
}}
QWidget#sermonSlideList QPushButton:hover {{
    background: {t['control_hover']};
}}
QLabel#sermonSlideListMeta {{
    color: {t['text_faint']};
    font-size: 11px;
    padding: 4px 0 0 0;
}}

/* 画布舞台 */
QWidget#sermonCanvasHost {{
    background: {t.get('stage_matte', t['surface_sunken'])};
}}
QGraphicsView#sermonCanvas {{
    background: transparent;
    border: none;
    border-radius: 0;
}}
QLabel#sermonCanvasCaption {{
    color: {t['text_muted']};
    font-size: 12px;
    font-weight: 500;
    padding: 8px 14px 4px 14px;
}}

/* 右侧属性轨 */
QWidget#sermonSideRail {{
    background: {t['surface']};
    border-left: 1px solid {t['border']};
}}

QGraphicsView#sermonSlideStage {{
    background: transparent;
    border: none;
    border-radius: 0;
}}

/* 会话底栏：悬浮主窗底部中央的紧凑胶囊，配色随亮暗主题 */
QWidget#sermonSessionBar {{
    background-color: {t['surface_raised']};
    border: 1px solid {t['border_strong']};
    border-radius: 20px;
}}
QWidget#sermonSessionBar QLabel#sermonSessionStatus {{
    background: transparent;
    color: {t['text']};
    font-size: 13px;
}}
QWidget#sermonSessionBar QPushButton {{
    background: {t['control']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 15px;
    padding: 0 16px;
    font-size: 12px;
}}
/* 翻页小钮固定 34px 宽，去掉通用内边距（16px 内边距会把内容区挤剩 2px，◀▶ 被裁光） */
QWidget#sermonSessionBar QPushButton#sermonNavBtn {{
    padding: 0;
}}
QWidget#sermonSessionBar QPushButton:hover {{
    background: {t['control_hover']};
}}
QWidget#sermonSessionBar QPushButton:disabled {{
    background: transparent;
    color: {t['text_faint']};
    border-color: {t['border']};
}}
QWidget#sermonSessionBar QPushButton#sermonSessionEnd {{
    color: {t['danger_text']};
    border-color: {t['danger']};
}}
QWidget#sermonSessionBar QPushButton#sermonSessionEnd:hover {{
    background: {t['danger_soft']};
}}
QWidget#sermonSessionBar QPushButton#sermonChannelActive {{
    background: {a['sermon_soft']};
    color: {a['sermon_text']};
    border-color: {a['sermon']};
}}

/* 主工具栏「讲篇」入口：与「经文搜索」等同权 */
QPushButton#sermonToolbarButton {{
    min-width: 56px;
    max-height: 40px;
    min-height: 40px;
    padding: 0 12px;
    font-size: 13px;
    font-weight: 400;
}}
"""


from PyQt6.QtCore import QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QListView,
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
)

from ui.themes import DwmBorderlessCard


_ITEM_ROW_MIN = 44  # 可视行高，避免末项被裁切
_POPUP_MAX_ROWS = 8  # 显示不全时最多 8 项；不足则全显
_POPUP_PAD = 12  # view 上下 padding + 边框余量


class _SermonComboItemDelegate(QStyledItemDelegate):
    """固定行高，避免 Windows 原生委托把条目画成薄条。"""

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:  # noqa: N802
        size = super().sizeHint(option, index)
        return QSize(size.width(), max(size.height(), _ITEM_ROW_MIN))


class _SermonComboListView(QListView):
    """下拉列表：像素滚动 + 需要时出滚动条（字体等长列表可快滑）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setAutoScroll(False)
        # 跟手拖滑，避免快滚时只跳选中、中间空白
        self.setUniformItemSizes(True)


def combo_popup_qss(theme: str = "dark") -> str:
    """弹出列表：无外框矩形，圆角浮层（与经文/设置侧观感一致）。"""
    t = theme_tokens(theme)
    return f"""
QAbstractItemView, QListView {{
    background: {t['surface_raised']};
    color: {t['text']};
    border: none;
    outline: none;
    padding: 4px;
}}
QAbstractItemView::item, QListView::item {{
    min-height: {_ITEM_ROW_MIN}px;
    padding: 4px 12px;
    border: none;
    border-radius: 4px;
    color: {t['text']};
}}
QAbstractItemView::item:hover, QListView::item:hover {{
    background: {t['control_hover']};
    color: {t['text']};
}}
QAbstractItemView::item:selected, QListView::item:selected {{
    background: {t['accent']};
    color: #FFFFFF;
}}
QAbstractItemView::item:selected:hover, QListView::item:selected:hover {{
    background: {t['accent_hover']};
    color: #FFFFFF;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 4px 2px 4px 0;
}}
QScrollBar::handle:vertical {{
    background: {t['border_strong']};
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: {t['text_faint']};
}}
QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical {{
    background: transparent;
    height: 0;
}}
"""


def combo_frame_qss(theme: str = "dark") -> str:
    t = theme_tokens(theme)
    return (
        f"QFrame, QWidget {{ background: {t['surface_raised']}; "
        f"border: none; outline: none; }}"
    )


class _BorderlessComboPopup(DwmBorderlessCard):
    """下拉列表浮层：不用 QComboBox 原生 Popup（那圈框的来源）。"""

    def __init__(self, combo: "SermonComboBox", theme: str = "dark"):
        super().__init__(combo.window() if combo is not None else None, radius=10)
        self._combo = combo
        self.set_theme(theme or "dark")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(0)
        self.list = QListWidget(self)
        self.list.setObjectName("sermonBorderlessComboList")
        self.list.setUniformItemSizes(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.itemClicked.connect(self._on_item)
        lay.addWidget(self.list)
        self._apply_list_qss()

    def _apply_list_qss(self):
        t = theme_tokens(self._theme)
        self.list.setStyleSheet(
            f"""
            QListWidget#sermonBorderlessComboList {{
                background: transparent;
                color: {t['text']};
                border: none;
                outline: none;
                padding: 0;
            }}
            QListWidget#sermonBorderlessComboList::item {{
                min-height: {_ITEM_ROW_MIN}px;
                padding: 4px 12px;
                border: none;
                border-radius: 4px;
                color: {t['text']};
            }}
            QListWidget#sermonBorderlessComboList::item:hover {{
                background: {t['control_hover']};
                color: {t['text']};
            }}
            QListWidget#sermonBorderlessComboList::item:selected {{
                background: {t['accent']};
                color: #FFFFFF;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 10px;
                margin: 4px 2px 4px 0;
            }}
            QScrollBar::handle:vertical {{
                background: {t['border_strong']};
                border-radius: 4px;
                min-height: 24px;
            }}
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical,
            QScrollBar::add-page:vertical,
            QScrollBar::sub-page:vertical {{
                background: transparent;
                height: 0;
            }}
            """
        )

    def rebuild(self, filter_text: str = ""):
        combo = self._combo
        self.list.clear()
        needle = (filter_text or "").strip().casefold()
        current = combo.currentIndex() if combo is not None else -1
        select_row = -1
        for i in range(combo.count() if combo is not None else 0):
            text = combo.itemText(i)
            if needle and needle not in (text or "").casefold():
                continue
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, i)
            self.list.addItem(item)
            if i == current:
                select_row = self.list.count() - 1
        if select_row >= 0:
            self.list.setCurrentRow(select_row)
            self.list.scrollToItem(self.list.item(select_row))
        long_list = self.list.count() > _POPUP_MAX_ROWS or bool(
            getattr(combo, "_searchable", False)
        )
        self.list.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOn
            if long_list
            else Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        rows = min(_POPUP_MAX_ROWS, max(1, self.list.count()))
        width = max(int(combo.width()) if combo is not None else 160, 120)
        height = _ITEM_ROW_MIN * rows + 12
        self.list.setFixedSize(width, height)
        self.setFixedSize(width + 8, height + 8)

    def _on_item(self, item: QListWidgetItem):
        if item is None or self._combo is None:
            self.close()
            return
        idx = int(item.data(Qt.ItemDataRole.UserRole) or -1)
        if idx >= 0:
            self._combo.setCurrentIndex(idx)
            # 可编辑框同步显示名
            self._combo.setEditText(self._combo.itemText(idx))
            self._combo.activated.emit(idx)
        self.close()


class SermonComboBox(QComboBox):
    """讲篇下拉：自绘无框浮层（与经文「扩展显示」同路径），不用 Qt Popup。"""

    popup_opened = pyqtSignal()
    popup_closed = pyqtSignal()

    def __init__(self, parent=None, *, searchable: bool = False):
        super().__init__(parent)
        self._sermon_theme = "dark"
        self._searchable = bool(searchable)
        self._borderless_popup: _BorderlessComboPopup | None = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMaxVisibleItems(_POPUP_MAX_ROWS)
        self.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.setMinimumContentsLength(6)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setEditable(True)
        # 关掉补全弹层：它也是 QPopup，会再画一圈框
        self.setCompleter(None)
        self._apply_edit_mode()
        polish_sermon_combo(self, self._sermon_theme)

    def _apply_edit_mode(self):
        edit = self.lineEdit()
        if edit is None:
            return
        edit.setReadOnly(not self._searchable)
        edit.setCursor(
            Qt.CursorShape.IBeamCursor
            if self._searchable
            else Qt.CursorShape.PointingHandCursor
        )
        if not getattr(edit, "_sermon_popup_click", False):
            def _press(_ev, box=self):
                box.showPopup()

            edit.mousePressEvent = _press  # type: ignore[method-assign]
            edit._sermon_popup_click = True
        if self._searchable and not getattr(edit, "_sermon_filter_hook", False):
            edit.textEdited.connect(self._on_filter_text)
            edit._sermon_filter_hook = True

    def _on_filter_text(self, text: str):
        popup = self._borderless_popup
        if popup is not None and popup.isVisible():
            popup.rebuild(text)

    def set_sermon_theme(self, theme: str):
        self._sermon_theme = theme or "dark"
        polish_sermon_combo(self, self._sermon_theme)
        self._apply_edit_mode()
        if self._borderless_popup is not None:
            self._borderless_popup.set_theme(self._sermon_theme)
            self._borderless_popup._apply_list_qss()

    def showPopup(self):
        # 不用 super().showPopup()：原生 Popup 必带直角黑框
        old = self._borderless_popup
        if old is not None and old.isVisible():
            old.close()
            return
        if old is not None:
            old.deleteLater()
        popup = _BorderlessComboPopup(self, self._sermon_theme)
        popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._borderless_popup = popup
        popup.destroyed.connect(self._on_borderless_popup_destroyed)
        needle = ""
        if self._searchable and self.lineEdit() is not None:
            needle = self.lineEdit().text()
            # 打开时若编辑框是当前项全文，不过滤，方便直接滚选
            if needle == self.currentText():
                needle = ""
        popup.rebuild(needle)
        origin = self.mapToGlobal(QPoint(0, self.height()))
        popup.move(origin)
        # 防溢出
        screen = self.window().screen() if self.window() is not None else None
        if screen is not None:
            avail = screen.availableGeometry()
            pos = popup.pos()
            if pos.x() + popup.width() > avail.right():
                pos.setX(max(avail.left(), avail.right() - popup.width()))
            if pos.y() + popup.height() > avail.bottom():
                pos.setY(max(avail.top(), self.mapToGlobal(QPoint(0, 0)).y() - popup.height()))
            popup.move(pos)
        self.popup_opened.emit()
        popup.show()
        popup.raise_()

    def _on_borderless_popup_destroyed(self, *_args):
        self._borderless_popup = None
        self.popup_closed.emit()

    def hidePopup(self):
        popup = self._borderless_popup
        if popup is not None:
            popup.close()
        # 兼容仍走到原生路径的兜底
        try:
            super().hidePopup()
        except Exception:
            pass


def polish_sermon_combo(combo: QComboBox, theme: str = "dark") -> None:
    """统一 view 样式 / 行高委托 / 选中色（含非 SermonComboBox 兜底）。"""
    if not isinstance(combo, QComboBox):
        return
    theme = theme or "dark"
    setattr(combo, "_sermon_theme", theme)
    t = theme_tokens(theme)

    if combo.maxVisibleItems() > _POPUP_MAX_ROWS or combo.maxVisibleItems() < 1:
        combo.setMaxVisibleItems(_POPUP_MAX_ROWS)

    # 凡讲篇下拉，强制 editable 路径（否则 Windows 原生弹出吃不到蓝选中）
    if not combo.isEditable():
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        edit = combo.lineEdit()
        if edit is not None and not isinstance(combo, SermonComboBox):
            edit.setReadOnly(True)

    view = combo.view()
    if not isinstance(view, _SermonComboListView):
        view = _SermonComboListView(combo)
        combo.setView(view)
    view.setUniformItemSizes(True)
    view.setTextElideMode(Qt.TextElideMode.ElideRight)
    # 字体等长列表：始终露出竖条，短列表 AsNeeded 自然隐藏
    long_list = combo.count() > _POPUP_MAX_ROWS or bool(
        getattr(combo, "_searchable", False)
    )
    view.setVerticalScrollBarPolicy(
        Qt.ScrollBarPolicy.ScrollBarAlwaysOn
        if long_list
        else Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    view.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
    view.setAutoScroll(False)
    view.setSpacing(0)
    view.setItemDelegate(_SermonComboItemDelegate(view))
    view.setStyleSheet(combo_popup_qss(theme))

    # Palette：Windows 样式经常只认这个，不认 QSS selected
    pal = view.palette()
    accent = QColor(t["accent"])
    pal.setColor(QPalette.ColorRole.Base, QColor(t["surface_raised"]))
    pal.setColor(QPalette.ColorRole.Text, QColor(t["text"]))
    pal.setColor(QPalette.ColorRole.Highlight, accent)
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    view.setPalette(pal)
    view.setAutoFillBackground(True)

    if "QComboBox QAbstractItemView" in (combo.styleSheet() or ""):
        combo.setStyleSheet("")


def apply_sermon_theme(widget, theme: str = "dark") -> None:
    """同步讲篇编辑器主题（与主应用 QSS 一致，含讲篇专属规则）。"""
    from ui.themes.stylesheet import build_stylesheet

    theme = theme or "dark"
    widget.setStyleSheet(build_stylesheet(theme))
    for combo in widget.findChildren(QComboBox):
        if isinstance(combo, SermonComboBox):
            combo.set_sermon_theme(theme)
        else:
            polish_sermon_combo(combo, theme)
