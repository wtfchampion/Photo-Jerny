from __future__ import annotations

from PyQt6.QtCore import QPoint, QRect, QSize, Qt, QEvent, pyqtSignal
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (
    QApplication, QDialog, QDoubleSpinBox, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QSpinBox, QStyledItemDelegate, QVBoxLayout,
)

from .theme import icon


class ScrubMixin:
    """Keep normal click-to-type/arrow behavior; horizontal drag scrubs the value."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._origin = None
        self._dragging = False
        self.lineEdit().installEventFilter(self)
        self.setKeyboardTracking(False)
        self.setToolTip("Click to type · Drag left/right to adjust · Shift for fine adjustment")

    def eventFilter(self, watched, event):
        if watched is self.lineEdit() and not self.isReadOnly():
            kind = event.type()
            if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                self._origin = event.globalPosition().x()
                self._last = self._origin
                self._value = self.value()
            elif kind == QEvent.Type.MouseMove and self._origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
                x = event.globalPosition().x()
                if not self._dragging and abs(x - self._origin) >= QApplication.startDragDistance():
                    self._dragging = True
                    self.lineEdit().setCursor(Qt.CursorShape.SizeHorCursor)
                    self.scrub_started.emit()
                if self._dragging:
                    rate = 0.1 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
                    self._value = max(self.minimum(), min(self.maximum(), self._value + (x - self._last) * rate / 3))
                    self._last = x
                    self.setValue(round(self._value, self.decimals() if isinstance(self, QDoubleSpinBox) else 0)
                                  if isinstance(self, QDoubleSpinBox) else round(self._value))
                    return True
            elif (kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton
                  or kind in (QEvent.Type.FocusOut, QEvent.Type.Hide, QEvent.Type.UngrabMouse)):
                self._origin = None
                if self._dragging:
                    self._dragging = False
                    self.lineEdit().unsetCursor()
                    self.lineEdit().deselect()
                    self.scrub_finished.emit()
        return super().eventFilter(watched, event)


class ScrubSpin(ScrubMixin, QSpinBox):
    scrub_started = pyqtSignal()
    scrub_finished = pyqtSignal()


class ScrubDoubleSpin(ScrubMixin, QDoubleSpinBox):
    scrub_started = pyqtSignal()
    scrub_finished = pyqtSignal()


FAMILY = Qt.ItemDataRole.UserRole
SOURCE = int(FAMILY) + 1
STARRED = int(FAMILY) + 2


class FontRows(QStyledItemDelegate):
    @staticmethod
    def star_rect(rect):
        return QRect(rect.right() - 35, rect.top(), 35, rect.height())

    def sizeHint(self, option, index):
        return QSize(220, 33 if index.data(FAMILY) else 25)

    def paint(self, painter, option, index):
        painter.save()
        r = option.rect
        family = index.data(FAMILY)
        if family:
            selected = bool(option.state & option.state.State_Selected)
            hover = bool(option.state & option.state.State_MouseOver)
            if selected or hover:
                painter.fillRect(r.adjusted(2, 1, -2, -1), QColor("#493e70" if selected else "#303246"))
            show_source = index.data(STARRED)
            text = r.adjusted(10, 0, -106 if show_source else -41, 0)
            painter.setPen(QColor("#f5efff"))
            font = QFont(family)
            font.setPixelSize(13)
            painter.setFont(font)
            painter.drawText(text, Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(family, Qt.TextElideMode.ElideRight, text.width()))
            if show_source:
                painter.setFont(option.font)
                painter.setPen(QColor("#aba9bf"))
                painter.drawText(r.adjusted(r.width() - 100, 0, -37, 0), Qt.AlignmentFlag.AlignCenter, index.data(SOURCE))
            icon("star_fill" if index.data(STARRED) else "star", 17, "#ffcf75" if index.data(STARRED) else "#b5b5cb").paint(painter, self.star_rect(r))
        else:
            painter.setFont(option.font)
            painter.setPen(QColor("#b8aaff"))
            painter.drawText(r.adjusted(9, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter, index.data(Qt.ItemDataRole.DisplayRole))
        painter.restore()


class FontList(QListWidget):
    starred = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setItemDelegate(FontRows(self))
        self._star_press = False
        self.setAccessibleName("Font families; press Space to toggle favorite")

    def mousePressEvent(self, event):
        pos = event.position().toPoint()
        item = self.itemAt(pos)
        self._star_press = bool(event.button() == Qt.MouseButton.LeftButton and item and item.data(FAMILY)
                                and FontRows.star_rect(self.visualItemRect(item)).contains(pos))
        if not self._star_press:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if self._star_press:
            self._star_press = False
            pos = event.position().toPoint()
            item = self.itemAt(pos)
            if item and item.data(FAMILY) and FontRows.star_rect(self.visualItemRect(item)).contains(pos):
                self.starred.emit(item.data(FAMILY))
        else:
            super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        item = self.currentItem()
        if event.key() == Qt.Key.Key_Space and item and item.data(FAMILY):
            self.starred.emit(item.data(FAMILY))
        else:
            super().keyPressEvent(event)


class FontPicker(QPushButton):
    chosen = pyqtSignal(str)
    favorites_changed = pyqtSignal(list)

    def __init__(self):
        super().__init__()
        self.family = ""
        self.system = set()
        self.imported = set()
        self.favorites = set()
        self.setIcon(icon("text", 16))
        self.setToolTip("Browse installed and imported fonts. Click a star to pin a family.")
        self.clicked.connect(self.open_picker)

    def set_family(self, family):
        self.family = family
        self.setText(self.fontMetrics().elidedText(family, Qt.TextElideMode.ElideRight, 155) + "  ▾")

    def set_catalog(self, system, imported):
        self.system, self.imported = set(system), set(imported)

    def groups(self, query=""):
        query = query.strip().casefold()
        available = self.system | self.imported
        for caption, group in (("FAVORITES", available & self.favorites),
                               ("IMPORTED FONTS", self.imported - self.favorites),
                               ("SYSTEM FONTS", self.system - self.imported - self.favorites)):
            yield caption, sorted((f for f in group if query in f.casefold()), key=str.casefold)

    def open_picker(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Choose font · Photo Jerny")
        dialog.resize(380, 490)
        layout = QVBoxLayout(dialog)
        search = QLineEdit()
        search.setPlaceholderText("Search font families…")
        layout.addWidget(search)
        rows = FontList()
        layout.addWidget(rows)

        def populate(selected=None, keep_scroll=False):
            scroll = rows.verticalScrollBar().value()
            rows.clear()
            found = None
            for caption, families in self.groups(search.text()):
                if not families:
                    continue
                header = QListWidgetItem(caption)
                header.setFlags(Qt.ItemFlag.NoItemFlags)
                rows.addItem(header)
                for family in families:
                    row = QListWidgetItem(family)
                    row.setData(FAMILY, family)
                    row.setData(SOURCE, "Imported" if family in self.imported else "System")
                    row.setData(STARRED, family in self.favorites)
                    row.setToolTip(f"{family} · {row.data(SOURCE)} · Click the star to pin/unpin")
                    rows.addItem(row)
                    if family == selected:
                        found = row
            if found:
                rows.setCurrentItem(found)
            if keep_scroll:
                rows.verticalScrollBar().setValue(scroll)

        def toggle(family):
            self.favorites.symmetric_difference_update((family,))
            self.favorites_changed.emit(sorted(self.favorites, key=str.casefold))
            current = rows.currentItem()
            populate(current.data(FAMILY) if current else None, keep_scroll=True)

        def choose(item):
            if item and (family := item.data(FAMILY)):
                dialog.accept()
                self.chosen.emit(family)

        rows.starred.connect(toggle)
        rows.itemClicked.connect(choose)
        rows.itemActivated.connect(choose)
        search.textChanged.connect(lambda: populate(self.family))
        search.returnPressed.connect(lambda: choose(rows.currentItem() or next((rows.item(i) for i in range(rows.count()) if rows.item(i).data(FAMILY)), None)))
        populate(self.family)
        search.setFocus()
        dialog.exec()
