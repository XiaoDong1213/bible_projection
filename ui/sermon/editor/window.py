"""讲篇编辑器主窗口（P0：多页 + 文本/图片/背景 + 保存打开）。"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from PyQt6.QtCore import QEvent, Qt, QBuffer, QIODevice, QPoint, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenuBar,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QTextEdit,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from ui.sermon.editor.rich_toolbar import RichFormatToolbar

from core.sermon.model import (
    Background,
    Element,
    ElementStyle,
    new_document,
    new_id,
    new_image_element,
    new_shape_element,
    new_slide,
    new_text_element,
    SermonDocument,
    Slide,
)

from core.sermon.store import (
    LEGACY_FILTER,
    PACKAGE_EXT,
    PACKAGE_FILTER,
    SermonStore,
    suggest_package_name,
)
from core.sermon.templates import TemplateStore

logger = logging.getLogger(__name__)

# 导入 / 导出 PPTX 共用（勿再散写两份字面量）
PPTX_FILTER = "PPTX 文件 (*.pptx)"

from .anim_panel import AnimPanel
from .canvas import SlideCanvas
from .property_panel import BackgroundPanel, PropertyPanel
from .slide_list import SlideListWidget
from .transition_panel import TransitionPanel
from ui.sermon.player.stage import SlideStage
from ui.sermon.styles import SermonComboBox, apply_sermon_theme
from ui.sermon.fonts import clear_font_list_cache
from ui.sermon.text_format import clear_font_cache


class SermonEditorWindow(QWidget):
    """主窗口中央全屏叠层编辑器（非独立顶层窗）。"""

    closed = pyqtSignal()

    def __init__(self, store: SermonStore | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("sermonEditorWindow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(True)

        self.store = store or SermonStore()
        self.template_store = TemplateStore()
        self.doc: SermonDocument = new_document()
        self._package_path: Path | None = None
        self._slide_index = 0
        self._dirty = False
        self._saved_once = False
        self._presenting = False
        # 无 .sermon 包绑定的工作副本 id：用户关闭时选「不保存」即删除，
        # 否则 sermons/ 会随每次新建/导入残留工作副本越积越多
        self._unsaved_workdirs: set[str] = set()
        self._hold_editor_canvas = False
        self._host_window = None
        self._clip_elements: list[Element] = []
        self._undo_stack: list[tuple] = []
        self._redo_stack: list[tuple] = []
        self._history_limit = 40
        self._restoring = False
        self._syncing_from_ctrl = False
        self._hold_live_output = False
        self._preview_enabled = False  # 编辑态是否并排显示观众预览
        self._wheel_guard_ms = 0
        self._thumb_queue: list[int] = []
        self._last_text_style = ElementStyle()
        self._paint_style = None
        self._format_sticky = False
        self._format_pick_source = False
        self._format_ignore = False

        self._build_ui()
        self._thumb_timer = QTimer(self)
        self._thumb_timer.setInterval(24)
        self._thumb_timer.timeout.connect(self._pump_thumbnails)
        self._style_save_timer = QTimer(self)
        self._style_save_timer.setSingleShot(True)
        self._style_save_timer.setInterval(400)
        self._style_save_timer.timeout.connect(self._flush_last_text_style)
        self._build_menus()
        self._build_present_shortcuts()
        self._wrap_canvas_remove()
        self._load_document(self.doc, mark_clean=True)
        self.apply_theme(self._parent_theme())

    def _parent_theme(self) -> str:
        host = getattr(self, "_host_window", None)
        if host is not None and hasattr(host, "theme"):
            return str(getattr(host, "theme") or "dark")
        parent = self.parent()
        if parent is not None and hasattr(parent, "theme"):
            return str(getattr(parent, "theme") or "dark")
        return "dark"

    def apply_theme(self, theme: str = "dark"):
        apply_sermon_theme(self, theme)
        from ui.themes import theme_tokens

        matte = theme_tokens(theme or "dark").get("stage_matte", "#12161E")
        if hasattr(self, "canvas") and hasattr(self.canvas, "set_stage_matte"):
            self.canvas.set_stage_matte(matte)
        if hasattr(self, "present_stage") and hasattr(self.present_stage, "set_stage_matte"):
            self.present_stage.set_stage_matte(matte)
        if hasattr(self, "rich_toolbar") and hasattr(self.rich_toolbar, "apply_theme"):
            self.rich_toolbar.apply_theme(theme or "dark")

    def eventFilter(self, obj, event):
        if obj is getattr(self, "btn_format", None) and event.type() == QEvent.Type.MouseButtonDblClick:
            self._start_format_paint(sticky=True)
            return True
        # 工具条开着时，点它和文字项以外的地方就退出文字编辑，
        # 避免工具条卡在画布上不消失
        canvas = getattr(self, "canvas", None)
        toolbar = getattr(self, "rich_toolbar", None)
        # 颜色对话框打开期间绝不退出编辑，否则选区/绑定被拆掉，上色空跑
        if toolbar is not None and getattr(toolbar, "dialog_open", False):
            return super().eventFilter(obj, event)
        if (
            canvas is not None
            and getattr(canvas, "_rich_toolbar_active", False)
            and event.type() == QEvent.Type.MouseButtonPress
            and isinstance(obj, QWidget)  # app 级 filter 也会收到 QWindow
        ):
            in_toolbar = toolbar is not None and (
                obj is toolbar or toolbar.isAncestorOf(obj)
            )
            in_text = obj is canvas or canvas.isAncestorOf(obj)
            if not in_toolbar and not in_text and not self._click_in_toolbar_popup(obj):
                self._exit_text_edit_global()
        return super().eventFilter(obj, event)

    def _click_in_toolbar_popup(self, obj) -> bool:
        """点击是否落在字体下拉的弹出窗口里（自绘浮层是独立 top-level）。"""
        if not isinstance(obj, QWidget):
            return False
        try:
            combo = self.rich_toolbar.font_combo
            popup = getattr(combo, "_borderless_popup", None)
            if popup is not None and popup.isVisible():
                w = obj
                while w is not None:
                    if w is popup:
                        return True
                    w = w.parentWidget()
            # 兼容旧原生 view
            view = combo.view()
            if view is not None and (obj is view or view.isAncestorOf(obj)):
                return True
        except Exception:
            pass
        return False

    def _exit_text_edit_global(self):
        """全局退出文字编辑：收起工具条、清选区、提交几何。"""
        if not getattr(self.canvas, "_rich_toolbar_active", False):
            return
        self.canvas._rich_toolbar_active = False
        self.rich_toolbar.detach()
        try:
            self.canvas._exit_text_edit()
        except Exception:
            pass

    def statusBar(self) -> QStatusBar:
        return self._status

    def menuBar(self) -> QMenuBar:
        return self._menu_bar

    def fit_to_parent(self):
        parent = self.parentWidget()
        if parent is None:
            return
        main = self._main_window()
        splitter = getattr(main, "main_splitter", None) if main is not None else None
        bar = getattr(main, "session_bar", None) if main is not None else None
        if splitter is not None and splitter.parentWidget() is parent:
            self.setGeometry(splitter.geometry())
        else:
            r = parent.rect()
            if bar is not None and bar.isVisible() and bar.parentWidget() is not None:
                top = bar.mapTo(parent, QPoint(0, 0))
                if 0 < top.y() < r.height():
                    r.setHeight(top.y())
                else:
                    h = max(bar.height(), bar.sizeHint().height())
                    r.setHeight(max(0, r.height() - h))
            self.setGeometry(r)
        self.raise_()
        if bar is not None and bar.isVisible():
            bar.raise_()

    def _build_ui(self):
        shell = QVBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        self._menu_bar = QMenuBar(self)
        shell.addWidget(self._menu_bar)

        toolbar = QToolBar("讲篇")
        toolbar.setMovable(False)
        toolbar.setObjectName("sermonToolBar")
        shell.addWidget(toolbar)

        self.title_label = QLabel("")
        self.title_label.setObjectName("sermonTitleLabel")
        toolbar.addWidget(self.title_label)
        toolbar.addSeparator()

        sec_canvas = QLabel("画布")
        sec_canvas.setObjectName("sermonToolSection")
        toolbar.addWidget(sec_canvas)
        self.aspect_combo = SermonComboBox()
        self.aspect_combo.addItem("16:9", "16:9")
        self.aspect_combo.addItem("4:3", "4:3")
        self.aspect_combo.setToolTip("画布比例")
        # 工具栏短下拉：不要 Expanding 抢宽度
        self.aspect_combo.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.aspect_combo.setMinimumContentsLength(4)
        self.aspect_combo.setFixedWidth(78)
        self.aspect_combo.currentIndexChanged.connect(self._on_aspect)
        toolbar.addWidget(self.aspect_combo)
        toolbar.addSeparator()

        sec_insert = QLabel("插入")
        sec_insert.setObjectName("sermonToolSection")
        toolbar.addWidget(sec_insert)
        btn_text = QPushButton("+ 文本")
        btn_text.setObjectName("sermonInsertTextBtn")
        btn_text.setToolTip("点一下直接在画布中间加一个文本框并进入编辑")
        btn_text.clicked.connect(self._quick_insert_text)
        btn_image = QPushButton("+ 图片")
        btn_image.setObjectName("sermonInsertImageBtn")
        btn_image.setToolTip("添加图片")
        btn_image.clicked.connect(self._add_image)
        btn_shape = QPushButton("+ 形状")
        btn_shape.setObjectName("sermonInsertShapeBtn")
        btn_shape.setToolTip("点一下直接在画布中间加一个形状")
        btn_shape.clicked.connect(self._quick_insert_shape)
        btn_draw = QPushButton("手动画框")
        btn_draw.setObjectName("sermonDrawModeBtn")
        btn_draw.setCheckable(True)
        btn_draw.setToolTip("想在指定位置画框时用这个：点一下再到画布上拖出范围")
        btn_draw.clicked.connect(self._toggle_draw_mode)
        btn_format = QPushButton("格式刷")
        btn_format.setObjectName("sermonFormatPaintBtn")
        btn_format.setCheckable(True)
        btn_format.setToolTip("先选中文本（含导入的），再点一次刷一个；双击可连续刷。Esc 取消")
        btn_format.clicked.connect(self._toggle_format_paint)
        btn_format.installEventFilter(self)
        toolbar.addWidget(btn_text)
        toolbar.addWidget(btn_image)
        toolbar.addWidget(btn_shape)
        toolbar.addWidget(btn_draw)
        toolbar.addWidget(btn_format)
        self.btn_text = btn_text
        self.btn_image = btn_image
        self.btn_shape = btn_shape
        self.btn_draw = btn_draw
        self.btn_format = btn_format
        toolbar.addSeparator()

        btn_save = QPushButton("保存")
        btn_save.setObjectName("sermonSaveBtn")
        btn_save.clicked.connect(self.save)
        toolbar.addWidget(btn_save)
        toolbar.addSeparator()

        sec_present = QLabel("放映")
        sec_present.setObjectName("sermonToolSection")
        toolbar.addWidget(sec_present)
        btn_preview = QPushButton("预览")
        btn_preview.setObjectName("sermonPreviewBtn")
        btn_preview.setCheckable(True)
        btn_preview.setToolTip("编辑时并排显示观众看到的效果，改一处同步一处")
        btn_preview.clicked.connect(self._toggle_preview)
        toolbar.addWidget(btn_preview)
        self.btn_preview = btn_preview
        self.play_btn = QPushButton("开始放映")
        self.play_btn.setObjectName("sermonPlayBtn")
        self.play_btn.setToolTip("在扩展屏放映当前讲篇  F5")
        self.play_btn.setMinimumWidth(96)
        self.play_btn.clicked.connect(self.start_presentation)
        self.edit_btn = QPushButton("编辑")
        self.edit_btn.setObjectName("sermonPresentEditBtn")
        self.edit_btn.setToolTip("放映中打开画布：对齐、格式刷、改字")
        self.edit_btn.clicked.connect(self._toggle_present_edit)
        self.edit_btn.setEnabled(False)
        self.stop_btn = QPushButton("结束放映")
        self.stop_btn.setObjectName("sermonStopBtn")
        self.stop_btn.setToolTip("结束放映并淡回经文  Esc")
        self.stop_btn.setMinimumWidth(88)
        self.stop_btn.clicked.connect(self.stop_presentation)
        self.stop_btn.setEnabled(False)
        toolbar.addWidget(self.play_btn)
        toolbar.addWidget(self.edit_btn)
        toolbar.addWidget(self.stop_btn)
        toolbar.addSeparator()

        btn_back = QPushButton("返回经文")
        btn_back.setObjectName("sermonBackBtn")
        btn_back.setToolTip("关闭讲篇编辑，回到经文界面")
        btn_back.clicked.connect(self.request_close)
        toolbar.addWidget(btn_back)
        for b in (
            btn_text,
            btn_image,
            btn_shape,
            btn_draw,
            btn_format,
            btn_preview,
            btn_save,
            self.play_btn,
            self.edit_btn,
            self.stop_btn,
            btn_back,
        ):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(32)
        # 插入类按钮不抢焦点，否则「+ 文本」后焦点停在按钮上，画布收不到打字
        for b in (btn_text, btn_image, btn_shape):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        body = QWidget()
        root = QHBoxLayout(body)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.slide_list = SlideListWidget()
        self.slide_list.slide_selected.connect(self._on_slide_selected)
        self.slide_list.scrolled.connect(self._on_slide_list_scrolled)
        self.slide_list.add_requested.connect(self._add_slide)
        self.slide_list.delete_requested.connect(self._delete_slide)
        self.slide_list.duplicate_requested.connect(self._duplicate_slide)
        self.slide_list.slides_reordered.connect(self._on_slides_reordered)
        root.addWidget(self.slide_list)

        canvas_host = QWidget()
        canvas_host.setObjectName("sermonCanvasHost")
        canvas_layout = QVBoxLayout(canvas_host)
        canvas_layout.setContentsMargins(0, 0, 0, 8)
        canvas_layout.setSpacing(0)
        self.canvas_caption = QLabel("")
        self.canvas_caption.setObjectName("sermonCanvasCaption")
        canvas_layout.addWidget(self.canvas_caption)
        self._refresh_canvas_caption()

        self.canvas_split = QSplitter(Qt.Orientation.Horizontal)
        self.canvas_split.setObjectName("sermonCanvasSplit")
        self.canvas_split.setChildrenCollapsible(True)
        self.canvas = SlideCanvas()
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
        self.rich_toolbar = RichFormatToolbar(self)
        self.rich_toolbar.apply_theme(self._parent_theme())
        self.rich_toolbar.hide()
        self.rich_toolbar.format_changed.connect(self._on_rich_format_changed)
        self.rich_toolbar.dialog_started.connect(
            lambda: setattr(self.canvas, "_suppress_text_deselect", True)
        )
        self.rich_toolbar.dialog_finished.connect(
            lambda: setattr(self.canvas, "_suppress_text_deselect", False)
        )
        self.canvas.selection_changed.connect(self._on_canvas_selection)
        self.canvas.slide_modified.connect(self._on_slide_modified)
        self.canvas.rect_drawn.connect(self._on_rect_drawn)
        self.canvas.status_message.connect(self._on_canvas_status)
        self.canvas.format_paint_target.connect(self._on_format_paint_target)
        self.canvas.edit_finished.connect(self._on_canvas_edit_finished)
        self.canvas.edit_started.connect(self._on_canvas_edit_started)
        self.canvas.history_checkpoint.connect(lambda: self._push_history())
        self.canvas.context_action.connect(self._on_context_action)
        self.canvas_split.addWidget(self.canvas)

        self.present_stage = SlideStage()
        self.present_stage.setObjectName("sermonPresentPreview")
        self.present_stage.set_preview_quality(True)
        self.present_stage.set_wheel_pages(True)
        self.present_stage.page_step_requested.connect(self._on_present_stage_step)
        self.present_stage.edit_requested.connect(self._on_present_stage_edit)
        self.canvas_split.addWidget(self.present_stage)
        self.present_stage.hide()
        canvas_layout.addWidget(self.canvas_split, 1)
        root.addWidget(canvas_host, 1)

        right = QWidget()
        right.setObjectName("sermonSideRail")
        right.setFixedWidth(340)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self.side_tabs = QTabWidget()
        self.side_tabs.setObjectName("sermonSideTabs")
        self.side_tabs.setDocumentMode(True)
        self.side_tabs.tabBar().setExpanding(True)

        self.bg_panel = BackgroundPanel()
        self.bg_panel.background_changed.connect(self._on_bg_changed)
        self.bg_panel.pick_bg_image.connect(self._pick_bg_image)
        self.bg_panel.clear_bg_image.connect(self._clear_bg_image)
        self.bg_panel.apply_to_all.connect(self._apply_bg_to_all)
        self.side_tabs.addTab(self.bg_panel, "背景")

        self.props = PropertyPanel()
        self.props.element_changed.connect(self._on_element_changed)
        self.props.layer_reorder.connect(self._on_layer_reorder)
        self.props.align_requested.connect(self._on_align_requested)
        self.props.distribute_requested.connect(self._on_distribute_requested)
        self.side_tabs.addTab(self.props, "属性")

        self.anim_panel = AnimPanel()
        self.anim_panel.before_change.connect(self._on_anims_before_change)
        self.anim_panel.changed.connect(self._on_anims_changed)
        self.side_tabs.addTab(self.anim_panel, "动画")

        self.transition_panel = TransitionPanel()
        self.transition_panel.changed.connect(self._on_transition_changed)
        self.side_tabs.addTab(self.transition_panel, "切换")
        right_layout.addWidget(self.side_tabs, 1)
        root.addWidget(right)

        shell.addWidget(body, 1)

        self._status = QStatusBar(self)
        self._status.setSizeGripEnabled(False)
        shell.addWidget(self._status)
        self._status.showMessage("就绪")

    def _build_menus(self):
        """菜单栏用自绘无框浮层（经文侧同款），不用 QMenu——Qt6 Popup 必带黑框。"""
        from ui.themes import BorderlessMenu, estimate_menu_width, shortcut_text

        self._menu_bar.clear()
        self._borderless_menu = None

        def _act(text, slot, shortcut=None) -> QAction:
            a = QAction(text, self)
            if shortcut is not None:
                a.setShortcut(shortcut)
            a.triggered.connect(slot)
            self.addAction(a)  # 快捷键仍生效
            return a

        act_new = _act("新建", self.new_document, QKeySequence.StandardKey.New)
        act_open = _act("打开…", self.open_document, QKeySequence.StandardKey.Open)
        act_save = _act("保存", self.save, QKeySequence.StandardKey.Save)
        act_save_as = _act("另存为…", self.save_as, QKeySequence.StandardKey.SaveAs)
        act_rename = _act("重命名讲篇…", self._rename)
        act_close = _act("返回经文", self.request_close, QKeySequence("Ctrl+W"))
        act_tpl_save = _act("另存为模板…", self.save_as_template)
        act_tpl_new = _act("从模板新建…", self.new_from_template)
        act_tpl_manage = _act("管理模板…", self.manage_templates)
        act_pptx_in = _act("导入 PPTX…", self.import_pptx)
        act_pptx_out = _act("导出 PPTX…", self.export_pptx)

        act_undo = _act("撤销", self._undo, QKeySequence.StandardKey.Undo)
        act_redo = _act("重做", self._redo, QKeySequence.StandardKey.Redo)
        act_cut = _act("剪切", self._cut_selected, QKeySequence.StandardKey.Cut)
        act_copy = _act("复制", self._copy_selected, QKeySequence.StandardKey.Copy)
        act_paste = _act("粘贴", self._paste_clipboard, QKeySequence.StandardKey.Paste)
        act_del = _act("删除选中元素", self._delete_selected, QKeySequence.StandardKey.Delete)
        act_select_all = _act("全选", self._select_all, QKeySequence.StandardKey.SelectAll)
        act_select_slides = _act(
            "全选幻灯片", self._select_all_slides, QKeySequence("Ctrl+Shift+A")
        )

        act_play = _act("开始放映", self.start_presentation, QKeySequence(Qt.Key.Key_F5))
        act_scripture = _act("切到经文", self._switch_to_scripture)
        act_stop = _act("结束放映", self.stop_presentation)
        act_next = _act("下一页", self._present_next)
        act_prev = _act("上一页", self._present_prev)

        menus = {
            "文件(&F)": [
                act_new,
                act_open,
                act_save,
                act_save_as,
                act_rename,
                act_close,
                None,
                act_tpl_save,
                act_tpl_new,
                act_tpl_manage,
                None,
                act_pptx_in,
                act_pptx_out,
            ],
            "编辑(&E)": [
                act_undo,
                act_redo,
                None,
                act_cut,
                act_copy,
                act_paste,
                act_del,
                act_select_all,
                act_select_slides,
            ],
            "放映(&P)": [act_play, act_scripture, act_stop, act_next, act_prev],
        }

        def _popup(bar_action: QAction, entries: list):
            old = getattr(self, "_borderless_menu", None)
            if old is not None:
                old.close()
                old.deleteLater()
            texts = [
                a.text() for a in entries if isinstance(a, QAction)
            ]
            scs = [
                shortcut_text(a) for a in entries if isinstance(a, QAction)
            ]
            menu = BorderlessMenu(
                self,
                theme=self._parent_theme(),
                min_width=estimate_menu_width(texts, scs),
            )
            for entry in entries:
                if entry is None:
                    menu.add_separator()
                else:
                    menu.add_action(entry)
            self._borderless_menu = menu
            rect = self._menu_bar.actionGeometry(bar_action)
            menu.popup_at(self._menu_bar.mapToGlobal(rect.bottomLeft()))

        for title, entries in menus.items():
            bar_act = self._menu_bar.addAction(title)
            bar_act.triggered.connect(
                lambda _=False, a=bar_act, e=entries: _popup(a, e)
            )

    def _build_present_shortcuts(self):
        """放映专用快捷键：仅在放映中启用。空格/↓ 下一页，↑ 上一页。"""
        self._present_shortcuts = []
        bindings = [
            (Qt.Key.Key_Space, self._present_next),
            (Qt.Key.Key_Down, self._present_next),
            (Qt.Key.Key_Up, self._present_prev),
            (Qt.Key.Key_Right, self._present_next),
            (Qt.Key.Key_Left, self._present_prev),
        ]
        for key, slot in bindings:
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            sc.setEnabled(False)
            sc.activated.connect(slot)
            self._present_shortcuts.append(sc)

    def _wrap_canvas_remove(self):
        """画布 Del 删除前写入撤销栈。"""
        self._canvas_remove_raw = self.canvas.remove_selected

        def _wrapped():
            if self.canvas.selected_elements():
                self._push_history()
            self._canvas_remove_raw()

        self.canvas.remove_selected = _wrapped  # type: ignore[method-assign]

    def _focus_is_text_field(self) -> bool:
        w = QApplication.focusWidget()
        if isinstance(w, (QLineEdit, QTextEdit, QAbstractSpinBox)):
            return True
        scene = self.canvas.scene()
        focus = scene.focusItem() if scene is not None else None
        if focus is not None and hasattr(focus, "textInteractionFlags"):
            flags = focus.textInteractionFlags()
            if flags != Qt.TextInteractionFlag.NoTextInteraction:
                return True
        return False

    def consume_escape(self) -> bool:
        """Esc：先取消格式刷/画框/文字编辑，不关扩展、不结束放映。"""
        if not self.isVisible():
            return False
        if self.canvas.is_format_painting():
            self._end_format_paint("已取消格式刷")
            return True
        if self.canvas.is_drawing():
            self.canvas.cancel_draw()
            self.btn_text.blockSignals(True)
            self.btn_shape.blockSignals(True)
            self.btn_text.setChecked(False)
            self.btn_shape.setChecked(False)
            self.btn_text.blockSignals(False)
            self.btn_shape.blockSignals(False)
            self.statusBar().showMessage("已取消画框", 2000)
            return True
        scene = self.canvas.scene()
        focus = scene.focusItem() if scene is not None else None
        if focus is not None and hasattr(focus, "textInteractionFlags"):
            flags = focus.textInteractionFlags()
            if flags != Qt.TextInteractionFlag.NoTextInteraction:
                focus.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
                focus.clearFocus()
                self._confirm_live_output()
                return True
        w = QApplication.focusWidget()
        if isinstance(w, (QLineEdit, QTextEdit, QAbstractSpinBox)):
            self.canvas.setFocus(Qt.FocusReason.OtherFocusReason)
            return True
        if self._presenting and self._hold_editor_canvas:
            self._enter_present_preview()
            self.statusBar().showMessage("已回到放映预览", 2000)
            return True
        return False

    def _push_history(self, *, full: bool = False):
        if self._restoring:
            return
        try:
            self.canvas.commit_geometry()
        except Exception:
            pass
        self._undo_stack.append(self._capture_history(full=full))
        if len(self._undo_stack) > self._history_limit:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def _capture_history(self, *, full: bool = False) -> tuple:
        idx = int(self._slide_index)
        if full:
            return ("doc", self.doc.to_dict(), idx)
        slide = self._current_slide()
        if slide is None:
            return ("doc", self.doc.to_dict(), idx)
        return ("slide", idx, slide.to_dict())

    def _capture_like(self, snap: tuple) -> tuple:
        if snap and snap[0] == "slide":
            idx = int(snap[1])
            idx = max(0, min(idx, len(self.doc.slides) - 1)) if self.doc.slides else 0
            if self.doc.slides:
                return ("slide", idx, self.doc.slides[idx].to_dict())
        return ("doc", self.doc.to_dict(), int(self._slide_index))

    def _restore_snapshot(self, snap: tuple):
        self._restoring = True
        self._hold_live_output = False
        try:
            kind = snap[0] if snap else "doc"
            if kind == "slide":
                _, idx, slide_data = snap
                idx = max(0, min(int(idx), len(self.doc.slides) - 1))
                if self.doc.slides:
                    self.doc.slides[idx] = Slide.from_dict(slide_data)
                self._slide_index = idx
                self.slide_list.refresh(self._slide_index)
                self._show_slide(self._slide_index)
            else:
                data, idx = snap[1], snap[2]
                doc_id = self.doc.id
                self.doc = SermonDocument.from_dict(data)
                self.doc.id = doc_id
                self._slide_index = max(0, min(int(idx), len(self.doc.slides) - 1))
                self.slide_list.set_document(self.doc, self._slide_index)
                self._show_slide(self._slide_index)
                QTimer.singleShot(0, self._refresh_all_thumbnails)
            self._set_dirty(True)
            self._sync_live_preview()
        finally:
            self._restoring = False

    def _text_item_focus(self):
        scene = self.canvas.scene()
        focus = scene.focusItem() if scene is not None else None
        if focus is None or not hasattr(focus, "textInteractionFlags"):
            return None
        if focus.textInteractionFlags() == Qt.TextInteractionFlag.NoTextInteraction:
            return None
        return focus

    def _try_text_undo(self) -> bool:
        focus = self._text_item_focus()
        if focus is None:
            return False
        doc = focus.document() if hasattr(focus, "document") else None
        if doc is not None and doc.isUndoAvailable():
            doc.undo()
            return True
        return False

    def _try_text_redo(self) -> bool:
        focus = self._text_item_focus()
        if focus is None:
            return False
        doc = focus.document() if hasattr(focus, "document") else None
        if doc is not None and doc.isRedoAvailable():
            doc.redo()
            return True
        return False

    def _undo(self):
        if not self._require_present_edit():
            return
        if self._try_text_undo():
            self.statusBar().showMessage("已撤销文字", 1500)
            return
        if not self._undo_stack:
            self.statusBar().showMessage("没有可撤销的操作", 2000)
            return
        focus = self._text_item_focus()
        if focus is not None:
            focus.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
            focus.clearFocus()
        try:
            self.canvas.commit_geometry()
        except Exception:
            pass
        snap = self._undo_stack.pop()
        self._redo_stack.append(self._capture_like(snap))
        self._restore_snapshot(snap)
        self.statusBar().showMessage("已撤销", 2000)

    def _redo(self):
        if not self._require_present_edit():
            return
        if self._try_text_redo():
            self.statusBar().showMessage("已重做文字", 1500)
            return
        if not self._redo_stack:
            self.statusBar().showMessage("没有可重做的操作", 2000)
            return
        focus = self._text_item_focus()
        if focus is not None:
            focus.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
            focus.clearFocus()
        try:
            self.canvas.commit_geometry()
        except Exception:
            pass
        snap = self._redo_stack.pop()
        self._undo_stack.append(self._capture_like(snap))
        self._restore_snapshot(snap)
        self.statusBar().showMessage("已重做", 2000)

    def _on_canvas_edit_started(self, *, checkpoint: bool = True):
        if self._syncing_from_ctrl or self._restoring:
            return
        self._hold_live_output = True
        # 「+ 文本」/拖画文本已在插入前 checkpoint，这里再推会变成连按两下撤销
        if checkpoint:
            self._push_history()
        # 浮动格式工具条：绑定到正在编辑的文字项
        focus = self.canvas.scene().focusItem() if self.canvas.scene() else None
        if focus is None or not hasattr(focus, "textCursor"):
            # 兜底：从选中项里找文字项
            for item in self.canvas.scene().selectedItems() if self.canvas.scene() else []:
                if hasattr(item, "textCursor"):
                    focus = item
                    break
        if focus is not None and hasattr(focus, "textCursor"):
            self.canvas._rich_toolbar_active = True
            self.rich_toolbar.attach(focus)
            self._position_rich_toolbar(focus)

    def _position_rich_toolbar(self, text_item):
        try:
            # 文本项场景坐标 → 画布视口坐标 → 编辑器(window)坐标
            view_pos = self.canvas.mapFromScene(text_item.sceneBoundingRect().topLeft())
            in_window = self.canvas.mapTo(self, view_pos)
            x = max(0, min(int(in_window.x()), self.width() - self.rich_toolbar.width()))
            y = int(in_window.y()) - self.rich_toolbar.height() - 8
            if y < 0:
                y = int(in_window.y()) + 8  # 上方放不下就放下面
            self.rich_toolbar.move(x, max(0, y))
            self.rich_toolbar.raise_()
        except Exception:
            pass

    def _on_rich_format_changed(self):
        # 浮动条改颜色/字体后立刻落盘；缩略图/热更新稍后再做，
        # 避免同步重渲把刚 merge 的字符色冲掉。
        self.canvas.commit_geometry()
        self._set_dirty(True)
        QTimer.singleShot(0, self._refresh_thumbnail)
        QTimer.singleShot(0, self._push_hot_update)

    def _copy_selected(self):
        if self._focus_is_text_field():
            return
        if self._presenting and not self._hold_editor_canvas:
            return
        els = self.canvas.selected_elements()
        if not els:
            return
        self._clip_elements = [e.clone() for e in els]
        self.statusBar().showMessage(f"已复制 {len(els)} 个图层", 2000)

    def _cut_selected(self):
        if self._focus_is_text_field():
            return
        if not self._require_present_edit():
            return
        els = self.canvas.selected_elements()
        if not els:
            return
        self._push_history()
        self._clip_elements = [e.clone() for e in els]
        self._canvas_remove_raw()
        self.statusBar().showMessage(f"已剪切 {len(els)} 个图层", 2000)

    def _paste_clipboard(self):
        if self._focus_is_text_field():
            return
        if not self._require_present_edit():
            return
        if not self._clip_elements:
            return
        slide = self._current_slide()
        if slide is None:
            return
        self._push_history()
        self.canvas.commit_geometry()
        pasted_ids: set[str] = set()
        for src in self._clip_elements:
            el = src.clone()
            el.x = float(src.x) + 24
            el.y = float(src.y) + 24
            el.z = len(slide.elements)
            slide.elements.append(el)
            pasted_ids.add(el.id)
            src.x = el.x
            src.y = el.y
        self.canvas.load_slide(self.doc, slide)
        for item in self.canvas._scene.items():
            eid = getattr(item, "element_id", None)
            item.setSelected(eid in pasted_ids)
        self._set_dirty(True)
        self._refresh_thumbnail()
        self._push_hot_update()
        self.statusBar().showMessage(f"已粘贴 {len(pasted_ids)} 个图层", 2000)

    def _slide_list_has_focus(self) -> bool:
        w = QApplication.focusWidget()
        if w is None:
            return False
        return w is self.slide_list or self.slide_list.isAncestorOf(w)

    def _delete_selected(self):
        if self._focus_is_text_field():
            return
        if not self._require_present_edit():
            return
        if self._slide_list_has_focus():
            self._delete_slide()
            return
        if not self.canvas.selected_elements():
            return
        self._push_history()
        self._canvas_remove_raw()

    def _select_all(self):
        if self._focus_is_text_field():
            w = QApplication.focusWidget()
            if isinstance(w, (QLineEdit, QTextEdit)):
                w.selectAll()
                return
            scene = self.canvas.scene()
            focus = scene.focusItem() if scene is not None else None
            if focus is not None and hasattr(focus, "textCursor"):
                from PyQt6.QtGui import QTextCursor

                cursor = focus.textCursor()
                cursor.select(QTextCursor.SelectionType.Document)
                focus.setTextCursor(cursor)
            return
        if self._slide_list_has_focus():
            self.slide_list.select_all_slides()
            n = len(self.slide_list.selected_indexes())
            if n:
                self.statusBar().showMessage(f"已全选 {n} 页幻灯片", 2000)
            return
        self.canvas.select_all()
        els = self.canvas.selected_elements()
        if els:
            self.statusBar().showMessage(f"已全选 {len(els)} 个图层", 2000)

    def _select_all_slides(self):
        self.slide_list.select_all_slides()
        n = len(self.slide_list.selected_indexes())
        if n:
            self.statusBar().showMessage(f"已全选 {n} 页幻灯片", 2000)

    def _set_present_shortcuts_enabled(self, enabled: bool):
        for sc in getattr(self, "_present_shortcuts", []):
            sc.setEnabled(enabled)

    def _main_window(self):
        host = getattr(self, "_host_window", None)
        if host is not None and hasattr(host, "start_sermon_presentation"):
            return host
        w = self.parent()
        while w is not None:
            if hasattr(w, "start_sermon_presentation"):
                return w
            w = w.parent()
        return None

    def start_presentation(self):
        main = self._main_window()
        if main is None:
            QMessageBox.warning(self, "放映", "无法连接到主窗口。")
            return
        self.canvas.commit_geometry()
        # 确保资源目录存在
        self.store.sermon_dir(self.doc.id).mkdir(parents=True, exist_ok=True)
        ok = main.start_sermon_presentation(
            self.doc,
            self._slide_index,
            self.store.sermon_dir(self.doc.id),
        )
        if not ok:
            QMessageBox.information(self, "放映", "无法打开扩展显示，请检查屏幕设置。")
            return
        self._presenting = True
        self._hold_editor_canvas = False
        # 放映期间继续补齐缩略图（原来直接 stop 导致后面的页永远占位）
        QTimer.singleShot(0, self._refresh_all_thumbnails)
        self._set_present_shortcuts_enabled(True)
        self.play_btn.setEnabled(False)
        self.edit_btn.setEnabled(True)
        self._update_present_edit_btn()
        self.stop_btn.setEnabled(True)
        self._enter_present_preview()
        self.fit_to_parent()
        self.show()
        self.raise_()
        main2 = self._main_window()
        if main2 is not None and hasattr(main2, "_update_session_chrome"):
            main2._update_session_chrome()

    def _switch_to_scripture(self):
        main = self._main_window()
        if main is not None:
            main.show_scripture_channel()
            self.statusBar().showMessage("已切到经文（讲篇进度保留）", 4000)

    def pause_for_scripture(self):
        """切到经文频道：保留放映态，关掉本页快捷键，避免主屏卡住抢键。"""
        if not self._presenting:
            return
        self._set_present_shortcuts_enabled(False)
        try:
            self.present_stage.abort_playback()
        except Exception:
            logger.warning("pause_for_scripture: abort_playback 失败", exc_info=True)

    def resume_from_scripture(self):
        """从经文切回讲篇：恢复预览与快捷键。"""
        if not self._presenting:
            return
        self._set_present_shortcuts_enabled(True)
        self.play_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.edit_btn.setEnabled(True)
        self._update_present_edit_btn()
        try:
            self.present_stage.flush_pending_hot()
        except Exception:
            logger.warning("resume_from_scripture: flush_pending_hot 失败", exc_info=True)
        if self._hold_editor_canvas:
            self._open_editor_canvas()
        else:
            self._enter_present_preview()
        self.fit_to_parent()
        self.show()
        self.raise_()
        # 避免被底栏/其它层挡住，主屏看起来「卡住」
        self.raise_()
        self.activateWindow()

    def stop_presentation(self):
        main = self._main_window()
        if main is not None:
            main.stop_sermon_presentation()
        else:
            self.on_presentation_stopped()

    def on_presentation_stopped(self, *, reshow: bool = True):
        self._presenting = False
        self._hold_editor_canvas = False
        self._set_present_shortcuts_enabled(False)
        self.play_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.anim_panel.set_play_cursor(-1)
        self._exit_present_preview()
        self._update_present_edit_btn()
        self.statusBar().showMessage("放映已结束", 3000)
        if self.doc.slides:
            self._show_slide(self._slide_index)
        # 放映期间缩略图队列被停掉，退出后补齐未渲染的页
        QTimer.singleShot(0, self._refresh_all_thumbnails)
        if getattr(self, "_suppress_reshow", False):
            return
        if not reshow:
            return
        self.fit_to_parent()
        self.show()
        self.raise_()
        host = self._main_window()
        btn = getattr(host, "sermon_button", None) if host is not None else None
        if btn is not None:
            btn.blockSignals(True)
            btn.setChecked(True)
            btn.blockSignals(False)

    def _want_editor_canvas(self) -> bool:
        if self.canvas.is_drawing() or self.canvas.is_format_painting():
            return True
        if self._hold_editor_canvas:
            return True
        return self._focus_is_text_field()

    def _apply_stage_layout(self, mode: str):
        """edit=只画布；present=只放映预览；split=画布+观众画面并排。"""
        split = self.canvas_split

        def _set(left: int, right: int):
            total = max(240, split.width())
            if right <= 0:
                split.setSizes([total, 0])
            elif left <= 0:
                split.setSizes([0, total])
            else:
                split.setSizes(
                    [max(120, int(total * left)), max(80, int(total * right))]
                )

        if mode == "split":
            self.canvas.show()
            self.present_stage.show()
            _set(0.58, 0.42)
            QTimer.singleShot(0, lambda: _set(0.58, 0.42))
            return
        if mode == "present":
            self.present_stage.show()
            self.canvas.hide()
            _set(0, 1)
            QTimer.singleShot(0, lambda: _set(0, 1))
            return
        self.canvas.show()
        self.present_stage.hide()
        _set(1, 0)
        QTimer.singleShot(0, lambda: _set(1, 0))

    def _toggle_preview(self, checked: bool = False):
        """编辑态并排预览开关：左画布编辑、右观众效果同步。"""
        if self._presenting:
            # 放映态沿用原有逻辑，这里只同步按钮状态
            self.btn_preview.blockSignals(True)
            self.btn_preview.setChecked(True)
            self.btn_preview.blockSignals(False)
            return
        self._preview_enabled = bool(checked)
        if self._preview_enabled:
            self._apply_stage_layout("split")
            self.canvas_caption.setText("编辑画布 · 右侧同步显示观众效果")
            self._refresh_present_preview()
        else:
            self._apply_stage_layout("edit")
            self._refresh_canvas_caption()

    def _open_editor_canvas(self, caption: str | None = None):
        """放映中也切到可编辑画布，并保留右侧观众预览。"""
        self._hold_editor_canvas = True
        if self._presenting and not self._syncing_from_ctrl:
            main = self._main_window()
            idx = int(self._slide_index)
            if main is not None and main.sermon_controller.active:
                idx = int(main.sermon_controller.index)
            if 0 <= idx < len(self.doc.slides):
                same = (
                    self.canvas.isVisible()
                    and self.canvas.current_slide() is self.doc.slides[idx]
                )
                if not same:
                    self._syncing_from_ctrl = True
                    try:
                        self._show_slide(idx, sync_output=False)
                        self.slide_list.list.blockSignals(True)
                        self.slide_list.set_current(idx)
                        self.slide_list.list.blockSignals(False)
                    finally:
                        self._syncing_from_ctrl = False
        if self._presenting:
            self._apply_stage_layout("split")
            self.canvas_caption.setText(caption or "放映中编辑 · 左侧改、右侧跟观众")
        else:
            self._apply_stage_layout("edit")
        self._update_present_edit_btn()
        self.canvas.setFocus(Qt.FocusReason.OtherFocusReason)

    def _update_present_edit_btn(self):
        btn = getattr(self, "edit_btn", None)
        if btn is None:
            return
        if not self._presenting:
            btn.setEnabled(False)
            btn.setText("编辑")
            self._sync_present_mutation_ui(True)
            return
        btn.setEnabled(True)
        if self._hold_editor_canvas:
            btn.setText("预览")
            btn.setToolTip("回到与观众同画的放映预览")
        else:
            btn.setText("编辑")
            btn.setToolTip("放映中打开画布：对齐、格式刷、改字")
        self._sync_present_mutation_ui(self._hold_editor_canvas)

    def _sync_present_mutation_ui(self, enabled: bool):
        """放映预览态关掉插入/侧栏/比例，避免未点「编辑」就改数据。"""
        can = bool(enabled)
        for w in (
            getattr(self, "btn_text", None),
            getattr(self, "btn_image", None),
            getattr(self, "btn_shape", None),
            getattr(self, "btn_format", None),
            getattr(self, "aspect_combo", None),
            getattr(self, "side_tabs", None),
        ):
            if w is not None:
                w.setEnabled(can)
        sl = getattr(self, "slide_list", None)
        if sl is not None:
            for name in ("add_btn", "dup_btn", "del_btn"):
                b = getattr(sl, name, None)
                if b is not None:
                    b.setEnabled(can)

    def _toggle_present_edit(self):
        if not self._presenting:
            return
        if self._hold_editor_canvas:
            if self.canvas.is_drawing():
                self.canvas.cancel_draw()
            if self.canvas.is_format_painting():
                self._end_format_paint(None)
            self._confirm_live_output()
            self._enter_present_preview()
            self.statusBar().showMessage("已回到放映预览", 2000)
            return
        self._open_editor_canvas("放映中编辑 · 点选元素后可对齐、格式刷或改属性")
        props_idx = self.side_tabs.indexOf(self.props)
        if props_idx >= 0:
            self.side_tabs.setCurrentIndex(props_idx)
        self.statusBar().showMessage("已打开画布，点选后可对齐 / 格式刷", 4000)

    def _enter_present_preview(self):
        """放映中：中间区换成与副屏同画的只读舞台。"""
        self._hold_editor_canvas = False
        root = self.store.sermon_dir(self.doc.id)
        self.present_stage.set_assets_root(root)
        self._apply_stage_layout("present")
        self.canvas_caption.setText(
            "放映预览 · 与观众同画（空格步进；点「编辑」可改对齐/格式）"
        )
        self._update_present_edit_btn()
        main = self._main_window()
        if main is not None and main.sermon_controller.active:
            ctrl = main.sermon_controller
            self.mirror_present_slide(
                ctrl.doc,
                ctrl.index,
                ctrl.assets_root,
                prepare_anims=True,
                anim_cursor=ctrl.anim_cursor,
            )
        else:
            self.mirror_present_slide(
                self.doc,
                self._slide_index,
                root,
                prepare_anims=True,
                anim_cursor=0,
            )

    def _exit_present_preview(self):
        self.present_stage.stop_animations(apply_end=False)
        self.present_stage.clear_stage()
        self._apply_stage_layout("edit")
        self._refresh_canvas_caption()

    def _on_present_stage_step(self, delta: int):
        if not self._presenting:
            return
        if delta < 0:
            self._present_prev()
        else:
            self._present_next()

    def mirror_present_slide(
        self,
        doc,
        index: int,
        assets_root=None,
        *,
        prepare_anims: bool = True,
        anim_cursor: int = 0,
        pending_reveal: bool = False,
    ):
        """跟副屏同步一页（不含换页过渡，入场跟控制器）。"""
        if doc is None or not doc.slides:
            return
        if index < 0 or index >= len(doc.slides):
            return
        if not self._presenting:
            return
        if not self._hold_editor_canvas:
            self.canvas_caption.setText(
                "放映预览 · 与观众同画（空格步进；点「编辑」可改对齐/格式）"
            )
        root = Path(assets_root) if assets_root else self.store.sermon_dir(doc.id)
        self.present_stage.set_assets_root(root)
        slide = doc.slides[index]
        if pending_reveal:
            self.present_stage.show_slide(doc, slide, prepare_anims=False)
            self.present_stage.reveal_all()
        else:
            self.present_stage.hot_refresh(doc, slide, anim_cursor=int(anim_cursor))
        # 编辑画布打开时只刷右侧观众预览，别把左侧正在编的页拽走
        if not self._hold_editor_canvas:
            self._slide_index = index
            self.slide_list.list.blockSignals(True)
            self.slide_list.set_current(index)
            self.slide_list.list.blockSignals(False)
            self.anim_panel.set_slide(slide)
        self._update_present_status(doc, index, anim_cursor)

    def mirror_present_steps(self, steps, anim_cursor: int | None = None):
        """主屏预览跟步进：先更新进度文字，动画延后一帧，避免和副屏抢线程。"""
        if not self._presenting:
            return
        batch = list(steps or [])
        main = self._main_window()
        cur = int(anim_cursor if anim_cursor is not None else 0)
        if main is not None and main.sermon_controller.active:
            ctrl = main.sermon_controller
            cur = int(anim_cursor if anim_cursor is not None else ctrl.anim_cursor)
            self.anim_panel.set_play_cursor(cur)
            if ctrl.doc is not None:
                self._update_present_status(ctrl.doc, ctrl.index, cur)
        if batch:
            QTimer.singleShot(0, lambda b=list(batch): self._play_preview_steps(b))

    def _play_preview_steps(self, batch: list):
        if not self._presenting or not self.present_stage.isVisible():
            return
        self.present_stage.play_steps(batch)

    def _on_present_stage_edit(self):
        if not self._presenting:
            return
        if self._hold_editor_canvas:
            return
        self.statusBar().showMessage("放映中请先点工具栏「编辑」再改内容", 3500)

    def _require_present_edit(self, tip: str | None = None) -> bool:
        """放映中必须先点「编辑」才能改画布。"""
        if not self._presenting:
            return True
        if self._hold_editor_canvas:
            return True
        self.statusBar().showMessage(
            tip or "放映中请先点「编辑」再操作", 4000
        )
        return False

    def mirror_present_reveal(self):
        if self._presenting:
            self.present_stage.reveal_all()

    def _update_present_status(self, doc, index: int, anim_cursor: int):
        if doc is None or not doc.slides:
            return
        if index < 0 or index >= len(doc.slides):
            return
        self.anim_panel.set_play_cursor(max(0, int(anim_cursor)))

    def _present_next(self):
        if not self._presenting:
            return
        if self._focus_is_text_field():
            return
        main = self._main_window()
        if main is None:
            return
        if getattr(main, "_projection_channel", "sermon") != "sermon":
            if hasattr(main, "show_sermon_channel"):
                main.show_sermon_channel()
            if getattr(main, "_projection_channel", "sermon") != "sermon":
                return
        main.sermon_controller.advance()
        self.sync_from_controller()

    def _present_prev(self):
        if not self._presenting:
            return
        if self._focus_is_text_field():
            return
        main = self._main_window()
        if main is None:
            return
        if getattr(main, "_projection_channel", "sermon") != "sermon":
            if hasattr(main, "show_sermon_channel"):
                main.show_sermon_channel()
            if getattr(main, "_projection_channel", "sermon") != "sermon":
                return
        main.sermon_controller.prev()
        self.sync_from_controller()

    def sync_from_controller(self, *, rebuild_canvas: bool = False):
        """放映同步：侧栏跟页；中间预览舞台由 mirror_* 驱动。"""
        main = self._main_window()
        if main is None or not main.sermon_controller.active:
            return
        ctrl = main.sermon_controller
        idx = ctrl.index
        page_changed = idx != self._slide_index
        if page_changed:
            self._syncing_from_ctrl = True
            try:
                self.slide_list.list.blockSignals(True)
                self._slide_index = max(0, min(idx, len(self.doc.slides) - 1))
                self.slide_list.set_current(self._slide_index)
                if self.isVisible() and 0 <= self._slide_index < len(self.doc.slides):
                    slide = self.doc.slides[self._slide_index]
                    self.anim_panel.set_slide(slide)
                    self.transition_panel.set_slide(slide)
                    self.bg_panel.set_slide(slide)
                    if rebuild_canvas or not self._presenting or self._want_editor_canvas():
                        self._show_slide(self._slide_index)
            finally:
                self.slide_list.list.blockSignals(False)
                self._syncing_from_ctrl = False
        if self.isVisible():
            self.anim_panel.set_play_cursor(int(ctrl.anim_cursor))
        if self._presenting and ctrl.doc is not None:
            if self._hold_editor_canvas:
                if not self.canvas.isVisible():
                    self._open_editor_canvas()
                # 编辑中也要刷新右侧观众预览，否则左右页不一致
                self._refresh_present_preview(index=idx, anim_cursor=int(ctrl.anim_cursor))
                return
            if self.canvas.isVisible():
                self._enter_present_preview()

    def _on_transition_changed(self):
        if not self._require_present_edit():
            return
        self._set_dirty(True)

    def wheelEvent(self, event):
        if (
            self._focus_is_text_field()
            or self.canvas.is_drawing()
            or self.canvas.is_format_painting()
        ):
            super().wheelEvent(event)
            return
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if delta == 0:
            event.accept()
            return
        from PyQt6.QtCore import QDateTime

        now = QDateTime.currentMSecsSinceEpoch()
        if now - self._wheel_guard_ms < 180:
            event.accept()
            return
        self._wheel_guard_ms = now
        self._wheel_change_slide(delta)
        event.accept()

    def _wheel_change_slide(self, delta: int):
        # 画框/改字时不翻页，避免误触
        if (
            self._focus_is_text_field()
            or self.canvas.is_drawing()
            or self.canvas.is_format_painting()
        ):
            return
        if self._presenting:
            if delta < 0:
                self._present_next()
            else:
                self._present_prev()
            return
        if not self.doc.slides:
            return
        nxt = self._slide_index + (1 if delta < 0 else -1)
        if nxt < 0 or nxt >= len(self.doc.slides):
            return
        self._show_slide(nxt)
        self.slide_list.list.blockSignals(True)
        self.slide_list.set_current(nxt)
        self.slide_list.list.blockSignals(False)

    def _defer_live_output(self) -> bool:
        return bool(
            self._hold_live_output
            or self.canvas.is_drawing()
            or self._focus_is_text_field()
        )

    def _confirm_live_output(self):
        self._hold_live_output = False
        try:
            self.canvas.commit_geometry()
        except Exception:
            pass
        if self._presenting:
            self._sync_live_preview()

    def _on_canvas_edit_finished(self):
        if self._syncing_from_ctrl or self._restoring:
            return
        if getattr(self.rich_toolbar, "dialog_open", False):
            return  # 弹颜色对话框导致的失焦，不收起工具条
        self.canvas._rich_toolbar_active = False
        self.rich_toolbar.detach()
        self._confirm_live_output()

    def _refresh_present_preview(
        self, *, index: int | None = None, anim_cursor: int | None = None
    ):
        """立刻刷新主屏右侧观众预览（不改编辑画布）。"""
        if not self.present_stage.isVisible():
            return
        if not self._presenting and not self._preview_enabled:
            return
        if not self.doc.slides:
            return
        idx = int(self._slide_index if index is None else index)
        idx = max(0, min(idx, len(self.doc.slides) - 1))
        cursor = 0 if anim_cursor is None else int(anim_cursor)
        if anim_cursor is None:
            main = self._main_window()
            if main is not None and main.sermon_controller.active:
                cursor = int(main.sermon_controller.anim_cursor)
        root = self.store.sermon_dir(self.doc.id)
        self.present_stage.set_assets_root(root)
        if not self._presenting:
            # 编辑态并排预览：静态整页刷新，不走 hot_refresh 的延迟合并
            # （快速翻页时合并会丢请求，导致预览停在旧页、和画布不同步）
            self.present_stage.abort_playback()
            self.present_stage.show_slide(
                self.doc, self.doc.slides[idx], prepare_anims=False
            )
        else:
            self.present_stage.hot_refresh(
                self.doc, self.doc.slides[idx], anim_cursor=cursor
            )

    def _push_hot_update(self):
        if self._syncing_from_ctrl:
            return
        if self._defer_live_output():
            return
        if self._presenting:
            main = self._main_window()
            if main is None:
                return
            self.canvas.commit_geometry()
            main.sermon_presentation_hot_update(
                self.doc,
                self._slide_index,
                self.store.sermon_dir(self.doc.id),
            )
        # 编辑态开了并排预览时，也把右侧预览同步刷新
        self._refresh_present_preview()

    # —— 文档生命周期 ——

    def _load_document(
        self,
        doc: SermonDocument,
        mark_clean: bool = False,
        package_path: Path | str | None = None,
    ):
        old_path = self._package_path
        old_doc_id = self.doc.id if hasattr(self, "doc") else None
        if old_doc_id and old_path is None:
            # 旧文档从未存过包：其工作副本列入待清理集合
            self._unsaved_workdirs.add(old_doc_id)
        self.doc = doc
        # 加载文档时刷新字体缓存：避免 app 启动早期字体未就绪时缓存了残缺列表，
        # 导致 PPT 字体名（如阿里巴巴普惠体）一直识别不出来、回退微软雅黑
        clear_font_cache()
        clear_font_list_cache()
        self._slide_index = 0
        self._undo_stack.clear()
        self._redo_stack.clear()
        if package_path is not None:
            self._package_path = Path(package_path)
            self._unsaved_workdirs.discard(doc.id)
        else:
            self._package_path = None
            self._unsaved_workdirs.add(doc.id)
        self._saved_once = bool(self._package_path and self._package_path.is_file())
        # PPT 元数据常写成 Presentation，改用文件名
        from core.sermon.model import normalize_sermon_title

        fallback = (
            self._package_path.stem
            if self._package_path is not None
            else (doc.title or "未命名讲篇")
        )
        fixed = normalize_sermon_title(doc.title, fallback)
        if fixed != doc.title:
            doc.title = fixed
        if hasattr(self.store, "cleanup_temps"):
            self.store.cleanup_temps(keep_id=doc.id)
        self.store.sermon_dir(doc.id).mkdir(parents=True, exist_ok=True)
        self.canvas.set_assets_root(self.store.sermon_dir(doc.id))
        idx = self.aspect_combo.findData(doc.aspect)
        self.aspect_combo.blockSignals(True)
        if idx >= 0:
            self.aspect_combo.setCurrentIndex(idx)
        self.aspect_combo.blockSignals(False)
        self.slide_list.set_document(doc, 0)
        self._show_slide(0)
        self._set_dirty(False if mark_clean else self._dirty)
        if mark_clean:
            self._set_dirty(False)
        self._update_title()
        # 导入/打开后稍晚刷缩略图，避免场景未布局时全是灰块
        QTimer.singleShot(80, self._refresh_all_thumbnails)
        QTimer.singleShot(280, self._refresh_all_thumbnails)

    def save_as_template(self):
        self.canvas.commit_geometry()
        title, ok = QInputDialog.getText(
            self, "另存为模板", "模板名称：", text=self.doc.title or "未命名模板"
        )
        if not ok:
            return
        pix = self.canvas.render_thumbnail(320)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        pix.toImage().save(buf, "PNG")
        thumb_bytes = bytes(buf.data())
        try:
            tpl_id = self.template_store.save_from_document(
                self.doc,
                title=title.strip() or "未命名模板",
                source_assets=self.store.sermon_dir(self.doc.id),
                thumb_png=thumb_bytes,
            )
        except OSError as exc:
            QMessageBox.warning(self, "保存模板失败", str(exc))
            return
        self.statusBar().showMessage(f"已保存模板：{tpl_id}", 4000)

    def new_from_template(self):
        if not self._confirm_discard():
            return
        items = self.template_store.list_templates()
        if not items:
            QMessageBox.information(self, "模板", "还没有模板，请先「另存为模板」。")
            return
        labels = [f"{it['title']}  ({it['id']})" for it in items]
        label, ok = QInputDialog.getItem(self, "从模板新建", "选择模板：", labels, 0, False)
        if not ok or not label:
            return
        tpl = items[labels.index(label)]
        doc = self.template_store.instantiate(tpl["id"])
        self.store.save(doc)
        self.template_store.copy_assets_to(tpl["id"], self.store.assets_dir(doc.id))
        self._load_document(doc, mark_clean=True, package_path=None)
        self.statusBar().showMessage("已从模板新建讲篇（请保存为 .sermon）", 3000)

    def manage_templates(self):
        items = self.template_store.list_templates()
        if not items:
            QMessageBox.information(self, "模板", "暂无模板。")
            return
        labels = [f"{it['title']}  ({it['id']})" for it in items]
        label, ok = QInputDialog.getItem(
            self, "管理模板", "选择要删除的模板：", labels, 0, False
        )
        if not ok or not label:
            return
        tpl = items[labels.index(label)]
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("删除模板")
        box.setText(f"确定删除模板「{tpl['title']}」？")
        yes_btn = box.addButton("是", QMessageBox.ButtonRole.YesRole)
        box.addButton("否", QMessageBox.ButtonRole.NoRole)
        box.exec()
        if box.clickedButton() is not yes_btn:
            return
        self.template_store.delete(tpl["id"])
        self.statusBar().showMessage("模板已删除", 3000)

    def import_pptx(self):
        if self._presenting:
            QMessageBox.information(self, "导入 PPTX", "放映中请先结束放映，再导入。")
            return
        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "导入 PPTX", "", PPTX_FILTER
        )
        if not path:
            return
        try:
            from core.sermon.pptx_io import import_pptx
        except Exception as exc:
            QMessageBox.warning(self, "导入失败", str(exc))
            return
        try:
            doc = import_pptx(path, self.store)
        except Exception as exc:
            QMessageBox.warning(self, "导入失败", str(exc))
            return
        self._load_document(doc, mark_clean=True, package_path=None)
        from core.sermon.import_report import import_dialog_body

        body = import_dialog_body(doc)
        if body:
            QMessageBox.information(self, "导入说明", body)
        skipped = int(getattr(doc, "import_skip_count", 0) or 0)
        extra = f"，{skipped} 处对象已跳过" if skipped else ""
        self.statusBar().showMessage(
            f"已导入 {len(doc.slides)} 页{extra}（请保存为 .sermon）", 5000
        )

    def export_pptx(self):
        self.canvas.commit_geometry()
        path, _ = QFileDialog.getSaveFileName(
            self,
            "导出 PPTX",
            f"{self.doc.title or '讲篇'}.pptx",
            PPTX_FILTER,
        )
        if not path:
            return
        try:
            from core.sermon.pptx_io import export_pptx

            dest = export_pptx(self.doc, path, self.store)
        except Exception as exc:
            QMessageBox.warning(self, "导出失败", str(exc))
            return
        self.statusBar().showMessage(f"已导出：{dest}", 4000)

    def new_document(self):
        if self._presenting:
            QMessageBox.information(self, "新建讲篇", "放映中请先结束放映，再建新讲篇。")
            return
        if not self._confirm_discard():
            return
        title, ok = QInputDialog.getText(self, "新建讲篇", "标题：", text="未命名讲篇")
        if not ok:
            return
        doc = new_document(title=title.strip() or "未命名讲篇")
        # 仅建工作目录；真正落盘等用户「保存」选路径
        self.store.save(doc)
        self._load_document(doc, mark_clean=True, package_path=None)
        self.statusBar().showMessage("已新建讲篇（尚未保存为 .sermon）", 3000)

    def open_document(self):
        if self._presenting:
            QMessageBox.information(self, "打开讲篇", "放映中请先结束放映，再打开其他讲篇。")
            return
        if not self._confirm_discard():
            return
        start_dir = str(
            self._package_path.parent
            if self._package_path is not None
            else self.store.default_save_dir()
        )
        path, _ = QFileDialog.getOpenFileName(
            self,
            "打开讲篇",
            start_dir,
            f"{PACKAGE_FILTER};;{LEGACY_FILTER};;所有文件 (*.*)",
        )
        if not path:
            return
        try:
            opened = Path(path)
            if opened.suffix.lower() == PACKAGE_EXT:
                doc = self.store.load_package(opened)
                self._load_document(doc, mark_clean=True, package_path=opened)
            else:
                doc = self.store.load_path(opened)
                self.store.save(doc)
                self._load_document(doc, mark_clean=True, package_path=None)
            self.statusBar().showMessage(f"已打开：{opened.name}", 4000)
        except Exception as exc:
            QMessageBox.warning(self, "打开失败", str(exc))

    def save(self) -> bool:
        self.canvas.commit_geometry()
        if self._package_path is None:
            return self.save_as()
        return self._write_package(self._package_path)

    def save_as(self) -> bool:
        self.canvas.commit_geometry()
        default_name = suggest_package_name(self.doc.title) + PACKAGE_EXT
        start_dir = (
            self._package_path.parent
            if self._package_path is not None
            else self.store.default_save_dir()
        )
        path, _ = QFileDialog.getSaveFileName(
            self,
            "保存讲篇",
            str(start_dir / default_name),
            PACKAGE_FILTER,
        )
        if not path:
            return False
        dest = Path(path)
        if dest.suffix.lower() != PACKAGE_EXT:
            dest = dest.with_suffix(PACKAGE_EXT)
        # 用文件名作为讲篇标题（对话框里可改名）
        stem = dest.stem.strip()
        if stem:
            self.doc.title = stem
            self._update_title()
        # 另存到新路径：换新 id，避免两个 .sermon 共用一个工作目录
        same_file = (
            self._package_path is not None
            and dest.resolve() == self._package_path.resolve()
        )
        if same_file:
            return self._write_package(dest)
        old_id = self.doc.id
        old_dir = self.store.sermon_dir(old_id)
        self.doc.id = new_id("sermon_")
        new_dir = self.store.sermon_dir(self.doc.id)
        try:
            if old_dir.is_dir() and old_dir.resolve() != new_dir.resolve():
                if new_dir.exists():
                    shutil.rmtree(new_dir)
                shutil.copytree(old_dir, new_dir)
            if not self._write_package(dest):
                self.doc.id = old_id
                return False
            # 另存后旧 id 工作副本成为孤儿，列入待清理集合
            self._unsaved_workdirs.add(old_id)
            self._unsaved_workdirs.discard(self.doc.id)
            return True
        except Exception:
            self.doc.id = old_id
            raise

    def _write_package(self, package_path: Path) -> bool:
        try:
            saved = self.store.save_package(self.doc, package_path)
        except OSError as exc:
            QMessageBox.critical(self, "保存失败", str(exc))
            return False
        except Exception as exc:
            QMessageBox.critical(self, "保存失败", str(exc))
            return False
        self._package_path = saved
        self._saved_once = True
        self._unsaved_workdirs.discard(self.doc.id)
        self._set_dirty(False)
        self.statusBar().showMessage(f"已保存：{saved}", 5000)
        return True

    def _rename(self):
        title, ok = QInputDialog.getText(self, "重命名", "标题：", text=self.doc.title)
        if not ok:
            return
        new_title = title.strip() or self.doc.title
        if new_title == self.doc.title:
            return
        self.doc.title = new_title
        self._set_dirty(True)
        self._update_title()
        # 若已绑定 .sermon，提示可用「另存为」改文件名
        if self._package_path is not None:
            self.statusBar().showMessage(
                "标题已改；若要改文件名请用「另存为…」", 4000
            )

    def _confirm_discard(self) -> bool:
        if not self._dirty:
            # 无未保存改动：历史遗留的无包工作副本也一并清理（内容等同初始态，删除无损）
            self._drop_unsaved_workdirs()
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("未保存的更改")
        box.setText("是否保存当前讲篇？")
        save_btn = box.addButton("保存", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("不保存", QMessageBox.ButtonRole.DestructiveRole)
        cancel_btn = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is cancel_btn:
            return False
        if clicked is save_btn:
            return self.save()
        # 不保存：丢弃改动，同时清掉无包绑定的工作副本，避免 sermons/ 堆积
        self._drop_unsaved_workdirs()
        return True

    def _drop_unsaved_workdirs(self):
        """删除未保存过 .sermon 包的工作副本目录（新建/导入后选「不保存」的残留）。"""
        for sid in list(self._unsaved_workdirs):
            try:
                self.store.delete(sid)
            except Exception:
                pass
        self._unsaved_workdirs.clear()

    def stash_and_hide(self) -> bool:
        """叠层收起：保留未保存更改；若在放映则继续投屏，不结束会话。"""
        try:
            self.canvas.commit_geometry()
        except Exception:
            pass
        if self._presenting:
            self._push_hot_update()
            # 叠层收起后由主窗口快捷键接管翻页
            self._set_present_shortcuts_enabled(False)
            main = self._main_window()
            if main is not None and hasattr(main, "_update_session_chrome"):
                main._update_session_chrome()
        self.hide()
        self.closed.emit()
        return True

    def request_close(self) -> bool:
        """关闭叠层回到经文（暂存，不问保存）。"""
        return self.stash_and_hide()

    def confirm_close_app(self) -> bool:
        """彻底退出程序时才询问未保存更改。"""
        if self._presenting:
            self._suppress_reshow = True
            try:
                self.stop_presentation()
            finally:
                self._suppress_reshow = False
        return self._confirm_discard()

    def closeEvent(self, event):
        if self.request_close():
            event.accept()
        else:
            event.ignore()

    def _set_dirty(self, dirty: bool):
        self._dirty = dirty
        self._update_title()
        self._refresh_canvas_caption()

    def _refresh_canvas_caption(self):
        """画布状态条：页码 + 未保存；放映态保留专用文案。"""
        if getattr(self, "canvas_caption", None) is None:
            return
        if self._presenting and not self._hold_editor_canvas:
            return
        if self._presenting and self._hold_editor_canvas:
            n = len(self.doc.slides)
            i = self._slide_index + 1 if n else 0
            dirty = " · 未保存" if self._dirty else ""
            self.canvas_caption.setText(
                f"放映中编辑 · 第 {i} / {n} 页{dirty} · 左侧改、右侧跟观众"
            )
            return
        n = len(self.doc.slides)
        i = self._slide_index + 1 if n else 0
        dirty = " · 未保存" if self._dirty else ""
        self.canvas_caption.setText(f"第 {i} / {n} 页{dirty}")

    def _update_title(self):
        mark = " *" if self._dirty else ""
        self.title_label.setText(f"  {self.doc.title}{mark}  ")
        if self._package_path is not None:
            self.setWindowTitle(f"{self.doc.title}{mark} — {self._package_path.name}")
        else:
            self.setWindowTitle(f"{self.doc.title}{mark}")

    # —— 幻灯片 ——

    def _current_slide(self):
        if not self.doc.slides:
            return None
        self._slide_index = max(0, min(self._slide_index, len(self.doc.slides) - 1))
        return self.doc.slides[self._slide_index]

    def _show_slide(self, index: int, *, sync_output: bool = True):
        if not self.doc.slides:
            return
        loaded = self.canvas.current_slide()
        cur = self.doc.slides[max(0, min(self._slide_index, len(self.doc.slides) - 1))]
        if loaded is cur:
            self.canvas.commit_geometry()
        self._slide_index = max(0, min(index, len(self.doc.slides) - 1))
        slide = self.doc.slides[self._slide_index]
        self.canvas.load_slide(self.doc, slide)
        self.bg_panel.set_slide(slide)
        self.props.set_selection([])
        self.anim_panel.set_slide(slide)
        self.anim_panel.set_selected_element(None)
        self.transition_panel.set_slide(slide)
        self._refresh_canvas_caption()
        QTimer.singleShot(0, self._refresh_thumbnail)
        if self._presenting:
            self._hold_live_output = False
        if self._presenting or self._preview_enabled:
            self._refresh_present_preview()
        if sync_output and self._presenting and not self._syncing_from_ctrl:
            main = self._main_window()
            if main is not None:
                main.sermon_presentation_go_to(self._slide_index)

    def _on_slide_selected(self, index: int):
        keep_list = self._slide_list_has_focus()
        if index != self._slide_index:
            self._show_slide(index)
        if keep_list:
            self.slide_list.list.setFocus(Qt.FocusReason.OtherFocusReason)

    def _add_slide(self):
        if not self._require_present_edit():
            return
        self._push_history(full=True)
        self.canvas.commit_geometry()
        cur = self._current_slide()
        bg = cur.background if cur is not None else None
        self.doc.slides.append(new_slide(background=bg))
        self._slide_index = len(self.doc.slides) - 1
        self.slide_list.refresh(self._slide_index)
        self._show_slide(self._slide_index)
        self._set_dirty(True)
        if self._presenting:
            self.statusBar().showMessage("已添加一页", 2000)

    def _delete_slide(self):
        if not self._require_present_edit():
            return
        idxs = self.slide_list.selected_indexes()
        if not idxs:
            idxs = [self._slide_index]
        if len(self.doc.slides) - len(idxs) < 1:
            QMessageBox.information(self, "提示", "至少保留一页幻灯片。")
            return
        self._push_history(full=True)
        for i in reversed(idxs):
            del self.doc.slides[i]
        self._slide_index = min(idxs[0], len(self.doc.slides) - 1)
        self.slide_list.refresh(self._slide_index)
        self._show_slide(self._slide_index)
        self._set_dirty(True)
        self._push_hot_update()

    def _duplicate_slide(self):
        if not self._require_present_edit():
            return
        idxs = self.slide_list.selected_indexes()
        if not idxs:
            idxs = [self._slide_index]
        self._push_history(full=True)
        self.canvas.commit_geometry()
        clones = [self.doc.slides[i].clone() for i in idxs if 0 <= i < len(self.doc.slides)]
        if not clones:
            return
        insert_at = idxs[-1] + 1
        for i, clone in enumerate(clones):
            self.doc.slides.insert(insert_at + i, clone)
        self._slide_index = insert_at + len(clones) - 1
        self.slide_list.refresh(self._slide_index)
        self._show_slide(self._slide_index)
        self._set_dirty(True)
        self._push_hot_update()

    def _on_slides_reordered(self, ids: list):
        if self._restoring or not ids:
            return
        if not self._require_present_edit():
            self.slide_list.refresh(self._slide_index)
            return
        by_id = {s.id: s for s in self.doc.slides}
        if set(ids) != set(by_id):
            self.slide_list.refresh(self._slide_index)
            return
        new_slides = [by_id[i] for i in ids]
        if [s.id for s in new_slides] == [s.id for s in self.doc.slides]:
            return
        self._push_history(full=True)
        current_id = self.doc.slides[self._slide_index].id if self.doc.slides else None
        self.doc.slides = new_slides
        if current_id:
            for i, s in enumerate(new_slides):
                if s.id == current_id:
                    self._slide_index = i
                    break
        self.slide_list.refresh(self._slide_index)
        self._set_dirty(True)
        self._push_hot_update()

    def _refresh_thumbnail(self):
        if self.doc is None or not self.doc.slides:
            return
        i = max(0, min(self._slide_index, len(self.doc.slides) - 1))
        # 统一离屏渲染：放映时 canvas 内容可能与 _slide_index 不同步，
        # 用 canvas 渲染当前页会把缩略图画成黑屏/错页（用户看到的占位）
        pix = self.canvas.render_slide_thumbnail(self.doc, self.doc.slides[i], 168 * 2)
        self.slide_list.update_thumbnail(i, pix)

    def _refresh_all_thumbnails(self):
        if self.doc is None or not self.doc.slides:
            self._thumb_queue = []
            self._thumb_timer.stop()
            return
        # 按需生成：只排当前页 + 可见页，其余滚动到时再补（避免页数多时卡顿）
        seen = set()
        ordered: list[int] = []
        priority = [self._slide_index] + self.slide_list.visible_indexes()
        for i in priority:
            if 0 <= i < len(self.doc.slides) and i not in seen:
                seen.add(i)
                ordered.append(i)
        self._thumb_queue = ordered
        if not self._thumb_timer.isActive():
            self._thumb_timer.start()

    def _on_slide_list_scrolled(self):
        """滚动停止后，只补渲染进入视野但还没缩略图的页。"""
        if self.doc is None or self._presenting:
            return
        missing = self.slide_list.missing_visible_indexes()
        if not missing:
            return
        for i in missing:
            if i not in self._thumb_queue:
                self._thumb_queue.append(i)
        if not self._thumb_timer.isActive():
            self._thumb_timer.start()

    def _queue_missing_thumbnails(self) -> bool:
        """把所有还没渲染的页排进队列（分帧渲染，不一次性阻塞）。"""
        if self.doc is None:
            return False
        missing = self.slide_list.missing_thumbnail_indexes()
        added = False
        for i in missing:
            if i not in self._thumb_queue:
                self._thumb_queue.append(i)
                added = True
        return added

    def _pump_thumbnails(self):
        """分帧渲染缩略图：队列空了自动补齐所有缺失页，渲完才停。"""
        if self.doc is None:
            self._thumb_timer.stop()
            self._thumb_queue = []
            return
        if not self._thumb_queue and not self._queue_missing_thumbnails():
            self._thumb_timer.stop()
            return
        if not self._thumb_queue:
            return
        i = self._thumb_queue.pop(0)
        if 0 <= i < len(self.doc.slides):
            # 离屏渲染：放映时 canvas 可能与当前页不同步，不能用 canvas 截当前页
            pix = self.canvas.render_slide_thumbnail(
                self.doc, self.doc.slides[i], 168 * 2
            )
            self.slide_list.update_thumbnail(i, pix)
        # 本帧队列空了再拉一轮缺失页；仍空才停，避免放映时后半本永远占位
        if not self._thumb_queue and not self._queue_missing_thumbnails():
            self._thumb_timer.stop()

    # —— 元素 / 背景 ——

    def _quick_insert_text(self):
        """单击即在画布中央插入文本框并进入编辑，无需拖拽。"""
        if not self._require_present_edit():
            return
        if self.canvas.is_drawing():
            self.canvas.cancel_draw()
        self._end_format_paint(None)
        cw, ch = self.doc.canvas_size()
        self._push_history()
        el = new_text_element(
            "在此输入",
            canvas_w=cw,
            canvas_h=ch,
            style=self._last_text_style,
        )
        w, h = 640.0, 120.0
        el.x = (cw - w) / 2
        el.y = (ch - h) / 2
        el.w, el.h = w, h
        self.canvas.add_element(el)
        self._set_dirty(True)
        eid = el.id
        QTimer.singleShot(
            0, lambda i=eid: self._begin_edit_text(i, checkpoint=False)
        )
        self.statusBar().showMessage("已插入文本框，直接打字；打完点空白确认", 4000)

    def _quick_insert_shape(self):
        """单击即在画布中央插入形状。"""
        if not self._require_present_edit():
            return
        if self.canvas.is_drawing():
            self.canvas.cancel_draw()
        self._end_format_paint(None)
        cw, ch = self.doc.canvas_size()
        self._push_history()
        el = new_shape_element(canvas_w=cw, canvas_h=ch)
        w, h = 400.0, 240.0
        el.x = (cw - w) / 2
        el.y = (ch - h) / 2
        el.w, el.h = w, h
        self.canvas.add_element(el)
        self._set_dirty(True)
        self._refresh_thumbnail()
        self._push_hot_update()
        self.statusBar().showMessage("已插入形状，拖动可移动、拉手柄可改大小", 4000)

    def _toggle_draw_mode(self):
        """手动画框模式：点一下后在画布上拖出范围（文本/形状二选一）。"""
        if self.canvas.is_drawing():
            self.canvas.cancel_draw()
            self.btn_draw.setChecked(False)
            self.statusBar().showMessage("已退出手动画框", 2000)
            return
        if not self._require_present_edit():
            self.btn_draw.setChecked(False)
            return
        self._end_format_paint(None)
        from ui.themes import BorderlessMenu

        menu = BorderlessMenu(self, theme=self._parent_theme(), min_width=140)

        def _text():
            self.canvas.begin_draw("text")
            self.statusBar().showMessage("在画布上拖出文本框", 4000)

        def _shape():
            self.canvas.begin_draw("shape")
            self.statusBar().showMessage("在画布上拖出形状", 4000)

        menu.add_item("画文本框", _text)
        menu.add_item("画形状", _shape)
        menu.popup_under(self.btn_draw)

    def _on_canvas_status(self, text: str):
        self.statusBar().showMessage(text, 4000)
        if not self.canvas.is_drawing():
            self.btn_draw.blockSignals(True)
            self.btn_draw.setChecked(False)
            self.btn_draw.blockSignals(False)

    def _on_rect_drawn(self, kind: str, x: float, y: float, w: float, h: float):
        self.btn_text.blockSignals(True)
        self.btn_shape.blockSignals(True)
        self.btn_text.setChecked(False)
        self.btn_shape.setChecked(False)
        self.btn_text.blockSignals(False)
        self.btn_shape.blockSignals(False)
        if self._presenting and not self._hold_editor_canvas:
            return
        self._push_history()
        cw, ch = self.doc.canvas_size()
        if kind == "text":
            self._hold_live_output = True
            el = new_text_element(
                "在此输入",
                canvas_w=cw,
                canvas_h=ch,
                style=self._last_text_style,
            )
            el.x, el.y, el.w, el.h = x, y, w, h
            self.canvas.add_element(el)
            eid = el.id
            QTimer.singleShot(
                0, lambda i=eid: self._begin_edit_text(i, checkpoint=False)
            )
            self.statusBar().showMessage("打完字后点空白或 Esc，确认到副屏", 4000)
        else:
            el = new_shape_element(canvas_w=cw, canvas_h=ch)
            el.x, el.y, el.w, el.h = x, y, w, h
            self.canvas.add_element(el)
            self.statusBar().showMessage("已创建形状", 2000)
            self._sync_live_preview()
        self._set_dirty(True)

    def _begin_edit_text(self, element_id: str, *, checkpoint: bool = True):
        if self._presenting and not self._hold_editor_canvas:
            return
        item = self.canvas._items.get(element_id)
        if item is None or not hasattr(item, "setTextInteractionFlags"):
            self._hold_live_output = False
            return
        item.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        if hasattr(item, "_place_cursor_for_edit"):
            item._place_cursor_for_edit()
        self._on_canvas_edit_started(checkpoint=checkpoint)
        # 浮动条 show 之后再抢焦点：QGraphicsView 必须先拿到 widget 焦点才能打字
        self.canvas.setFocus(Qt.FocusReason.OtherFocusReason)
        item.setFocus(Qt.FocusReason.OtherFocusReason)

    def _add_image(self):
        if not self._require_present_edit():
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择图片",
            "",
            "图片 (*.png *.jpg *.jpeg *.bmp *.webp *.gif)",
        )
        if not path:
            return
        try:
            # 确保目录存在后再导入
            self.store.sermon_dir(self.doc.id).mkdir(parents=True, exist_ok=True)
            rel = self.store.import_asset(self.doc.id, path)
        except OSError as exc:
            QMessageBox.warning(self, "导入失败", str(exc))
            return
        self._push_history()
        el = new_image_element(rel)
        self.canvas.add_element(el)
        self._set_dirty(True)
        self._refresh_thumbnail()
        self._sync_live_preview()

    def _pick_bg_image(self):
        if not self._require_present_edit():
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "背景图片",
            "",
            "图片 (*.png *.jpg *.jpeg *.bmp *.webp *.gif)",
        )
        if not path:
            return
        slide = self._current_slide()
        if slide is None:
            return
        try:
            self.store.sermon_dir(self.doc.id).mkdir(parents=True, exist_ok=True)
            rel = self.store.import_asset(self.doc.id, path)
        except OSError as exc:
            QMessageBox.warning(self, "导入失败", str(exc))
            return
        self._push_history()
        slide.background = Background(type="image", value=rel, fit=slide.background.fit)
        self.canvas.refresh_background()
        self.bg_panel.set_slide(slide)
        self._set_dirty(True)
        self._refresh_thumbnail()
        self._sync_live_preview()

    def _clear_bg_image(self):
        if not self._require_present_edit():
            return
        slide = self._current_slide()
        if slide is None:
            return
        color = "#1A1A2E"
        if slide.background.type == "color":
            color = slide.background.value
        self._push_history()
        slide.background = Background(type="color", value=color)
        self.canvas.refresh_background()
        self.bg_panel.set_slide(slide)
        self._set_dirty(True)
        self._refresh_thumbnail()
        self._sync_live_preview()

    def _on_bg_changed(self):
        if not self._require_present_edit():
            slide = self._current_slide()
            if slide is not None:
                self.bg_panel.set_slide(slide)
            return
        self.canvas.refresh_background()
        self._set_dirty(True)
        self._refresh_thumbnail()
        self._push_hot_update()

    def _apply_bg_to_all(self):
        if not self._require_present_edit():
            return
        slide = self._current_slide()
        if slide is None or not self.doc.slides:
            return
        self._push_history(full=True)
        src = slide.background.clone()
        for s in self.doc.slides:
            s.background = src.clone()
        self.canvas.refresh_background()
        self._set_dirty(True)
        self._refresh_all_thumbnails()
        self._push_hot_update()
        self.statusBar().showMessage("已将当前背景应用到全部幻灯片，之后仍可单页修改", 4000)

    def _app_config(self):
        host = self._main_window()
        return getattr(host, "config", None) if host is not None else None

    def reload_last_text_style(self):
        cfg = self._app_config()
        if cfg is None:
            return
        self._last_text_style = cfg.load_sermon_text_style()

    def _remember_text_style(self, element):
        if element is None or getattr(element, "type", None) != "text":
            return
        self._last_text_style = element.style.clone()
        self._style_save_timer.start()

    def _flush_last_text_style(self):
        cfg = self._app_config()
        if cfg is not None:
            cfg.save_sermon_text_style(self._last_text_style)

    def _toggle_format_paint(self, checked: bool = False):
        if self._format_ignore:
            return
        if not self.btn_format.isChecked():
            self._end_format_paint()
            return
        self._start_format_paint(sticky=False)

    def _start_format_paint(self, *, sticky: bool):
        if not self._require_present_edit():
            self._format_ignore = True
            self.btn_format.setChecked(False)
            self._format_ignore = False
            return
        src = None
        for el in self.canvas.selected_elements():
            if el.type == "text":
                src = el
                break
        self._format_sticky = sticky
        self._format_ignore = True
        self.btn_format.setChecked(True)
        self._format_ignore = False
        self.btn_text.blockSignals(True)
        self.btn_shape.blockSignals(True)
        self.btn_text.setChecked(False)
        self.btn_shape.setChecked(False)
        self.btn_text.blockSignals(False)
        self.btn_shape.blockSignals(False)
        self.canvas.set_format_paint(True)
        if src is None:
            self._paint_style = None
            self._format_pick_source = True
            self.statusBar().showMessage("格式刷：先点样板文本框，再点要套用的", 5000)
            return
        self._format_pick_source = False
        self._remember_text_style(src)
        self._paint_style = src.style.clone()
        if sticky:
            self.statusBar().showMessage("连续格式刷：点文本框套用样式，Esc 取消", 5000)
        else:
            self.statusBar().showMessage("格式刷：点一个文本框套用样式，Esc 取消", 4000)

    def _end_format_paint(self, message: str | None = "已取消格式刷"):
        self._format_sticky = False
        self._format_pick_source = False
        self._paint_style = None
        self.canvas.set_format_paint(False)
        self._format_ignore = True
        self.btn_format.setChecked(False)
        self._format_ignore = False
        if message:
            self.statusBar().showMessage(message, 2500)

    def _on_format_paint_target(self, target):
        if target is False:
            self._end_format_paint("已取消格式刷")
            return
        if target is None or getattr(target, "type", None) != "text":
            if not self._format_sticky and not self._format_pick_source:
                self._end_format_paint("已取消格式刷")
            return
        if self._format_pick_source or self._paint_style is None:
            self._paint_style = target.style.clone()
            self._remember_text_style(target)
            self._format_pick_source = False
            self.statusBar().showMessage("已取样，再点要套用的文本框", 4000)
            return
        self._push_history()
        style = self._paint_style or self._last_text_style
        target.style = style.clone()
        self.canvas.update_selected_from_element(target)
        self.props.set_element(target)
        self._remember_text_style(target)
        self._set_dirty(True)
        self._refresh_thumbnail()
        self._push_hot_update()
        if self._format_sticky:
            self.statusBar().showMessage("已套用格式，可继续点其他文本框", 2500)
        else:
            self._end_format_paint("已套用文字格式")

    def _on_element_changed(self, payload):
        if not self._require_present_edit():
            return
        els = payload if isinstance(payload, list) else [payload]
        els = [e for e in els if e is not None]
        if not els:
            return
        # 先把属性面板的改动同步到画布 item，再做历史快照。
        # 顺序不能反：_push_history 会调 canvas.commit_geometry()，
        # 它从画布 item 的 QTextDocument 提取样式写回 model；若此时 item 还是旧样式，
        # 会把属性面板刚改好的字体/颜色/粗体覆盖回旧值（用户看到"改了没反应"）。
        self.canvas.update_elements_from_model(els)
        if not self._restoring and not getattr(self, "_props_hist_armed", False):
            self._push_history()
            self._props_hist_armed = True
            QTimer.singleShot(700, lambda: setattr(self, "_props_hist_armed", False))
        for el in els:
            if el.type == "text":
                self._remember_text_style(el)
                break
        self._set_dirty(True)
        self._refresh_thumbnail()
        self._push_hot_update()

    def _on_layer_reorder(self, action: str):
        if not self._require_present_edit():
            return
        if not self.canvas.selected_elements():
            self.statusBar().showMessage("请先在画布上选中元素", 4000)
            return
        self._push_history()
        self.canvas.reorder_selected(action)
        self._set_dirty(True)
        self._refresh_thumbnail()
        self._push_hot_update()

    def _on_align_requested(self, mode: str):
        if not self._require_present_edit():
            return
        if not self.canvas.selected_elements():
            self.statusBar().showMessage("请先在画布上点选要对齐的元素", 4000)
            return
        self._push_history()
        self.canvas.align_selected(mode, relative=self.props.align_relative_mode())
        self._set_dirty(True)
        self._refresh_thumbnail()
        self._push_hot_update()

    def _on_distribute_requested(self, axis: str):
        if not self._require_present_edit():
            return
        if not self.canvas.selected_elements():
            self.statusBar().showMessage("请先在画布上选中至少 3 个元素", 4000)
            return
        self._push_history()
        self.canvas.distribute_selected(axis)
        self._set_dirty(True)
        self._refresh_thumbnail()
        self._push_hot_update()

    def _on_context_action(self, action: str):
        """画布右键就地菜单分发。"""
        if action == "copy":
            self._copy_selected()
        elif action == "paste":
            self._paste_clipboard()
        elif action == "delete":
            self._delete_selected()
        elif action in ("front", "back", "up", "down"):
            self._on_layer_reorder(action)
        elif action == "center_h":
            self._push_history()
            self.canvas.align_selected("hcenter", relative="slide")
            self._set_dirty(True)
            self._refresh_thumbnail()
            self._push_hot_update()
        elif action == "center_v":
            self._push_history()
            self.canvas.align_selected("vcenter", relative="slide")
            self._set_dirty(True)
            self._refresh_thumbnail()
            self._push_hot_update()

    def _on_canvas_selection(self, element):
        els = self.canvas.selected_elements()
        self.props.set_selection(els)
        self.anim_panel.set_selected_element(element if len(els) == 1 else None)
        # 有选中就切到属性；无选中且在属性页则回背景
        if els:
            props_idx = self.side_tabs.indexOf(self.props)
            if props_idx >= 0:
                self.side_tabs.setCurrentIndex(props_idx)
        elif self.side_tabs.currentWidget() is self.props:
            bg_idx = self.side_tabs.indexOf(self.bg_panel)
            if bg_idx >= 0:
                self.side_tabs.setCurrentIndex(bg_idx)

    def _on_anims_before_change(self):
        self._push_history()

    def _on_anims_changed(self):
        self._set_dirty(True)
        self._push_hot_update()
        self._refresh_present_preview()

    def _prune_orphan_anims(self):
        slide = self._current_slide()
        if slide is None:
            return
        ids = {e.id for e in slide.elements}
        kept = [a for a in slide.animations if a.element_id in ids]
        if len(kept) != len(slide.animations):
            slide.animations = kept
            for i, a in enumerate(slide.sorted_animations()):
                a.order = i
            slide.animations = slide.sorted_animations()
            self.anim_panel.refresh()

    def _on_slide_modified(self):
        if self._syncing_from_ctrl:
            return
        self._prune_orphan_anims()
        self._set_dirty(True)
        els = self.canvas.selected_elements()
        self.props.set_selection(els)
        self.anim_panel.set_selected_element(els[0] if len(els) == 1 else None)
        QTimer.singleShot(0, self._refresh_thumbnail)
        self._push_hot_update()

    def _sync_live_preview(self):
        """放映中加页/加元素后立刻同步副屏与主屏预览。"""
        self._hold_live_output = False
        self._refresh_thumbnail()
        self._push_hot_update()
        self._refresh_present_preview()

    def _on_aspect(self):
        aspect = self.aspect_combo.currentData()
        if not aspect or aspect == self.doc.aspect:
            return
        if not self._require_present_edit():
            self.aspect_combo.blockSignals(True)
            idx = self.aspect_combo.findData(self.doc.aspect)
            if idx >= 0:
                self.aspect_combo.setCurrentIndex(idx)
            self.aspect_combo.blockSignals(False)
            return
        self.canvas.commit_geometry()
        self.doc.aspect = aspect
        self._show_slide(self._slide_index)
        self._set_dirty(True)
        self._push_hot_update()
