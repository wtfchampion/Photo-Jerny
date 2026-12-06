from __future__ import annotations

from PyQt6.QtCore import QEvent, QPoint, QRect, QSize, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPolygon
from PyQt6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QFormLayout,
    QHBoxLayout, QLabel, QListWidget, QPushButton, QScrollArea,
    QStyledItemDelegate, QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

from .controls import FontPicker, ScrubDoubleSpin, ScrubSpin
from .effects import EFFECTS
from .engine import INT_RULES, MODES, RASTER, SHADOW_PRESETS, SHADOW_STYLES, SHAPES, Layer, color
from .theme import icon


def label(text: str, role: str = "muted") -> QLabel:
    widget = QLabel(text)
    widget.setObjectName(role)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    return widget


def button(text: str, glyph: str, callback, primary: bool = False) -> QPushButton:
    b = QPushButton(text)
    b.setIcon(icon(glyph, 17, "#211a42" if primary else "#dcdaee"))
    b.setIconSize(QSize(17, 17))
    b.clicked.connect(lambda checked=False: callback())
    if primary:
        b.setObjectName("primary")
    return b


class MenuToolButton(QToolButton):
    def __init__(self, open_menu):
        super().__init__()
        self.open_menu = open_menu
        self.hold = QTimer(self)
        self.hold.setSingleShot(True)
        self.hold.setInterval(450)
        self.hold.timeout.connect(self.open_on_hold)
        self.held = False
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self.show_options)

    def show_options(self, pos):
        self.hold.stop()
        self.open_menu(self.mapToGlobal(pos))

    def open_on_hold(self):
        if self.isDown():
            self.held = True
            self.setDown(False)
            self.show_options(QPoint(self.width(), self.height() - 4))

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self.held = False
            if self.isDown():
                self.hold.start()

    def mouseMoveEvent(self, event):
        if not self.rect().contains(event.position().toPoint()):
            self.hold.stop()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.hold.stop()
            if self.held:
                self.held = False
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        x, y = self.width() - 5, self.height() - 5
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#c8beff"))
        painter.drawPolygon(QPolygon([QPoint(x - 7, y), QPoint(x, y - 7), QPoint(x, y)]))
        painter.end()


def tool_button(glyph: str, tooltip: str, callback, size: int = 32, *, menu=None) -> QToolButton:
    b = MenuToolButton(menu) if menu is not None else QToolButton()
    b.setObjectName("tool")
    b.setIcon(icon(glyph))
    b.setIconSize(QSize(20, 20))
    b.setToolTip(tooltip)
    b.setAccessibleName(tooltip)
    b.setFixedSize(size, size)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    b.clicked.connect(lambda checked=False: callback())
    return b


def pick_color(parent, title: str, value: str) -> str | None:
    c = QColorDialog.getColor(color(value), parent, title, QColorDialog.ColorDialogOption.ShowAlphaChannel)
    return c.name(QColor.NameFormat.HexArgb) if c.isValid() else None


DATA = Qt.ItemDataRole.UserRole


class LayerDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(180, 46)

    def paint(self, painter: QPainter, option, index):
        layer: Layer = index.data(DATA)
        if layer is None:
            return
        r = option.rect.adjusted(3, 2, -3, -2)
        y = r.center().y()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        selected = bool(option.state & option.state.State_Selected)
        fill = QColor("#443b66" if selected else "#292b3a")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(r, 6, 6)
        icon("eye" if layer.visible else "eyeoff", 16).paint(painter, QRect(r.left() + 6, y - 8, 16, 16))
        thumb = QRect(r.left() + 30, y - 14, 28, 28)
        painter.setBrush(QColor("#59517d" if selected else "#3e4055"))
        painter.drawRoundedRect(thumb, 5, 5)
        if layer.image is not None and layer.kind == "image":
            pix = layer.image.scaled(26, 26, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            painter.drawImage(thumb.center().x() - pix.width() // 2, y - pix.height() // 2, pix)
        else:
            icon(layer.kind, 17).paint(painter, QRect(thumb.x() + 6, y - 8, 17, 17))
        painter.setPen(QColor("#f3efff" if layer.visible else "#a3a6bb"))
        textrect = QRect(r.left() + 66, r.top() + 4, max(10, r.width() - 103), 18)
        painter.setFont(option.font)
        painter.drawText(textrect, Qt.AlignmentFlag.AlignVCenter, option.fontMetrics.elidedText(layer.name, Qt.TextElideMode.ElideRight, textrect.width()))
        font = QFont(option.font)
        font.setPixelSize(10)
        painter.setFont(font)
        painter.setPen(QColor("#bfc0d7"))
        painter.drawText(textrect.translated(0, 17), Qt.AlignmentFlag.AlignVCenter, f"{layer.kind.title()}  ·  {layer.opacity}%")
        icon("lock" if layer.locked else "unlock", 15, "#cfbfff" if layer.locked else "#8588a5").paint(painter, QRect(r.right() - 23, y - 7, 15, 15))
        painter.restore()


class LayerList(QListWidget):
    toggled = pyqtSignal(str, str)

    def __init__(self):
        super().__init__()
        self.setItemDelegate(LayerDelegate(self))
        self.setUniformItemSizes(True)
        self.setMinimumHeight(104)
        self.setAccessibleName("Layers")
        self.viewport().installEventFilter(self)

    def eventFilter(self, watched, event):
        if watched is self.viewport() and event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            item = self.itemAt(pos)
            if item:
                r = self.visualItemRect(item)
                field = "visible" if pos.x() - r.left() < 30 else "locked" if r.right() - pos.x() < 30 else ""
                if field:
                    self.toggled.emit(item.data(DATA).uid, field)
                    return True
        return super().eventFilter(watched, event)


class Inspector(QWidget):
    edited = pyqtSignal(str, object)
    edit_text = pyqtSignal()
    font_import = pyqtSignal()
    scrub_started = pyqtSignal(str)
    scrub_finished = pyqtSignal()
    shadow_preset = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("panel")
        self.loading = False
        self.fields = {}
        self.colors = {}
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(14, 12, 14, 10)
        head.addWidget(label("Properties", "panelTitle"))
        head.addStretch()
        self.kind = label("NO LAYER", "overline")
        head.addWidget(self.kind)
        col.addLayout(head)
        self.tabs = QTabWidget()
        col.addWidget(self.tabs, 1)
        self.empty = label("Select a layer to edit its properties.")
        self.empty.setContentsMargins(14, 0, 14, 12)
        col.addWidget(self.empty)

        layout = self.page("Layout")
        self.x = self.number(layout, "X position", "x", -1_000_000, 1_000_000, " px", decimal=True)
        self.y = self.number(layout, "Y position", "y", -1_000_000, 1_000_000, " px", decimal=True)
        self.number(layout, "Width scale", "scale_x", suffix="%")
        self.number(layout, "Height scale", "scale_y", suffix="%")
        self.number(layout, "Rotation", "angle", -360, 360, "°", decimal=True)
        flips = QHBoxLayout()
        flips.addWidget(self.check("Horizontal", "flip_x"))
        flips.addWidget(self.check("Vertical", "flip_y"))
        layout.addRow("Flip", flips)

        effects = self.page("Effects")
        self.combo(effects, "Blend mode", "blend", MODES)
        self.number(effects, "Opacity", "opacity", suffix="%")
        effects.addRow(self.check("Enable shadow", "shadow"))
        self.presets = QComboBox()
        self.presets.addItems(("Choose a preset…", *SHADOW_PRESETS))
        self.presets.activated.connect(self.apply_preset)
        effects.addRow("Shadow preset", self.presets)
        self.shadow_form, form = self.group(effects)
        self.combo(form, "Style", "shadow_style", SHADOW_STYLES)
        self.color_field(form, "Color", "shadow_color")
        self.number(form, "Strength", "shadow_opacity", suffix="%")
        self.number(form, "Blur", "shadow_blur", suffix=" px")
        self.number(form, "Offset X", "shadow_x", suffix=" px")
        self.number(form, "Offset Y", "shadow_y", suffix=" px")

        content = self.page("Content")
        self.text_box, text_form = self.group(content)
        text_form.addRow(button("Edit text…", "text", self.edit_text.emit))
        self.font = FontPicker()
        self.font.chosen.connect(lambda family: self.emit("family", family))
        self.fields["family"] = self.font
        text_form.addRow("Font", self.font)
        text_form.addRow(button("Import font…", "plus", self.font_import.emit))
        self.number(text_form, "Size", "font_size", suffix=" px")
        self.combo(text_form, "Alignment", "align", ("Auto", "Left", "Center", "Right"))
        styles = QHBoxLayout()
        styles.addWidget(self.check("Bold", "bold"))
        styles.addWidget(self.check("Italic", "italic"))
        text_form.addRow("Style", styles)
        self.color_field(text_form, "Text color", "fill")

        self.shape_box, shape_form = self.group(content)
        self.number(shape_form, "Width", "width", suffix=" px")
        self.number(shape_form, "Height", "height", suffix=" px")
        self.color_field(shape_form, "Fill", "fill")
        self.color_field(shape_form, "Stroke", "stroke")
        self.number(shape_form, "Stroke width", "stroke_width", suffix=" px")
        self.corner_radius = self.number(shape_form, "Corner radius", "radius", suffix=" px")
        self.corner_label = shape_form.labelForField(self.corner_radius)

        self.raster_box, raster_form = self.group(content)
        self.combo(raster_form, "Image effect", "effect", EFFECTS)
        self.effect_strength = self.number(raster_form, "Effect strength", "effect_strength", suffix="%")
        self.effect_label = raster_form.labelForField(self.effect_strength)
        self.fields["effect"].currentTextChanged.connect(self.show_effect_strength)
        self.number(raster_form, "Brightness", "brightness", suffix="%")
        self.number(raster_form, "Contrast", "contrast", suffix="%")
        self.number(raster_form, "Saturation", "saturation", suffix="%")
        raster_form.addRow(self.check("Grayscale", "grayscale"))
        self.load(None)

    def show_effect_strength(self, effect):
        self.effect_label.setVisible(effect != "None")
        self.effect_strength.setVisible(effect != "None")

    def page(self, name: str) -> QFormLayout:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("panelBody")
        form = QFormLayout(body)
        form.setContentsMargins(13, 10, 13, 12)
        form.setSpacing(7)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        scroll.setWidget(body)
        self.tabs.addTab(scroll, name)
        return form

    @staticmethod
    def group(outer: QFormLayout):
        widget = QWidget()
        form = QFormLayout(widget)
        form.setContentsMargins(0, 2, 0, 0)
        form.setSpacing(7)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        outer.addRow(widget)
        return widget, form

    def emit(self, field, value):
        if not self.loading:
            self.edited.emit(field, value)

    def apply_preset(self, index):
        if index > 0:
            name = self.presets.itemText(index)
            self.presets.setCurrentIndex(0)
            self.shadow_preset.emit(name)

    def number(self, form, title, field, lo=None, hi=None, suffix="", decimal=False):
        lo, hi = (lo, hi) if lo is not None else INT_RULES[field]
        b = ScrubDoubleSpin() if decimal else ScrubSpin()
        if decimal:
            b.setDecimals(1)
        b.setRange(lo, hi)
        b.setSuffix(suffix)
        b.scrub_started.connect(lambda: self.scrub_started.emit(field))
        b.scrub_finished.connect(self.scrub_finished.emit)
        b.valueChanged.connect(lambda v: self.emit(field, v))
        self.fields[field] = b
        form.addRow(title, b)
        return b

    def check(self, title, field):
        b = QCheckBox(title)
        b.toggled.connect(lambda v: self.emit(field, v))
        self.fields[field] = b
        return b

    def combo(self, form, title, field, choices):
        b = QComboBox()
        b.addItems(list(choices))
        b.currentTextChanged.connect(lambda v: self.emit(field, v))
        self.fields[field] = b
        form.addRow(title, b)

    def color_field(self, form, title, field):
        b = QPushButton()
        self.colors.setdefault(field, []).append(b)

        def clicked():
            new = pick_color(self, title, b.property("color"))
            if new:
                self.emit(field, new)

        b.clicked.connect(clicked)
        form.addRow(title, b)

    def load(self, layer: Layer | None):
        self.loading = True
        try:
            self.empty.setVisible(layer is None)
            self.tabs.setVisible(layer is not None)
            self.tabs.setEnabled(layer is not None and not layer.locked)
            self.kind.setText((layer.kind.upper() + ("  /  LOCKED" if layer.locked else "")) if layer else "NO LAYER")
            if layer is None:
                return
            self.shadow_form.setVisible(layer.shadow)
            self.text_box.setVisible(layer.kind == "text")
            self.shape_box.setVisible(layer.kind in SHAPES)
            self.raster_box.setVisible(layer.kind in RASTER)
            self.show_effect_strength(layer.effect)
            self.corner_radius.setVisible(layer.kind == "rectangle")
            self.corner_label.setVisible(layer.kind == "rectangle")
            for field, widget in self.fields.items():
                value = getattr(layer, field)
                if isinstance(widget, FontPicker):
                    widget.set_family(value)
                elif isinstance(widget, QComboBox):
                    widget.setCurrentText(value)
                elif isinstance(widget, QCheckBox):
                    widget.setChecked(value)
                else:
                    widget.setValue(value)
            for field, swatches in self.colors.items():
                value = getattr(layer, field)
                c = color(value)
                rgb = c.name()
                for b in swatches:
                    b.setText(f"{rgb.upper()}  ·  {round(c.alphaF()*100)}%")
                    b.setProperty("color", value)
                    b.setStyleSheet(f"border-left: 13px solid {rgb};")
        finally:
            self.loading = False
