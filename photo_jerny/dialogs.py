from __future__ import annotations

from PyQt6.QtCore import QSignalBlocker
from PyQt6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel

from .controls import ScrubSpin
from .engine import MAX_SIDE, check_size
from .exporting import FORMATS, available_formats


CANVAS_PRESETS = (
    ("HD", 1280, 720),
    ("Full HD", 1920, 1080),
    ("QHD", 2560, 1440),
    ("4K UHD", 3840, 2160),
    ("Instagram post · Square", 1080, 1080),
    ("Instagram post · Portrait (4:5)", 1080, 1350),
    ("Instagram post · Portrait (3:4)", 1080, 1440),
    ("Stories / Reels / Shorts · Vertical", 1080, 1920),
    ("YouTube banner", 2560, 1440),
    ("YouTube thumbnail", 1280, 720),
)


class CanvasSizeOptions(QDialog):
    def __init__(self, parent, title, width, height):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(440)
        form = QFormLayout(self)
        self.preset = QComboBox()
        self.preset.addItem("Custom")
        for name, w, h in CANVAS_PRESETS:
            self.preset.addItem(f"{name} — {w} × {h}", (w, h))
        form.addRow("Preset", self.preset)
        self.width_spin, self.height_spin = ScrubSpin(), ScrubSpin()
        for title, widget, value in (("Width", self.width_spin, width), ("Height", self.height_spin, height)):
            widget.setRange(1, MAX_SIDE)
            widget.setValue(value)
            widget.setSuffix(" px")
            widget.valueChanged.connect(self.on_dimensions_changed)
            form.addRow(title, widget)
        self.details = QLabel()
        self.details.setWordWrap(True)
        form.addRow(self.details)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.preset.currentIndexChanged.connect(self.apply_preset)
        self.on_dimensions_changed()

    def values(self):
        return self.width_spin.value(), self.height_spin.value()

    def apply_preset(self):
        size = self.preset.currentData()
        if size is not None:
            with QSignalBlocker(self.width_spin), QSignalBlocker(self.height_spin):
                self.width_spin.setValue(size[0])
                self.height_spin.setValue(size[1])
            self.validate_size()

    def on_dimensions_changed(self):
        if self.preset.currentData() != self.values():
            with QSignalBlocker(self.preset):
                self.preset.setCurrentIndex(max(0, self.preset.findData(self.values())))
        self.validate_size()

    def validate_size(self):
        try:
            check_size(*self.values())
        except ValueError as exc:
            self.details.setText(str(exc))
            self.ok.setEnabled(False)
        else:
            self.details.setText("Canvas limit: 8192 px per side and 32 megapixels.")
            self.ok.setEnabled(True)


class ExportOptions(QDialog):
    def __init__(self, parent, preferred="PNG"):
        super().__init__(parent)
        self.setWindowTitle("Export image · Settings")
        self.setMinimumWidth(400)
        form = QFormLayout(self)
        self.format = QComboBox()
        for fmt in available_formats():
            self.format.addItem(FORMATS[fmt][0], fmt)
        index = self.format.findData(preferred)
        if index >= 0:
            self.format.setCurrentIndex(index)
        form.addRow("Format", self.format)
        self.details = QLabel()
        self.details.setWordWrap(True)
        form.addRow(self.details)
        self.quality = ScrubSpin()
        self.quality.setRange(0, 100)
        self.quality.setValue(94)
        form.addRow("Quality", self.quality)
        self.quality_label = form.labelForField(self.quality)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Choose file…")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.format.currentIndexChanged.connect(self.update_format)
        self.update_format()

    def update_format(self):
        fmt = self.format.currentData()
        self.details.setText(FORMATS[fmt][2])
        lossy = fmt in ("JPEG", "WEBP")
        self.quality.setVisible(lossy)
        self.quality_label.setVisible(lossy)

    def values(self):
        return self.format.currentData(), self.quality.value()
