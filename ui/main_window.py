"""主窗口：业务逻辑（含方向键逻辑导航与扩展屏滚动同步）。"""

from __future__ import annotations

import logging
import sys
import time

logger = logging.getLogger(__name__)

from PyQt6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QSplitter,
    QStatusBar,
    QLabel,
    QApplication,
    QAbstractSpinBox,
    QLineEdit,
    QAbstractItemView,
    QTextEdit,
    QMessageBox,
)
from PyQt6.QtCore import QEvent, QObject, QRectF, Qt, QPoint, QTimer
from PyQt6.QtGui import (
    QColor,
    QFontMetrics,
    QKeySequence,
    QPainter,
    QPainterPath,
    QShortcut,
)

from core.config import AppConfig
from core.database import BibleDatabase
from core.selection import ScriptureSelection, VerseSpan
from core.logical import normalize_selection
from core.paths import styles_dir
from ui.quick_search import SearchWidget
from ui.navigation import NavigationPanel
from ui.toolbar import ToolBarWidget
from ui.display import PreviewHost, ExtensionWindow
from ui.display.screens import (
    extension_open_mode,
    resolve_saved_output,
    screen_choice_label,
)
from ui.themes import build_stylesheet, strip_dwm_chrome, theme_tokens
from ui.sermon.player import PresentationController
from ui.sermon.player.session_bar import SessionBar


def _win32_monitor_rect(device_name: str, *, work_area: bool):
    """Win32 物理像素显示器矩形；对不上设备名则返回 None。"""
    import ctypes
    from ctypes import wintypes

    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", ctypes.c_long),
            ("top", ctypes.c_long),
            ("right", ctypes.c_long),
            ("bottom", ctypes.c_long),
        ]

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", RECT),
            ("rcWork", RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * 32),
        ]

    found = {}
    wanted = str(device_name or "")

    def _cb(hmon, _hdc, _lprc, _lp):
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if ctypes.windll.user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            name = str(info.szDevice)
            if name == wanted or (wanted and wanted in name):
                r = info.rcWork if work_area else info.rcMonitor
                found["rect"] = (int(r.left), int(r.top), int(r.right - r.left), int(r.bottom - r.top))
        return 1

    proto = ctypes.WINFUNCTYPE(
        ctypes.c_int, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(RECT), wintypes.LPARAM
    )
    ctypes.windll.user32.EnumDisplayMonitors(None, None, proto(_cb), 0)
    return found.get("rect")


class _TipOverlay(QWidget):
    """自绘 tooltip：透明背景上的圆角卡片。

    原生 QTipLabel 窗口是不透明矩形，Win11 的 DWM 还会叠系统圆角与描边，
    样式层怎么调都会留一圈白/黑框；自绘从机制上没有这个问题。"""

    def __init__(self):
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        # 压掉 Win11 DWM 给窗口叠的系统圆角与描边（同款黑框来源）
        self._dwm_stripped = False
        self._text = ""
        self._theme = "dark"
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(9000)
        self._hide_timer.timeout.connect(self.hide)

    def show_tip(self, text, theme, global_pos):
        self._text = str(text or "")
        self._theme = theme
        fm = QFontMetrics(self.font())
        lines = self._text.split("\n")
        w = max(fm.horizontalAdvance(line) for line in lines) + 24
        h = fm.height() * len(lines) + 16
        self.resize(max(w, 40), h)
        self.move(global_pos)
        self.show()
        self.raise_()
        # show 后窗口已 native 化，DWM 属性此时设置才有效
        if not self._dwm_stripped:
            strip_dwm_chrome(self)
            self._dwm_stripped = True
        self._hide_timer.start()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = theme_tokens(self._theme)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, self.width(), self.height()), 6, 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t["surface_raised"]))
        p.drawPath(path)
        p.setPen(QColor(t["text"]))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._text)


class _TipController(QObject):
    """接管全局 tooltip：QEvent.ToolTip 时显示自绘圆角卡片，
    鼠标离开控件/按下/滚轮时隐藏。原生 QTipLabel 从此不再创建。"""

    def __init__(self):
        super().__init__()
        self.theme = "dark"
        self._overlay = None

    def _ensure_overlay(self):
        if self._overlay is None:
            self._overlay = _TipOverlay()
        return self._overlay

    def eventFilter(self, obj, event):
        et = event.type()
        if et == QEvent.Type.ToolTip:
            text = obj.toolTip()
            if text:
                overlay = self._ensure_overlay()
                overlay.show_tip(text, self.theme, event.globalPos())
                return True
        elif et in (
            QEvent.Type.Leave,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.Wheel,
        ):
            if self._overlay is not None and self._overlay.isVisible():
                self._overlay.hide()
        return False


