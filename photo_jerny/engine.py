from __future__ import annotations

import json
import math
import os
import tempfile
import time
import unicodedata
import uuid
import zipfile
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageOps
from PyQt6.QtCore import QByteArray, QBuffer, QIODevice, QPointF, QRectF, QStandardPaths, Qt
from PyQt6.QtGui import (
    QColor, QFont, QFontMetricsF, QImage, QImageReader,
    QPainter, QPen, QPolygonF, QTextLayout, QTextOption, QTransform,
)

from .effects import EFFECTS, apply_effect

MAX_SIDE = 8192
MAX_PIXELS = 32_000_000
MAX_LAYERS = 100
MAX_ARCHIVE = 512 * 1024**2
SHAPES = {"rectangle": "Rectangle", "ellipse": "Ellipse", "triangle": "Triangle", "diamond": "Diamond", "star": "Star"}
KINDS = ("image", "paint", "text", *SHAPES)
MODES = {label: getattr(QPainter.CompositionMode, "CompositionMode_" + mode) for label, mode in (
    ("Normal", "SourceOver"), ("Multiply", "Multiply"), ("Screen", "Screen"),
    ("Overlay", "Overlay"), ("Darken", "Darken"), ("Lighten", "Lighten"),
    ("Soft Light", "SoftLight"), ("Difference", "Difference"),
)}
RASTER = ("image", "paint")
SHADOW_STYLES = ("Drop", "Ambient", "Cinematic", "Long")
SHADOW_PRESETS = {
    "Studio soft": ("Ambient", "#ff151020", 60, 24, 0, 9),
    "Cinema depth": ("Cinematic", "#ff160f2e", 80, 26, 13, 21),
    "Neon glow": ("Ambient", "#ff8954ff", 95, 22, 0, 0),
    "Long diagonal": ("Long", "#ff241844", 78, 2, 48, 48),
}
SHADOW_FIELDS = ("shadow_style", "shadow_color", "shadow_opacity", "shadow_blur", "shadow_x", "shadow_y")


def data_root() -> Path:
    documents = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    return (Path(documents) if documents else Path.home() / "Documents") / "Photo Jerny"


def check_size(w: int, h: int) -> None:
    if not (1 <= w <= MAX_SIDE and 1 <= h <= MAX_SIDE and w * h <= MAX_PIXELS):
        raise ValueError("Dimensions must be 1–8192 px per side and no more than 32 megapixels.")


def blank(w: int, h: int) -> QImage:
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    if img.isNull():
        raise ValueError("Not enough memory to create the image.")
    img.fill(Qt.GlobalColor.transparent)
    return img


@dataclass
class Layer:
    kind: str
    name: str
    uid: str = field(default_factory=lambda: uuid.uuid4().hex)
    visible: bool = True
    locked: bool = False
    opacity: int = 100
    blend: str = "Normal"
    x: float = 0
    y: float = 0
    scale_x: int = 100
    scale_y: int = 100
    angle: float = 0
    flip_x: bool = False
    flip_y: bool = False
    width: int = 320
    height: int = 200
    fill: str = "#ff7669ff"
    stroke: str = "#ffffffff"
    stroke_width: int = 0
    radius: int = 0
    text: str = "Your text"
    family: str = "Segoe UI"
    font_size: int = 64
    bold: bool = False
    italic: bool = False
    align: str = "Auto"
    shadow: bool = False
    shadow_style: str = "Drop"
    shadow_color: str = "#ff000000"
    shadow_opacity: int = 65
    shadow_blur: int = 12
    shadow_x: int = 8
    shadow_y: int = 10
    brightness: int = 0
    contrast: int = 0
    saturation: int = 0
    grayscale: bool = False
    effect: str = "None"
    effect_strength: int = 100
    image: QImage | None = field(default=None, repr=False, compare=False)

    def clone(self) -> Layer:
        return replace(self, image=QImage(self.image) if self.image is not None else None)


