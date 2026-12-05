from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from PyQt6.QtCore import QSettings, QSignalBlocker, QSize, Qt, QUrl
from PyQt6.QtGui import QAction, QDesktopServices, QFont, QFontDatabase, QImageWriter, QKeySequence
from PyQt6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QFrame, QHBoxLayout, QInputDialog, QListWidgetItem, QMainWindow,
    QMessageBox, QPlainTextEdit, QSizePolicy, QSplitter, QVBoxLayout, QWidget,
)

from .canvas import Canvas
from .controls import ScrubSpin
from .demo import demo_scene
from .engine import (
    MAX_LAYERS, MAX_SIDE, SHADOW_FIELDS, SHADOW_PRESETS, History, Layer, Renderer, Scene,
    check_size, color, data_root, export_image, load_image, load_project, save_project,
)
from .panels import DATA, Inspector, LayerList, button, label, pick_color, tool_button
from .theme import icon


TOOLS = {
    "move": ("Move / transform", "V", "Drag a layer or resize from a corner.  ·  Space: pan"),
    "brush": ("Brush", "B", "Paint on a separate layer."),
    "eraser": ("Eraser", "E", "Erase from the selected paint layer."),
    "crop": ("Crop", "C", "Drag the area to keep, then Apply crop."),
    "hand": ("Hand", "H", "Drag to pan.  ·  Scroll to zoom."),
}