class MainWindow(QMainWindow):
    def __init__(self, db: BibleDatabase, config: AppConfig):
        super().__init__()
        self.db = db
        self.config = config
        # 监听全局 tooltip 事件：自绘圆角卡片替代原生 QTipLabel
        self._tip_rounder = _TipController()
        QApplication.instance().installEventFilter(self._tip_rounder)
        self.extension_window = None
        self._syncing_scroll = False
        self.current_book = None
        self.current_chapter = None
        self.current_start = None
        self.current_end = None
        self.current_selection = None
        self._bible_file = "和合本.db"  # 当前圣经版本文件名
        self.verses = []
        self.settings = config.load_display_settings()
        self.theme = self.settings.get("theme", "dark")
        self._stylesheet_cache = ""
        self._last_speed = 3
        from app.version import APP_NAME, APP_VERSION

        self.setWindowTitle(f"{APP_NAME}")
        self.setMinimumSize(800, 600)
        self._app_version = APP_VERSION

        geometry = config.load_window_state()
        if geometry:
            self.restoreGeometry(geometry)
        else:
            self.resize(1200, 800)
        # 打开直接最大化（恢复的几何作为还原时的基准）
        self.setWindowState(Qt.WindowState.WindowMaximized)

        self.sermon_controller = PresentationController(self)
        self.sermon_controller.started.connect(self._on_sermon_started)
        self.sermon_controller.stopped.connect(self._on_sermon_stopped)
        self.sermon_controller.slide_changed.connect(self._on_sermon_slide_changed)
        self.sermon_controller.steps_requested.connect(self._on_sermon_steps)
        self.sermon_controller.resume_requested.connect(self._on_sermon_resume)
        self.sermon_controller.status_changed.connect(self._on_sermon_status)
        self._projection_channel = "scripture"
        self._channel_gen = 0  # 经文/讲篇来回切时作废过期的 singleShot
        self._keep_editor_after_stop = True
        self._main_fullscreen = False  # 单屏「全屏显示」状态
        self._fullscreen_transitioning = False  # 盖板过渡期间吞掉重复 Esc
        saved_screen = str(self.settings.get("extension_screen_name") or "").strip()
        self._extension_screen_name = saved_screen or None

        # 先套主题，再建大量控件：避免「先造百余按钮再全局 polish」
        self._load_theme_style()
        self._create_toolbar()      # 先建工具栏（central 顶部要装它）
        self._create_central_widget()
        self._create_shortcuts()
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
        self._create_statusbar()
        self._apply_settings(self.settings)
        self._update_mode_badge()

        # 历史与非当前书卷页：窗口显示后再补
        QTimer.singleShot(0, self._deferred_startup)

        # v1：定时拉取 + scroll_changed 持续按比例同步副屏；副屏自身不滚。
        # 16ms 兜底与主屏 60Hz 滚动时钟对齐（同步主体是 scroll_changed 直推，
        # timer 只在直推缺席时兜底；拉到同值不触发重绘）
        self._extension_sync_timer = QTimer(self)
        self._extension_sync_timer.setInterval(16)
        self._extension_sync_timer.timeout.connect(self._sync_extension_scroll)

    def _deferred_startup(self):
        # 切到上次使用的圣经版本（需在 UI 就绪后；历史随后按新库回填）
        self._apply_saved_bible_file()
        # 先接线再加载：load_history 对旧条目补译本标记后的广播要写入 config
        self.nav_panel.history_changed.connect(self._save_history)
        self.nav_panel.load_history(self.config.load_history())
        # 启动默认停在「历史」tab，便于直接恢复上次位置
        self.nav_panel.show_history_tab()
        # 屏幕插拔即时重估单屏/多屏形态
        app = QApplication.instance()
        if app is not None:
            app.screenAdded.connect(self._on_screens_changed)
            app.screenRemoved.connect(self._on_screens_changed)
        self._disable_dwm_transitions()
        self._apply_screen_mode()
        # 稍后再补齐其余书卷页，避免和首屏抢同一帧
        QTimer.singleShot(50, self.nav_panel.warm_book_tabs)
        # 启动数秒后静默检查更新（仅有新版本才弹窗）
        QTimer.singleShot(4000, self._quiet_check_update)

    def _quiet_check_update(self):
        from ui.update_prompt import run_update_check

        run_update_check(self, quiet=True)

    def _save_history(self, h):
        self.config.save_history(h)

    def _load_theme_style(self):
        sheet = build_stylesheet(self.theme, styles_dir())
        self._stylesheet_cache = sheet
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(sheet)
            # 自绘 tooltip 跟随主题
            self._tip_rounder.theme = self.theme
        tokens = theme_tokens(self.theme)
        if hasattr(self, "preview_host"):
            self.preview_host.apply_theme(tokens)
            # 主题切换后仍用经文背景填黑边
            bg = getattr(self.scripture_display, "bg_color", None)
            if bg is not None:
                self.preview_host.set_content_background(bg)
        if hasattr(self, "search_widget") and self.search_widget is not None:
            self.search_widget.apply_theme(self.theme)
        if getattr(self, "_scripture_search_widget", None) is not None:
            self._scripture_search_widget.apply_theme(self.theme)

    def _create_toolbar(self):
        self.toolbar = ToolBarWidget()
        self.toolbar.theme = self.theme
        self.toolbar.load_settings(self.settings)
        self.toolbar.scroll_speed_changed.connect(self._on_scroll_speed)
        self.toolbar.extend_toggled.connect(self._toggle_extension)
        self.toolbar.prepare_extend_menu.connect(self._fill_extend_screen_menu)
        self.toolbar.extend_screen_picked.connect(self._on_extend_screen_picked)
        self.toolbar.settings_changed.connect(self._on_settings_changed)
        self.toolbar.topmost_toggled.connect(self._toggle_extension_topmost)
        self.toolbar.scroll_up.connect(lambda: self._scroll_manual(-40))
        self.toolbar.scroll_down.connect(lambda: self._scroll_manual(40))
        self.toolbar.clear_requested.connect(self._clear_display)

    def _create_central_widget(self):
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self.toolbar)  # 自适应换行工具栏（窄窗口折两行）

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.nav_panel = NavigationPanel(self.db)
        self.nav_panel.book_selected.connect(self._on_book_selected)
        self.nav_panel.range_selected.connect(self._on_range_selected)
        self.nav_panel.history_opened.connect(self._on_history_opened)
        self.nav_panel.verse_segmentation_changed.connect(self._on_verse_segmentation_changed)
        splitter.addWidget(self.nav_panel)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self.preview_host = PreviewHost()
        self.scripture_display = self.preview_host.display
        self.scripture_display.scroll_changed.connect(self._sync_extension_scroll)
        self.scripture_display.scroll_finished.connect(self._on_scroll_finished)
        self.preview_host.apply_theme(theme_tokens(self.theme))
        self.preview_host.set_empty(True)
        right_layout.addWidget(self.preview_host, 1)

        splitter.addWidget(right)
        splitter.setSizes([320, 880])
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 3)
        splitter.setHandleWidth(1)
        self.main_splitter = splitter
        outer.addWidget(splitter, 1)

        # 放映会话浮条：悬浮主窗底部中央，不占布局高度；位置可拖动并记忆
        self.session_bar = SessionBar(self)
        self.session_bar.to_scripture.connect(self.show_scripture_channel)
        self.session_bar.to_sermon.connect(self.show_sermon_channel)
        self.session_bar.prev_page.connect(self._presenter_prev)
        self.session_bar.next_page.connect(self._presenter_next)
        self.session_bar.end_session.connect(self.stop_sermon_presentation)
        self._session_bar_pos = self.config.load_session_bar_pos()
        self.session_bar.drag_moved.connect(self._save_session_bar_pos)
        self.setCentralWidget(central)
        self._build_presenter_shortcuts()

    def _build_presenter_shortcuts(self):
        self._presenter_shortcuts = []
        for key, slot in (
            (Qt.Key.Key_Space, self._presenter_next),
            (Qt.Key.Key_Right, self._presenter_next),
            (Qt.Key.Key_Left, self._presenter_prev),
        ):
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            sc.setEnabled(False)
            sc.activated.connect(slot)
            self._presenter_shortcuts.append(sc)

    def _set_presenter_shortcuts(self, enabled: bool):
        for sc in getattr(self, "_presenter_shortcuts", []):
            sc.setEnabled(bool(enabled))

    def _set_scripture_nav_shortcuts(self, enabled: bool):
        """放映讲篇时关掉经文左右/空格，避免抢翻页。"""
        for s in getattr(self, "_shortcuts", []):
            try:
                seq = s.key().toString()
            except Exception:
                continue
            if seq in (
                "Left",
                "Right",
                "Up",
                "Down",
                "Space",
                "Ctrl+Left",
                "Ctrl+Right",
            ):
                s.setEnabled(bool(enabled))

    def _deck_presenting(self) -> bool:
        editor = getattr(self, "_sermon_editor", None)
        return bool(editor is not None and getattr(editor, "_presenting", False))

    def _sermon_session_active(self) -> bool:
        return bool(self.sermon_controller.active or self._deck_presenting())

    def _update_mode_badge(self):
        """顶栏投影状态胶囊（颜色即信息）：未投影=灰；投影中·经文/讲篇=黄/绿
        （黄=翻页或速度档按键暂不生效：焦点在输入框/列表，或焦点在扩展窗、
        对话框等其他本软件窗口——主窗口快捷键此时不触发；绿=按键生效）；
        本软件窗口未激活（切到别的软件）=红，按键必然无效。"""
        tb = getattr(self, "toolbar", None)
        if tb is None or not hasattr(tb, "set_mode_badge"):
            return
        presenting = self._sermon_session_active()
        ext_visible = bool(
            self.extension_window is not None and self.extension_window.isVisible()
        )
        # 本应用完全失活（切到其他软件）：activeWindow 为空，按键必然无效 → 红
        app_lost = QApplication.activeWindow() is None
        if presenting:
            if app_lost:
                tb.set_mode_badge("投影中 · 未激活", tip="点击本软件窗口后才能用键盘控制放映", mode="app_lost")
                return
            ch = "讲篇" if self._projection_channel == "sermon" else "经文"
            page = self._sermon_session_status_text()
            keys_ok = self._nav_keys_effective()
            tip = f"放映中 · 观众看{ch}"
            if page:
                tip = f"{tip} {page}"
            if not keys_ok:
                tip = f"{tip}（焦点在输入框或其他窗口，翻页按键暂不生效）"
            if ch == "讲篇":
                mode = "sermon" if keys_ok else "sermon_hold"
                tb.set_mode_badge("投影中 · 讲篇", tip=tip, mode=mode)
            else:
                mode = "scripture_focus" if keys_ok else "scripture"
                tb.set_mode_badge("投影中 · 经文", tip=tip, mode=mode)
        elif ext_visible:
            if app_lost:
                tb.set_mode_badge("投影中 · 未激活", tip="点击本软件窗口后才能用键盘控制投影", mode="app_lost")
            elif not self._nav_keys_effective():
                tb.set_mode_badge("投影中 · 经文", tip="焦点在输入框或其他窗口，速度档按键暂不生效", mode="scripture")
            else:
                tb.set_mode_badge("投影中 · 经文", tip="速度档按键生效", mode="scripture_focus")
        else:
            tb.set_mode_badge("未投影", tip="按 F12 开启扩展显示", mode="idle")

    def _on_focus_changed(self, *_args):
        """焦点进出输入框/列表时刷新胶囊的按键有效性配色。"""
        self._update_mode_badge()

    def changeEvent(self, event):
        # 切到/切回本软件时刷新红色警示态（focusChanged 覆盖不到的失活路径兜底）
        if event.type() in (
            QEvent.Type.WindowActivate,
            QEvent.Type.WindowDeactivate,
        ):
            self._update_mode_badge()
        super().changeEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # 放映会话浮条跟随主窗（用户拖动过的位置则保持相对锚点）
        if hasattr(self, "session_bar") and self.session_bar.isVisible():
            self.session_bar.reposition(self, self._session_bar_pos)

    def _save_session_bar_pos(self, x: int, y: int):
        self._session_bar_pos = (x, y)
        self.config.save_session_bar_pos(x, y)

    def _update_session_chrome(self, *, sync_editor: bool = True):
        """放映中：主屏用放映台叠层；底栏控制翻页/切频道。"""
        active = self._sermon_session_active()
        self._update_mode_badge()
        if not hasattr(self, "session_bar"):
            return
        if not active:
            self.session_bar.hide()
            self._refit_sermon_chrome()
            QTimer.singleShot(0, self._refit_sermon_chrome)
            self._set_scripture_nav_shortcuts(True)
            self._set_presenter_shortcuts(False)
            return

        page = self._sermon_session_status_text()

        self.session_bar.show()
        self.session_bar.reposition(self, self._session_bar_pos)
        self.session_bar.set_channel(self._projection_channel, page)
        self._refit_sermon_chrome()
        QTimer.singleShot(0, self._refit_sermon_chrome)
        on_sermon = self._projection_channel == "sermon"
        self._set_scripture_nav_shortcuts(not on_sermon)
        editor = getattr(self, "_sermon_editor", None)
        editor_presenting = bool(
            editor is not None
            and editor.isVisible()
            and getattr(editor, "_presenting", False)
        )
        # 放映台可见时用其快捷键；否则用主窗口
        self._set_presenter_shortcuts(on_sermon and not editor_presenting)
        if (
            sync_editor
            and editor is not None
            and editor.isVisible()
            and hasattr(editor, "sync_from_controller")
        ):
            editor.sync_from_controller()

    def _refit_sermon_chrome(self):
        editor = getattr(self, "_sermon_editor", None)
        if editor is not None and editor.isVisible() and hasattr(editor, "fit_to_parent"):
            editor.fit_to_parent()
        if hasattr(self, "session_bar") and self.session_bar.isVisible():
            self.session_bar.raise_()

    def _sermon_session_status_text(self) -> str:
        """底栏附加：讲篇频道只写页码。"""
        if self._projection_channel != "sermon":
            return ""
        ctrl = self.sermon_controller
        if not ctrl.active or ctrl.doc is None or not ctrl.doc.slides:
            return ""
        n = len(ctrl.doc.slides)
        idx = max(0, min(ctrl.index, n - 1))
        return f"{idx + 1}/{n}"

    def _presenter_next(self):
        if not self._sermon_session_active():
            return
        if self._focus_blocks_nav_shortcuts():
            return
        if self._projection_channel != "sermon":
            self.show_sermon_channel()
            if self._projection_channel != "sermon":
                return
        editor = getattr(self, "_sermon_editor", None)
        if editor is not None and getattr(editor, "_presenting", False) and hasattr(editor, "_present_next"):
            editor._present_next()
            return
        self.sermon_controller.advance()

    def _presenter_prev(self):
        if not self._sermon_session_active():
            return
        if self._focus_blocks_nav_shortcuts():
            return
        if self._projection_channel != "sermon":
            self.show_sermon_channel()
            # 频道已切回则继续退动画，避免连按才生效像「卡住」
            if self._projection_channel != "sermon":
                return
        editor = getattr(self, "_sermon_editor", None)
        if editor is not None and getattr(editor, "_presenting", False) and hasattr(editor, "_present_prev"):
            editor._present_prev()
            return
        self.sermon_controller.prev()

    def _nav_keys_effective(self) -> bool:
        """速度档等经文导航按键此刻是否真的生效（与 QShortcut WindowShortcut 触发条件对齐）：
        激活窗口或焦点控件在本应用的其他顶层窗口（扩展窗、对话框、下拉弹层）时，
        主窗口快捷键不触发——只按焦点控件类型判定会误报绿。"""
        active = QApplication.activeWindow()
        if active is not None and active is not self:
            return False
        fw = QApplication.focusWidget()
        if fw is not None and fw.window() is not self:
            return False
        return not self._focus_blocks_nav_shortcuts()

    def _focus_blocks_nav_shortcuts(self):
        w = QApplication.focusWidget()
        if w is None:
            return False
        if isinstance(w, (QAbstractSpinBox, QLineEdit, QTextEdit, QAbstractItemView)):
            return True
        editor = getattr(self, "_sermon_editor", None)
        if editor is not None and editor.isVisible() and hasattr(editor, "_focus_is_text_field"):
            if editor._focus_is_text_field():
                return True
        return False

    def _sermon_alive(self, gen: int) -> bool:
        ctrl = self.sermon_controller
        return bool(ctrl.active and int(ctrl.generation) == int(gen))

    def _after_sermon(self, gen: int, fn):
        def _go():
            if self._sermon_alive(gen):
                fn()

        return _go

    def _set_extension_scroll_sync(self, on: bool):
        if (
            on
            and self.extension_window
            and self.extension_window.isVisible()
            and getattr(self.extension_window, "display_mode", None) != "sermon"
        ):
            self._extension_sync_timer.start()
            return
        self._extension_sync_timer.stop()

    def _abort_extension_sermon_layer(self):
        ext = self.extension_window
        if ext is None:
            return
        try:
            ext.slide_stage.abort_playback()
        except Exception:
            pass
        if ext.isVisible() and getattr(ext, "display_mode", None) == "sermon":
            ext.set_display_mode("scripture", animate=False)
        try:
            ext.slide_stage.clear_stage()
        except Exception:
            pass

    def _on_escape(self):
        if self._sermon_session_active():
            self.stop_sermon_presentation()
            return
        if getattr(self, "_fullscreen_transitioning", False):
            return
        if self._main_fullscreen:
            self._toggle_main_fullscreen()
            return
        self._close_extension()

    def _disable_dwm_transitions(self):
        """禁用 DWM 窗口过渡动画：投影软件的全屏/最大化需要瞬时切换，不要缩放动画。"""
        if sys.platform != "win32":
            return
        try:
            import ctypes

            hwnd = int(self.winId())
            # DWMWA_TRANSITIONS_FORCEDISABLED = 3，TRUE = 禁用过渡
            val = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 3, ctypes.byref(val), ctypes.sizeof(val)
            )
        except Exception:
            pass

    def _toggle_main_fullscreen(self):
        """单屏「全屏显示」：纯经文画面（隐藏工具栏/导航/状态栏）。仅单屏使用。"""
        if getattr(self, "_fullscreen_transitioning", False):
            return
        if self._main_fullscreen:
            self._main_fullscreen = False
            self._fullscreen_transitioning = True
            self._finish_exit_fullscreen()
            return
        editor = getattr(self, "_sermon_editor", None)
        if editor is not None and editor.isVisible() and hasattr(editor, "request_close"):
            editor.request_close()
        # 全屏是纯经文画面：导航与搜索面板一并隐藏；退出按快照恢复原布局
        self._pre_fullscreen_sizes = self.main_splitter.sizes()[:]
        panel = getattr(self, "_scripture_search_widget", None)
        self._pre_fullscreen_panel_visible = bool(panel is not None and panel.isVisible())
        if panel is not None:
            panel.hide()
        self.toolbar.hide()
        self.nav_panel.hide()
        self.statusBar().hide()
        # 无副屏舞台：退出 letterbox，铺满屏幕原生分辨率
        self.preview_host.clear_stage()
        self.preview_host.set_fullscreen_hint(True)
        self._pre_fullscreen_state = self.windowState() & ~Qt.WindowState.WindowFullScreen
        self.showFullScreen()
        self._main_fullscreen = True
        self.toolbar.set_extend_active(True)
        self.status_label.setText("全屏显示 · Esc 退出")
        # 显示面尺寸突变：重估 fill 缩放（否则字号仍冻结在全屏前的小窗口刻度）
        QTimer.singleShot(120, self.scripture_display.recalibrate_fill_scale)

    def _finish_exit_fullscreen(self):
        """退出全屏：Win32 层一步「恢复边框 + 最大化」，杜绝普通窗口中间态。

        Qt 的 state 切换（直切或 NoState 中转）在 Windows 上都会先落到普通
        窗口几何再最大化，中间帧就是反复出现的闪烁。原生 API 在同一帧内
        恢复边框样式并最大化，普通几何从不落屏；Qt 收到 WM_SIZE 后会
        自动把窗口态同步成 Maximized。"""
        import ctypes

        user32 = ctypes.windll.user32
        GWL_STYLE = -16
        WS_CAPTION = 0x00C00000
        WS_THICKFRAME = 0x00040000
        WS_SYSMENU = 0x00080000
        WS_MINIMIZEBOX = 0x00020000
        WS_MAXIMIZEBOX = 0x00010000
        SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_FRAMECHANGED = 0x1, 0x2, 0x4, 0x20
        SW_SHOWMAXIMIZED, SW_SHOWNORMAL = 3, 1

        hwnd = int(self.winId())
        get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
        set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
        try:
            style = get_long(hwnd, GWL_STYLE)
            style |= WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX
            set_long(hwnd, GWL_STYLE, style)
            user32.SetWindowPos(
                hwnd, None, 0, 0, 0, 0,
                SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_FRAMECHANGED,
            )
            maximize = bool(
                self._pre_fullscreen_state & Qt.WindowState.WindowMaximized
            )
            user32.ShowWindow(hwnd, SW_SHOWMAXIMIZED if maximize else SW_SHOWNORMAL)
        except Exception:
            # 原生调用失败兜底：退回 Qt 直切（至少能退出全屏）
            self.setWindowState(self._pre_fullscreen_state)
        self.toolbar.show()
        self.nav_panel.show()
        self.statusBar().show()
        panel = getattr(self, "_scripture_search_widget", None)
        if panel is not None and getattr(self, "_pre_fullscreen_panel_visible", False):
            panel.show()
        self.toolbar.set_extend_active(False)
        self.preview_host.set_fullscreen_hint(False)
        self._fullscreen_transitioning = False
        self.status_label.setText("已退出全屏")
        # 窗口几何落定后按快照恢复分割条：全屏期间归零的导航面板
        # 不会被 splitter 当成折叠态丢掉
        def _restore_splitter():
            sizes = getattr(self, "_pre_fullscreen_sizes", None)
            if sizes:
                self.main_splitter.setSizes(sizes)
        QTimer.singleShot(60, _restore_splitter)
        # 显示面恢复：重估 fill 缩放（全屏时字号被放大过，退出后回到窗口刻度）
        QTimer.singleShot(220, self.scripture_display.recalibrate_fill_scale)

    def _apply_screen_mode(self):
        """按当前屏幕数切换单屏/多屏形态（按钮文案、讲篇可用性）。"""
        single = len(QApplication.screens()) <= 1
        if not single:
            if self._main_fullscreen:
                self._toggle_main_fullscreen()
            if self.extension_window is not None and self.extension_window.isVisible():
                self._close_extension()
        else:
            # 单屏时副屏已无意义：屏幕减少后若扩展窗还开着则一并关闭
            if self.extension_window is not None and self.extension_window.isVisible():
                self._close_extension()
            # 清掉可能残留的副屏舞台，预览/全屏按本机分辨率铺满
            self.preview_host.clear_stage()
        self.toolbar.set_screen_mode(single)
        button = getattr(self, "sermon_button", None)
        if button is not None:
            button.setEnabled(not single)
            button.setToolTip(
                "单屏模式下讲篇不可用"
                if single
                else "打开讲篇编辑（叠在主界面上；再点一次可返回经文）"
            )

    def _on_screens_changed(self, _screen=None):
        QTimer.singleShot(0, self._apply_screen_mode)

    def _wrap_nav(self, fn):
        def handler():
            if self._focus_blocks_nav_shortcuts():
                return
            fn()

        return handler

    def _create_shortcuts(self):
        bindings = [
            (Qt.Key.Key_F12, self._toggle_extension, False),
            (Qt.Key.Key_F1, self.toolbar._open_help, False),
            (Qt.Key.Key_Right, self._add_verse_end, True),
            (Qt.Key.Key_Left, self._remove_verse_end, True),
            # 前面一节：Ctrl+← 增加，Ctrl+→ 减少
            ("Ctrl+Left", self._add_verse_start, True),
            ("Ctrl+Right", self._remove_verse_start, True),
            (Qt.Key.Key_Up, lambda: self._scroll_manual(-30), True),
            (Qt.Key.Key_Down, lambda: self._scroll_manual(30), True),
            (Qt.Key.Key_Space, self._toggle_scroll_pause, True),
        ]
        for i in range(1, 10):
            bindings.append((getattr(Qt.Key, f"Key_{i}"), lambda i=i: self._set_speed_hotkey(i), True))

        self._shortcuts = []
        for key, fn, guard in bindings:
            s = QShortcut(QKeySequence(key), self)
            s.setContext(Qt.ShortcutContext.WindowShortcut)
            s.activated.connect(self._wrap_nav(fn) if guard else fn)
            self._shortcuts.append(s)
        # 速度档按键有效性联动：焦点进出输入框/列表即时刷新胶囊配色
        QApplication.instance().focusChanged.connect(self._on_focus_changed)

    def eventFilter(self, obj, event):
        if event.type() != QEvent.Type.KeyPress:
            return super().eventFilter(obj, event)
        if QApplication.activeModalWidget() is not None:
            return super().eventFilter(obj, event)
        key = event.key()
        popup = QApplication.activePopupWidget()
        search = getattr(self, "search_widget", None)
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if popup is not None and popup is not search:
                return super().eventFilter(obj, event)
            if popup is search or (search is not None and search.isVisible()):
                self._show_search()
                return True
            if self._focus_blocks_nav_shortcuts():
                return super().eventFilter(obj, event)
            self._show_search()
            return True
        if key == Qt.Key.Key_Escape:
            if popup is not None and popup is not search:
                return super().eventFilter(obj, event)
            if search is not None and search.isVisible():
                self._close_search()
                return True
            if self.extension_window is not None and QApplication.activeWindow() is self.extension_window:
                return super().eventFilter(obj, event)
            editor = getattr(self, "_sermon_editor", None)
            if editor is not None and editor.isVisible() and hasattr(editor, "consume_escape"):
                if editor.consume_escape():
                    return True
            self._on_escape()
            return True
        return super().eventFilter(obj, event)

    def _set_speed_hotkey(self, speed):
        self.toolbar._set_speed(speed)

    def _on_scroll_finished(self):
        self.toolbar._set_speed(0)

    def _create_statusbar(self):
        self.status_label = QLabel("按回车键打开搜索")
        status = QStatusBar()
        status.addWidget(self.status_label)
        self.setStatusBar(status)

    def _apply_saved_bible_file(self):
        """启动时切到上次使用的圣经版本；失败保持默认（不弹窗）。"""
        saved = str(self.settings.get("bible_file", "") or "")
        if saved:
            self._switch_bible_version(saved, quiet=True)

    def _remap_book_name(self, old_name, old_meta):
        """跨译本书卷名映射：书名 → 简称 → 拼音，逐级匹配新库；失败返回 None。"""
        if old_name in self.db.book_meta:
            return old_name
        info = old_meta.get(old_name)
        if not info:
            return None
        for key in ("short", "pinyin"):
            value = str(info.get(key) or "").strip()
            if not value:
                continue
            matches = [
                name
                for name, meta in self.db.book_meta.items()
                if str(meta.get(key) or "").strip() == value
            ]
            if len(matches) == 1:
                return matches[0]
        return None

    def _switch_bible_version(self, filename, quiet=False):
        """切换圣经数据库；成功后刷新在屏经文、书卷网格与搜索结果。"""
        from core.bible_versions import available_bible_versions, resolve_bible_path

        path = resolve_bible_path(filename)
        if path is None:
            if not quiet:
                QMessageBox.warning(self, "圣经版本", f"未找到版本文件：{filename}")
            return False
        old_meta = dict(self.db.book_meta)
        old_selection = self.current_selection
        try:
            self.db.reopen(str(path))
        except Exception as exc:
            logger.warning("切换圣经版本失败: %s", exc, exc_info=True)
            if not quiet:
                QMessageBox.warning(
                    self, "圣经版本", f"无法加载该版本：\n{exc}\n\n已保持当前版本。"
                )
            return False
        self._bible_file = filename
        # 当前选区迁移到新译本的书卷名（各译本书卷命名可能不同）
        new_selection = None
        if old_selection is not None:
            new_book = self._remap_book_name(old_selection.book, old_meta)
            if new_book:
                try:
                    new_selection = ScriptureSelection(
                        new_book,
                        tuple(
                            VerseSpan(s.chapter, s.start, s.end)
                            for s in old_selection.spans
                        ),
                    )
                except Exception:
                    logger.warning("切换版本后选区迁移失败", exc_info=True)
        if new_selection is not None:
            try:
                self._load_selection(new_selection, reset_scroll=False)
            except Exception:
                logger.warning("切换版本后重取经文失败", exc_info=True)
        else:
            self._clear_display()
        self.nav_panel.refresh_books()
        if new_selection is not None:
            self.nav_panel.sync_from_selection(new_selection)
        # 全文搜索：旧结果与范围过时，清空并按新译本重建书卷列表
        panel = getattr(self, "_scripture_search_widget", None)
        if panel is not None and hasattr(panel, "on_bible_changed"):
            try:
                panel.on_bible_changed()
            except Exception:
                pass
        version_name = next(
            (
                v["name"]
                for v in available_bible_versions()
                if v["file"] == filename
            ),
            filename,
        )
        self.status_label.setText(f"圣经版本：{version_name}")
        return True

    def _on_settings_changed(self, s):
        new_file = str(s.get("bible_file", "") or "")
        if new_file != str(self.settings.get("bible_file", "") or ""):
            if not self._switch_bible_version(new_file):
                s = dict(s)
                s["bible_file"] = str(self.settings.get("bible_file", "") or "")
        self.settings.update(s)
        # 主题随设置对话框一起应用（顶栏不再有独立切换按钮）
        new_theme = str(s.get("theme", "") or "")
        if new_theme and new_theme != str(self.theme):
            self._on_theme_changed(new_theme)
        self._apply_settings(s)
        self.config.save_display_settings(s)

    def _apply_settings(self, s):
        enabled = bool(s.get("verse_segmentation", self.settings.get("verse_segmentation", False)))
        self.scripture_display.apply_settings(s)
        if hasattr(self, "preview_host"):
            bg = getattr(self.scripture_display, "bg_color", None)
            if bg is not None:
                self.preview_host.set_content_background(bg)
        self.nav_panel.set_verse_segmentation(enabled)
        if self.extension_window:
            self.extension_window.apply_settings(s)
            self._sync_extension_scroll()

    def _on_theme_changed(self, t):
        self.theme = t
        self.settings["theme"] = t
        self._load_theme_style()
        if hasattr(self, "toolbar") and hasattr(self.toolbar, "set_theme"):
            self.toolbar.set_theme(t)
        self.config.save_display_settings({"theme": t})
        editor = getattr(self, "_sermon_editor", None)
        if editor is not None and hasattr(editor, "apply_theme"):
            editor.apply_theme(t)

    def _show_search(self):
        existing = getattr(self, "search_widget", None)
        if existing is not None and existing.isVisible():
            # 搜索已打开：Enter 交给搜索面板确认，不要和「关搜索」抢键
            if hasattr(existing, "confirm_from_enter"):
                existing.confirm_from_enter()
            return
        if existing is None:
            self.search_widget = SearchWidget(self.db, self, theme=self.theme)
            self.search_widget.search_triggered.connect(self._on_search_result)
            self.search_widget.close_requested.connect(self._close_search)
        else:
            self.search_widget.apply_theme(self.theme)
        self.search_widget.move(self.mapToGlobal(QPoint(self.width() // 2 - 330, 72)))
        self.search_widget.show()
        self.search_widget.search_input.setFocus()

    def _close_search(self):
        widget = getattr(self, "search_widget", None)
        if widget is not None:
            widget.hide()

    def _on_search_result(self, selection):
        selection = self._coerce_selection(selection)
        if selection is None:
            return
        # Enter 确认搜索：若讲篇叠层开着，静默暂存并回到经文
        editor = getattr(self, "_sermon_editor", None)
        if editor is not None and editor.isVisible():
            if hasattr(editor, "stash_and_hide"):
                editor.stash_and_hide()
            elif hasattr(editor, "request_close"):
                editor.request_close()
        self._load_selection(selection)
        self.nav_panel.add_selection_to_history(selection)
        self.nav_panel.sync_from_selection(selection, focus_book=True)
        self._close_search()

    def _on_book_selected(self, b, c):
        max_v = self.db.get_verse_count(b, c)
        selection = ScriptureSelection.single_chapter(b, c, 1, max_v, max_verse=max_v)
        self._load_selection(selection)
        self.nav_panel.add_selection_to_history(selection)
        self.nav_panel.sync_from_selection(selection)

    def _on_verse_segmentation_changed(self, e):
        enabled = bool(e)
        self.settings["verse_segmentation"] = enabled
        self.scripture_display.set_verse_segmentation(enabled)
        if self.extension_window:
            self.extension_window.scripture_display.set_verse_segmentation(enabled)
        self._sync_extension_scroll()
        self.config.save_display_settings({"verse_segmentation": enabled})

    def _on_range_selected(self, selection):
        selection = self._coerce_selection(selection)
        if selection is None:
            return
        self._load_selection(selection)
        self.nav_panel.add_selection_to_history(selection)

    def _on_history_opened(self, selection):
        selection = self._coerce_selection(selection)
        if selection is None:
            return
        # 历史条目属于其它译本时先切过去
        bible_file = str(getattr(selection, "bible_file", "") or "")
        if bible_file and bible_file != self._bible_file:
            self._switch_bible_version(bible_file, quiet=True)
        self._load_selection(selection)

    @staticmethod
    def _coerce_selection(value):
        if isinstance(value, ScriptureSelection):
            return value
        if isinstance(value, (list, tuple)) and len(value) == 4:
            return ScriptureSelection.from_legacy(*value)
        if isinstance(value, dict):
            return ScriptureSelection.from_history_entry(value)
        return None

    def _load_selection(self, selection: ScriptureSelection, reset_scroll=True, restore_scroll_y=None):
        selection = normalize_selection(self.db, selection)
        self.current_selection = selection
        self.current_book = selection.book
        self.current_chapter = selection.primary_chapter
        self.current_start = selection.primary_start
        self.current_end = selection.primary_end
        self.verses = self.db.get_selection_verses(selection)
        self.scripture_display.set_from_selection(
            selection, self.verses, reset_scroll=reset_scroll
        )
        if hasattr(self, "preview_host"):
            self.preview_host.set_empty(not bool(self.verses))
        if restore_scroll_y is not None:
            self.scripture_display.text_display.set_scroll_y(restore_scroll_y, emit=False)
            self.scripture_display.update()
        if self.extension_window and self.extension_window.isVisible():
            if reset_scroll:
                QApplication.processEvents()
            self.extension_window.update_from_selection(
                selection, self.verses, reset_scroll=reset_scroll
            )
            self._sync_extension_scroll()
            # 选了经文就切到经文频道，讲篇页码保留
            if self.extension_window.display_mode == "sermon" or self.sermon_controller.active:
                self.show_scripture_channel(ensure_extension=False)
        self._update_status()
        self._update_mode_badge()

    def _update_status(self):
        if self.sermon_controller.active:
            return
        if self.current_selection is not None:
            self.status_label.setText(self.current_selection.label())
        elif self.current_book:
            self.status_label.setText(
                f"{self.current_book} {self.current_chapter}:{self.current_start}-{self.current_end}"
            )
        else:
            self.status_label.setText("按回车键打开搜索")

    def _clear_display(self):
        self.toolbar._set_speed(0)
        self.current_selection = None
        self.current_book = None
        self.current_chapter = 1
        self.current_start = 1
        self.current_end = 1
        self.verses = []
        self.scripture_display.clear_scripture()
        if hasattr(self, "preview_host"):
            self.preview_host.set_empty(True)
        if self.extension_window:
            self.extension_window.scripture_display.clear_scripture()
        self.status_label.setText("已清屏")
        self._update_mode_badge()

    def _output_screens(self):
        screens = QApplication.screens()
        primary = QApplication.primaryScreen()
        return [s for s in screens if s is not primary]

    def _remember_extension_screen(self, name: str | None):
        name = str(name or "").strip()
        self._extension_screen_name = name or None
        self.settings["extension_screen_name"] = name
        self.config.save_display_settings({"extension_screen_name": name})

    def _screen_choice_label(self, screen, index: int) -> str:
        geom = screen.geometry()
        return screen_choice_label(index, geom.width(), geom.height())

    def _fill_extend_screen_menu(self, popup):
        """填充「扩展显示」屏幕选择自绘浮层（toolbar.ExtendScreenPopup）。"""
        popup.clear_items()
        extras = self._output_screens()
        if not extras:
            popup.add_item("未检测到第二块屏幕", enabled=False)
            return
        current = self._extension_screen_name or extras[0].name()
        for i, screen in enumerate(extras, start=1):
            popup.add_item(
                self._screen_choice_label(screen, i),
                data=screen.name(),
                checked=screen.name() == current,
                tooltip=screen.name(),
            )

    def _on_extend_screen_picked(self, name: str):
        self._remember_extension_screen(name)
        target = None
        for screen in self._output_screens():
            if screen.name() == self._extension_screen_name:
                target = screen
                break
        if target is None:
            self.status_label.setText("找不到所选屏幕")
            return
        if self.extension_window and self.extension_window.isVisible():
            self._place_extension_on_screen(target, single=False)
            extras = self._output_screens()
            idx = extras.index(target) + 1 if target in extras else 1
            self.status_label.setText(f"扩展显示: {self._screen_choice_label(target, idx)}")
            return
        self._show_extension(preferred_name=self._extension_screen_name)

    def _native_place_window(self, win, target, *, single: bool):
        if sys.platform != "win32":
            return
        try:
            import ctypes

            hwnd = int(win.winId())
            insert = -1 if bool(self.settings.get("extension_topmost", True)) else -2
            rect = _win32_monitor_rect(target.name(), work_area=single)
            flags = 0x0040 | 0x0020  # SHOWWINDOW | FRAMECHANGED
            if rect is None:
                # 拿不到物理像素时只改 Z 序，避免用 DIP 误放窗口
                flags |= 0x0001 | 0x0002  # NOSIZE | NOMOVE
                ctypes.windll.user32.SetWindowPos(hwnd, insert, 0, 0, 0, 0, flags)
                return
            x, y, w, h = rect
            ctypes.windll.user32.SetWindowPos(hwnd, insert, x, y, w, h, flags)
        except Exception:
            return

    def _place_extension_on_screen(self, target, *, single: bool):
        if target is None or self.extension_window is None:
            return
        win = self.extension_window
        geom = target.availableGeometry() if single else target.geometry()
        stage_w, stage_h = geom.width(), geom.height()
        # 先放到目标屏再显示，避免首次在主屏闪一下
        first_show = not win.isVisible()
        if first_show:
            win.setWindowOpacity(0.0)
        self.preview_host.set_stage_size(stage_w, stage_h)
        win.scripture_display.set_stage_size(stage_w, stage_h)
        if win.windowHandle() is None:
            win.winId()
        handle = win.windowHandle()
        if handle is not None:
            handle.setScreen(target)
        win.setGeometry(geom)
        if single:
            win.showMaximized()
        else:
            # 副屏投影窗是无边框窗且已 setGeometry 到副屏全屏几何，直接 show 即可。
            # 不能用 showFullScreen：跨屏时 Qt 会把窗口几何错置成主屏逻辑尺寸
            # （物理像素与 Qt 逻辑脱节，布局按错误几何分配子部件，
            # 讲篇舞台偏移、经文内容放大裁切——即「分辨率不对」）
            win.show()
        self._native_place_window(win, target, single=single)
        self.preview_host._fit_view()
        if first_show:
            QTimer.singleShot(
                0,
                lambda t=target, s=single: self._reveal_extension_after_place(t, s),
            )
        else:
            QTimer.singleShot(
                0,
                lambda t=target, s=single: self._reassert_extension_geometry(t, s),
            )

    def _reveal_extension_after_place(self, target, single: bool):
        win = self.extension_window
        if win is None:
            return
        self._reassert_extension_geometry(target, single, soft=True)
        win.setWindowOpacity(1.0)

    def _reassert_extension_geometry(self, target, single: bool, *, soft: bool = False):
        win = self.extension_window
        if win is None or not win.isVisible() or target is None:
            return
        handle = win.windowHandle()
        if handle is not None and handle.screen() is not target:
            handle.setScreen(target)
        geom = target.availableGeometry() if single else target.geometry()
        win.setGeometry(geom)
        center = win.frameGeometry().center()
        need_fullscreen = not soft and (
            handle is None
            or handle.screen() is not target
            or not target.geometry().contains(center)
        )
        if need_fullscreen:
            if single:
                win.showMaximized()
            else:
                # 同 _place_extension_on_screen：副屏全屏用几何 show，不用 showFullScreen
                win.setGeometry(target.geometry())
                win.show()
        stage = getattr(win, "slide_stage", None)
        if stage is not None and hasattr(stage, "_fit_view"):
            QTimer.singleShot(0, stage._fit_view)
        if handle is None or handle.screen() is not target or not target.geometry().contains(center):
            self._native_place_window(win, target, single=single)
        # 预览尺寸已在 place 时设过，仅几何纠正时不必再刷，减少主屏闪一下
        if not soft:
            self.preview_host.set_stage_size(geom.width(), geom.height())
            win.scripture_display.set_stage_size(geom.width(), geom.height())
            self.preview_host._fit_view()

    def _toggle_extension(self):
        if self.extension_window and self.extension_window.isVisible():
            self._close_extension()
            return
        mode = extension_open_mode(len(QApplication.screens()))
        if mode == "none":
            # 单屏：按钮与 F12 的语义是「全屏显示」
            self._toggle_main_fullscreen()
            return
        if mode == "ask":
            self.toolbar.popup_extend_screen_menu()
            return
        self._show_extension()

    def _close_extension(self):
        ext = self.extension_window
        presenting = self.sermon_controller.active
        editor = getattr(self, "_sermon_editor", None)
        self._keep_editor_after_stop = bool(editor is not None and editor.isVisible())
        self._abort_extension_sermon_layer()
        if ext is not None and ext.isVisible():
            ext.hide()
            self._extension_sync_timer.stop()
            self.toolbar.set_extend_active(False)
        if presenting:
            self.sermon_controller.stop()
        else:
            self._update_session_chrome()
        self.status_label.setText("扩展显示已关闭")

    def _bind_extension_signals(self, ext: ExtensionWindow):
        ext.close_requested.connect(self._close_extension)
        ext.sermon_next_requested.connect(self._presenter_next)
        ext.sermon_prev_requested.connect(self._presenter_prev)
        ext.sermon_stop_requested.connect(self.stop_sermon_presentation)
        ext.scripture_channel_requested.connect(self.show_scripture_channel)

    def ensure_extension_visible(self, *, allow_single_screen: bool = False) -> bool:
        """确保副屏可见；讲篇放映时可在单屏下落到主屏窗口。"""
        if self.extension_window and self.extension_window.isVisible():
            return True
        return self._show_extension(allow_single_screen=allow_single_screen)

    def _show_extension(self, *, allow_single_screen: bool = False, preferred_name: str | None = None) -> bool:
        screens = QApplication.screens()
        single = len(screens) < 2
        if single and not allow_single_screen:
            self.status_label.setText("未检测到第二块屏幕")
            return False

        topmost = bool(self.settings.get("extension_topmost", True))
        if not self.extension_window:
            self.extension_window = ExtensionWindow(topmost=topmost)
            self._bind_extension_signals(self.extension_window)
            self.extension_window.apply_settings(self.settings)
        else:
            self.extension_window.apply_topmost(topmost)

        primary = QApplication.primaryScreen()
        extras = self._output_screens()
        extra_names = [s.name() for s in extras]
        name = preferred_name or self._extension_screen_name
        chosen, used_fallback = resolve_saved_output(extra_names, name)
        target = None
        if chosen:
            for screen in extras:
                if screen.name() == chosen:
                    target = screen
                    break
        if target is None:
            target = extras[0] if extras else (primary or screens[0])
        if target is not None and target is not primary:
            self._remember_extension_screen(target.name())

        self._place_extension_on_screen(target, single=single)
        if single:
            status = f"扩展显示(单屏): {target.geometry().width()}×{target.geometry().height()}"
        else:
            extras = self._output_screens()
            idx = extras.index(target) + 1 if target in extras else 1
            status = (
                f"扩展显示: {self._screen_choice_label(target, idx)}，预览已按副屏等比缩放"
            )
        if used_fallback and not single:
            status = f"找不到上次屏幕，已改投扩展屏 {idx}。{status}"

        if self.verses and self.current_selection is not None:
            self.extension_window.update_from_selection(self.current_selection, self.verses)
        elif self.verses:
            self.extension_window.update_scripture(
                self.current_book, self.current_chapter, self.current_start, self.current_end, self.verses
            )
        self.extension_window.set_scroll_speed(0)
        self.preview_host._fit_view()
        self._sync_extension_scroll()
        self.toolbar.set_extend_active(True)
        if self.sermon_controller.active and self._projection_channel == "sermon":
            self.sermon_controller.resume_display()
            self.extension_window.set_display_mode("sermon", animate=True)
            self._set_extension_scroll_sync(False)
        else:
            self._projection_channel = "scripture"
            self._set_extension_scroll_sync(True)
        self._update_session_chrome()
        self.status_label.setText(status)
        return True

    def show_scripture_channel(self, ensure_extension: bool = True):
        """扩展屏切到经文；主屏收起讲篇叠层，露出经文预览。"""
        editor = getattr(self, "_sermon_editor", None)
        # 先确保扩展可用，再 pause；避免 ensure 失败时快捷键已被关掉
        if ensure_extension:
            if not self.ensure_extension_visible(allow_single_screen=True):
                return
        if not self.extension_window:
            return
        if editor is not None and hasattr(editor, "pause_for_scripture"):
            editor.pause_for_scripture()
        self._projection_channel = "scripture"
        self._channel_gen = int(getattr(self, "_channel_gen", 0)) + 1
        gen = self._channel_gen
        if self.extension_window.display_mode != "scripture":
            self.extension_window.set_display_mode("scripture", animate=True)
        QTimer.singleShot(0, lambda g=gen: self._after_scripture_channel_chrome(g))

    def _after_scripture_channel_chrome(self, gen: int | None = None):
        if gen is not None and gen != getattr(self, "_channel_gen", 0):
            return
        if self._projection_channel != "scripture":
            return
        editor = getattr(self, "_sermon_editor", None)
        if editor is not None and editor.isVisible():
            if hasattr(editor, "_set_present_shortcuts_enabled"):
                editor._set_present_shortcuts_enabled(False)
            editor.hide()
            from ui.sermon.install import _on_editor_closed

            _on_editor_closed(self)
        self._set_extension_scroll_sync(True)
        self._sync_extension_scroll()
        self._update_session_chrome(sync_editor=False)
        if not self._sermon_session_active():
            if self.current_selection is not None:
                self.status_label.setText(f"扩展屏：经文 · {self.current_selection.label()}")
            else:
                self.status_label.setText("扩展屏：经文")

    def show_sermon_channel(self):
        """扩展屏显示讲篇；主屏打开讲片放映台。"""
        editor = getattr(self, "_sermon_editor", None)
        self._channel_gen = int(getattr(self, "_channel_gen", 0)) + 1
        gen = self._channel_gen

        if editor is not None and getattr(editor, "_presenting", False):
            if not self.ensure_extension_visible(allow_single_screen=True):
                return
            from ui.sermon.install import _open_editor

            _open_editor(self)
            self._projection_channel = "sermon"
            if self.sermon_controller.active:
                self.sermon_controller.resume_display()
            if self.extension_window:
                self.extension_window.set_display_mode("sermon", animate=True)
            if hasattr(editor, "resume_from_scripture"):
                editor.resume_from_scripture()
            elif hasattr(editor, "_enter_present_preview"):
                editor._set_present_shortcuts_enabled(True)
                editor._enter_present_preview()
            self._set_extension_scroll_sync(False)
            self._update_session_chrome(sync_editor=False)
            return

        if self.sermon_controller.active:
            if not self.ensure_extension_visible(allow_single_screen=True):
                return
            self._projection_channel = "sermon"
            self.sermon_controller.resume_display()
            self.extension_window.set_display_mode("sermon", animate=True)
            self._set_extension_scroll_sync(False)
            QTimer.singleShot(0, lambda: self._update_session_chrome(sync_editor=False))
            QTimer.singleShot(
                self._channel_fade_wait_ms(),
                lambda g=gen: self._restore_sermon_editor_chrome(g),
            )
            return

        if editor is None:
            from ui.sermon.install import _open_editor

            _open_editor(self)
            editor = getattr(self, "_sermon_editor", None)
        if editor is None:
            QMessageBox.information(self, "讲篇放映", "请先打开讲篇并导入 PPT 或加现场页。")
            return
        editor.start_presentation()

    def _restore_sermon_editor_chrome(self, gen: int | None = None):
        if gen is not None and gen != getattr(self, "_channel_gen", 0):
            return
        if self._projection_channel != "sermon":
            return
        from ui.sermon.install import _open_editor

        _open_editor(self)
        editor = getattr(self, "_sermon_editor", None)
        if editor is None:
            return
        if hasattr(editor, "resume_from_scripture") and getattr(editor, "_presenting", False):
            editor.resume_from_scripture()
            return
        if not self.sermon_controller.active:
            return
        editor._presenting = True
        if hasattr(editor, "_set_present_shortcuts_enabled"):
            editor._set_present_shortcuts_enabled(True)
        for name, enabled in (("play_btn", False), ("btn_play", False), ("stop_btn", True), ("btn_stop", True)):
            btn = getattr(editor, name, None)
            if btn is not None:
                btn.setEnabled(enabled)
        if hasattr(editor, "edit_btn"):
            editor.edit_btn.setEnabled(True)
        if hasattr(editor, "_enter_present_preview"):
            editor._enter_present_preview()
        elif hasattr(editor, "sync_from_controller"):
            editor.sync_from_controller()
        if hasattr(editor, "_update_present_edit_btn"):
            editor._update_present_edit_btn()

    # —— 讲篇放映 ——

    def start_sermon_presentation(self, doc, slide_index: int, assets_root) -> bool:
        if not self.ensure_extension_visible(allow_single_screen=True):
            return False
        if self.sermon_controller.active:
            self.sermon_controller.hot_update(doc, index=slide_index, assets_root=assets_root)
            self._projection_channel = "sermon"
            self.extension_window.set_display_mode("sermon", animate=True)
            self._set_extension_scroll_sync(False)
            self._update_session_chrome()
            return True
        ok = bool(self.sermon_controller.start(doc, slide_index, assets_root))
        if ok:
            self._projection_channel = "sermon"
            self._update_session_chrome()
        return ok

    def stop_sermon_presentation(self):
        editor = getattr(self, "_sermon_editor", None)
        self._keep_editor_after_stop = bool(editor is not None and editor.isVisible())
        deck = self._deck_presenting()
        self._abort_extension_sermon_layer()
        if self.sermon_controller.active:
            self.sermon_controller.stop()
            return
        if deck and editor is not None and hasattr(editor, "on_presentation_stopped"):
            editor.on_presentation_stopped(reshow=self._keep_editor_after_stop)
            # 编辑器放映结束路径此前漏刷新会话浮条，结束放映后仍残留
            self._update_session_chrome()
            return
        self._projection_channel = "scripture"
        self._set_extension_scroll_sync(True)
        self._update_session_chrome()

    def sermon_presentation_hot_update(self, doc, slide_index: int, assets_root=None):
        if not self.sermon_controller.active:
            return
        self.sermon_controller.hot_update(doc, index=slide_index, assets_root=assets_root)

    def sermon_presentation_go_to(self, slide_index: int):
        if self.sermon_controller.active:
            self.sermon_controller.go_to(slide_index)

    def _on_sermon_started(self, doc, index, assets_root):
        ext = self.extension_window
        if ext is None:
            return
        slide = doc.slides[index]
        ext.show_sermon_slide(doc, slide, assets_root, prepare_anims=True)
        ext.set_display_mode("sermon", animate=True)
        self._set_extension_scroll_sync(False)
        self._last_sermon_index = index
        self._projection_channel = "sermon"
        gen = self.sermon_controller.generation
        wait = self._channel_fade_wait_ms()
        QTimer.singleShot(
            wait,
            self._after_sermon(
                gen,
                lambda: self._cache_current_and_prefetch(doc, index, slide),
            ),
        )
        editor = getattr(self, "_sermon_editor", None)
        if editor is not None and hasattr(editor, "mirror_present_slide"):
            if getattr(editor, "_presenting", False):
                QTimer.singleShot(
                    self._channel_fade_wait_ms(),
                    lambda: editor.mirror_present_slide(
                        doc, index, assets_root, prepare_anims=True, anim_cursor=0
                    ),
                )
        QTimer.singleShot(0, self._update_session_chrome)

    def _on_sermon_stopped(self):
        self._abort_extension_sermon_layer()
        self._projection_channel = "scripture"
        self._set_extension_scroll_sync(True)
        editor = getattr(self, "_sermon_editor", None)
        keep = bool(getattr(self, "_keep_editor_after_stop", True))
        self._keep_editor_after_stop = True
        if editor is not None:
            # 先复位编辑器放映态（_presenting），再刷会话浮条；
            # 否则 _sermon_session_active() 仍视为放映中，浮条会残留（需点两下才消失）
            editor.on_presentation_stopped(reshow=keep)
        self._update_session_chrome()
        self._update_status()

    def _on_sermon_slide_changed(self, doc, index, assets_root):
        if not self.extension_window:
            return
        if index < 0 or index >= len(doc.slides):
            return
        ctrl = self.sermon_controller
        gen = int(ctrl.generation)
        hot = bool(getattr(ctrl, "_hot_refresh", False))
        ctrl._hot_refresh = False
        pending_reveal = bool(getattr(ctrl, "_pending_reveal", False))
        ctrl._pending_reveal = False
        slide = doc.slides[index]
        stage = self.extension_window.slide_stage

        if self._projection_channel != "sermon":
            self._update_session_chrome()
            return

        editor = getattr(self, "_sermon_editor", None)

        if hot:
            if assets_root is not None:
                stage.set_assets_root(assets_root)
            stage.hot_refresh(doc, slide, anim_cursor=int(ctrl.anim_cursor))
            stage.flush_pending_hot()
            if editor is not None and hasattr(editor, "mirror_present_slide"):
                editor.mirror_present_slide(
                    doc,
                    index,
                    assets_root,
                    prepare_anims=True,
                    anim_cursor=int(ctrl.anim_cursor),
                )
            self._prefetch_next_sermon_slide(doc, index)
            self._update_session_chrome()
            return

        tr = getattr(slide, "transition", None)
        kind = getattr(tr, "kind", "none") if tr is not None else "none"
        dur = int(getattr(tr, "duration_ms", 0) or 0) if tr is not None else 0
        use_transition = kind not in ("", "none") and dur >= 40
        last = getattr(self, "_last_sermon_index", -1)
        forward = index >= last
        self._last_sermon_index = index

        # 上一页过渡还在播 / 连翻过快：打断并瞬切终态，避免入场动画没播完就翻走变成「缺标题」
        now = time.monotonic()
        last_t = float(getattr(self, "_sermon_slide_change_at", 0.0) or 0.0)
        rapid = (now - last_t) < 0.22
        self._sermon_slide_change_at = now
        busy = (
            getattr(stage, "_page_anim", None) is not None
            or getattr(stage, "_new_base_item", None) is not None
        )
        if busy:
            stage._stop_page_transition(apply_end=False)
            use_transition = False
        if busy or rapid:
            use_transition = False
            pending_reveal = True
            ctrl.anim_cursor = len(slide.sorted_animations())

        prepare = not pending_reveal

        old_pix = stage.take_old_snapshot()
        new_pix = stage.cached_slide_pixmap(doc, slide, prepare_anims=prepare)
        if new_pix.isNull():
            new_pix = stage.render_slide_pixmap(doc, slide, prepare_anims=prepare)

        def _mirror_editor():
            if not self._sermon_alive(gen):
                return
            ed = getattr(self, "_sermon_editor", None)
            if ed is not None and hasattr(ed, "mirror_present_slide"):
                ed.mirror_present_slide(
                    doc,
                    index,
                    assets_root,
                    prepare_anims=prepare,
                    anim_cursor=(
                        0 if prepare else len(slide.sorted_animations())
                    ),
                    pending_reveal=pending_reveal,
                )

        def _rebuild_live():
            if not self._sermon_alive(gen) or self.extension_window is None:
                return
            self.extension_window.show_sermon_slide(
                doc, slide, assets_root, prepare_anims=prepare
            )
            if pending_reveal:
                stage.reveal_all()
                if editor is not None and hasattr(editor, "mirror_present_reveal"):
                    editor.mirror_present_reveal()
            stage.release_hold()
            stage.flush_pending_hot()
            if not pending_reveal and hasattr(ctrl, "maybe_auto_start"):
                QTimer.singleShot(50, self._after_sermon(gen, ctrl.maybe_auto_start))
            QTimer.singleShot(
                0,
                self._after_sermon(gen, lambda: self._prefetch_next_sermon_slide(doc, index)),
            )
            QTimer.singleShot(50, self._after_sermon(gen, self._update_session_chrome))

        def _commit_scene(*, defer_rebuild: bool = True):
            if not self._sermon_alive(gen) or self.extension_window is None:
                return
            if not new_pix.isNull():
                stage.hold_pixmap(new_pix)
                stage.set_old_snapshot(new_pix)
            if defer_rebuild:
                QTimer.singleShot(0, self._after_sermon(gen, _rebuild_live))
            else:
                _rebuild_live()

        # 编辑器预览立即跟随目标页，不等副屏过渡动画播完。
        # 否则快速翻页时预览总比副屏慢一截（原为过渡后再延迟 400ms 镜像）。
        _mirror_editor()

        if (
            use_transition
            and old_pix is not None
            and not old_pix.isNull()
            and new_pix is not None
            and not new_pix.isNull()
        ):
            stage.play_dual_pixmap_transition(
                kind, dur, old_pix, new_pix, forward=forward, on_done=_commit_scene
            )
        else:
            # 瞬切同步重建，避免再等一帧被下一次快翻 gen 作废
            _commit_scene(defer_rebuild=False)

    def _channel_fade_wait_ms(self) -> int:
        try:
            ms = int(self.settings.get("channel_fade_ms", 400) or 400)
        except (TypeError, ValueError):
            ms = 400
        if ms < 40:
            return 80
        return ms + 50

    def _cache_current_and_prefetch(self, doc, index: int, slide):
        ext = self.extension_window
        if ext is None or not self.sermon_controller.active:
            return
        pix = ext.slide_stage.render_slide_pixmap(doc, slide, prepare_anims=True)
        if pix is not None and not pix.isNull():
            ext.slide_stage.set_old_snapshot(pix)
        self._prefetch_next_sermon_slide(doc, index)

    def _prefetch_next_sermon_slide(self, doc, index: int):
        if not self.sermon_controller.active or doc is None:
            return
        ext = self.extension_window
        if ext is None:
            return
        nxt = index + 1
        if nxt < 0 or nxt >= len(doc.slides):
            return
        ext.slide_stage.prefetch_slide(doc, doc.slides[nxt], prepare_anims=True)

    def _on_sermon_steps(self, steps):
        """同批入场：副屏立刻播；主屏预览与底栏延后，减轻卡顿。"""
        batch = list(steps or [])
        if not batch:
            return
        gen = self.sermon_controller.generation
        if self.extension_window and self._projection_channel == "sermon":
            self.extension_window.slide_stage.play_steps(batch)
        cursor = int(self.sermon_controller.anim_cursor)
        # 主屏预览立刻跟播（再拖一帧容易被快翻 gen 作废，出现扩展屏有字、预览缺标题）
        self._deferred_step_chrome(list(batch), cursor)
        # 仍挂一帧兜底：若当时 present_stage 还没切可见
        QTimer.singleShot(
            0,
            self._after_sermon(
                gen, lambda b=list(batch), c=cursor: self._deferred_step_chrome(b, c)
            ),
        )

    def _deferred_step_chrome(self, batch, anim_cursor: int):
        if not self.sermon_controller.active:
            return
        if hasattr(self, "session_bar"):
            self.session_bar.set_channel(
                self._projection_channel, self._sermon_session_status_text()
            )
        editor = getattr(self, "_sermon_editor", None)
        if editor is not None and hasattr(editor, "mirror_present_steps"):
            editor.mirror_present_steps(batch, anim_cursor=int(anim_cursor))
        elif (
            editor is not None
            and editor.isVisible()
            and hasattr(editor, "sync_from_controller")
        ):
            editor.sync_from_controller(rebuild_canvas=False)

    def _on_sermon_resume(self, doc, index, assets_root, anim_cursor):
        if not self.extension_window:
            return
        if index < 0 or index >= len(doc.slides):
            return
        slide = doc.slides[index]
        ext = self.extension_window
        same = ext.showing_sermon_slide_id() == getattr(slide, "id", None)
        if not same:
            ext.show_sermon_slide(doc, slide, assets_root, prepare_anims=True)
            played = slide.sorted_animations()[: max(0, int(anim_cursor))]
            if played:
                ext.slide_stage.apply_played_steps(played)
        ext.slide_stage.show()
        ext.slide_stage.lower()

    def _on_sermon_status(self, text: str):
        if self.sermon_controller.active:
            return
        self.status_label.setText(text or "")

    def _toggle_extension_topmost(self, on):
        self.settings["extension_topmost"] = bool(on)
        if self.extension_window and self.extension_window.isVisible():
            self.extension_window.apply_topmost(on)
            extras = self._output_screens()
            target = None
            for screen in extras:
                if screen.name() == self._extension_screen_name:
                    target = screen
                    break
            if target is None and extras:
                target = extras[0]
            if target is not None:
                self._place_extension_on_screen(target, single=len(QApplication.screens()) < 2)
            else:
                # 同上：跨屏全屏用几何 show，不走 showFullScreen
                self.extension_window.show()
        self.config.save_display_settings({"extension_topmost": bool(on)})

    def _on_scroll_speed(self, speed):
        self.scripture_display.set_scroll_speed(speed)
        if self.extension_window and self.extension_window.isVisible():
            self.extension_window.set_scroll_speed(0)

    def _scroll_manual(self, delta):
        self.scripture_display.scroll_by(delta)

    def _toggle_scroll_pause(self):
        current = self.toolbar.current_speed()
        if current > 0:
            self._last_speed = current
            self.toolbar._set_speed(0)
        else:
            self.toolbar._set_speed(getattr(self, "_last_speed", 3))

    # --- 方向键：逻辑连续节导航（内联原 arrow_navigation_patch） ---

    def _logical_range(self, book, chapter, verse):
        label, _text = self.db.get_verse_display_info(book, chapter, verse)
        text = str(label or "").strip()
        if "-" in text:
            start_text, end_text = text.split("-", 1)
            try:
                return int(start_text), int(end_text)
            except ValueError:
                pass
        try:
            value = int(text)
        except ValueError:
            value = int(verse)
        return value, value

    def _next_logical_start(self, book, chapter, verse):
        _start, end = self._logical_range(book, chapter, verse)
        candidate = end + 1
        max_v = self.db.get_verse_count(book, chapter)
        if candidate > max_v:
            return None
        start, _end = self._logical_range(book, chapter, candidate)
        return start

    def _previous_logical_range(self, book, chapter, verse):
        start, _end = self._logical_range(book, chapter, verse)
        candidate = start - 1
        if candidate < 1:
            return None
        return self._logical_range(book, chapter, candidate)

    def _current_scroll_y(self):
        try:
            return float(self.scripture_display.text_display.scroll_y())
        except (AttributeError, TypeError, ValueError):
            return 0.0

    def _replace_history_selection(self, old_selection, new_selection):
        from dataclasses import replace

        history = getattr(self.nav_panel, "history", None)
        if not history or old_selection is None:
            return
        for index, item in enumerate(history):
            # 不比 pinned：列表里置顶后 current_selection 可能仍是未置顶副本
            if (
                item.book == old_selection.book
                and item.spans == old_selection.spans
                and item.bible_file == old_selection.bible_file
            ):
                history[index] = replace(
                    new_selection, pinned=bool(getattr(item, "pinned", False))
                )
                self.nav_panel.update_history_entry(index, history[index])
                self.nav_panel.history_changed.emit(
                    [entry.to_history_entry() for entry in history]
                )
                return

    def _load_and_restore(self, selection, scroll_y):
        old_selection = getattr(self, "current_selection", None)
        self._load_selection(
            selection, reset_scroll=False, restore_scroll_y=scroll_y
        )
        if old_selection is not None:
            self._replace_history_selection(old_selection, self.current_selection)
        self.nav_panel.sync_from_selection(self.current_selection)

    def _add_verse_end(self):
        selection = self._simple_selection_or_none()
        if selection is None:
            return
        scroll_y = self._current_scroll_y()
        span = selection.spans[0]
        next_start = self._next_logical_start(selection.book, span.chapter, span.end)
        if next_start is None:
            return
        self._load_and_restore(
            ScriptureSelection.single_chapter(
                selection.book, span.chapter, span.start, next_start
            ),
            scroll_y,
        )

    def _remove_verse_end(self):
        selection = self._simple_selection_or_none()
        if selection is None:
            return
        scroll_y = self._current_scroll_y()
        span = selection.spans[0]
        current_start, _current_end = self._logical_range(
            selection.book, span.chapter, span.end
        )

        if current_start > span.start:
            new_end = current_start - 1
            _prev_start, prev_end = self._logical_range(
                selection.book, span.chapter, new_end
            )
            new_end = prev_end
            if new_end < span.start:
                return
            target_start = span.start
        else:
            previous = self._previous_logical_range(
                selection.book, span.chapter, current_start
            )
            if previous is None:
                return
            target_start, new_end = previous

        self._load_and_restore(
            ScriptureSelection.single_chapter(
                selection.book, span.chapter, target_start, new_end
            ),
            scroll_y,
        )

    def _add_verse_start(self):
        selection = self._simple_selection_or_none()
        if selection is None:
            return
        scroll_y = self._current_scroll_y()
        span = selection.spans[0]
        previous = self._previous_logical_range(
            selection.book, span.chapter, span.start
        )
        if previous is None:
            return
        prev_start, _prev_end = previous
        self._load_and_restore(
            ScriptureSelection.single_chapter(
                selection.book, span.chapter, prev_start, span.end
            ),
            scroll_y,
        )

    def _remove_verse_start(self):
        selection = self._simple_selection_or_none()
        if selection is None:
            return
        scroll_y = self._current_scroll_y()
        span = selection.spans[0]
        start, end = self._logical_range(
            selection.book, span.chapter, span.start
        )
        if end >= span.end:
            return
        new_start = end + 1
        new_start, _new_end = self._logical_range(
            selection.book, span.chapter, new_start
        )
        if new_start > span.end:
            return
        self._load_and_restore(
            ScriptureSelection.single_chapter(
                selection.book, span.chapter, new_start, span.end
            ),
            scroll_y,
        )

    def _simple_selection_or_none(self):
        if self.current_selection is None or not self.verses:
            return None
        if not self.current_selection.is_simple:
            self.status_label.setText("跨章或跳节选择请用搜索调整范围")
            return None
        return self.current_selection

    def _sync_extension_scroll(self, value=None):
        if self._syncing_scroll or not self.extension_window or not self.extension_window.isVisible():
            return
        if getattr(self.extension_window, "display_mode", None) == "sermon":
            return
        # 自动滚动时也直推：主屏滚完立刻同批更新副屏，双窗绘制帧间隔稳定对齐
        # （渲染已轻量化 paint~4ms，同批绘制无压力；timer 仅兜底，
        # 拉到同值不触发重绘。旧守卫是 paint 14ms 超预算年代的产物，已拆除）
        self._syncing_scroll = True
        try:
            self.extension_window.sync_from_main(self.scripture_display)
        finally:
            self._syncing_scroll = False

    def closeEvent(self, event):
        # 强制更新进行中：禁止关主窗口逃升级
        try:
            from ui.update_prompt import UpdateController

            ctrl = getattr(self, "_update_controller", None)
            if isinstance(ctrl, UpdateController) and ctrl.blocks_app_close():
                from PyQt6.QtWidgets import QMessageBox

                QMessageBox.information(
                    self,
                    "请先完成更新",
                    "正在进行重要更新，请先下载并安装后再关闭。",
                )
                event.ignore()
                return
        except Exception:
            pass
        editor = getattr(self, "_sermon_editor", None)
        if editor is not None:
            # 彻底关程序才问保存；叠层本身回经文不弹窗
            if hasattr(editor, "confirm_close_app"):
                if not editor.confirm_close_app():
                    event.ignore()
                    return
            elif editor.isVisible() and hasattr(editor, "request_close"):
                if not editor.request_close():
                    event.ignore()
                    return
            if editor.isVisible():
                editor.hide()
        try:
            from ui.update_prompt import shutdown_update_threads

            shutdown_update_threads(self)
        except Exception:
            pass
        try:
            self.config.save_window_state(self.saveGeometry())
        except Exception:
            pass
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        if self.extension_window:
            self.extension_window.hide()
        try:
            self.db.close()
        except Exception:
            pass
        super().closeEvent(event)