@dataclass
class Scene:
    width: int = 1280
    height: int = 800
    layers: list[Layer] = field(default_factory=list)
    active: str = ""

    def current(self) -> Layer | None:
        return next((layer for layer in self.layers if layer.uid == self.active), None)

    def copy(self) -> Scene:
        return Scene(self.width, self.height, [layer.clone() for layer in self.layers], self.active)

    def add(self, layer: Layer) -> None:
        if len(self.layers) >= MAX_LAYERS:
            raise ValueError(f"A project can contain up to {MAX_LAYERS} layers.")
        current = self.current()
        if current is None:
            self.layers.append(layer)
        else:
            idx = next(i for i, entry in enumerate(self.layers) if entry.uid == current.uid)
            self.layers.insert(idx + 1, layer)
        self.active = layer.uid

    def crop(self, x: int, y: int, width: int, height: int) -> None:
        check_size(width, height)
        self.width, self.height = width, height
        for layer in self.layers:
            layer.x -= x
            layer.y -= y


class History:
    """Copy-on-write raster snapshots; merge consecutive edits to the same field."""
    def __init__(self, scene: Scene):
        self.scene = scene
        self.previous: list[tuple[Scene, int]] = []
        self.following: list[tuple[Scene, int]] = []
        self.rev = self.next_rev = self.clean = 0
        self.last_key = None
        self.last_time = 0.0

    @property
    def dirty(self) -> bool:
        return self.rev != self.clean

    def mark_saved(self) -> None:
        self.clean = self.rev
        self.last_key = None

    def record(self, before: Scene, key=None) -> None:
        now = time.monotonic()
        if key is None or key != self.last_key or now - self.last_time > 0.7 or self.following:
            self.previous.append((before, self.rev))
        self.following.clear()
        self.last_key, self.last_time = key, now
        self.next_rev += 1
        self.rev = self.next_rev
        self.trim()

    def trim(self) -> None:
        sizes: dict[int, int] = {}
        keep = 0
        size = 0
        for scene, _ in reversed(self.previous[-40:]):
            for layer in scene.layers:
                if layer.image is not None:
                    key = layer.image.cacheKey()
                    if key not in sizes:
                        sizes[key] = layer.image.sizeInBytes()
                        size += sizes[key]
            if keep > 0 and size > 256 * 1024**2:
                break
            keep += 1
        if keep:
            self.previous = self.previous[-keep:]

    def undo(self) -> None:
        if self.previous:
            self.following.append((self.scene, self.rev))
            self.scene, self.rev = self.previous.pop()
            self.last_key = None

    def redo(self) -> None:
        if self.following:
            self.previous.append((self.scene, self.rev))
            self.scene, self.rev = self.following.pop()
            self.last_key = None


def color(text: str) -> QColor:
    c = QColor(text)
    return c if c.isValid() else QColor("white")


def to_pil(img: QImage) -> Image.Image:
    rgba = img.convertToFormat(QImage.Format.Format_RGBA8888)
    ptr = rgba.constBits()
    ptr.setsize(rgba.sizeInBytes())
    return Image.frombytes("RGBA", (rgba.width(), rgba.height()), bytes(ptr), "raw", "RGBA", rgba.bytesPerLine())


def from_pil(img: Image.Image) -> QImage:
    w, h = img.size
    raw = img.tobytes()
    return QImage(raw, w, h, 4 * w, QImage.Format.Format_RGBA8888).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


@dataclass
class TextLayout:
    bounds: QRectF
    lines: list[tuple[QTextLayout, QPointF]]

    def draw(self, painter: QPainter, fill: str) -> None:
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setPen(color(fill))
        for layout, position in self.lines:
            layout.draw(painter, position)


def layout_text(layer: Layer) -> TextLayout:
    font = QFont(layer.family)
    font.setPixelSize(layer.font_size)
    font.setBold(layer.bold)
    font.setItalic(layer.italic)
    metrics = QFontMetricsF(font)
    lines = []
    width = 1.0
    y = 0.0
    for paragraph in layer.text.replace("\r", "").split("\n"):
        layout = QTextLayout(paragraph, font)
        opt = QTextOption()
        opt.setWrapMode(QTextOption.WrapMode.NoWrap)
        opt.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignAbsolute)
        layout.setTextOption(opt)
        layout.beginLayout()
        line = layout.createLine()
        if line.isValid():
            line.setLineWidth(1_000_000)
            width = max(width, line.naturalTextWidth())
        layout.endLayout()
        lines.append((layout, line, y, paragraph))
        y += max(metrics.height(), line.height() if line.isValid() else 0)
    padding = max(3, math.ceil(layer.font_size * 0.18))
    w, h = math.ceil(width) + padding * 2, math.ceil(y) + padding * 2
    check_size(w, h)
    result = []
    for layout, line, y, paragraph in lines:
        if not line.isValid():
            continue
        extra = width - line.naturalTextWidth()
        align = layer.align
        if align == "Auto":
            direction = next((b for ch in paragraph if (b := unicodedata.bidirectional(ch)) in ("L", "R", "AL")), "L")
            align = "Right" if direction != "L" else "Left"
        x = extra if align == "Right" else extra / 2 if align == "Center" else 0
        result.append((layout, QPointF(padding + x, padding + y)))
    return TextLayout(QRectF(0, 0, w, h), result)