class Editor(QMainWindow):
    def __init__(self, root: Path | None = None):
        super().__init__()
        self.root = Path(root) if root is not None else data_root()
        self.projects = self.root / "Projects"
        self.fonts = self.root / "Fonts"
        self.projects.mkdir(parents=True, exist_ok=True)
        self.fonts.mkdir(parents=True, exist_ok=True)
        self.settings = QSettings(str(self.root / "settings.ini"), QSettings.Format.IniFormat)
        self.system_families = QFontDatabase.families()
        self.registered: dict[Path, list[str]] = {}
        for path in self.fonts.iterdir():
            if path.is_file() and path.suffix.lower() in (".ttf", ".otf", ".ttc"):
                self.register_font(path)
        self.renderer = Renderer()
        self.history = History(Scene())
        self.path: Path | None = None
        self.document_name = "Untitled"
        self.actions: dict[str, QAction] = {}
        self.scrub = None
        self.setAcceptDrops(True)
        self.setMinimumSize(1050, 650)
        self.resize(1360, 880)
        self.make_menus()
        self.make_workspace()
        geometry = self.settings.value("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        self.sync(scene_changed=True, fit=True)
        self.tool_status("move")

    @property
    def scene(self) -> Scene:
        return self.history.scene

    def act(self, menu, key, title, fn, shortcut=None, glyph=None):
        action = QAction(title, self)
        if glyph:
            action.setIcon(icon(glyph, 16))
            action.setIconVisibleInMenu(True)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(lambda checked=False: fn())
        if menu is not None:
            menu.addAction(action)
        else:
            self.addAction(action)
        self.actions[key] = action

    def make_menus(self):
        f = self.menuBar().addMenu("&File")
        self.act(f, "new", "&New project…", self.new_project, "Ctrl+N", "new")
        self.act(f, "open", "&Open project…", self.open_project, "Ctrl+O", "open")
        self.act(f, "import", "Place images as layers…", self.import_images, "Ctrl+I", "image")
        f.addSeparator()
        self.act(f, "save", "&Save project", self.save, "Ctrl+S", "save")
        self.act(f, "save_as", "Save project &as…", lambda: self.save(True), "Ctrl+Shift+S", "save")
        self.act(f, "export", "&Export image…", self.export, "Ctrl+Alt+S", "export")
        f.addSeparator()
        self.act(f, "folder", "Open Photo Jerny folder", self.open_folder, glyph="folder")
        self.act(f, "exit", "E&xit", self.close, "Ctrl+Q", "exit")

        e = self.menuBar().addMenu("&Edit")
        self.act(e, "undo", "&Undo", lambda: self.step_history(False), "Ctrl+Z", "undo")
        self.act(e, "redo", "&Redo", lambda: self.step_history(True), "Ctrl+Shift+Z", "redo")
        self.actions["redo"].setShortcuts([QKeySequence("Ctrl+Shift+Z"), QKeySequence("Ctrl+Y")])
        e.addSeparator()
        self.act(e, "paste", "Paste image as layer", self.paste, "Ctrl+V", "paste")

        im = self.menuBar().addMenu("&Image")
        self.act(im, "canvas_size", "Canvas size…", self.canvas_size, glyph="fit")
        self.act(im, "crop", "Crop tool", lambda: self.switch_tool("crop"), glyph="crop")

        lay = self.menuBar().addMenu("&Layer")
        self.act(lay, "image_layer", "Place images…", self.import_images, glyph="image")
        self.act(lay, "paint_layer", "New paint layer", self.new_paint, glyph="paint")
        self.act(lay, "text", "New text layer…", self.new_text, "T", "text")
        self.act(lay, "rectangle", "New rectangle", lambda: self.new_shape("rectangle"), glyph="rectangle")
        self.act(lay, "ellipse", "New ellipse", lambda: self.new_shape("ellipse"), glyph="ellipse")
        lay.addSeparator()
        self.act(lay, "duplicate", "Duplicate layer", self.duplicate, "Ctrl+J", "copy")
        self.act(lay, "rename", "Rename layer…", self.rename, "F2", "edit")
        self.act(lay, "delete", "Delete layer", self.delete, "Delete", "trash")
        self.act(lay, "raise", "Move layer up", lambda: self.reorder(1), "Ctrl+Up", "up")
        self.act(lay, "lower", "Move layer down", lambda: self.reorder(-1), "Ctrl+Down", "down")

        type_menu = self.menuBar().addMenu("&Type")
        self.act(type_menu, "edit_text", "Edit layer text…", self.edit_text, glyph="edit")
        self.act(type_menu, "font", "Import font…", self.import_fonts, glyph="text")
        v = self.menuBar().addMenu("&View")
        self.act(v, "fit", "Fit canvas", lambda: self.canvas.fit(), "Ctrl+0", "fit")
        self.act(v, "one", "Actual pixels (100%)", lambda: self.canvas.set_zoom(1), "Ctrl+1", "rectangle")
        self.act(v, "zoom_in", "Zoom in", lambda: self.canvas.set_zoom(self.canvas.scale * 1.25), "Ctrl+=", "plus")
        self.act(v, "zoom_out", "Zoom out", lambda: self.canvas.set_zoom(self.canvas.scale / 1.25), "Ctrl+-", "minus")
        v.addSeparator()
        self.act(v, "snap", "Snap to canvas guides", lambda: None, glyph="snap")
        self.actions["snap"].setCheckable(True)
        help_menu = self.menuBar().addMenu("&Help")
        self.act(help_menu, "demo", "Open layered demo", self.open_demo, glyph="image")
        self.act(help_menu, "about", "About Photo Jerny", self.about, glyph="info")
        for key, (title, shortcut, _) in TOOLS.items():
            self.act(None, f"tool_{key}", title, lambda t=key: self.switch_tool(t), shortcut)
        self.act(None, "cancel", "Cancel tool gesture", lambda: self.canvas.cancel(), "Esc")

    @staticmethod
    def bar(name: str, margins: tuple[int, int, int, int], spacing: int = 9):
        frame = QFrame()
        frame.setObjectName(name)
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(*margins)
        layout.setSpacing(spacing)
        return frame, layout

    def make_workspace(self):
        root = QWidget()
        main = QVBoxLayout(root)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        header, h = self.bar("header", (13, 10, 14, 10), 10)
        logo = label("", "logo")
        logo.setFixedSize(36, 36)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setPixmap(icon("brand", 23, "#ffffff").pixmap(23, 23))
        h.addWidget(logo)
        brand = QVBoxLayout()
        brand.setSpacing(0)
        brand.addWidget(label("Photo Jerny", "brand"))
        brand.addWidget(label("LAYERED PHOTO EDITOR", "tag"))
        h.addLayout(brand)
        h.addStretch(1)
        for key, glyph in (("undo", "undo"), ("redo", "redo")):
            b = tool_button(glyph, self.actions[key].text().replace("&", ""), self.actions[key].trigger)
            self.actions[key].changed.connect(lambda a=self.actions[key], w=b: w.setEnabled(a.isEnabled()))
            h.addWidget(b)
        h.addSpacing(8)
        h.addWidget(button("Open", "open", self.open_project))
        h.addWidget(button("Save", "save", self.save))
        h.addWidget(button("Export", "export", self.export, primary=True))
        main.addWidget(header)

        workspace = QHBoxLayout()
        workspace.setSpacing(0)
        main.addLayout(workspace, 1)
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(58)
        r = QVBoxLayout(rail)
        r.setContentsMargins(8, 10, 8, 10)
        r.setSpacing(6)
        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)
        self.tool_buttons = {}
        for key, (title, shortcut, _) in TOOLS.items():
            b = tool_button(key, f"{title} ({shortcut})", lambda t=key: self.switch_tool(t), 40)
            b.setCheckable(True)
            self.tool_group.addButton(b)
            self.tool_buttons[key] = b
            r.addWidget(b)
        r.addSpacing(12)
        for key, glyph in (("import", "image"), ("text", "text"), ("rectangle", "rectangle"), ("ellipse", "ellipse")):
            r.addWidget(tool_button(glyph, self.actions[key].text().replace("&", ""), self.actions[key].trigger, 40))
        r.addStretch(1)
        workspace.addWidget(rail)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        workspace.addWidget(split, 1)
        middle = QWidget()
        mv = QVBoxLayout(middle)
        mv.setContentsMargins(0, 0, 0, 0)
        mv.setSpacing(0)
        context, ctx = self.bar("context", (13, 7, 13, 7))
        self.doc_title = label("Untitled", "docTitle")
        self.doc_title.setMaximumWidth(170)
        self.doc_title.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.doc_title.setMinimumWidth(0)
        self.dims = label("", "chip")
        ctx.addWidget(self.doc_title)
        ctx.addWidget(self.dims)
        ctx.addStretch(1)
        self.tool_name = label("", "overline")
        ctx.addWidget(self.tool_name)
        self.brush_spin = ScrubSpin()
        self.brush_spin.setRange(1, 256)
        self.brush_spin.setSuffix(" px")
        self.brush_spin.setValue(24)
        self.brush_spin.valueChanged.connect(lambda value: setattr(self.canvas, "brush_size", value))
        ctx.addWidget(self.brush_spin)
        self.brush_swatch = button("Brush color", "brush", self.choose_brush)
        self.brush_swatch.setStyleSheet("border-left: 10px solid #a9a2ff;")
        ctx.addWidget(self.brush_swatch)
        self.apply_crop_button = button("Apply crop", "check", self.apply_crop)
        self.apply_crop_button.setEnabled(False)
        ctx.addWidget(self.apply_crop_button)
        self.snap_button = tool_button("snap", "Snap to canvas center and edges · Hold Alt while moving to bypass", self.actions["snap"].trigger)
        self.snap_button.setCheckable(True)
        ctx.addWidget(self.snap_button)
        mv.addWidget(context)
        self.canvas = Canvas(self.renderer)
        self.actions["snap"].toggled.connect(self.set_snap)
        snap = self.settings.value("canvas/snap", False, type=bool)
        if snap:
            self.actions["snap"].setChecked(True)
        self.canvas.selected.connect(self.select)
        self.canvas.committed.connect(self.commit)
        self.canvas.refreshed.connect(self.sync)
        self.canvas.error.connect(self.notice)
        self.canvas.crop_ready.connect(self.apply_crop_button.setEnabled)
        mv.addWidget(self.canvas, 1)
        footer, fv = self.bar("foot", (12, 5, 8, 5), 6)
        self.status = label("")
        fv.addWidget(self.status, 1)
        fv.addWidget(tool_button("minus", "Zoom out", self.actions["zoom_out"].trigger, 27))
        self.zoom = QComboBox()
        self.zoom.addItems(["Fit", "25%", "50%", "100%", "200%", "400%"])
        self.zoom.setEditable(True)
        self.zoom.lineEdit().setReadOnly(True)
        self.zoom.setFixedWidth(88)
        self.zoom.activated.connect(self.set_zoom_choice)
        self.canvas.zoomed.connect(lambda s: self.zoom.setEditText(f"{s * 100:.1f}%".replace(".0%", "%")))
        fv.addWidget(self.zoom)
        fv.addWidget(tool_button("plus", "Zoom in", self.actions["zoom_in"].trigger, 27))
        fv.addWidget(button("Fit", "fit", self.canvas.fit))
        mv.addWidget(footer)
        split.addWidget(middle)

        sidebar = QSplitter(Qt.Orientation.Vertical)
        sidebar.setObjectName("side")
        sidebar.setChildrenCollapsible(False)
        sidebar.setMinimumWidth(313)
        sidebar.setMaximumWidth(475)
        layers_pane = QWidget()
        layers_pane.setObjectName("panel")
        lv = QVBoxLayout(layers_pane)
        lv.setContentsMargins(11, 11, 11, 8)
        lv.setSpacing(8)
        panel_head = QHBoxLayout()
        panel_head.addWidget(label("Layers", "panelTitle"))
        panel_head.addStretch()
        self.layer_count = label("0 LAYERS", "overline")
        panel_head.addWidget(self.layer_count)
        lv.addLayout(panel_head)
        self.layers = LayerList()
        self.layers.currentItemChanged.connect(lambda item, _: self.select(item.data(DATA).uid if item else ""))
        self.layers.itemDoubleClicked.connect(lambda item: self.edit_text() if item.data(DATA).kind == "text" else self.rename())
        self.layers.toggled.connect(self.toggle_layer)
        lv.addWidget(self.layers, 1)
        layer_buttons = QHBoxLayout()
        layer_buttons.addWidget(button("Add images", "image", self.import_images), 1)
        self.layer_tools = {}
        for key, glyph, tip in (("raise", "up", "Move layer up"), ("lower", "down", "Move layer down"), ("delete", "trash", "Delete layer")):
            b = tool_button(glyph, tip, self.actions[key].trigger)
            self.layer_tools[key] = b
            layer_buttons.addWidget(b)
        lv.addLayout(layer_buttons)
        sidebar.addWidget(layers_pane)
        self.inspector = Inspector()
        self.inspector.setMinimumHeight(187)
        self.inspector.edited.connect(self.edit_field)
        self.inspector.scrub_started.connect(self.start_scrub)
        self.inspector.scrub_finished.connect(self.finish_scrub)
        self.inspector.shadow_preset.connect(self.apply_shadow_preset)
        self.inspector.edit_text.connect(self.edit_text)
        self.inspector.font_import.connect(self.import_fonts)
        self.inspector.font.favorites = set(self.settings.value("fonts/favorites", [], type=list))
        self.inspector.font.favorites_changed.connect(self.save_favorites)
        self.update_font_catalog()
        sidebar.addWidget(self.inspector)
        sidebar.setSizes([306, 435])
        sidebar.setStretchFactor(1, 1)
        split.addWidget(sidebar)
        split.setSizes([975, 325])
        split.setStretchFactor(0, 1)
        self.setCentralWidget(root)

    def notice(self, text: str):
        self.status.setText(text)
        self.status.setToolTip(text)

    def warn(self, title, error):
        QMessageBox.warning(self, title, str(error) or type(error).__name__)

    def sync(self, scene_changed: bool = False, fit: bool = False, inspect: bool = True):
        if scene_changed:
            self.renderer.clear()
            self.canvas.show_scene(self.scene, fit)
        else:
            self.canvas.update()
        current = self.scene.current()
        layers = list(reversed(self.scene.layers))
        old = self.layers.verticalScrollBar().value()
        with QSignalBlocker(self.layers):
            current_ids = [self.layers.item(i).data(DATA).uid for i in range(self.layers.count())]
            if current_ids != [layer.uid for layer in layers]:
                self.layers.clear()
                for layer in layers:
                    item = QListWidgetItem()
                    item.setData(DATA, layer)
                    self.layers.addItem(item)
            row = -1
            for i, layer in enumerate(layers):
                item = self.layers.item(i)
                item.setData(DATA, layer)
                item.setToolTip(f"{layer.name}\nClick the eye to hide or show; click the lock to protect edits.")
                item.setData(Qt.ItemDataRole.AccessibleTextRole, layer.name)
                if current is layer:
                    row = i
            self.layers.setCurrentRow(row)
            self.layers.verticalScrollBar().setValue(old)
            self.layers.viewport().update()
        if inspect:
            self.inspector.load(current)
        self.layer_count.setText(f"{len(layers)} {'LAYER' if len(layers) == 1 else 'LAYERS'}")
        self.dims.setText(f"{self.scene.width} × {self.scene.height} px")
        title = self.path.stem if self.path else self.document_name
        self.doc_title.setText(title + (" *" if self.history.dirty else ""))
        self.doc_title.setToolTip(str(self.path) if self.path else title)
        self.setWindowTitle(f"{title}{' *' if self.history.dirty else ''} — Photo Jerny")
        for key, enabled in {
            "undo": bool(self.history.previous), "redo": bool(self.history.following),
            "rename": bool(current and not current.locked), "duplicate": bool(current and len(layers) < MAX_LAYERS),
            "delete": bool(current and not current.locked), "raise": row > 0 and not current.locked,
            "lower": 0 <= row < len(layers)-1 and not current.locked,
            "edit_text": bool(current and current.kind == "text" and not current.locked),
        }.items():
            self.actions[key].setEnabled(enabled)
            if key in self.layer_tools:
                self.layer_tools[key].setEnabled(enabled)

    def select(self, uid: str):
        if uid != self.scene.active:
            self.scene.active = uid
            self.history.last_key = None
            self.sync()

    def commit(self, before: Scene, key=None, inspect=True, fit=False):
        self.history.record(before, key)
        if fit:
            self.canvas.fit()
        self.sync(inspect=inspect)

    def step_history(self, redo: bool):
        self.canvas.cancel()
        size = self.scene.width, self.scene.height
        if redo:
            self.history.redo()
        else:
            self.history.undo()
        self.sync(scene_changed=True, fit=(self.scene.width, self.scene.height) != size)

    def switch_tool(self, name: str):
        self.canvas.set_tool(name)
        self.tool_status(name)
        self.canvas.setFocus()

    def tool_status(self, name):
        title, _, tip = TOOLS[name]
        self.tool_buttons[name].setChecked(True)
        self.tool_name.setText(title.upper())
        self.brush_spin.setVisible(name in ("brush", "eraser"))
        self.brush_swatch.setVisible(name == "brush")
        self.apply_crop_button.setVisible(name == "crop")
        self.notice(tip)

    def choose_brush(self):
        value = pick_color(self, "Brush color", self.canvas.brush_color.name(self.canvas.brush_color.NameFormat.HexArgb))
        if value:
            self.canvas.brush_color = color(value)
            self.brush_swatch.setStyleSheet(f"border-left: 10px solid {color(value).name()};")

    def set_zoom_choice(self, index: int):
        text = self.zoom.itemText(index)
        if text == "Fit":
            self.canvas.fit()
        elif text:
            self.canvas.set_zoom(float(text.strip("%")) / 100)

    def set_snap(self, enabled):
        self.snap_button.setChecked(enabled)
        self.canvas.set_snap(enabled)
        self.settings.setValue("canvas/snap", enabled)

    def start_scrub(self, field):
        layer = self.scene.current()
        if layer and not layer.locked:
            self.scrub = (self.scene.copy(), layer.uid, field, getattr(layer, field))

    def finish_scrub(self):
        if self.scrub is None:
            return
        before, uid, field, initial = self.scrub
        self.scrub = None
        layer = self.scene.current()
        if layer and layer.uid == uid and getattr(layer, field) != initial:
            self.commit(before, inspect=False)

    def apply_shadow_preset(self, name):
        layer = self.scene.current()
        if not layer or layer.locked:
            return
        before = self.scene.copy()
        layer.shadow = True
        for field, value in zip(SHADOW_FIELDS, SHADOW_PRESETS[name]):
            setattr(layer, field, value)
        self.commit(before)

    def edit_field(self, field: str, value):
        layer = self.scene.current()
        if not layer or layer.locked or getattr(layer, field) == value:
            return
        scrubbing = self.scrub is not None and self.scrub[1:3] == (layer.uid, field)
        before = None if scrubbing else self.scene.copy()
        previous = getattr(layer, field)
        setattr(layer, field, value)
        try:
            if field in ("width", "height"):
                check_size(layer.width, layer.height)
            if layer.kind == "text" and field in ("text", "font_size", "bold", "italic", "family", "align"):
                self.renderer.text_layout(layer)
        except (ValueError, MemoryError) as exc:
            setattr(layer, field, previous)
            if scrubbing:
                self.notice(str(exc))
            else:
                self.sync()
                self.warn("Invalid layer property", exc)
            return
        if scrubbing:
            self.canvas.update()
        else:
            self.commit(before, (layer.uid, field), inspect=field in ("shadow", "fill", "stroke", "shadow_color", "family"))

    def toggle_layer(self, uid, field):
        layer = next((l for l in self.scene.layers if l.uid == uid), None)
        if layer:
            before = self.scene.copy()
            setattr(layer, field, not getattr(layer, field))
            self.commit(before)

    def add(self, layers: list[Layer]):
        if not layers:
            return False
        if len(layers) + len(self.scene.layers) > MAX_LAYERS:
            self.warn("Layer limit", f"A project can contain up to {MAX_LAYERS} layers.")
            return False
        before = self.scene.copy()
        for layer in layers:
            self.scene.add(layer)
        self.commit(before)
        return True

    def center(self, layer: Layer, auto_fit: bool = False):
        rect = self.renderer.bounds(layer)
        layer.x = round((self.scene.width - rect.width()) / 2, 1)
        layer.y = round((self.scene.height - rect.height()) / 2, 1)
        if auto_fit:
            scale = min(1.0, self.scene.width / rect.width(), self.scene.height / rect.height())
            layer.scale_x = layer.scale_y = max(5, int(scale * 100))
        return layer

    def import_images(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Place images as layers", str(self.root),
            "Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.tif *.tiff *.ico);;All files (*)")
        self.place(paths)

    def place(self, paths: list[str]):
        stack = []
        failed = []
        for path in paths:
            if len(stack) + len(self.scene.layers) >= MAX_LAYERS:
                failed.append("Layer limit reached. Some files were not added.")
                break
            try:
                img = load_image(path)
                stack.append(self.center(Layer("image", Path(path).stem[:255], image=img), True))
            except (ValueError, MemoryError) as exc:
                failed.append(f"{Path(path).name}: {exc}")
        if self.add(stack):
            self.switch_tool("move")
            self.notice(f"Added {len(stack)} {'image' if len(stack) == 1 else 'images'} as independent layers.")
        if failed:
            self.warn("Some images could not be placed", "\n".join(failed[:7]))

    def paste(self):
        img = QApplication.clipboard().image()
        if img.isNull():
            self.notice("No image on the clipboard.")
            return
        try:
            check_size(img.width(), img.height())
            layer = Layer("image", "Clipboard image", image=img.convertToFormat(img.Format.Format_ARGB32_Premultiplied))
            if self.add([self.center(layer, True)]):
                self.switch_tool("move")
        except ValueError as exc:
            self.warn("Cannot paste image", exc)

    def new_paint(self):
        from .engine import blank
        if len(self.scene.layers) >= MAX_LAYERS:
            self.notice("Layer limit reached.")
            return
        try:
            if self.add([Layer("paint", "Paint strokes", image=blank(self.scene.width, self.scene.height))]):
                self.switch_tool("brush")
        except ValueError as exc:
            self.warn("Cannot create paint layer", exc)

    def text_dialog(self, prompt: str, text: str = "") -> str | None:
        dialog = QDialog(self)
        dialog.setWindowTitle(prompt)
        dialog.resize(460, 235)
        layout = QVBoxLayout(dialog)
        layout.addWidget(label("Multiline text · Persian and mixed-direction text supported"))
        editor = QPlainTextEdit(text)
        editor.setPlaceholderText("Type your text / متن خود را بنویسید")
        layout.addWidget(editor)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.rejected.connect(dialog.reject)

        def accept():
            value = editor.toPlainText()
            if not value.strip():
                self.warn("Text is empty", "Enter some text or cancel the dialog.")
            elif len(value) > 1000:
                self.warn("Text is too long", "Each text layer can hold up to 1000 characters.")
            else:
                dialog.accept()

        buttons.accepted.connect(accept)
        layout.addWidget(buttons)
        editor.setFocus()
        return editor.toPlainText() if dialog.exec() == QDialog.DialogCode.Accepted else None

    def new_text(self):
        text = self.text_dialog("New text layer")
        if text is None:
            return
        families = QFontDatabase.families()
        family = next((f for f in ("Tahoma", "DejaVu Sans", "Segoe UI") if f in families), QFont().defaultFamily())
        layer = Layer("text", text.strip().splitlines()[0][:72], text=text, family=family, fill="#fff7f5ff", font_size=max(4, min(64, self.scene.height // 8)))
        try:
            if self.add([self.center(layer, True)]):
                self.switch_tool("move")
                self.inspector.tabs.setCurrentIndex(2)
        except (ValueError, MemoryError) as exc:
            self.renderer.text.pop(layer.uid, None)
            self.warn("Cannot create text layer", exc)

    def edit_text(self):
        layer = self.scene.current()
        if layer and layer.kind == "text" and not layer.locked:
            new = self.text_dialog("Edit layer text", layer.text)
            if new is not None:
                self.edit_field("text", new)

    def new_shape(self, kind: str):
        w, h = max(1, self.scene.width // 3), max(1, self.scene.height // 4)
        layer = Layer(kind, kind.title(), width=w, height=h, radius=18)
        try:
            if self.add([self.center(layer)]):
                self.switch_tool("move")
                self.inspector.tabs.setCurrentIndex(2)
        except ValueError as exc:
            self.warn("Cannot create shape", exc)

    def duplicate(self):
        layer = self.scene.current()
        if layer:
            import uuid
            copy = layer.clone()
            copy.uid = uuid.uuid4().hex
            copy.name = (copy.name[:250] + " copy")
            copy.x, copy.y = min(1_000_000, copy.x + 16), min(1_000_000, copy.y + 16)
            copy.locked = False
            self.add([copy])

    def rename(self):
        layer = self.scene.current()
        if not layer or layer.locked:
            return
        name, confirmed = QInputDialog.getText(self, "Rename layer", "Name", text=layer.name)
        if confirmed and name.strip():
            self.edit_field("name", name.strip()[:255])

    def delete(self):
        layer = self.scene.current()
        if layer is None or layer.locked:
            return
        before = self.scene.copy()
        index = next(i for i, l in enumerate(self.scene.layers) if l.uid == layer.uid)
        self.scene.layers.pop(index)
        self.scene.active = self.scene.layers[max(0, index - 1)].uid if self.scene.layers else ""
        self.commit(before)

    def reorder(self, direction):
        layer = self.scene.current()
        if not layer or layer.locked:
            return
        idx = next(i for i, l in enumerate(self.scene.layers) if l.uid == layer.uid)
        other = idx + direction
        if 0 <= other < len(self.scene.layers):
            before = self.scene.copy()
            stack = self.scene.layers
            stack[idx], stack[other] = stack[other], stack[idx]
            self.commit(before)

    def size_dialog(self, title: str):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        form = QFormLayout(dialog)
        w, h = ScrubSpin(), ScrubSpin()
        for widget, value in ((w, self.scene.width), (h, self.scene.height)):
            widget.setRange(1, MAX_SIDE)
            widget.setValue(value)
            widget.setSuffix(" px")
        form.addRow("Width", w)
        form.addRow("Height", h)
        form.addRow(label("Limit: 32 megapixels"))
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.rejected.connect(dialog.reject)

        def accept():
            try:
                check_size(w.value(), h.value())
            except ValueError as exc:
                self.warn("Invalid canvas size", exc)
                return
            dialog.accept()

        b.accepted.connect(accept)
        form.addRow(b)
        return (w.value(), h.value()) if dialog.exec() == QDialog.DialogCode.Accepted else None

    def apply_crop(self):
        r = self.canvas.crop_rect
        if not r.isEmpty():
            x, y, w, h = (round(v) for v in (r.x(), r.y(), r.width(), r.height()))
            before = self.scene.copy()
            self.scene.crop(x, y, w, h)
            self.canvas.cancel()
            self.commit(before, fit=True)
            self.switch_tool("move")
            self.notice("Canvas cropped. Image layer pixels outside the canvas are retained.")

    def canvas_size(self):
        size = self.size_dialog("Canvas size (anchored top left)")
        if size and size != (self.scene.width, self.scene.height):
            before = self.scene.copy()
            self.scene.crop(0, 0, *size)
            self.canvas.cancel()
            self.commit(before, fit=True)

    def ok_replace(self) -> bool:
        if not self.history.dirty:
            return True
        d = QMessageBox.question(self, "Save changes?", "Save changes to this project before continuing?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save)
        return d == QMessageBox.StandardButton.Discard or (d == QMessageBox.StandardButton.Save and self.save())

    def install_scene(self, scene: Scene, path: Path | None = None, title: str = "Untitled"):
        self.canvas.cancel()
        self.history = History(scene)
        self.path, self.document_name = path, title
        self.sync(scene_changed=True, fit=True)
        self.switch_tool("move")

    def new_project(self):
        size = self.size_dialog("New project")
        if size and self.ok_replace():
            self.install_scene(Scene(*size))

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open Photo Jerny project", str(self.projects), "Photo Jerny project (*.pjerny)")
        if path:
            self.open_path(Path(path))

    def open_path(self, path: Path):
        if self.ok_replace():
            try:
                scene = load_project(path, Renderer())
            except Exception as exc:
                self.warn("Cannot open project", exc)
                return
            self.install_scene(scene, path)
            self.notice(f"Opened {path.name}")

    def save(self, save_as: bool = False) -> bool:
        self.canvas.cancel()
        path = self.path
        if save_as or not path:
            proposed = path if path else self.projects / f"{self.document_name}.pjerny"
            name, _ = QFileDialog.getSaveFileName(self, "Save editable project", str(proposed), "Photo Jerny project (*.pjerny)")
            if not name:
                return False
            path = Path(name)
            if path.suffix.lower() != ".pjerny":
                path = self.append_ext(path, ".pjerny")
                if path is None:
                    return False
        try:
            save_project(path, self.scene)
        except Exception as exc:
            self.warn("Cannot save project", exc)
            return False
        self.path = path
        self.history.mark_saved()
        self.sync()
        self.notice(f"Saved {path.name}")
        return True

    def append_ext(self, path: Path, ext: str) -> Path | None:
        path = path.with_name(path.name + ext)
        if path.exists() and QMessageBox.question(self, "Replace existing file?", f"Replace {path.name}?") != QMessageBox.StandardButton.Yes:
            return None
        return path

    def export(self):
        formats = [bytes(f).decode("ascii") for f in QImageWriter.supportedImageFormats()]
        choices = {"PNG — transparency (*.png)": ("png", (".png",))}
        if "jpeg" in formats:
            choices["JPEG — white background (*.jpg *.jpeg)"] = ("jpeg", (".jpg", ".jpeg"))
        if "webp" in formats:
            choices["WebP — transparency (*.webp)"] = ("webp", (".webp",))
        if "bmp" in formats:
            choices["BMP — white background (*.bmp)"] = ("bmp", (".bmp",))
        base = self.path.stem if self.path else self.document_name
        name, choice = QFileDialog.getSaveFileName(self, "Export flattened image", str(self.projects / base), ";;".join(choices))
        if not name:
            return
        fmt, suffixes = choices.get(choice, ("png", (".png",)))
        path = Path(name)
        if path.suffix.lower() not in suffixes:
            path = self.append_ext(path, suffixes[0])
            if path is None:
                return
        quality = 94
        if fmt in ("jpeg", "webp"):
            quality, ok = QInputDialog.getInt(self, "Export quality", "Quality (0–100)", 94, 0, 100)
            if not ok:
                return
        try:
            export_image(path, self.scene, self.renderer, fmt, quality)
        except Exception as exc:
            self.warn("Cannot export image", exc)
            return
        self.notice(f"Exported {path.name} · {self.scene.width} × {self.scene.height} px")

    def save_favorites(self, families):
        self.settings.setValue("fonts/favorites", families)
        self.settings.sync()

    def update_font_catalog(self):
        imported = {family for families in self.registered.values() for family in families}
        self.inspector.font.set_catalog(self.system_families, imported)

    def register_font(self, path: Path) -> list[str]:
        path = path.resolve()
        if path in self.registered:
            return self.registered[path]
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id < 0:
            return []
        families = QFontDatabase.applicationFontFamilies(font_id)
        self.registered[path] = families
        return families

    def import_fonts(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Import fonts into Photo Jerny", str(self.root),
            "Font files (*.ttf *.otf *.ttc)")
        added = []
        failed = []
        self.inspector.loading = True
        try:
            for path in map(Path, paths):
                try:
                    if path.suffix.lower() not in (".ttf", ".otf", ".ttc") or path.stat().st_size > 64 * 1024**2:
                        raise ValueError("Choose a font file under 64 MB.")
                    hexdigest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
                    destination = self.fonts / (hexdigest + "-" + path.stem[:100] + path.suffix.lower())
                    copied = not destination.exists()
                    if copied:
                        shutil.copy2(path, destination)
                    families = self.register_font(destination)
                    if not families:
                        if copied:
                            destination.unlink()
                        raise ValueError("Qt could not load this font.")
                    added.extend(families)
                except (OSError, ValueError) as exc:
                    failed.append(f"{path.name}: {exc}")
        finally:
            self.inspector.loading = False
        if added:
            self.renderer.clear()
            self.update_font_catalog()
            layer = self.scene.current()
            if layer and layer.kind == "text" and not layer.locked:
                self.edit_field("family", added[0])
            self.sync()
            self.notice("Font available: " + ", ".join(dict.fromkeys(added)))
        if failed:
            self.warn("Some fonts were not imported", "\n".join(failed[:7]))

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.root)))

    def open_demo(self):
        if self.ok_replace():
            self.install_scene(demo_scene(), title="Afterlight — Demo")
            self.inspector.tabs.setCurrentIndex(1)
            self.notice("Layered demo · Try the text shadow or rearrange the layers.")

    def about(self):
        QMessageBox.about(self, "Photo Jerny", "<b>Photo Jerny</b><br>Layered photo editing with PyQt6.<br><br>Save as <b>.pjerny</b> to preserve layers. Use <b>Export</b> for shareable images.")

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if not paths:
            return
        event.acceptProposedAction()
        if len(paths) == 1 and Path(paths[0]).suffix.lower() == ".pjerny":
            self.open_path(Path(paths[0]))
        else:
            self.place(paths)

    def closeEvent(self, event):
        if self.ok_replace():
            self.settings.setValue("window/geometry", self.saveGeometry())
            event.accept()
        else:
            event.ignore()
