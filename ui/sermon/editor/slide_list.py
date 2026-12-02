"""幻灯片缩略图列表。"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QKeySequence, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.sermon.model import SermonDocument

# PPT 式：图标在上、页码在下；略加宽便于扫页
_THUMB_W = 176
_PANEL_W = 220
_LABEL_H = 30  # 页码文字占用的高度
_THUMB_H_169 = 99   # 16:9 = 176 * 9/16
_THUMB_H_43 = 132   # 4:3  = 176 * 3/4
_GRID_GAP = 12


class SlideListWidget(QWidget):
    """左侧缩略图 + 增删复制。"""

    slide_selected = pyqtSignal(int)
    add_requested = pyqtSignal()
    delete_requested = pyqtSignal()
    duplicate_requested = pyqtSignal()
    slides_reordered = pyqtSignal(list)
    scrolled = pyqtSignal()  # 滚动到位，请求补生成可见页缩略图

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sermonSlideList")
        self.setFixedWidth(_PANEL_W)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 12, 10, 12)
        layout.setSpacing(8)

        title = QLabel("幻灯片")
        title.setObjectName("sermonPanelTitle")
        layout.addWidget(title)

        self._thumb_h = _THUMB_H_169
        self._grid_h = _THUMB_H_169 + _LABEL_H + _GRID_GAP

        self.list = QListWidget()
        self.list.setObjectName("sermonSlideListView")
        self.list.setViewMode(QListWidget.ViewMode.IconMode)
        self.list.setFlow(QListWidget.Flow.TopToBottom)
        self.list.setWrapping(False)
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list.setMovement(QListWidget.Movement.Static)
        self.list.setUniformItemSizes(True)
        self.list.setIconSize(QSize(_THUMB_W, self._thumb_h))
        self.list.setGridSize(QSize(_THUMB_W + 16, self._grid_h))
        self.list.setSpacing(6)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.list.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.list.setDragEnabled(True)
        self.list.setAcceptDrops(True)
        self.list.setDropIndicatorShown(True)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.currentRowChanged.connect(self._on_row)
        self.list.installEventFilter(self)
        self.list.viewport().installEventFilter(self)
        # 滚动停止后补生成可见页缩略图（防抖）
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setSingleShot(True)
        self._scroll_timer.setInterval(90)
        self._scroll_timer.timeout.connect(self.scrolled.emit)
        sb = self.list.verticalScrollBar()
        if sb is not None:
            sb.valueChanged.connect(lambda _: self._scroll_timer.start())
        layout.addWidget(self.list, 1)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.add_btn = QPushButton("＋")
        self.add_btn.setToolTip("新增幻灯片")
        self.add_btn.clicked.connect(self.add_requested.emit)
        self.dup_btn = QPushButton("复制")
        self.dup_btn.setToolTip("复制选中页")
        self.dup_btn.clicked.connect(self.duplicate_requested.emit)
        self.del_btn = QPushButton("删除")
        self.del_btn.setToolTip("删除选中页")
        self.del_btn.clicked.connect(self.delete_requested.emit)
        for b in (self.add_btn, self.dup_btn, self.del_btn):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(30)
            row.addWidget(b)
        layout.addLayout(row)

        self.meta = QLabel("")
        self.meta.setObjectName("sermonSlideListMeta")
        layout.addWidget(self.meta)

        self._doc: SermonDocument | None = None
        self._block = False
        self._order_ids: list[str] = []

    def set_document(self, doc: SermonDocument | None, current: int = 0):
        self._doc = doc
        self._apply_aspect()
        self.refresh(current)

    def _apply_aspect(self):
        """按文档比例调整缩略图框，消除黑边。"""
        aspect = getattr(self._doc, "aspect", "16:9") if self._doc else "16:9"
        self._thumb_h = _THUMB_H_43 if aspect == "4:3" else _THUMB_H_169
        self._grid_h = self._thumb_h + _LABEL_H + _GRID_GAP
        self.list.setIconSize(QSize(_THUMB_W, self._thumb_h))
        self.list.setGridSize(QSize(_THUMB_W + 16, self._grid_h))

    def refresh(self, current: int | None = None):
        if current is None:
            current = self.list.currentRow()
        # 保留旧图标和滚动位置，重建时避免闪烁跳动
        kept: dict[str, QIcon] = {}
        kept_ready: set[str] = set()
        for i in range(self.list.count()):
            old = self.list.item(i)
            if old is None:
                continue
            sid = old.data(Qt.ItemDataRole.UserRole)
            icon = old.icon()
            if sid and not icon.isNull():
                kept[str(sid)] = QIcon(icon)
                if old.data(Qt.ItemDataRole.UserRole + 1):
                    kept_ready.add(str(sid))
        scrollbar = self.list.verticalScrollBar()
        scroll_pos = scrollbar.value() if scrollbar is not None else 0
        self._block = True
        self.list.clear()
        if self._doc is None:
            self.meta.setText("")
            self._order_ids = []
            self._block = False
            return
        placeholder = self._make_placeholder()
        n = len(self._doc.slides)
        for i, slide in enumerate(self._doc.slides):
            item = QListWidgetItem(str(i + 1))
            item.setData(Qt.ItemDataRole.UserRole, slide.id)
            item.setToolTip(f"第 {i + 1} 页，共 {n} 页")
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            icon = kept.get(slide.id)
            item.setIcon(icon if icon is not None else QIcon(placeholder))
            if str(slide.id) in kept_ready:
                item.setData(Qt.ItemDataRole.UserRole + 1, True)
            item.setSizeHint(QSize(_THUMB_W + 16, self._grid_h))
            self.list.addItem(item)
        row = max(0, min(current, self.list.count() - 1))
        if self.list.count():
            self.list.setCurrentRow(row)
        self.meta.setText(f"共 {n} 页")
        self._order_ids = self.slide_ids()
        self._block = False
        # 恢复滚动位置，避免重建后跳回顶部
        if scrollbar is not None:
            scrollbar.setValue(min(scroll_pos, scrollbar.maximum()))

    def _make_placeholder(self) -> QPixmap:
        """渲染中的占位图：柔和底色 + 居中「…」，比纯灰块自然。"""
        pix = QPixmap(_THUMB_W, self._thumb_h)
        pix.fill(QColor("#2A2F3A"))
        p = QPainter(pix)
        p.setPen(QColor("#5A6272"))
        font = QFont()
        font.setPixelSize(28)
        p.setFont(font)
        p.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, "…")
        p.end()
        return pix

    def set_current(self, index: int):
        """切页时同步高亮并滚动到可见，不改文档、不重建列表。"""
        if index < 0 or index >= self.list.count():
            return
        if self.list.currentRow() == index:
            self.list.scrollToItem(self.list.item(index))
            return
        self._block = True
        self.list.setCurrentRow(index)
        self._block = False
        self.list.scrollToItem(self.list.item(index))

    def update_thumbnail(self, index: int, pixmap: QPixmap):
        item = self.list.item(index)
        if item is None or pixmap.isNull():
            return
        # 四周留内边距，缩略图不贴着选中框（PPT 缩略图也有留白）
        pad = 5
        avail_w, avail_h = _THUMB_W - pad * 2, self._thumb_h - pad * 2
        fitted = QPixmap(_THUMB_W, self._thumb_h)
        fitted.fill(QColor("#2A2F3A"))
        scaled = pixmap.scaled(
            avail_w,
            avail_h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = pad + max(0, (avail_w - scaled.width()) // 2)
        y = pad + max(0, (avail_h - scaled.height()) // 2)
        painter = QPainter(fitted)
        painter.drawPixmap(x, y, scaled)
        painter.end()
        item.setIcon(QIcon(fitted))
        item.setData(Qt.ItemDataRole.UserRole + 1, True)

    def slide_ids(self) -> list[str]:
        ids: list[str] = []
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item is None:
                continue
            sid = item.data(Qt.ItemDataRole.UserRole)
            if sid:
                ids.append(str(sid))
        return ids

    def missing_visible_indexes(self) -> list[int]:
        """可见区内仍是占位图的页索引（需要补渲染）。"""
        vp = self.list.viewport().rect()
        out: list[int] = []
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item is None or not vp.intersects(self.list.visualItemRect(item)):
                continue
            # 占位图是纯色无缓存标志；用 itemData 记录是否已渲染
            if not item.data(Qt.ItemDataRole.UserRole + 1):
                out.append(i)
        return out

    def missing_thumbnail_indexes(self) -> list[int]:
        """全部还没渲染的页索引（兜底补齐用）。"""
        out: list[int] = []
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item is not None and not item.data(Qt.ItemDataRole.UserRole + 1):
                out.append(i)
        return out

    def mark_thumb_ready(self, index: int):
        item = self.list.item(index)
        if item is not None:
            item.setData(Qt.ItemDataRole.UserRole + 1, True)

    def visible_indexes(self) -> list[int]:
        vp = self.list.viewport().rect()
        rows: list[int] = []
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item is None:
                continue
            if vp.intersects(self.list.visualItemRect(item)):
                rows.append(i)
        return rows


    def selected_indexes(self) -> list[int]:
        rows = {self.list.row(item) for item in self.list.selectedItems()}
        return sorted(i for i in rows if i >= 0)

    def select_all_slides(self):
        # IconMode 下 QListWidget.selectAll() 经常无效，逐项勾选。
        self.list.setFocus(Qt.FocusReason.ShortcutFocusReason)
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item is not None:
                item.setSelected(True)

    def eventFilter(self, obj, event):
        if obj is self.list and event.type() == QEvent.Type.KeyPress:
            if event.matches(QKeySequence.StandardKey.SelectAll):
                self.select_all_slides()
                return True
        if obj in (self.list, self.list.viewport()) and event.type() == QEvent.Type.Drop:
            QTimer.singleShot(0, self._emit_order_if_changed)
        return super().eventFilter(obj, event)

    def _emit_order_if_changed(self):
        if self._block:
            return
        ids = self.slide_ids()
        if ids and ids != self._order_ids:
            self._order_ids = list(ids)
            self.slides_reordered.emit(ids)

    def _on_row(self, row: int):
        if self._block or row < 0:
            return
        self.slide_selected.emit(row)