def text_raster(layer: Layer, layout: TextLayout) -> QImage:
    image = blank(int(layout.bounds.width()), int(layout.bounds.height()))
    painter = QPainter(image)
    try:
        layout.draw(painter, layer.fill)
    finally:
        painter.end()
    return image


def draw_shape(p: QPainter, kind: str, rect: QRectF, radius: float = 0) -> None:
    if kind == "ellipse":
        p.drawEllipse(rect)
    elif kind == "rectangle":
        p.drawRoundedRect(rect, radius, radius)
    else:
        if kind == "triangle":
            points = ((.5, 0), (1, 1), (0, 1))
        elif kind == "diamond":
            points = ((.5, 0), (1, .5), (.5, 1), (0, .5))
        else:
            points = []
            for i in range(10):
                angle, r = i * math.pi / 5 - math.pi / 2, .5 if i % 2 == 0 else .21
                points.append((.5 + r * math.cos(angle), .5 + r * math.sin(angle)))
        p.drawPolygon(QPolygonF([QPointF(rect.x() + x * rect.width(), rect.y() + y * rect.height()) for x, y in points]))


def shape_raster(layer: Layer) -> QImage:
    img = blank(layer.width, layer.height)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(color(layer.fill))
    stroke = min(layer.stroke_width, (min(layer.width, layer.height) - 1) / 2)
    pen = QPen(color(layer.stroke), stroke) if stroke > 0 else QPen(Qt.PenStyle.NoPen)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    rect = QRectF(stroke / 2, stroke / 2, layer.width - stroke, layer.height - stroke)
    draw_shape(p, layer.kind, rect, layer.radius)
    p.end()
    return img


class Renderer:
    def __init__(self):
        self.cache: dict[str, tuple[tuple, QImage]] = {}
        self.text: dict[str, tuple[tuple, TextLayout]] = {}
        self.shadows: dict[str, tuple[tuple, QImage, QRectF]] = {}

    def clear(self) -> None:
        self.cache.clear()
        self.text.clear()
        self.shadows.clear()

    @staticmethod
    def text_key(layer: Layer):
        return (layer.text, layer.family, layer.font_size, layer.bold, layer.italic, layer.align)

    def text_layout(self, layer: Layer) -> TextLayout:
        key = self.text_key(layer)
        cached = self.text.get(layer.uid)
        if cached is None or cached[0] != key:
            cached = self.text[layer.uid] = (key, layout_text(layer))
        return cached[1]

    def bounds(self, layer: Layer) -> QRectF:
        if layer.kind == "text":
            return self.text_layout(layer).bounds
        if layer.kind in RASTER:
            return QRectF(layer.image.rect())
        return QRectF(0, 0, layer.width, layer.height)

    def raster(self, layer: Layer) -> QImage:
        if layer.kind in RASTER:
            img = layer.image
            effect = (layer.effect, layer.effect_strength) if layer.effect != "None" and layer.effect_strength else None
            key = (layer.kind, img.cacheKey(), layer.brightness, layer.contrast, layer.saturation, layer.grayscale, effect)
            if not any(key[2:]):
                self.cache.pop(layer.uid, None)
                return img
        elif layer.kind == "text":
            key = (layer.kind, *self.text_key(layer), layer.fill)
        else:
            key = (layer.kind, layer.width, layer.height, layer.fill, layer.stroke, layer.stroke_width, layer.radius)
        cached = self.cache.get(layer.uid)
        if cached and cached[0] == key:
            return cached[1]
        if layer.kind in RASTER:
            rgba = to_pil(layer.image)
            rgb = rgba.convert("RGB")
            if layer.brightness:
                rgb = ImageEnhance.Brightness(rgb).enhance(1 + layer.brightness / 100)
            if layer.contrast:
                rgb = ImageEnhance.Contrast(rgb).enhance(1 + layer.contrast / 100)
            if layer.saturation:
                rgb = ImageEnhance.Color(rgb).enhance(1 + layer.saturation / 100)
            if layer.grayscale:
                rgb = ImageOps.grayscale(rgb).convert("RGB")
            if effect:
                rgb = apply_effect(rgb, *effect)
            rgb.putalpha(rgba.getchannel("A"))
            img = from_pil(rgb)
        elif layer.kind == "text":
            img = text_raster(layer, self.text_layout(layer))
        else:
            img = shape_raster(layer)
        self.cache[layer.uid] = (key, img)
        return img

    def shadow(self, layer: Layer, img: QImage) -> tuple[QImage, QRectF]:
        key = (img.cacheKey(), *(getattr(layer, field) for field in SHADOW_FIELDS))
        cached = self.shadows.get(layer.uid)
        if cached and cached[0] == key:
            return cached[1], cached[2]

        style, blur, dx, dy = layer.shadow_style, layer.shadow_blur, layer.shadow_x, layer.shadow_y
        if style == "Cinematic":
            passes = ((dx * .26, dy * .26, blur * .22, .85),
                      (dx, dy, blur * .63, .76), (dx * .52, dy * .52, blur * 1.65, .60))
        elif style == "Ambient":
            passes = ((dx, dy, blur * 1.25, 1),)
        elif style == "Long":
            passes = ((0, 0, blur, 1), (dx, dy, blur, 1))
        else:
            passes = ((dx, dy, blur, 1),)

        x0 = math.floor(min(x - 3 * b for x, _, b, _ in passes))
        y0 = math.floor(min(y - 3 * b for _, y, b, _ in passes))
        w = img.width() + math.ceil(max(x + 3 * b for x, _, b, _ in passes)) - x0
        h = img.height() + math.ceil(max(y + 3 * b for _, y, b, _ in passes)) - y0
        if style == "Long" and (dx or dy):
            budget = 500_000
        else:
            budget = 8_000_000
        step = max(1, math.ceil(math.sqrt(w * h / budget)))
        work = img if step == 1 else img.scaled(math.ceil(img.width() / step), math.ceil(img.height() / step),
                                                Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        alpha = to_pil(work).getchannel("A")
        ww, hh = max(math.ceil(w / step), work.width()), max(math.ceil(h / step), work.height())
        c = color(layer.shadow_color)
        strength = c.alphaF() * layer.shadow_opacity / 100
        result = Image.new("L", (ww, hh))
        if style == "Long":
            count = max(1, math.ceil(max(abs(dx), abs(dy)) / step))
            for i in range(count + 1):
                x = round((dx * i / count - x0) / step)
                y = round((dy * i / count - y0) / step)
                region = (x, y, x + alpha.width, y + alpha.height)
                result.paste(ImageChops.lighter(result.crop(region), alpha), (x, y))
            if blur:
                result = result.filter(ImageFilter.GaussianBlur(blur / step))
            result = result.point([round(i * strength) for i in range(256)])
        else:
            for x, y, radius, weight in passes:
                channel = Image.new("L", result.size)
                channel.paste(alpha, (round((x - x0) / step), round((y - y0) / step)))
                if radius:
                    channel = channel.filter(ImageFilter.GaussianBlur(radius / step))
                channel = channel.point([round(i * strength * weight) for i in range(256)])
                result = ImageChops.screen(result, channel)
        shadow = Image.new("RGBA", result.size, (c.red(), c.green(), c.blue(), 0))
        shadow.putalpha(result)
        image = from_pil(shadow)
        rect = QRectF(x0, y0, ww * step, hh * step)
        self.shadows[layer.uid] = (key, image, rect)
        return image, rect

    def transform(self, layer: Layer) -> QTransform:
        center = self.bounds(layer).center()
        t = QTransform()
        t.translate(layer.x + center.x(), layer.y + center.y())
        t.rotate(layer.angle)
        t.scale(layer.scale_x / 100 * (-1 if layer.flip_x else 1), layer.scale_y / 100 * (-1 if layer.flip_y else 1))
        t.translate(-center.x(), -center.y())
        return t

    def draw_layer(self, layer: Layer, p: QPainter, img: QImage | None, shadow) -> None:
        if shadow:
            shadow_image, rect = shadow
            p.drawImage(rect, shadow_image)
        if img is None:
            # Draw shaped text at the actual target transform, not an enlarged bitmap.
            self.text_layout(layer).draw(p, layer.fill)
        else:
            p.drawImage(QPointF(), img)

    def paint(self, p: QPainter, scene: Scene) -> None:
        existing = {l.uid for l in scene.layers}
        for cache in (self.cache, self.text, self.shadows):
            for uid in cache.keys() - existing:
                del cache[uid]
        p.save()
        try:
            p.setClipRect(QRectF(0, 0, scene.width, scene.height), Qt.ClipOperation.IntersectClip)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            for layer in scene.layers:
                has_shadow = layer.shadow and bool(layer.shadow_opacity)
                if not has_shadow:
                    self.shadows.pop(layer.uid, None)
                    if layer.kind == "text":
                        self.cache.pop(layer.uid, None)
                if not layer.visible or not layer.opacity:
                    continue
                img = self.raster(layer) if layer.kind != "text" else None
                shadow = self.shadow(layer, img if img is not None else self.raster(layer)) if has_shadow else None
                p.save()
                try:
                    p.setCompositionMode(MODES[layer.blend])
                    p.setOpacity(layer.opacity / 100)
                    p.setWorldTransform(self.transform(layer), True)
                    if (shadow or layer.kind == "text") and (layer.opacity != 100 or layer.blend != "Normal"):
                        bounds = self.bounds(layer)
                        if shadow:
                            bounds = bounds.united(shadow[1])
                        self.draw_group(layer, p, bounds, img, shadow)
                    else:
                        self.draw_layer(layer, p, img, shadow)
                finally:
                    p.restore()
        finally:
            p.restore()

    def draw_group(self, layer, p, bounds, img, shadow) -> None:
        # Isolate opacity and blending at device resolution so text stays crisp.
        device = p.device()
        dpr = device.devicePixelRatioF()
        transform = p.worldTransform()
        area = p.deviceTransform().mapRect(bounds).adjusted(-2, -2, 2, 2).toAlignedRect().intersected(
            device.rect())
        if area.isEmpty():
            return
        group = blank(area.width(), area.height())
        group.setDevicePixelRatio(dpr)
        origin = QPointF(area.x() / dpr, area.y() / dpr)
        gp = QPainter(group)
        try:
            gp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            gp.setWorldTransform(transform * QTransform.fromTranslate(-origin.x(), -origin.y()))
            self.draw_layer(layer, gp, img, shadow)
        finally:
            gp.end()
        p.resetTransform()
        p.drawImage(origin, group)


    def composite(self, scene: Scene) -> QImage:
        img = blank(scene.width, scene.height)
        painter = QPainter(img)
        try:
            self.paint(painter, scene)
        finally:
            painter.end()
        return img


def reader_image(reader: QImageReader) -> QImage:
    size = reader.size()
    if not size.isValid():
        raise ValueError(reader.errorString())
    check_size(size.width(), size.height())
    reader.setAutoTransform(True)
    img = reader.read()
    if img.isNull():
        raise ValueError(reader.errorString())
    check_size(img.width(), img.height())
    return img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


def load_image(path: str | Path) -> QImage:
    return reader_image(QImageReader(str(path)))


def png_bytes(img: QImage) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not img.save(buffer, "PNG"):
        raise ValueError("A layer could not be encoded as PNG.")
    return bytes(buffer.data())


INT_RULES = {
    "opacity": (0, 100), "scale_x": (5, 400), "scale_y": (5, 400),
    "width": (1, 8192), "height": (1, 8192), "stroke_width": (0, 80), "radius": (0, 1000),
    "font_size": (4, 512), "shadow_opacity": (0, 100), "shadow_blur": (0, 80),
    "shadow_x": (-256, 256), "shadow_y": (-256, 256), "brightness": (-100, 100),
    "contrast": (-100, 100), "saturation": (-100, 100), "effect_strength": (0, 100),
}


def read_layer(data: dict, archive: zipfile.ZipFile, renderer: Renderer) -> Layer:
    if not isinstance(data, dict) or data.get("kind") not in KINDS:
        raise ValueError("Invalid layer type.")
    layer = Layer(data["kind"], "Layer")
    for f in fields(Layer):
        k = f.name
        if k in ("kind", "image") or k not in data:
            continue
        v, default = data[k], getattr(layer, k)
        if k in INT_RULES:
            lo, hi = INT_RULES[k]
            valid = type(v) is int and lo <= v <= hi
        elif k in ("x", "y", "angle"):
            valid = type(v) in (int, float) and abs(v) <= (360 if k == "angle" else 1_000_000)
        elif isinstance(default, bool):
            valid = type(v) is bool
        elif k == "blend":
            valid = isinstance(v, str) and v in MODES
        elif k == "align":
            valid = v in ("Auto", "Left", "Center", "Right")
        elif k == "shadow_style":
            valid = v in SHADOW_STYLES
        elif k == "effect":
            valid = v in EFFECTS
        elif k == "uid":
            valid = isinstance(v, str) and len(v) == 32 and all(c in "0123456789abcdef" for c in v)
        else:
            valid = isinstance(v, str) and len(v) <= (1000 if k == "text" else 255)
            if k in ("fill", "stroke", "shadow_color"):
                valid = valid and QColor(v).isValid()
        if not valid:
            raise ValueError(f"Invalid layer property: {k}")
        setattr(layer, k, v)
    if layer.kind in RASTER:
        name = f"layers/{layer.uid}.png"
        buffer = QBuffer()
        buffer.setData(QByteArray(archive.read(name)))
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        layer.image = reader_image(QImageReader(buffer, b"png"))
    elif layer.kind == "text":
        # Validate text sizing before the scene is handed to the interactive canvas.
        renderer.text_layout(layer)
        renderer.text.clear()
    else:
        check_size(layer.width, layer.height)
    return layer


def save_project(path: str | Path, scene: Scene) -> None:
    destination = Path(path)
    with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".tmp", delete=False) as handle:
        temp = Path(handle.name)
    manifest = {"version": 1, "width": scene.width, "height": scene.height, "active": scene.active, "layers": []}
    total = 0
    try:
        with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_STORED) as archive:
            for layer in scene.layers:
                manifest["layers"].append({f.name: getattr(layer, f.name) for f in fields(Layer) if f.name != "image"})
                if layer.image is not None:
                    data = png_bytes(layer.image)
                    total += len(data)
                    if total > MAX_ARCHIVE - 1024**2:
                        raise ValueError("This project is too large to save in one file.")
                    archive.writestr(f"layers/{layer.uid}.png", data)
            archive.writestr("project.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
        os.replace(temp, destination)
    finally:
        temp.unlink(missing_ok=True)


def load_project(path: str | Path, renderer: Renderer) -> Scene:
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_LAYERS + 1 or sum(e.file_size for e in entries) > MAX_ARCHIVE:
            raise ValueError("Project exceeds the archive limit.")
        if len({e.filename for e in entries}) != len(entries) or archive.getinfo("project.json").file_size > 1024**2:
            raise ValueError("Invalid project archive.")
        data = json.loads(archive.read("project.json"))
        if not isinstance(data, dict) or data.get("version") != 1:
            raise ValueError("Unsupported Photo Jerny project version.")
        w, h = data.get("width"), data.get("height")
        if type(w) is not int or type(h) is not int:
            raise ValueError("Invalid canvas size.")
        check_size(w, h)
        if not isinstance(data.get("layers"), list) or len(data["layers"]) > MAX_LAYERS:
            raise ValueError("Invalid layer list.")
        layers = [read_layer(entry, archive, renderer) for entry in data["layers"]]
        ids = {layer.uid for layer in layers}
        if len(ids) != len(layers):
            raise ValueError("Duplicate layer identifier.")
        active = data.get("active")
        if not isinstance(active, str) or active not in ids:
            active = layers[-1].uid if layers else ""
        return Scene(w, h, layers, active)

