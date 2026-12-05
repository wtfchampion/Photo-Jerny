#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Photo Jerny  -  Layer based photo editor
----------------------------------------
Requirements :  pip install PyQt6 numpy
Run          :  python photo_jerny.py

All user data (fonts, projects, exports, settings) lives in:
    C:\\Documents\\Photo Jerny
(falls back to  ~/Documents/Photo Jerny  if C:\\Documents can not be created)
"""
import sys
import os
import json
import math
import time
import shutil
import zipfile
import functools
from pathlib import Path

import numpy as np

from PyQt6.QtCore import (Qt, QPointF, QRectF, QSize, QTimer, QByteArray, QBuffer,
                          QIODevice, QUrl, QSettings, pyqtSignal, QObject)
from PyQt6.QtGui import (QImage, QPixmap, QPainter, QColor, QPen, QBrush, QFont,
                         QFontMetricsF, QFontDatabase, QPainterPath, QTransform,
                         QIcon, QAction, QActionGroup, QKeySequence, QPolygonF,
                         QRadialGradient, QDesktopServices, QImageReader, QCursor)
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QLabel, QPushButton, QToolButton, QSlider,
                             QSpinBox, QDoubleSpinBox, QComboBox, QCheckBox,
                             QListWidget, QListWidgetItem, QDockWidget, QToolBar,
                             QScrollArea, QGroupBox, QPlainTextEdit, QFileDialog,
                             QColorDialog, QMessageBox, QInputDialog, QDialog,
                             QDialogButtonBox, QFormLayout, QStackedWidget,
                             QButtonGroup, QSizePolicy, QFrame)

APP_NAME = "Photo Jerny"
FMT = QImage.Format.Format_ARGB32_Premultiplied


# =============================================================================
#  Data folder   (C:\Documents\Photo Jerny)
# =============================================================================
def _resolve_data_dir() -> Path:
    candidates = []
    if sys.platform.startswith("win"):
        candidates.append(Path("C:/Documents") / APP_NAME)
    candidates.append(Path.home() / "Documents" / APP_NAME)
    candidates.append(Path.cwd() / APP_NAME)
    for c in candidates:
        try:
            c.mkdir(parents=True, exist_ok=True)
            probe = c / ".write_test"
            probe.write_text("ok")
            probe.unlink()
            return c
        except Exception:
            continue
    return Path.cwd()


DATA_DIR = _resolve_data_dir()
FONTS_DIR = DATA_DIR / "Fonts"
PROJECTS_DIR = DATA_DIR / "Projects"
EXPORTS_DIR = DATA_DIR / "Exports"
for _d in (FONTS_DIR, PROJECTS_DIR, EXPORTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif", ".tif", ".tiff")
PROJECT_EXT = ".jerny"


# =============================================================================
#  Small helpers
# =============================================================================
def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def load_image(path):
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)          # respects EXIF rotation of phone photos
    img = reader.read()
    if img.isNull():
        return None
    return img.convertToFormat(FMT)


def blank_image(w, h):
    img = QImage(int(w), int(h), FMT)
    img.fill(0)
    return img


def load_fonts():
    n = 0
    for f in sorted(FONTS_DIR.iterdir()):
        if f.suffix.lower() in (".ttf", ".otf", ".ttc"):
            if QFontDatabase.addApplicationFont(str(f)) != -1:
                n += 1
    return n


@functools.lru_cache(maxsize=None)
def make_icon_pixmap(name, color="#dcdcdc", size=24):
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    col = QColor(color)
    p.setPen(QPen(col, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.scale(size / 24.0, size / 24.0)

    def poly(*pts):
        p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in pts]))

    if name == "move":
        p.drawLine(12, 3, 12, 21)
        p.drawLine(3, 12, 21, 12)
        poly((9, 6), (12, 3), (15, 6))
        poly((9, 18), (12, 21), (15, 18))
        poly((6, 9), (3, 12), (6, 15))
        poly((18, 9), (21, 12), (18, 15))
    elif name == "brush":
        p.setPen(QPen(col, 3.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(18, 5, 10, 13)
        p.setPen(QPen(col, 1.8))
        p.setBrush(col)
        p.drawEllipse(QPointF(7.5, 16.5), 3.2, 3.2)
    elif name == "eraser":
        p.save()
        p.translate(12, 12)
        p.rotate(-40)
        p.drawRoundedRect(QRectF(-8, -4.5, 16, 9), 2, 2)
        p.drawLine(QPointF(-1, -4.5), QPointF(-1, 4.5))
        p.restore()
        p.drawLine(4, 20, 20, 20)
    elif name == "text":
        p.drawLine(5, 6, 19, 6)
        p.drawLine(12, 6, 12, 19)
        p.drawLine(9, 19, 15, 19)
        p.drawLine(5, 6, 5, 9)
        p.drawLine(19, 6, 19, 9)
    elif name == "shape":
        p.drawRect(QRectF(3.5, 3.5, 11, 11))
        p.drawEllipse(QPointF(15.5, 15.5), 5.5, 5.5)
    elif name == "crop":
        poly((7, 3), (7, 17), (21, 17))
        poly((3, 7), (17, 7), (17, 21))
    elif name == "eyedropper":
        p.drawLine(5, 19, 13, 11)
        p.save()
        p.translate(16, 8)
        p.rotate(45)
        p.drawRoundedRect(QRectF(-3, -5, 6, 10), 2, 2)
        p.restore()
    elif name == "hand":
        p.drawRoundedRect(QRectF(6.5, 10, 11, 10), 3, 3)
        p.drawLine(9, 10, 9, 5)
        p.drawLine(QPointF(12, 10), QPointF(12, 3.5))
        p.drawLine(15, 10, 15, 5)
        p.drawLine(QPointF(6.5, 14), QPointF(4.5, 11.5))
    elif name == "plus":
        p.drawLine(12, 5, 12, 19)
        p.drawLine(5, 12, 19, 12)
    elif name == "copy":
        p.drawRoundedRect(QRectF(8, 8, 12, 12), 2, 2)
        poly((16, 8), (16, 4), (4, 4), (4, 16), (8, 16))
    elif name == "trash":
        p.drawLine(5, 7, 19, 7)
        poly((9, 7), (9, 4), (15, 4), (15, 7))
        poly((7, 7), (8, 20), (16, 20), (17, 7))
    elif name == "up":
        poly((6, 15), (12, 8), (18, 15))
    elif name == "down":
        poly((6, 9), (12, 16), (18, 9))
    elif name == "lock":
        p.drawRoundedRect(QRectF(6, 11, 12, 9), 2, 2)
        p.drawArc(QRectF(8, 3.5, 8, 11), 0, 180 * 16)
    p.end()
    return pm


def make_icon(name, color="#dcdcdc", size=24):
    return QIcon(make_icon_pixmap(name, color, size))


def make_checker(a="#f2f2f2", b="#c9c9c9", n=10):
    pm = QPixmap(n * 2, n * 2)
    p = QPainter(pm)
    p.fillRect(0, 0, n * 2, n * 2, QColor(a))
    p.fillRect(0, 0, n, n, QColor(b))
    p.fillRect(n, n, n, n, QColor(b))
    p.end()
    return pm


# =============================================================================
#  Image processing  (numpy)
# =============================================================================
def qimage_to_np(img, premult=False):
    fmt = QImage.Format.Format_RGBA8888_Premultiplied if premult else QImage.Format.Format_RGBA8888
    im = img.convertToFormat(fmt)
    w, h = im.width(), im.height()
    ptr = im.constBits()
    ptr.setsize(im.sizeInBytes())
    arr = np.frombuffer(ptr, dtype=np.uint8).reshape(h, im.bytesPerLine())[:, :w * 4]
    return arr.reshape(h, w, 4).copy()


def np_to_qimage(arr, premult=False):
    arr = np.ascontiguousarray(arr, dtype=np.uint8)
    h, w, _ = arr.shape
    fmt = QImage.Format.Format_RGBA8888_Premultiplied if premult else QImage.Format.Format_RGBA8888
    tmp = QImage(arr.data, w, h, w * 4, fmt)
    out = tmp.copy()
    del tmp
    return out.convertToFormat(FMT)


def _box1d(a, r):
    n = a.shape[0]
    p = np.pad(a, ((r, r),) + ((0, 0),) * (a.ndim - 1))
    c = np.cumsum(p, axis=0, dtype=np.float64)
    c = np.concatenate([np.zeros((1,) + a.shape[1:]), c], axis=0)
    return ((c[2 * r + 1:2 * r + 1 + n] - c[:n]) / (2 * r + 1)).astype(np.float32)


def blur_array(a, radius):
    """Approximate gaussian blur (3x box blur). a: HxW or HxWxC float32."""
    if radius < 0.5:
        return a
    r = max(1, int(round(radius * 0.5)))
    for _ in range(3):
        a = _box1d(a, r)
        a = np.swapaxes(_box1d(np.swapaxes(a, 0, 1), r), 0, 1)
    return a


def make_shadow_image(sil, color, opacity, blur):
    """sil: silhouette image. Returns a same-size image holding the coloured, blurred shadow."""
    w, h = sil.width(), sil.height()
    factor = 1 if blur <= 8 else int(blur // 8) + 1
    small = sil
    if factor > 1:
        small = sil.scaled(max(1, w // factor), max(1, h // factor),
                           Qt.AspectRatioMode.IgnoreAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
    a = qimage_to_np(small)[..., 3].astype(np.float32) / 255.0
    a = blur_array(a, blur / factor)
    a = np.clip(a * opacity, 0.0, 1.0)
    out = np.zeros(a.shape + (4,), np.uint8)
    out[..., 0], out[..., 1], out[..., 2] = color.red(), color.green(), color.blue()
    out[..., 3] = (a * 255).astype(np.uint8)
    img = np_to_qimage(out)
    if factor > 1:
        img = img.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    return img


def f_adjust(img, vals):
    brightness, contrast, saturation, hue = vals
    arr = qimage_to_np(img)
    rgb = arr[..., :3].astype(np.float32)
    if hue:
        th = math.radians(hue)
        yiq = np.array([[0.299, 0.587, 0.114], [0.596, -0.274, -0.322], [0.211, -0.523, 0.312]], np.float32)
        rot = np.array([[1, 0, 0], [0, math.cos(th), -math.sin(th)], [0, math.sin(th), math.cos(th)]], np.float32)
        m = np.linalg.inv(yiq) @ rot @ yiq
        rgb = rgb @ m.T
    if saturation:
        gray = (rgb @ np.array([0.299, 0.587, 0.114], np.float32))[..., None]
        rgb = gray + (rgb - gray) * (1.0 + saturation / 100.0)
    if contrast:
        f = (100.0 + contrast) / 100.0 if contrast < 0 else 100.0 / (100.0 - min(contrast, 99))
        rgb = (rgb - 128.0) * f + 128.0
    if brightness:
        rgb = rgb + brightness * 2.55
    arr[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    return np_to_qimage(arr)


def f_grayscale(img, *_):
    arr = qimage_to_np(img)
    g = (arr[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)).astype(np.uint8)
    arr[..., 0] = arr[..., 1] = arr[..., 2] = g
    return np_to_qimage(arr)


def f_sepia(img, *_):
    arr = qimage_to_np(img)
    m = np.array([[0.393, 0.769, 0.189], [0.349, 0.686, 0.168], [0.272, 0.534, 0.131]], np.float32)
    arr[..., :3] = np.clip(arr[..., :3].astype(np.float32) @ m.T, 0, 255).astype(np.uint8)
    return np_to_qimage(arr)


def f_invert(img, *_):
    arr = qimage_to_np(img)
    arr[..., :3] = 255 - arr[..., :3]
    return np_to_qimage(arr)


def f_blur(img, vals):
    arr = qimage_to_np(img, premult=True).astype(np.float32)
    arr = blur_array(arr, vals[0])
    return np_to_qimage(np.clip(arr, 0, 255), premult=True)


def f_sharpen(img, vals=(100,)):
    arr = qimage_to_np(img, premult=True).astype(np.float32)
    b = blur_array(arr, 3)
    out = arr + (arr - b) * (vals[0] / 100.0)
    out[..., 3] = arr[..., 3]
    out[..., :3] = np.minimum(out[..., :3], out[..., 3:4])      # keep premultiplied valid
    return np_to_qimage(np.clip(out, 0, 255), premult=True)


def f_pixelate(img, vals):
    n = max(1, int(vals[0]))
    w, h = img.width(), img.height()
    small = img.scaled(max(1, w // n), max(1, h // n), Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
    return small.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                        Qt.TransformationMode.FastTransformation).convertToFormat(FMT)


# =============================================================================
#  Layer model
# =============================================================================
CM = QPainter.CompositionMode
BLEND_MODES = {
    "Normal": CM.CompositionMode_SourceOver, "Multiply": CM.CompositionMode_Multiply,
    "Screen": CM.CompositionMode_Screen, "Overlay": CM.CompositionMode_Overlay,
    "Darken": CM.CompositionMode_Darken, "Lighten": CM.CompositionMode_Lighten,
    "Color Dodge": CM.CompositionMode_ColorDodge, "Color Burn": CM.CompositionMode_ColorBurn,
    "Hard Light": CM.CompositionMode_HardLight, "Soft Light": CM.CompositionMode_SoftLight,
    "Difference": CM.CompositionMode_Difference, "Exclusion": CM.CompositionMode_Exclusion,
    "Add": CM.CompositionMode_Plus,
}

SHAPES = [("rect", "Rectangle"), ("rounded", "Rounded Rectangle"), ("ellipse", "Ellipse"),
          ("triangle", "Triangle"), ("pentagon", "Pentagon"), ("hexagon", "Hexagon"),
          ("star", "Star"), ("line", "Line"), ("arrow", "Arrow")]
SHAPE_NAMES = dict(SHAPES)

LAYER_DEFAULTS = dict(
    name="Layer", visible=True, locked=False, opacity=1.0, blend="Normal",
    cx=0.0, cy=0.0, rot=0.0, sx=1.0, sy=1.0, flipx=False, flipy=False,
    text="Your text", font_family="Arial", font_size=120.0, bold=False, italic=False,
    underline=False, align="center", letter_spacing=0.0, line_spacing=1.0,
    shape="rect", w=300.0, h=200.0, radius=0.0, stroke_width=0.0,
    sh_enabled=False, sh_opacity=0.6, sh_blur=14.0, sh_dx=8.0, sh_dy=8.0,
)
COLOR_DEFAULTS = dict(color="#ff000000", fill="#ff2d7ff9", stroke_color="#ff000000", sh_color="#ff000000")
CONTENT_ATTRS = {"text", "font_family", "font_size", "bold", "italic", "underline", "align",
                 "letter_spacing", "line_spacing", "shape", "w", "h", "radius", "stroke_width",
                 "color", "fill", "stroke_color"}


class Layer:
    def __init__(self, kind="image", **kw):
        for k, v in LAYER_DEFAULTS.items():
            setattr(self, k, v)
        for k, v in COLOR_DEFAULTS.items():
            setattr(self, k, QColor(v))
        self.kind = kind                 # 'image' | 'text' | 'shape'
        self.image = None                # QImage for raster layers
        self._content = None
        self._sh_key = None
        self._sh_cache = None
        self.srev = 0
        for k, v in kw.items():
            setattr(self, k, v)

    # ---- serialisation --------------------------------------------------
    def to_dict(self):
        d = {k: getattr(self, k) for k in LAYER_DEFAULTS}
        d.update({k: getattr(self, k).name(QColor.NameFormat.HexArgb) for k in COLOR_DEFAULTS})
        d["kind"] = self.kind
        return d

    @staticmethod
    def from_dict(d):
        l = Layer(d.get("kind", "image"))
        for k in LAYER_DEFAULTS:
            if k in d:
                setattr(l, k, d[k])
        for k in COLOR_DEFAULTS:
            if k in d:
                setattr(l, k, QColor(d[k]))
        return l

    def clone(self):
        l = Layer.from_dict(self.to_dict())
        l.image = QImage(self.image) if self.image is not None else None   # implicitly shared
        return l

    # ---- content --------------------------------------------------------
    def touch(self, shadow=True):
        self._content = None
        if shadow:
            self.srev += 1

    def content(self):
        if self.kind == "image":
            return self.image
        if self._content is None:
            self._content = self._build_text() if self.kind == "text" else self._build_shape()
        return self._content

    def rasterize(self):
        if self.kind != "image":
            self.image = QImage(self.content())
            self.kind = "image"
            self.sx = self.sy = 1.0
            self.touch()

    def _build_text(self):
        font = QFont(self.font_family)
        font.setPixelSize(max(1, int(round(self.font_size))))
        font.setBold(self.bold)
        font.setItalic(self.italic)
        if self.letter_spacing:
            font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, self.letter_spacing)
        fm = QFontMetricsF(font)
        lines = self.text.split("\n") or [""]
        lh = fm.lineSpacing() * self.line_spacing
        widths = [fm.horizontalAdvance(s) for s in lines]
        tw = max(max(widths), 1.0)
        th = lh * (len(lines) - 1) + fm.height()
        sw = self.stroke_width if self.stroke_color.alpha() else 0.0
        pad = int(math.ceil(sw)) + 6
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.WindingFill)
        for i, s in enumerate(lines):
            if not s:
                continue
            x = {"left": 0.0, "center": (tw - widths[i]) / 2, "right": tw - widths[i]}.get(self.align, 0.0)
            y = i * lh + fm.ascent()
            path.addText(QPointF(x, y), font, s)
            if self.underline:
                path.addRect(QRectF(x, y + fm.underlinePos(), widths[i], max(1.0, fm.lineWidth())))
        img = blank_image(math.ceil(tw) + 2 * pad, math.ceil(th) + 2 * pad)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(pad, pad)
        if sw > 0:
            p.strokePath(path, QPen(self.stroke_color, sw * 2, Qt.PenStyle.SolidLine,
                                    Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.fillPath(path, QBrush(self.color))
        p.end()
        return img

    def shape_pad(self):
        if self.shape in ("line", "arrow"):
            t = max(1.0, self.stroke_width)
            head = (t * 3.5 + 8) * 0.5 if self.shape == "arrow" else 0
            return int(math.ceil(max(t, head))) + 3
        sw = self.stroke_width if self.stroke_color.alpha() else 0.0
        return int(math.ceil(sw / 2)) + 2

    def _build_shape(self):
        pad = self.shape_pad()
        w, h = max(1.0, self.w), max(1.0, self.h)
        if self.shape in ("line", "arrow"):
            t = max(1.0, self.stroke_width)
            img = blank_image(math.ceil(w) + 2 * pad, 2 * pad)
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(self.stroke_color, t, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            x1 = pad + w
            p.drawLine(QPointF(pad, pad), QPointF(x1, pad))
            if self.shape == "arrow":
                hl, a = t * 3.5 + 8, math.radians(28)
                for s in (-1, 1):
                    p.drawLine(QPointF(x1, pad), QPointF(x1 - hl * math.cos(a), pad + s * hl * math.sin(a)))
            p.end()
            return img
        img = blank_image(math.ceil(w) + 2 * pad, math.ceil(h) + 2 * pad)
        r = QRectF(pad, pad, w, h)
        path = QPainterPath()
        if self.shape == "rect":
            path.addRect(r)
        elif self.shape == "rounded":
            rad = clamp(self.radius, 0, min(w, h) / 2)
            path.addRoundedRect(r, rad, rad)
        elif self.shape == "ellipse":
            path.addEllipse(r)
        else:
            path.addPolygon(QPolygonF(self._poly_points(r)))
            path.closeSubpath()
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        sw = self.stroke_width if self.stroke_color.alpha() else 0.0
        if sw > 0:
            p.setPen(QPen(self.stroke_color, sw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        else:
            p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(self.fill))
        p.drawPath(path)
        p.end()
        return img

    def _poly_points(self, r):
        n, star = {"triangle": (3, False), "pentagon": (5, False),
                   "hexagon": (6, False), "star": (5, True)}.get(self.shape, (3, False))
        m = n * 2 if star else n
        pts = []
        for i in range(m):
            ang = -math.pi / 2 + i * 2 * math.pi / m
            k = 0.42 if (star and i % 2) else 1.0
            pts.append((k * math.cos(ang), k * math.sin(ang)))
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        return [QPointF(r.x() + (x - x0) / (x1 - x0) * r.width(),
                        r.y() + (y - y0) / (y1 - y0) * r.height()) for x, y in pts]

    # ---- geometry -------------------------------------------------------
    def transform(self):
        c = self.content()
        t = QTransform()
        t.translate(self.cx, self.cy)
        t.rotate(self.rot)
        t.scale(self.sx * (-1 if self.flipx else 1), self.sy * (-1 if self.flipy else 1))
        t.translate(-c.width() / 2, -c.height() / 2)
        return t

    def box_size(self):
        c = self.content()
        return c.width() * self.sx, c.height() * self.sy

    def hit(self, pt):
        c = self.content()
        if c is None or c.isNull():
            return False
        inv, ok = self.transform().inverted()
        if not ok:
            return False
        q = inv.map(pt)
        x, y = int(math.floor(q.x())), int(math.floor(q.y()))
        if not (0 <= x < c.width() and 0 <= y < c.height()):
            return False
        if self.kind == "image":
            return c.pixelColor(x, y).alpha() > 10
        return True

    # ---- rendering ------------------------------------------------------
    def _shadow(self):
        key = (self.srev, self.rot, self.sx, self.sy, self.flipx, self.flipy,
               self.sh_color.rgb(), self.sh_opacity, self.sh_blur)
        if key == self._sh_key and self._sh_cache is not None:
            return self._sh_cache
        c = self.content()
        cw, ch = c.width(), c.height()
        t = QTransform()
        t.rotate(self.rot)
        t.scale(self.sx * (-1 if self.flipx else 1), self.sy * (-1 if self.flipy else 1))
        r = t.mapRect(QRectF(-cw / 2, -ch / 2, cw, ch))
        pad = int(self.sh_blur * 1.5) + 2
        W, H = int(math.ceil(r.width())) + 2 * pad, int(math.ceil(r.height())) + 2 * pad
        sil = blank_image(W, H)
        p = QPainter(sil)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.translate(W / 2, H / 2)
        p.setTransform(t, True)
        p.drawImage(QPointF(-cw / 2, -ch / 2), c)
        p.end()
        img = make_shadow_image(sil, self.sh_color, self.sh_opacity, self.sh_blur)
        self._sh_key = key
        self._sh_cache = (img, -W / 2.0, -H / 2.0)
        return self._sh_cache

    def draw(self, p):
        if not self.visible:
            return
        c = self.content()
        if c is None or c.isNull():
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setOpacity(self.opacity)
        if self.sh_enabled and self.sh_opacity > 0:
            img, ox, oy = self._shadow()
            p.drawImage(QPointF(self.cx + self.sh_dx + ox, self.cy + self.sh_dy + oy), img)
        p.setCompositionMode(BLEND_MODES.get(self.blend, CM.CompositionMode_SourceOver))
        p.setTransform(self.transform(), True)
        p.drawImage(0, 0, c)
        p.restore()

    def thumbnail(self, size=44):
        pm = QPixmap(size, size)
        pm.fill(QColor("#8d8d93"))
        c = self.content()
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if c is not None and not c.isNull():
            s = c.scaled(size - 6, size - 6, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
            p.drawImage((size - s.width()) // 2, (size - s.height()) // 2, s)
        if self.locked:
            p.drawPixmap(size - 15, size - 15, make_icon_pixmap("lock", "#ffffff", 14))
        p.end()
        return pm


def new_raster_layer(doc, name=None):
    n = sum(1 for l in doc.layers if l.kind == "image") + 1
    l = Layer("image", name=name or f"Layer {n}")
    l.image = blank_image(doc.w, doc.h)
    l.cx, l.cy = doc.w / 2, doc.h / 2
    return l


# =============================================================================
#  Document  (layers + undo/redo)
# =============================================================================
class Document(QObject):
    changed = pyqtSignal()      # pixels / values changed
    structure = pyqtSignal()    # layer list changed
    selected = pyqtSignal()     # selection changed

    def __init__(self, w=1280, h=720, bg=None):
        super().__init__()
        self.w, self.h = int(w), int(h)
        self.bg = QColor(bg) if bg is not None else QColor("white")
        self.layers = []
        self.sel = -1
        self.undo_stack, self.redo_stack = [], []
        self._last_key, self._last_time = None, 0.0
        self.dirty = False
        self.path = None

    # ---- selection ------------------------------------------------------
    def current(self):
        return self.layers[self.sel] if 0 <= self.sel < len(self.layers) else None

    def select(self, i):
        if 0 <= i < len(self.layers) and i != self.sel:
            self.sel = i
            self.selected.emit()

    # ---- undo / redo ----------------------------------------------------
    def _snap(self):
        return (self.w, self.h, QColor(self.bg), [l.clone() for l in self.layers], self.sel)

    def checkpoint(self, key=None):
        now = time.monotonic()
        if key is not None and key == self._last_key and now - self._last_time < 1.0:
            self._last_time = now
            return
        self._last_key, self._last_time = key, now
        self.undo_stack.append(self._snap())
        del self.undo_stack[:-40]
        self.redo_stack.clear()
        self.dirty = True

    def discard_checkpoint(self):
        if self.undo_stack:
            self.undo_stack.pop()

    def _restore(self, s):
        self.w, self.h, self.bg, self.layers, self.sel = s
        self._last_key = None
        self.dirty = True
        self.structure.emit()
        self.changed.emit()

    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(self._snap())
            self._restore(self.undo_stack.pop())

    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(self._snap())
            self._restore(self.redo_stack.pop())

    # ---- layer operations ----------------------------------------------
    def add_layer(self, l, index=None):
        if index is None:
            self.layers.append(l)
            self.sel = len(self.layers) - 1
        else:
            self.layers.insert(index, l)
            self.sel = index
        self.structure.emit()
        self.changed.emit()

    def delete_layer(self):
        if self.current() is None:
            return
        self.checkpoint()
        del self.layers[self.sel]
        self.sel = min(self.sel, len(self.layers) - 1)
        self.structure.emit()
        self.changed.emit()

    def duplicate_layer(self):
        l = self.current()
        if l is None:
            return
        self.checkpoint()
        c = l.clone()
        c.name = l.name + " copy"
        self.add_layer(c, self.sel + 1)

    def move_layer(self, target):
        i = self.sel
        target = clamp(target, 0, len(self.layers) - 1)
        if i < 0 or target == i:
            return
        self.checkpoint()
        self.layers.insert(target, self.layers.pop(i))
        self.sel = target
        self.structure.emit()
        self.changed.emit()

    def set_attrs(self, d, key=None, layer=None):
        l = layer or self.current()
        if l is None:
            return
        if all(getattr(l, k) == v for k, v in d.items()):
            return
        self.checkpoint(key or ("p", tuple(d), id(l)))
        for k, v in d.items():
            setattr(l, k, v)
        if CONTENT_ATTRS & set(d):
            l.touch()
        self.changed.emit()

    # ---- rendering ------------------------------------------------------
    def render(self, with_bg=True, layers=None):
        img = QImage(self.w, self.h, FMT)
        img.fill(self.bg if with_bg else Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for l in (self.layers if layers is None else layers):
            l.draw(p)
        p.end()
        return img

    def merge_down(self):
        i = self.sel
        if i <= 0:
            return
        self.checkpoint()
        a, b = self.layers[i - 1], self.layers[i]
        n = Layer("image", name=a.name)
        n.image = self.render(False, [a, b])
        n.cx, n.cy = self.w / 2, self.h / 2
        self.layers[i - 1:i + 1] = [n]
        self.sel = i - 1
        self.structure.emit()
        self.changed.emit()

    def flatten(self):
        if len(self.layers) < 2:
            return
        self.checkpoint()
        n = Layer("image", name="Background")
        n.image = self.render(False)
        n.cx, n.cy = self.w / 2, self.h / 2
        self.layers = [n]
        self.sel = 0
        self.structure.emit()
        self.changed.emit()

    # ---- canvas operations ---------------------------------------------
    def rotate_canvas(self, deg):
        self.checkpoint()
        W, H = self.w, self.h
        for l in self.layers:
            x, y = l.cx, l.cy
            if deg == 90:
                l.cx, l.cy, l.sh_dx, l.sh_dy = H - y, x, -l.sh_dy, l.sh_dx
            elif deg == -90:
                l.cx, l.cy, l.sh_dx, l.sh_dy = y, W - x, l.sh_dy, -l.sh_dx
            else:
                l.cx, l.cy, l.sh_dx, l.sh_dy = W - x, H - y, -l.sh_dx, -l.sh_dy
            l.rot = ((l.rot + deg + 180) % 360) - 180
        if deg in (90, -90):
            self.w, self.h = H, W
        self.structure.emit()
        self.changed.emit()

    def flip_canvas(self, horizontal):
        self.checkpoint()
        for l in self.layers:
            if horizontal:
                l.cx, l.sh_dx, l.flipx = self.w - l.cx, -l.sh_dx, not l.flipx
            else:
                l.cy, l.sh_dy, l.flipy = self.h - l.cy, -l.sh_dy, not l.flipy
            l.rot = -l.rot
        self.structure.emit()
        self.changed.emit()

    def resize_canvas(self, nw, nh):
        self.checkpoint()
        dx, dy = (nw - self.w) / 2, (nh - self.h) / 2
        for l in self.layers:
            l.cx += dx
            l.cy += dy
        self.w, self.h = int(nw), int(nh)
        self.structure.emit()
        self.changed.emit()

    def resize_image(self, nw, nh):
        self.checkpoint()
        fx, fy = nw / self.w, nh / self.h
        f = (fx + fy) / 2
        for l in self.layers:
            l.cx *= fx
            l.cy *= fy
            l.sh_dx *= fx
            l.sh_dy *= fy
            l.sh_blur *= f
            if l.kind == "image":
                l.sx *= fx
                l.sy *= fy
            elif l.kind == "text":
                l.font_size *= f
                l.stroke_width *= f
                l.letter_spacing *= f
                l.touch()
            else:
                l.w *= fx
                l.h *= fy
                l.stroke_width *= f
                l.radius *= f
                l.touch()
        self.w, self.h = int(nw), int(nh)
        self.structure.emit()
        self.changed.emit()

    def crop(self, r):
        self.checkpoint()
        for l in self.layers:
            l.cx -= r.x()
            l.cy -= r.y()
        self.w, self.h = int(r.width()), int(r.height())
        self.structure.emit()
        self.changed.emit()

    # ---- project file ---------------------------------------------------
    def save_project(self, path):
        meta = dict(version=1, w=self.w, h=self.h, bg=self.bg.name(QColor.NameFormat.HexArgb),
                    sel=self.sel, layers=[l.to_dict() for l in self.layers])
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("project.json", json.dumps(meta, ensure_ascii=False, indent=1))
            for i, l in enumerate(self.layers):
                if l.kind == "image" and l.image is not None:
                    ba = QByteArray()
                    buf = QBuffer(ba)
                    buf.open(QIODevice.OpenModeFlag.WriteOnly)
                    l.image.save(buf, "PNG")
                    buf.close()
                    z.writestr(f"layers/{i}.png", ba.data(), compress_type=zipfile.ZIP_STORED)
        self.path = str(path)
        self.dirty = False

    @staticmethod
    def load_project(path):
        with zipfile.ZipFile(path, "r") as z:
            meta = json.loads(z.read("project.json").decode("utf-8"))
            doc = Document(meta["w"], meta["h"], QColor(meta.get("bg", "#ffffffff")))
            for i, d in enumerate(meta["layers"]):
                l = Layer.from_dict(d)
                if l.kind == "image":
                    img = QImage.fromData(z.read(f"layers/{i}.png"))
                    l.image = img.convertToFormat(FMT)
                doc.layers.append(l)
            doc.sel = clamp(meta.get("sel", len(doc.layers) - 1), -1, len(doc.layers) - 1)
        doc.path = str(path)
        return doc


# =============================================================================
#  Reusable widgets / dialogs
# =============================================================================
class ColorButton(QPushButton):
    colorChanged = pyqtSignal(QColor)

    def __init__(self, color="#000000", alpha=True, size=(52, 24)):
        super().__init__()
        self._c = QColor(color)
        self.alpha = alpha
        self.setFixedSize(*size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._chk = make_checker(n=5)
        self.clicked.connect(self._pick)

    def color(self):
        return QColor(self._c)

    def setColor(self, c):
        self._c = QColor(c)
        self.update()

    def _pick(self):
        opt = QColorDialog.ColorDialogOption.DontUseNativeDialog
        if self.alpha:
            opt |= QColorDialog.ColorDialogOption.ShowAlphaChannel
        c = QColorDialog.getColor(self._c, self.window(), "Choose color", opt)
        if c.isValid():
            self.setColor(c)
            self.colorChanged.emit(QColor(c))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 5, 5)
        p.setClipPath(path)
        p.fillRect(r, QBrush(self._chk))
        p.fillRect(r, self._c)
        p.setClipping(False)
        p.setPen(QPen(QColor("#6a6a72"), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 5, 5)


class SliderSpin(QWidget):
    valueChanged = pyqtSignal(float)

    def __init__(self, lo, hi, val=0, suffix="", decimals=0):
        super().__init__()
        self._k = 10 ** decimals
        self._lock = False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(int(lo * self._k), int(hi * self._k))
        self.spin = QDoubleSpinBox()
        self.spin.setRange(lo, hi)
        self.spin.setDecimals(decimals)
        self.spin.setSuffix(suffix)
        self.spin.setFixedWidth(74)
        lay.addWidget(self.slider, 1)
        lay.addWidget(self.spin)
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)
        self.setValue(val)

    def _from_slider(self, v):
        if self._lock:
            return
        self._lock = True
        self.spin.setValue(v / self._k)
        self._lock = False
        self.valueChanged.emit(v / self._k)

    def _from_spin(self, v):
        if self._lock:
            return
        self._lock = True
        self.slider.setValue(int(round(v * self._k)))
        self._lock = False
        self.valueChanged.emit(v)

    def setValue(self, v):
        self._lock = True
        self.slider.setValue(int(round(v * self._k)))
        self.spin.setValue(v)
        self._lock = False

    def value(self):
        return self.spin.value()


class NewDocDialog(QDialog):
    PRESETS = [("Custom", 0, 0), ("HD  1920 x 1080", 1920, 1080), ("Square  1080 x 1080", 1080, 1080),
               ("Story  1080 x 1920", 1080, 1920), ("4K  3840 x 2160", 3840, 2160),
               ("A4 (150 dpi)  1240 x 1754", 1240, 1754), ("Banner  1500 x 500", 1500, 500)]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New Document")
        form = QFormLayout(self)
        self.preset = QComboBox()
        for n, _, _ in self.PRESETS:
            self.preset.addItem(n)
        self.w = QSpinBox()
        self.h = QSpinBox()
        for s, v in ((self.w, 1920), (self.h, 1080)):
            s.setRange(1, 30000)
            s.setValue(v)
            s.setSuffix(" px")
        self.bg = QComboBox()
        self.bg.addItems(["White", "Black", "Transparent", "Custom color..."])
        self.bgc = ColorButton("#ffffff", alpha=False)
        self.bgc.setVisible(False)
        form.addRow("Preset", self.preset)
        form.addRow("Width", self.w)
        form.addRow("Height", self.h)
        form.addRow("Background", self.bg)
        form.addRow("", self.bgc)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)
        self.preset.currentIndexChanged.connect(self._preset)
        self.bg.currentIndexChanged.connect(lambda i: self.bgc.setVisible(i == 3))

    def _preset(self, i):
        _, w, h = self.PRESETS[i]
        if w:
            self.w.setValue(w)
            self.h.setValue(h)

    def values(self):
        i = self.bg.currentIndex()
        col = [QColor("white"), QColor("black"), QColor(0, 0, 0, 0), self.bgc.color()][i]
        return self.w.value(), self.h.value(), col


class SizeDialog(QDialog):
    def __init__(self, parent, title, w, h, lock=True):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._ratio = w / h
        self._busy = False
        form = QFormLayout(self)
        self.w, self.h = QSpinBox(), QSpinBox()
        for s, v in ((self.w, w), (self.h, h)):
            s.setRange(1, 30000)
            s.setValue(v)
            s.setSuffix(" px")
        self.lock = QCheckBox("Keep proportions")
        self.lock.setChecked(lock)
        form.addRow("Width", self.w)
        form.addRow("Height", self.h)
        form.addRow("", self.lock)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)
        self.w.valueChanged.connect(lambda v: self._link(True))
        self.h.valueChanged.connect(lambda v: self._link(False))

    def _link(self, from_w):
        if self._busy or not self.lock.isChecked():
            return
        self._busy = True
        if from_w:
            self.h.setValue(max(1, round(self.w.value() / self._ratio)))
        else:
            self.w.setValue(max(1, round(self.h.value() * self._ratio)))
        self._busy = False

    def values(self):
        return self.w.value(), self.h.value()


class ParamDialog(QDialog):
    """Generic slider dialog with live preview."""

    def __init__(self, parent, title, params, on_change):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(380)
        self.on_change = on_change
        form = QFormLayout(self)
        self.sliders = []
        for label, lo, hi, default in params:
            s = SliderSpin(lo, hi, default)
            s.valueChanged.connect(lambda _v: self.on_change(self.values()))
            self.sliders.append(s)
            form.addRow(label, s)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def values(self):
        return [s.value() for s in self.sliders]


# =============================================================================
#  Tool options (shared state between option-bar and canvas)
# =============================================================================
class ToolOptions:
    def __init__(self):
        self.fg = QColor("#000000")
        self.brush_size = 30
        self.hardness = 0.8
        self.opacity = 1.0
        self.auto_select = True
        self.shape = "rect"
        self.shape_fill = QColor("#2d7ff9")
        self.shape_stroke = QColor("#000000")
        self.shape_stroke_w = 0.0
        self.text_size = 120
        self.font_family = "Arial"


HANDLES = [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]


# =============================================================================
#  Canvas
# =============================================================================
class Canvas(QWidget):
    zoom_changed = pyqtSignal(float)
    mouse_moved = pyqtSignal(float, float)
    color_picked = pyqtSignal(QColor)
    edit_text_requested = pyqtSignal()
    message = pyqtSignal(str)

    def __init__(self, opts):
        super().__init__()
        self.opts = opts
        self.doc = None
        self.tool = "move"
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self.fit_mode = True
        self.drag = None
        self.panning = None
        self.space = False
        self.mouse = None
        self.crop_rect = None
        self._tips = {}
        self._checker = make_checker()
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(320, 240)
        self.set_tool("move")

    # ---- setup / view ---------------------------------------------------
    def set_doc(self, doc):
        self.doc = doc
        self.drag = None
        self.crop_rect = None
        self.fit()

    def set_tool(self, tool):
        self.tool = tool
        if tool != "crop":
            self.crop_rect = None
        cur = {"move": Qt.CursorShape.ArrowCursor, "text": Qt.CursorShape.IBeamCursor,
               "hand": Qt.CursorShape.OpenHandCursor}.get(tool, Qt.CursorShape.CrossCursor)
        self.setCursor(cur)
        self.update()

    def to_doc(self, pos):
        return QPointF((pos.x() - self.pan.x()) / self.zoom, (pos.y() - self.pan.y()) / self.zoom)

    def to_screen(self, pt):
        return QPointF(pt.x() * self.zoom + self.pan.x(), pt.y() * self.zoom + self.pan.y())

    def fit(self):
        if not self.doc:
            return
        m = 48
        z = min((self.width() - m) / self.doc.w, (self.height() - m) / self.doc.h)
        self.zoom = clamp(z, 0.02, 8.0)
        self.pan = QPointF((self.width() - self.doc.w * self.zoom) / 2, (self.height() - self.doc.h * self.zoom) / 2)
        self.fit_mode = True
        self.zoom_changed.emit(self.zoom)
        self.update()

    def zoom_at(self, pos, factor):
        nz = clamp(self.zoom * factor, 0.02, 64.0)
        self.pan = pos - (pos - self.pan) * (nz / self.zoom)
        self.zoom = nz
        self.fit_mode = False
        self.zoom_changed.emit(nz)
        self.update()

    def set_zoom(self, z):
        self.zoom_at(QPointF(self.width() / 2, self.height() / 2), z / self.zoom)

    def resizeEvent(self, e):
        if self.fit_mode:
            self.fit()

    def wheelEvent(self, e):
        self.zoom_at(e.position(), 1.15 ** (e.angleDelta().y() / 120.0))

    # ---- geometry helpers ----------------------------------------------
    def box_pt(self, l, ux, uy):
        W, H = l.box_size()
        th = math.radians(l.rot)
        co, si = math.cos(th), math.sin(th)
        x, y = ux * W / 2, uy * H / 2
        return QPointF(l.cx + x * co - y * si, l.cy + x * si + y * co)

    def rot_handle_pos(self, l):
        top = self.to_screen(self.box_pt(l, 0, -1))
        ctr = self.to_screen(QPointF(l.cx, l.cy))
        dx, dy = top.x() - ctr.x(), top.y() - ctr.y()
        n = math.hypot(dx, dy) or 1.0
        return QPointF(top.x() + dx / n * 28, top.y() + dy / n * 28)

    def active_handles(self, l):
        if l.kind == "shape" and l.shape in ("line", "arrow"):
            return [(-1, 0), (1, 0)]
        return HANDLES

    def hit_handle(self, pos):
        l = self.doc.current() if self.doc else None
        if not l or l.locked or not l.visible or self.tool != "move":
            return None
        rp = self.rot_handle_pos(l)
        if math.hypot(pos.x() - rp.x(), pos.y() - rp.y()) < 10:
            return "rot"
        for h in self.active_handles(l):
            s = self.to_screen(self.box_pt(l, *h))
            if math.hypot(pos.x() - s.x(), pos.y() - s.y()) < 9:
                return h
        return None

    def pick(self, pt, only=None):
        for l in reversed(self.doc.layers):
            if l.visible and (only is None or l.kind == only) and l.hit(pt):
                return l
        return None

    # ---- painting -------------------------------------------------------
    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#18181b"))
        if not self.doc:
            return
        doc, z = self.doc, self.zoom
        r = QRectF(self.pan.x(), self.pan.y(), doc.w * z, doc.h * z)
        p.fillRect(r.translated(4, 6), QColor(0, 0, 0, 90))
        vis = r.intersected(QRectF(self.rect())).toAlignedRect()
        if not vis.isEmpty():
            p.fillRect(vis, QBrush(self._checker))
            dpr = self.devicePixelRatioF()
            buf = QImage(int(vis.width() * dpr), int(vis.height() * dpr), FMT)
            buf.setDevicePixelRatio(dpr)
            buf.fill(0)
            bp = QPainter(buf)
            bp.setRenderHint(QPainter.RenderHint.Antialiasing)
            bp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            bp.translate(-vis.x(), -vis.y())
            bp.translate(self.pan)
            bp.scale(z, z)
            bp.setClipRect(QRectF(0, 0, doc.w, doc.h))
            if doc.bg.alpha():
                bp.fillRect(QRectF(0, 0, doc.w, doc.h), doc.bg)
            for l in doc.layers:
                l.draw(bp)
            bp.end()
            p.drawImage(vis.topLeft(), buf)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.draw_overlay(p)

    def draw_overlay(self, p):
        l = self.doc.current()
        blue = QColor("#2d8cff")
        if self.tool in ("move", "text") and l and l.visible:
            quad = [self.to_screen(self.box_pt(l, ux, uy)) for ux, uy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            p.setPen(QPen(blue, 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolygon(QPolygonF(quad))
            if self.tool == "move" and not l.locked:
                p.setBrush(QColor("white"))
                for h in self.active_handles(l):
                    c = self.to_screen(self.box_pt(l, *h))
                    p.drawRect(QRectF(c.x() - 4, c.y() - 4, 8, 8))
                top = self.to_screen(self.box_pt(l, 0, -1))
                rp = self.rot_handle_pos(l)
                p.drawLine(top, rp)
                p.drawEllipse(rp, 5, 5)
        if self.tool in ("brush", "eraser") and self.mouse is not None:
            rad = max(1.0, self.opts.brush_size * self.zoom / 2)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(0, 0, 0, 200), 2))
            p.drawEllipse(self.mouse, rad, rad)
            p.setPen(QPen(QColor(255, 255, 255, 230), 1))
            p.drawEllipse(self.mouse, rad, rad)
        if self.tool == "crop" and self.crop_rect is not None:
            a = self.to_screen(self.crop_rect.topLeft())
            b = self.to_screen(self.crop_rect.bottomRight())
            sr = QRectF(a, b)
            path = QPainterPath()
            path.addRect(QRectF(self.rect()))
            path.addRect(sr)
            p.fillPath(path, QColor(0, 0, 0, 140))
            p.setPen(QPen(QColor("white"), 1, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(sr)
            p.setPen(QColor("white"))
            p.drawText(sr.topLeft() + QPointF(4, -6),
                       f"{int(self.crop_rect.width())} x {int(self.crop_rect.height())}   (Enter = apply, Esc = cancel)")

    # ---- mouse ----------------------------------------------------------
    def mousePressEvent(self, e):
        self.setFocus()
        pos = e.position()
        if e.button() == Qt.MouseButton.MiddleButton or (
                e.button() == Qt.MouseButton.LeftButton and (self.space or self.tool == "hand")):
            self.panning = (pos, QPointF(self.pan))
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if e.button() != Qt.MouseButton.LeftButton or not self.doc:
            return
        fn = getattr(self, "press_" + self.tool, None)
        if fn:
            fn(pos, e)

    def mouseMoveEvent(self, e):
        pos = e.position()
        self.mouse = pos
        if self.doc:
            d = self.to_doc(pos)
            self.mouse_moved.emit(d.x(), d.y())
        if self.panning:
            self.pan = self.panning[1] + (pos - self.panning[0])
            self.fit_mode = False
            self.update()
            return
        if not self.doc:
            return
        if e.buttons() & Qt.MouseButton.LeftButton:
            fn = getattr(self, "move_" + self.tool, None)
            if fn:
                fn(pos, e)
        elif self.tool == "move":
            self.update_hover_cursor(pos)
        if self.tool in ("brush", "eraser"):
            self.update()

    def mouseReleaseEvent(self, e):
        if self.panning:
            self.panning = None
            if self.space:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.set_tool(self.tool)
            return
        if e.button() == Qt.MouseButton.LeftButton and self.doc:
            fn = getattr(self, "release_" + self.tool, None)
            if fn:
                fn(e.position(), e)

    def mouseDoubleClickEvent(self, e):
        if self.doc and self.tool == "move" and e.button() == Qt.MouseButton.LeftButton:
            l = self.pick(self.to_doc(e.position()))
            if l is not None and l.kind == "text":
                self.doc.select(self.doc.layers.index(l))
                self.edit_text_requested.emit()

    def update_hover_cursor(self, pos):
        h = self.hit_handle(pos)
        if h == "rot":
            c = Qt.CursorShape.PointingHandCursor
        elif h is None:
            c = Qt.CursorShape.ArrowCursor
        elif h[0] and h[1]:
            c = Qt.CursorShape.SizeFDiagCursor if h[0] == h[1] else Qt.CursorShape.SizeBDiagCursor
        else:
            c = Qt.CursorShape.SizeHorCursor if h[0] else Qt.CursorShape.SizeVerCursor
        self.setCursor(c)

    def _cp_once(self, d):
        if not d.get("cp"):
            self.doc.checkpoint()
            d["cp"] = True

    # ---- Move tool ------------------------------------------------------
    def press_move(self, pos, e):
        doc = self.doc
        l = doc.current()
        h = self.hit_handle(pos)
        if h is not None:
            self.begin_handle(l, h)
            return
        pt = self.to_doc(pos)
        target = self.pick(pt) if self.opts.auto_select else l
        if target is None:
            return
        if target is not l:
            doc.select(doc.layers.index(target))
        if target.locked:
            self.message.emit("This layer is locked.")
            return
        self.drag = dict(kind="move", start=pt, cx=target.cx, cy=target.cy, layer=target, cp=False)

    def move_move(self, pos, e):
        d = self.drag
        if not d:
            return
        if d["kind"] == "move":
            self._cp_once(d)
            m = self.to_doc(pos)
            dx, dy = m.x() - d["start"].x(), m.y() - d["start"].y()
            if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                if abs(dx) > abs(dy):
                    dy = 0
                else:
                    dx = 0
            d["layer"].cx, d["layer"].cy = d["cx"] + dx, d["cy"] + dy
        else:
            self._cp_once(d)
            self.update_handle(pos, e)
        self.doc.changed.emit()

    def release_move(self, pos, e):
        if self.drag:
            moved = self.drag.get("cp")
            self.drag = None
            if moved:
                self.doc.structure.emit()

    def begin_handle(self, l, h):
        W, H = l.box_size()
        self.drag = dict(kind="rot" if h == "rot" else "scale", layer=l, h=h, cx=l.cx, cy=l.cy,
                         rot=l.rot, W=W, H=H, sx=l.sx, sy=l.sy, fs=l.font_size, w=l.w, h_=l.h,
                         pad=l.shape_pad() if l.kind == "shape" else 0, cp=False)

    def update_handle(self, pos, e):
        d = self.drag
        l = d["layer"]
        m = self.to_doc(pos)
        shift = bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if d["kind"] == "rot":
            ang = math.degrees(math.atan2(m.y() - d["cy"], m.x() - d["cx"])) + 90
            if shift:
                ang = round(ang / 15.0) * 15.0
            l.rot = ((ang + 180) % 360) - 180
            return
        hx, hy = d["h"]
        th = math.radians(d["rot"])
        co, si = math.cos(th), math.sin(th)
        dx, dy = m.x() - d["cx"], m.y() - d["cy"]
        vx, vy = dx * co + dy * si, -dx * si + dy * co
        W, H = d["W"], d["H"]
        ax, ay = -hx * W / 2, -hy * H / 2
        nW = W if hx == 0 else max(8.0, (vx - ax) * hx)
        nH = H if hy == 0 else max(8.0, (vy - ay) * hy)
        if l.kind == "text":
            s = nW / W if hx else nH / H
            nW, nH = W * s, H * s
        elif hx and hy and not shift:
            s = max(nW / W, nH / H)
            nW, nH = W * s, H * s
        ccx, ccy = ax + hx * nW / 2, ay + hy * nH / 2
        l.cx = d["cx"] + ccx * co - ccy * si
        l.cy = d["cy"] + ccx * si + ccy * co
        if l.kind == "image":
            l.sx, l.sy = d["sx"] * nW / W, d["sy"] * nH / H
        elif l.kind == "text":
            l.font_size = max(4.0, d["fs"] * nW / W)
            l.touch()
        else:
            l.w = max(1.0, nW - 2 * d["pad"])
            if l.shape not in ("line", "arrow"):
                l.h = max(1.0, nH - 2 * d["pad"])
            l.touch()

    # ---- Brush / Eraser -------------------------------------------------
    def get_tip(self, size, hardness, color):
        key = (round(size, 1), round(hardness, 2), color.rgb())
        if key in self._tips:
            return self._tips[key]
        if len(self._tips) > 60:
            self._tips.clear()
        n = max(2, int(math.ceil(size)) + 2)
        img = blank_image(n, n)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        rect = QRectF((n - size) / 2, (n - size) / 2, size, size)
        if hardness >= 0.99:
            p.setBrush(QColor(color.red(), color.green(), color.blue()))
        else:
            g = QRadialGradient(n / 2, n / 2, size / 2)
            c0 = QColor(color.red(), color.green(), color.blue(), 255)
            c1 = QColor(color.red(), color.green(), color.blue(), 0)
            g.setColorAt(0, c0)
            g.setColorAt(max(0.01, min(0.98, hardness)), c0)
            g.setColorAt(1, c1)
            p.setBrush(QBrush(g))
        p.drawEllipse(rect)
        p.end()
        self._tips[key] = img
        return img

    def press_brush(self, pos, e):
        doc = self.doc
        l = doc.current()
        if l is None:
            doc.checkpoint()
            l = new_raster_layer(doc)
            doc.add_layer(l)
        elif l.locked or not l.visible:
            self.message.emit("The selected layer is locked or hidden.")
            return
        elif l.kind != "image":
            ans = QMessageBox.question(self, APP_NAME,
                                       "This layer must be rasterized before you can paint on it.\nContinue?")
            if ans != QMessageBox.StandardButton.Yes:
                return
            doc.checkpoint()
            l.rasterize()
            doc.structure.emit()
        else:
            doc.checkpoint()
        self.drag = dict(kind="paint", layer=l, last=None)
        self.paint_to(pos)

    def paint_to(self, pos):
        d = self.drag
        l = d["layer"]
        inv, ok = l.transform().inverted()
        if not ok:
            return
        lp = inv.map(self.to_doc(pos))
        k = (abs(l.sx) + abs(l.sy)) / 2 or 1.0
        size = max(1.0, self.opts.brush_size / k)
        eraser = self.tool == "eraser"
        tip = self.get_tip(size, self.opts.hardness, QColor(0, 0, 0) if eraser else self.opts.fg)
        p = QPainter(l.image)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if eraser:
            p.setCompositionMode(CM.CompositionMode_DestinationOut)
        p.setOpacity(self.opts.opacity)
        last = d["last"]
        step = max(0.6, size * 0.1)
        if last is None:
            pts = [lp]
        else:
            dist = math.hypot(lp.x() - last.x(), lp.y() - last.y())
            n = max(1, int(dist / step))
            pts = [QPointF(last.x() + (lp.x() - last.x()) * i / n, last.y() + (lp.y() - last.y()) * i / n)
                   for i in range(1, n + 1)]
        for q in pts:
            p.drawImage(QPointF(q.x() - tip.width() / 2, q.y() - tip.height() / 2), tip)
        p.end()
        d["last"] = lp
        l.touch(shadow=False)
        self.doc.changed.emit()

    def move_brush(self, pos, e):
        if self.drag and self.drag["kind"] == "paint":
            self.paint_to(pos)

    def release_brush(self, pos, e):
        if self.drag and self.drag["kind"] == "paint":
            self.drag["layer"].touch()
            self.drag = None
            self.doc.structure.emit()

    press_eraser, move_eraser, release_eraser = press_brush, move_brush, release_brush

    # ---- Text tool ------------------------------------------------------
    def press_text(self, pos, e):
        pt = self.to_doc(pos)
        hit = self.pick(pt, only="text")
        if hit is not None:
            self.doc.select(self.doc.layers.index(hit))
        else:
            self.doc.checkpoint()
            l = Layer("text", name="Text", text="Your text", font_family=self.opts.font_family,
                      font_size=float(self.opts.text_size), color=QColor(self.opts.fg))
            l.cx, l.cy = pt.x(), pt.y()
            self.doc.add_layer(l)
        self.edit_text_requested.emit()

    # ---- Shape tool -----------------------------------------------------
    def make_shape_layer(self, shape):
        o = self.opts
        if shape in ("line", "arrow"):
            return Layer("shape", name=SHAPE_NAMES[shape], shape=shape, w=240.0,
                         stroke_color=QColor(o.shape_fill),
                         stroke_width=o.shape_stroke_w if o.shape_stroke_w > 0 else 6.0)
        return Layer("shape", name=SHAPE_NAMES[shape], shape=shape, fill=QColor(o.shape_fill),
                     stroke_color=QColor(o.shape_stroke), stroke_width=o.shape_stroke_w,
                     radius=40.0 if shape == "rounded" else 0.0, w=200.0, h=200.0)

    def press_shape(self, pos, e):
        self.drag = dict(kind="shape", start=self.to_doc(pos), layer=None)

    def move_shape(self, pos, e):
        d = self.drag
        if not d:
            return
        m, s = self.to_doc(pos), d["start"]
        if d["layer"] is None:
            if math.hypot(m.x() - s.x(), m.y() - s.y()) * self.zoom < 4:
                return
            self.doc.checkpoint()
            l = self.make_shape_layer(self.opts.shape)
            l.cx, l.cy = s.x(), s.y()
            self.doc.add_layer(l)
            d["layer"] = l
        l = d["layer"]
        dx, dy = m.x() - s.x(), m.y() - s.y()
        shift = bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if l.shape in ("line", "arrow"):
            ang, length = math.atan2(dy, dx), math.hypot(dx, dy)
            if shift:
                ang = round(ang / (math.pi / 12)) * (math.pi / 12)
            l.w = max(2.0, length)
            l.rot = math.degrees(ang)
            l.cx, l.cy = s.x() + math.cos(ang) * length / 2, s.y() + math.sin(ang) * length / 2
        else:
            if shift:
                side = max(abs(dx), abs(dy))
                dx, dy = math.copysign(side, dx), math.copysign(side, dy)
            l.w, l.h = max(1.0, abs(dx)), max(1.0, abs(dy))
            l.cx, l.cy = s.x() + dx / 2, s.y() + dy / 2
        l.touch()
        self.doc.changed.emit()

    def release_shape(self, pos, e):
        d, self.drag = self.drag, None
        if not d:
            return
        if d["layer"] is None:                       # simple click -> default sized shape
            self.doc.checkpoint()
            l = self.make_shape_layer(self.opts.shape)
            l.cx, l.cy = d["start"].x(), d["start"].y()
            self.doc.add_layer(l)
        else:
            self.doc.structure.emit()

    # ---- Eyedropper -----------------------------------------------------
    def press_eyedropper(self, pos, e):
        self.move_eyedropper(pos, e)

    def move_eyedropper(self, pos, e):
        pt = self.to_doc(pos)
        x, y = int(pt.x()), int(pt.y())
        if 0 <= x < self.doc.w and 0 <= y < self.doc.h:
            c = self.doc.render().pixelColor(x, y)
            if c.alpha() > 0:
                self.color_picked.emit(QColor(c.red(), c.green(), c.blue()))

    # ---- Crop -----------------------------------------------------------
    def press_crop(self, pos, e):
        self.drag = dict(kind="crop", start=self.to_doc(pos))
        self.crop_rect = None

    def move_crop(self, pos, e):
        if self.drag and self.drag["kind"] == "crop":
            r = QRectF(self.drag["start"], self.to_doc(pos)).normalized()
            self.crop_rect = r.intersected(QRectF(0, 0, self.doc.w, self.doc.h))
            self.update()

    def release_crop(self, pos, e):
        self.drag = None

    def apply_crop(self):
        r = self.crop_rect
        if r is None or r.width() < 2 or r.height() < 2:
            self.message.emit("Drag a rectangle with the Crop tool first.")
            return
        self.doc.crop(r.toRect())
        self.crop_rect = None
        self.fit()

    def cancel_crop(self):
        self.crop_rect = None
        self.update()

    # ---- keyboard -------------------------------------------------------
    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_Space and not e.isAutoRepeat():
            self.space = True
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            return
        if self.tool == "crop":
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.apply_crop()
                return
            if k == Qt.Key.Key_Escape:
                self.cancel_crop()
                return
        if self.tool == "move" and self.doc and k in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            l = self.doc.current()
            if l and not l.locked:
                step = 10 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
                dx = {Qt.Key.Key_Left: -step, Qt.Key.Key_Right: step}.get(k, 0)
                dy = {Qt.Key.Key_Up: -step, Qt.Key.Key_Down: step}.get(k, 0)
                self.doc.set_attrs({"cx": l.cx + dx, "cy": l.cy + dy}, key=("nudge", id(l)))
            return
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key.Key_Space and not e.isAutoRepeat():
            self.space = False
            self.set_tool(self.tool)
            return
        super().keyReleaseEvent(e)


# =============================================================================
#  Layers panel
# =============================================================================
class LayersPanel(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.doc = None
        self._busy = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)

        top = QHBoxLayout()
        self.blend = QComboBox()
        self.blend.addItems(list(BLEND_MODES))
        top.addWidget(QLabel("Blend"))
        top.addWidget(self.blend, 1)
        lay.addLayout(top)
        self.opacity = SliderSpin(0, 100, 100, "%")
        row = QHBoxLayout()
        row.addWidget(QLabel("Opacity"))
        row.addWidget(self.opacity, 1)
        lay.addLayout(row)

        self.list = QListWidget()
        self.list.setIconSize(QSize(44, 44))
        self.list.setSpacing(2)
        lay.addWidget(self.list, 1)

        btns = QHBoxLayout()
        btns.setSpacing(4)
        for icon, tip, fn in (("plus", "New raster layer", main.new_layer),
                              ("text", "New text layer", main.new_text_layer),
                              ("copy", "Duplicate layer", main.duplicate_layer),
                              ("up", "Move layer up", lambda: main.shift_layer(+1)),
                              ("down", "Move layer down", lambda: main.shift_layer(-1)),
                              ("lock", "Lock / unlock layer", main.toggle_lock),
                              ("trash", "Delete layer", main.delete_layer)):
            b = QToolButton()
            b.setIcon(make_icon(icon, size=20))
            b.setIconSize(QSize(20, 20))
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, f=fn: f())
            btns.addWidget(b)
        lay.addLayout(btns)

        self.list.currentItemChanged.connect(self._current_changed)
        self.list.itemChanged.connect(self._item_changed)
        self.opacity.valueChanged.connect(lambda v: self._set("opacity", v / 100.0))
        self.blend.activated.connect(lambda i: self._set("blend", self.blend.itemText(i)))

    def set_doc(self, doc):
        self.doc = doc

    def _set(self, attr, v):
        if not self._busy and self.doc:
            self.doc.set_attrs({attr: v})

    def rebuild(self):
        doc = self.doc
        self._busy = True
        self.list.clear()
        for i in reversed(range(len(doc.layers))):
            l = doc.layers[i]
            it = QListWidgetItem(QIcon(l.thumbnail()), l.name)
            it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable |
                        Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEditable)
            it.setCheckState(Qt.CheckState.Checked if l.visible else Qt.CheckState.Unchecked)
            it.setData(Qt.ItemDataRole.UserRole, i)
            self.list.addItem(it)
            if i == doc.sel:
                self.list.setCurrentItem(it)
        self._busy = False
        self.sync_controls()

    def select_current(self):
        self._busy = True
        for r in range(self.list.count()):
            it = self.list.item(r)
            if it.data(Qt.ItemDataRole.UserRole) == self.doc.sel:
                self.list.setCurrentItem(it)
        self._busy = False
        self.sync_controls()

    def update_thumbs(self):
        if not self.doc:
            return
        self._busy = True
        for r in range(self.list.count()):
            it = self.list.item(r)
            i = it.data(Qt.ItemDataRole.UserRole)
            if 0 <= i < len(self.doc.layers):
                it.setIcon(QIcon(self.doc.layers[i].thumbnail()))
        self._busy = False

    def sync_controls(self):
        l = self.doc.current() if self.doc else None
        self._busy = True
        self.opacity.setEnabled(l is not None)
        self.blend.setEnabled(l is not None)
        if l:
            if not self.opacity.spin.hasFocus():
                self.opacity.setValue(round(l.opacity * 100))
            self.blend.setCurrentText(l.blend)
        self._busy = False

    def _current_changed(self, cur, prev):
        if self._busy or cur is None:
            return
        self.doc.select(cur.data(Qt.ItemDataRole.UserRole))

    def _item_changed(self, it):
        if self._busy:
            return
        i = it.data(Qt.ItemDataRole.UserRole)
        if not (0 <= i < len(self.doc.layers)):
            return
        l = self.doc.layers[i]
        vis = it.checkState() == Qt.CheckState.Checked
        if vis != l.visible:
            self.doc.set_attrs({"visible": vis}, key=("vis", id(l)), layer=l)
        elif it.text() != l.name:
            self.doc.set_attrs({"name": it.text()}, layer=l)


# =============================================================================
#  Properties panel
# =============================================================================
class PropertiesPanel(QScrollArea):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.doc = None
        self._busy = False
        self.refs = []
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)

        self.title = QLabel("No layer selected")
        self.title.setStyleSheet("font-weight:600; color:#9fb4d6;")
        lay.addWidget(self.title)

        # ---- Transform
        g = self.group("Transform", lay)
        g.addWidget(self.row("X", self.spin("cx", -50000, 50000, 1, 1, " px")))
        g.addWidget(self.row("Y", self.spin("cy", -50000, 50000, 1, 1, " px")))
        g.addWidget(self.row("Rotation", self.spin("rot", -180, 180, 1, 1, " °")))
        self.scale = QDoubleSpinBox()
        self.scale.setRange(1, 10000)
        self.scale.setDecimals(1)
        self.scale.setSuffix(" %")
        self.scale.valueChanged.connect(lambda v: self.set_many({"sx": v / 100.0, "sy": v / 100.0}))
        self.refs.append(lambda l: self.put(self.scale, (abs(l.sx) + abs(l.sy)) * 50))
        self.row_scale = self.row("Scale", self.scale)
        g.addWidget(self.row_scale)
        fl = QHBoxLayout()
        for text, attr in (("Flip H", "flipx"), ("Flip V", "flipy")):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, a=attr: self.flip(a))
            fl.addWidget(b)
        g.addLayout(fl)

        # ---- Text
        self.g_text_box, g = self.group("Text", lay, box=True)
        self.text_edit = QPlainTextEdit()
        self.text_edit.setFixedHeight(84)
        self.text_edit.setPlaceholderText("Type your text here...")
        self.text_edit.textChanged.connect(lambda: self.set("text", self.text_edit.toPlainText()))
        self.refs.append(self.refresh_text)
        g.addWidget(self.text_edit)
        self.font_combo = QComboBox()
        self.font_combo.setMaxVisibleItems(18)
        self.font_combo.activated.connect(lambda i: self.set("font_family", self.font_combo.itemText(i)))
        self.refs.append(lambda l: self.put_combo(self.font_combo, l.font_family))
        add_font = QPushButton("Add font...")
        add_font.clicked.connect(lambda _=False: main.add_font())
        fr = QHBoxLayout()
        fr.addWidget(self.font_combo, 1)
        fr.addWidget(add_font)
        g.addLayout(fr)
        g.addWidget(self.row("Size", self.spin("font_size", 1, 5000, 0, 1, " px")))
        sr = QHBoxLayout()
        self.style_btns = {}
        for text, attr in (("B", "bold"), ("I", "italic"), ("U", "underline")):
            b = QToolButton()
            b.setText(text)
            b.setCheckable(True)
            b.setFixedSize(32, 28)
            f = b.font()
            f.setBold(attr == "bold")
            f.setItalic(attr == "italic")
            f.setUnderline(attr == "underline")
            b.setFont(f)
            b.toggled.connect(lambda v, a=attr: self.set(a, bool(v)))
            self.refs.append(lambda l, b=b, a=attr: self.put_check(b, getattr(l, a)))
            sr.addWidget(b)
        sr.addSpacing(8)
        self.align_group = QButtonGroup(self)
        for text, val in (("L", "left"), ("C", "center"), ("R", "right")):
            b = QToolButton()
            b.setText(text)
            b.setCheckable(True)
            b.setFixedSize(32, 28)
            b.setToolTip(f"Align {val}")
            self.align_group.addButton(b)
            b.clicked.connect(lambda _=False, v=val: self.set("align", v))
            self.refs.append(lambda l, b=b, v=val: self.put_check(b, l.align == v))
            sr.addWidget(b)
        sr.addStretch(1)
        g.addLayout(sr)
        g.addWidget(self.row("Color", self.color("color")))
        g.addWidget(self.row("Letter sp.", self.spin("letter_spacing", -50, 500, 1, 0.5)))
        g.addWidget(self.row("Line sp.", self.spin("line_spacing", 0.3, 5, 2, 0.05)))
        g.addWidget(self.row("Outline", self.color("stroke_color")))
        g.addWidget(self.row("Outline w.", self.spin("stroke_width", 0, 200, 1, 0.5, " px")))

        # ---- Shape
        self.g_shape_box, g = self.group("Shape", lay, box=True)
        self.shape_combo = QComboBox()
        for key, label in SHAPES:
            self.shape_combo.addItem(label, key)
        self.shape_combo.activated.connect(lambda i: self.set("shape", self.shape_combo.itemData(i)))
        self.refs.append(lambda l: self.put_combo(self.shape_combo, l.shape, data=True))
        g.addWidget(self.row("Type", self.shape_combo))
        self.row_w = self.row("Width", self.spin("w", 1, 50000, 1, 1, " px"))
        self.row_h = self.row("Height", self.spin("h", 1, 50000, 1, 1, " px"))
        self.row_r = self.row("Radius", self.spin("radius", 0, 5000, 1, 1, " px"))
        self.row_fill = self.row("Fill", self.color("fill"))
        self.row_sc = self.row("Stroke", self.color("stroke_color"))
        self.lbl_sw = QLabel("Stroke w.")
        for w_ in (self.row_w, self.row_h, self.row_r, self.row_fill, self.row_sc):
            g.addWidget(w_)
        self.row_sw = self.row("Stroke w.", self.spin("stroke_width", 0, 500, 1, 0.5, " px"))
        g.addWidget(self.row_sw)

        # ---- Shadow
        _, g = self.group("Drop shadow", lay, box=True)
        sh = QCheckBox("Enable shadow")
        sh.toggled.connect(lambda v: self.set("sh_enabled", bool(v)))
        self.refs.append(lambda l: self.put_check(sh, l.sh_enabled))
        g.addWidget(sh)
        g.addWidget(self.row("Color", self.color("sh_color")))
        g.addWidget(self.row("Opacity", self.slider("sh_opacity", 0, 100, 100.0, "%")))
        g.addWidget(self.row("Blur", self.slider("sh_blur", 0, 100, 1.0, " px")))
        g.addWidget(self.row("Offset X", self.spin("sh_dx", -2000, 2000, 1, 1, " px")))
        g.addWidget(self.row("Offset Y", self.spin("sh_dy", -2000, 2000, 1, 1, " px")))
        lay.addStretch(1)
        self.setMinimumWidth(300)
        self.reload_fonts()

    # ---- builders -------------------------------------------------------
    def group(self, title, parent_layout, box=False):
        gb = QGroupBox(title)
        v = QVBoxLayout(gb)
        v.setContentsMargins(10, 14, 10, 10)
        v.setSpacing(6)
        parent_layout.addWidget(gb)
        return (gb, v) if box else v

    def row(self, label, widget):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        lab = QLabel(label)
        lab.setFixedWidth(74)
        h.addWidget(lab)
        h.addWidget(widget, 1)
        return w

    def spin(self, attr, lo, hi, dec=0, step=1, suffix=""):
        w = QDoubleSpinBox()
        w.setRange(lo, hi)
        w.setDecimals(dec)
        w.setSingleStep(step)
        w.setSuffix(suffix)
        w.valueChanged.connect(lambda v: self.set(attr, v))
        self.refs.append(lambda l: self.put(w, getattr(l, attr)))
        return w

    def slider(self, attr, lo, hi, scale, suffix=""):
        w = SliderSpin(lo, hi, 0, suffix)
        w.valueChanged.connect(lambda v: self.set(attr, v / scale))
        self.refs.append(lambda l: self.put(w, getattr(l, attr) * scale))
        return w

    def color(self, attr):
        w = ColorButton()
        w.colorChanged.connect(lambda c: self.set(attr, QColor(c)))
        self.refs.append(lambda l: w.setColor(getattr(l, attr)))
        return w

    # ---- value pushing --------------------------------------------------
    def put(self, w, v):
        if isinstance(w, SliderSpin):
            if w.spin.hasFocus() or w.slider.isSliderDown():
                return
            w.setValue(v)
            return
        if w.hasFocus():
            return
        old = w.blockSignals(True)
        w.setValue(v)
        w.blockSignals(old)

    def put_check(self, w, v):
        old = w.blockSignals(True)
        w.setChecked(bool(v))
        w.blockSignals(old)

    def put_combo(self, w, v, data=False):
        old = w.blockSignals(True)
        i = w.findData(v) if data else w.findText(v)
        if i >= 0:
            w.setCurrentIndex(i)
        w.blockSignals(old)

    def refresh_text(self, l):
        if self.text_edit.toPlainText() != l.text and not self.text_edit.hasFocus():
            old = self.text_edit.blockSignals(True)
            self.text_edit.setPlainText(l.text)
            self.text_edit.blockSignals(old)

    def reload_fonts(self, select=None):
        old = self.font_combo.blockSignals(True)
        self.font_combo.clear()
        for fam in QFontDatabase.families():
            self.font_combo.addItem(fam)
            self.font_combo.setItemData(self.font_combo.count() - 1, QFont(fam, 11), Qt.ItemDataRole.FontRole)
        self.font_combo.blockSignals(old)
        if select:
            self.put_combo(self.font_combo, select)

    # ---- edit -----------------------------------------------------------
    def set(self, attr, v):
        if self._busy or not self.doc:
            return
        self.doc.set_attrs({attr: v}, key=("p", attr, id(self.doc.current())))

    def set_many(self, d):
        if self._busy or not self.doc:
            return
        self.doc.set_attrs(d, key=("p", "many", id(self.doc.current())))

    def flip(self, attr):
        l = self.doc.current() if self.doc else None
        if l:
            self.doc.set_attrs({attr: not getattr(l, attr)}, key=("flip", attr, id(l), time.time()))

    def set_doc(self, doc):
        self.doc = doc

    def focus_text(self):
        l = self.doc.current() if self.doc else None
        if l is not None and l.kind == "text":
            self.text_edit.setFocus()
            self.text_edit.selectAll()

    def refresh(self):
        l = self.doc.current() if self.doc else None
        self.widget().setEnabled(l is not None)
        if l is None:
            self.title.setText("No layer selected")
            return
        self._busy = True
        for f in self.refs:
            f(l)
        self.g_text_box.setVisible(l.kind == "text")
        self.g_shape_box.setVisible(l.kind == "shape")
        self.row_scale.setVisible(l.kind == "image")
        is_line = l.kind == "shape" and l.shape in ("line", "arrow")
        self.row_h.setVisible(not is_line)
        self.row_fill.setVisible(not is_line)
        self.row_r.setVisible(l.shape == "rounded")
        self.title.setText(f"{l.name}   -   {l.kind} layer")
        self._busy = False


# =============================================================================
#  Style
# =============================================================================
STYLE = """
* { font-family: 'Segoe UI', 'Noto Sans', sans-serif; font-size: 9pt; }
QWidget { background: #2b2b2f; color: #dadade; }
QLabel { background: transparent; }
QMainWindow::separator { background: #18181b; width: 2px; height: 2px; }
QMenuBar { background: #212124; padding: 2px; }
QMenuBar::item { padding: 5px 11px; background: transparent; border-radius: 4px; }
QMenuBar::item:selected { background: #3b3b42; }
QMenu { background: #2f2f34; border: 1px solid #18181b; padding: 4px; }
QMenu::item { padding: 6px 30px 6px 24px; border-radius: 4px; }
QMenu::item:selected { background: #2d7ff9; color: white; }
QMenu::separator { height: 1px; background: #46464e; margin: 4px 8px; }
QToolBar { background: #212124; border: none; spacing: 4px; padding: 5px; }
QToolButton { background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 5px; }
QToolButton:hover { background: #3b3b42; }
QToolButton:checked { background: #2d7ff9; border-color: #5ba0ff; color: white; }
QToolTip { background: #1d1d20; color: #eee; border: 1px solid #46464e; padding: 4px; }
QDockWidget { titlebar-close-icon: none; font-weight: 600; }
QDockWidget::title { background: #212124; padding: 7px 10px; border-bottom: 1px solid #18181b; }
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: #1d1d20; border: 1px solid #3f3f47; border-radius: 5px; padding: 3px 6px;
    selection-background-color: #2d7ff9; }
QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus { border-color: #2d7ff9; }
QComboBox::drop-down { border: none; width: 18px; }
QComboBox QAbstractItemView { background: #1d1d20; selection-background-color: #2d7ff9; border: 1px solid #3f3f47; }
QPushButton { background: #3b3b42; border: 1px solid #4b4b54; border-radius: 5px; padding: 5px 12px; }
QPushButton:hover { background: #484851; }
QPushButton:pressed { background: #2d7ff9; }
QSlider::groove:horizontal { height: 4px; background: #18181b; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #2d7ff9; border-radius: 2px; }
QSlider::handle:horizontal { background: #ececf0; width: 12px; height: 12px; margin: -5px 0; border-radius: 6px; }
QListWidget { background: #1d1d20; border: 1px solid #3f3f47; border-radius: 6px; outline: none; }
QListWidget::item { padding: 3px; border-radius: 5px; }
QListWidget::item:hover { background: #2f2f36; }
QListWidget::item:selected { background: #2d5fae; color: white; }
QListWidget::indicator, QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid #5a5a63; border-radius: 4px; background: #1d1d20; }
QListWidget::indicator:checked, QCheckBox::indicator:checked { background: #2d7ff9; border-color: #2d7ff9; }
QGroupBox { border: 1px solid #3f3f47; border-radius: 7px; margin-top: 10px; padding-top: 6px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; color: #9aa3b5; }
QScrollArea { border: none; }
QScrollBar:vertical { background: #212124; width: 11px; margin: 0; }
QScrollBar::handle:vertical { background: #4a4a53; border-radius: 5px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: #5b5b66; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QStatusBar { background: #212124; color: #a5a5b0; }
QStatusBar::item { border: none; }
QDialog { background: #2b2b2f; }
QMessageBox { background: #2b2b2f; }
"""


# =============================================================================
#  Main window
# =============================================================================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1560, 940)
        self.setAcceptDrops(True)
        self.settings = QSettings(str(DATA_DIR / "settings.ini"), QSettings.Format.IniFormat)
        self.opts = ToolOptions()
        fams = QFontDatabase.families()
        self.opts.font_family = "Segoe UI" if "Segoe UI" in fams else QFont().family()
        self.doc = None

        self.canvas = Canvas(self.opts)
        self.setCentralWidget(self.canvas)
        self.layers_panel = LayersPanel(self)
        self.props = PropertiesPanel(self)

        self.dock_layers = self._dock("Layers", self.layers_panel, 320)
        self.dock_props = self._dock("Properties", self.props, 320)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_layers)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_props)
        self.resizeDocks([self.dock_layers, self.dock_props], [340, 560], Qt.Orientation.Vertical)

        self.thumb_timer = QTimer(self)
        self.thumb_timer.setSingleShot(True)
        self.thumb_timer.setInterval(300)
        self.thumb_timer.timeout.connect(self.layers_panel.update_thumbs)

        self.build_menus()
        self.build_toolbox()
        self.build_option_bar()
        self.build_statusbar()

        self.canvas.zoom_changed.connect(lambda z: self.lbl_zoom.setText(f"{z * 100:.0f}%"))
        self.canvas.mouse_moved.connect(lambda x, y: self.lbl_pos.setText(f"{int(x)}, {int(y)} px"))
        self.canvas.color_picked.connect(self.set_fg)
        self.canvas.edit_text_requested.connect(self.props.focus_text)
        self.canvas.message.connect(lambda m: self.statusBar().showMessage(m, 4000))

        self.set_document(Document(1280, 720, QColor("white")))
        g = self.settings.value("geometry")
        if g:
            self.restoreGeometry(g)
        s = self.settings.value("state")
        if s:
            self.restoreState(s)
        self.statusBar().showMessage(f"Data folder: {DATA_DIR}", 8000)

    def _dock(self, title, widget, width):
        d = QDockWidget(title, self)
        d.setObjectName(title)
        d.setWidget(widget)
        d.setMinimumWidth(width)
        d.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable | QDockWidget.DockWidgetFeature.DockWidgetFloatable |
                      QDockWidget.DockWidgetFeature.DockWidgetClosable)
        return d

    # ---- document binding ----------------------------------------------
    def set_document(self, doc):
        self.doc = doc
        doc.changed.connect(self.on_changed)
        doc.structure.connect(self.on_structure)
        doc.selected.connect(self.on_selected)
        self.canvas.set_doc(doc)
        self.layers_panel.set_doc(doc)
        self.props.set_doc(doc)
        self.on_structure()
        self.update_title()
        self.canvas.fit()

    def on_changed(self):
        self.canvas.update()
        self.props.refresh()
        self.layers_panel.sync_controls()
        self.thumb_timer.start()
        self.update_title()

    def on_structure(self):
        self.canvas.update()
        self.layers_panel.rebuild()
        self.props.refresh()
        self.lbl_size.setText(f"{self.doc.w} x {self.doc.h} px")

    def on_selected(self):
        self.canvas.update()
        self.layers_panel.select_current()
        self.props.refresh()

    def update_title(self):
        name = Path(self.doc.path).name if self.doc.path else "Untitled"
        self.setWindowTitle(f"{APP_NAME}  -  {name}{' *' if self.doc.dirty else ''}")

    # ---- menus ----------------------------------------------------------
    def act(self, menu, text, slot, shortcut=None, checkable=False):
        a = QAction(text, self)
        if shortcut:
            if isinstance(shortcut, (list, tuple)):
                a.setShortcuts([QKeySequence(s) for s in shortcut])
            else:
                a.setShortcut(QKeySequence(shortcut))
        a.setCheckable(checkable)
        a.triggered.connect(lambda checked=False, s=slot: s())
        menu.addAction(a)
        return a

    def build_menus(self):
        mb = self.menuBar()
        # File
        m = mb.addMenu("&File")
        self.act(m, "New...", self.new_document, "Ctrl+N")
        self.act(m, "Open...", self.open_file, "Ctrl+O")
        self.act(m, "Place Image(s) as Layers...", self.place_dialog, "Ctrl+Shift+P")
        m.addSeparator()
        self.act(m, "Save Project", self.save_project, "Ctrl+S")
        self.act(m, "Save Project As...", lambda: self.save_project(True), "Ctrl+Shift+S")
        m.addSeparator()
        ex = m.addMenu("Export")
        self.act(ex, "Export as PNG (transparent)...", lambda: self.export("png"), "Ctrl+Alt+S")
        self.act(ex, "Export as JPG...", lambda: self.export("jpg"), "Ctrl+Alt+J")
        self.act(ex, "Export as WEBP...", lambda: self.export("webp"))
        self.act(ex, "Export as BMP...", lambda: self.export("bmp"))
        m.addSeparator()
        self.act(m, "Open Data Folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(DATA_DIR))))
        m.addSeparator()
        self.act(m, "Exit", self.close, "Ctrl+Q")
        # Edit
        m = mb.addMenu("&Edit")
        self.act(m, "Undo", lambda: self.doc.undo(), "Ctrl+Z")
        self.act(m, "Redo", lambda: self.doc.redo(), ["Ctrl+Shift+Z", "Ctrl+Y"])
        m.addSeparator()
        self.act(m, "Copy Layer", self.copy_layer, "Ctrl+C")
        self.act(m, "Copy Merged", self.copy_merged, "Ctrl+Shift+C")
        self.act(m, "Paste as New Layer", self.paste, "Ctrl+V")
        m.addSeparator()
        self.act(m, "Delete Layer", self.delete_layer, "Delete")
        # Image
        m = mb.addMenu("&Image")
        self.act(m, "Image Size...", self.image_size, "Ctrl+Alt+I")
        self.act(m, "Canvas Size...", self.canvas_size, "Ctrl+Alt+C")
        self.act(m, "Canvas Background Color...", self.canvas_bg)
        self.act(m, "Crop (Crop tool)", lambda: self.tool_actions["crop"].trigger())
        m.addSeparator()
        rot = m.addMenu("Rotate Canvas")
        self.act(rot, "90° Clockwise", lambda: self.canvas_op(self.doc.rotate_canvas, 90))
        self.act(rot, "90° Counter-clockwise", lambda: self.canvas_op(self.doc.rotate_canvas, -90))
        self.act(rot, "180°", lambda: self.canvas_op(self.doc.rotate_canvas, 180))
        self.act(m, "Flip Canvas Horizontal", lambda: self.canvas_op(self.doc.flip_canvas, True))
        self.act(m, "Flip Canvas Vertical", lambda: self.canvas_op(self.doc.flip_canvas, False))
        m.addSeparator()
        self.act(m, "Adjustments (Brightness / Contrast / Saturation / Hue)...", self.adjustments, "Ctrl+U")
        # Layer
        m = mb.addMenu("&Layer")
        self.act(m, "New Layer", self.new_layer, "Ctrl+Shift+N")
        self.act(m, "New Text Layer", self.new_text_layer)
        self.act(m, "Add Image as Layer...", self.place_dialog)
        self.act(m, "Duplicate Layer", self.duplicate_layer, "Ctrl+J")
        self.act(m, "Delete Layer", self.delete_layer)
        self.act(m, "Rename Layer", self.rename_layer, "F2")
        m.addSeparator()
        self.act(m, "Lock / Unlock Layer", self.toggle_lock, "Ctrl+/")
        self.act(m, "Rasterize Layer", self.rasterize_layer)
        m.addSeparator()
        ar = m.addMenu("Arrange")
        self.act(ar, "Bring to Front", lambda: self.doc.move_layer(len(self.doc.layers) - 1), "Ctrl+Shift+]")
        self.act(ar, "Bring Forward", lambda: self.shift_layer(1), "Ctrl+]")
        self.act(ar, "Send Backward", lambda: self.shift_layer(-1), "Ctrl+[")
        self.act(ar, "Send to Back", lambda: self.doc.move_layer(0), "Ctrl+Shift+[")
        al = m.addMenu("Align to Canvas")
        self.act(al, "Center Horizontally", lambda: self.align("h"))
        self.act(al, "Center Vertically", lambda: self.align("v"))
        self.act(al, "Center Both", lambda: self.align("hv"))
        self.act(m, "Fit Layer to Canvas", self.fit_layer)
        self.act(m, "Flip Layer Horizontal", lambda: self.flip_layer("flipx"))
        self.act(m, "Flip Layer Vertical", lambda: self.flip_layer("flipy"))
        m.addSeparator()
        self.act(m, "Merge Down", self.doc_call("merge_down"), "Ctrl+E")
        self.act(m, "Flatten Image", self.doc_call("flatten"), "Ctrl+Shift+E")
        # Type
        m = mb.addMenu("&Type")
        self.act(m, "Add Font...", self.add_font)
        self.act(m, "Open Fonts Folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(FONTS_DIR))))
        self.act(m, "New Text Layer", self.new_text_layer)
        # Filter
        m = mb.addMenu("F&ilter")
        self.act(m, "Grayscale", lambda: self.apply_filter(f_grayscale))
        self.act(m, "Sepia", lambda: self.apply_filter(f_sepia))
        self.act(m, "Invert", lambda: self.apply_filter(f_invert))
        self.act(m, "Sharpen", lambda: self.apply_filter(f_sharpen))
        m.addSeparator()
        self.act(m, "Gaussian Blur...", lambda: self.param_filter("Gaussian Blur", [("Radius", 0, 100, 8)], f_blur))
        self.act(m, "Pixelate...", lambda: self.param_filter("Pixelate", [("Cell size", 1, 100, 12)], f_pixelate))
        # View
        m = mb.addMenu("&View")
        self.act(m, "Zoom In", lambda: self.canvas.zoom_at(self.canvas_center(), 1.25), ["Ctrl+=", "Ctrl++"])
        self.act(m, "Zoom Out", lambda: self.canvas.zoom_at(self.canvas_center(), 0.8), "Ctrl+-")
        self.act(m, "Fit on Screen", self.canvas.fit, "Ctrl+0")
        self.act(m, "Actual Size (100%)", lambda: self.canvas.set_zoom(1.0), "Ctrl+1")
        # Window
        self.menu_window = mb.addMenu("&Window")
        self.menu_window.addAction(self.dock_layers.toggleViewAction())
        self.menu_window.addAction(self.dock_props.toggleViewAction())
        # Help
        m = mb.addMenu("&Help")
        self.act(m, "Keyboard Shortcuts", self.show_shortcuts)
        self.act(m, f"About {APP_NAME}", self.about)

    def canvas_center(self):
        return QPointF(self.canvas.width() / 2, self.canvas.height() / 2)

    def doc_call(self, name):
        return lambda: getattr(self.doc, name)()

    # ---- toolbox / option bar ------------------------------------------
    def build_toolbox(self):
        tb = QToolBar("Tools")
        tb.setObjectName("Tools")
        tb.setOrientation(Qt.Orientation.Vertical)
        tb.setMovable(False)
        tb.setIconSize(QSize(24, 24))
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, tb)
        grp = QActionGroup(self)
        self.tool_actions = {}
        for key, tip, sc in (("move", "Move Tool", "V"), ("brush", "Brush Tool", "B"), ("eraser", "Eraser Tool", "E"),
                             ("text", "Type Tool", "T"), ("shape", "Shape Tool", "U"), ("crop", "Crop Tool", "C"),
                             ("eyedropper", "Eyedropper Tool", "I"), ("hand", "Hand Tool", "H")):
            a = QAction(make_icon(key), tip, self)
            a.setCheckable(True)
            a.setShortcut(QKeySequence(sc))
            a.setToolTip(f"{tip}  ({sc})")
            a.triggered.connect(lambda checked=False, k=key: self.set_tool(k))
            grp.addAction(a)
            tb.addAction(a)
            self.tool_actions[key] = a
        self.tool_actions["move"].setChecked(True)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        tb.addWidget(spacer)
        self.fg_btn = ColorButton("#000000", alpha=False, size=(38, 38))
        self.fg_btn.setToolTip("Foreground color (brush, new text)")
        self.fg_btn.colorChanged.connect(lambda c: setattr(self.opts, "fg", QColor(c)))
        tb.addWidget(self.fg_btn)

    def set_fg(self, c):
        self.opts.fg = QColor(c)
        self.fg_btn.setColor(c)

    def build_option_bar(self):
        tb = QToolBar("Options")
        tb.setObjectName("Options")
        tb.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)
        self.opt_stack = QStackedWidget()
        self.opt_pages = {}

        def page(name, *widgets, hint=None):
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(6, 0, 6, 0)
            h.setSpacing(10)
            for x in widgets:
                h.addWidget(x)
            if hint:
                lb = QLabel(hint)
                lb.setStyleSheet("color:#8d8d99;")
                h.addWidget(lb)
            h.addStretch(1)
            self.opt_stack.addWidget(w)
            self.opt_pages[name] = w

        # Move
        auto = QCheckBox("Auto-Select layer")
        auto.setChecked(True)
        auto.toggled.connect(lambda v: setattr(self.opts, "auto_select", bool(v)))
        page("move", auto, hint="Drag the handles to resize (Shift = free), top circle rotates (Shift = 15° steps). "
                                "Arrow keys nudge. Double-click text to edit.")
        # Brush / eraser
        size = SliderSpin(1, 500, self.opts.brush_size, " px")
        size.setFixedWidth(230)
        size.valueChanged.connect(lambda v: setattr(self.opts, "brush_size", v))
        hard = SliderSpin(0, 100, 80, "%")
        hard.setFixedWidth(210)
        hard.valueChanged.connect(lambda v: setattr(self.opts, "hardness", v / 100.0))
        opac = SliderSpin(1, 100, 100, "%")
        opac.setFixedWidth(210)
        opac.valueChanged.connect(lambda v: setattr(self.opts, "opacity", v / 100.0))
        page("brush", QLabel("Size"), size, QLabel("Hardness"), hard, QLabel("Opacity"), opac)
        # Text
        ts = QSpinBox()
        ts.setRange(6, 2000)
        ts.setValue(self.opts.text_size)
        ts.setSuffix(" px")
        ts.valueChanged.connect(lambda v: setattr(self.opts, "text_size", v))
        page("text", QLabel("New text size"), ts,
             hint="Click on the canvas to add text, then edit it in the Properties panel (font, color, outline, shadow).")
        # Shape
        sc = QComboBox()
        for key, label in SHAPES:
            sc.addItem(label, key)
        sc.activated.connect(lambda i: setattr(self.opts, "shape", sc.itemData(i)))
        fill = ColorButton(self.opts.shape_fill)
        fill.colorChanged.connect(lambda c: setattr(self.opts, "shape_fill", QColor(c)))
        stroke = ColorButton(self.opts.shape_stroke)
        stroke.colorChanged.connect(lambda c: setattr(self.opts, "shape_stroke", QColor(c)))
        sw = QDoubleSpinBox()
        sw.setRange(0, 200)
        sw.setSuffix(" px")
        sw.valueChanged.connect(lambda v: setattr(self.opts, "shape_stroke_w", v))
        page("shape", QLabel("Shape"), sc, QLabel("Fill"), fill, QLabel("Stroke"), stroke, QLabel("Width"), sw,
             hint="Drag on canvas (Shift = square / 15° line). Lines use the Fill color.")
        # Crop
        ok = QPushButton("Apply crop")
        ok.clicked.connect(lambda: self.canvas.apply_crop())
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(lambda: self.canvas.cancel_crop())
        page("crop", ok, cancel, hint="Drag a rectangle on the canvas, then press Enter.")
        page("eyedropper", hint="Click anywhere to pick a color into the foreground swatch.")
        page("hand", hint="Drag to pan. Mouse wheel zooms. (Hold Space for temporary pan with any tool.)")
        tb.addWidget(self.opt_stack)
        self.opt_stack.setCurrentWidget(self.opt_pages["move"])

    def set_tool(self, key):
        self.canvas.set_tool(key)
        self.tool_actions[key].setChecked(True)
        self.opt_stack.setCurrentWidget(self.opt_pages["brush" if key == "eraser" else key])

    def build_statusbar(self):
        sb = self.statusBar()
        self.lbl_pos, self.lbl_zoom, self.lbl_size = QLabel("0, 0 px"), QLabel("100%"), QLabel("")
        for lb in (self.lbl_size, self.lbl_pos, self.lbl_zoom):
            lb.setMinimumWidth(110)
            sb.addPermanentWidget(lb)

    # ---- file operations ------------------------------------------------
    def maybe_save(self):
        if not self.doc.dirty:
            return True
        r = QMessageBox.question(self, APP_NAME, "Save changes to the current project?",
                                 QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard |
                                 QMessageBox.StandardButton.Cancel)
        if r == QMessageBox.StandardButton.Save:
            return self.save_project()
        return r == QMessageBox.StandardButton.Discard

    def new_document(self):
        dlg = NewDocDialog(self)
        if dlg.exec() and self.maybe_save():
            w, h, col = dlg.values()
            self.set_document(Document(w, h, col))

    def open_file(self):
        exts = " ".join("*" + e for e in IMAGE_EXTS)
        path, _ = QFileDialog.getOpenFileName(
            self, "Open", self.settings.value("last_open", str(PROJECTS_DIR)),
            f"Images & projects ({exts} *{PROJECT_EXT});;Projects (*{PROJECT_EXT});;Images ({exts});;All files (*)")
        if path:
            self.settings.setValue("last_open", str(Path(path).parent))
            self.open_path(path)

    def open_path(self, path):
        if not self.maybe_save():
            return
        try:
            if str(path).lower().endswith(PROJECT_EXT):
                self.set_document(Document.load_project(path))
            else:
                img = load_image(path)
                if img is None:
                    raise ValueError("Unsupported or corrupted image.")
                doc = Document(img.width(), img.height(), QColor(0, 0, 0, 0))
                l = Layer("image", name=Path(path).stem)
                l.image = img
                l.cx, l.cy = doc.w / 2, doc.h / 2
                doc.layers.append(l)
                doc.sel = 0
                self.set_document(doc)
        except Exception as ex:
            QMessageBox.warning(self, APP_NAME, f"Could not open file:\n{ex}")

    def place_dialog(self):
        exts = " ".join("*" + e for e in IMAGE_EXTS)
        paths, _ = QFileDialog.getOpenFileNames(self, "Add image(s) as layers",
                                                self.settings.value("last_open", str(Path.home())),
                                                f"Images ({exts});;All files (*)")
        if paths:
            self.settings.setValue("last_open", str(Path(paths[0]).parent))
            self.place_images(paths)

    def place_images(self, paths):
        added = False
        for p in paths:
            img = load_image(p)
            if img is None:
                self.statusBar().showMessage(f"Could not load {Path(p).name}", 5000)
                continue
            self.add_image_layer(img, Path(p).stem, checkpoint=not added)
            added = True

    def add_image_layer(self, img, name, checkpoint=True):
        if checkpoint:
            self.doc.checkpoint()
        l = Layer("image", name=name)
        l.image = img
        l.cx, l.cy = self.doc.w / 2, self.doc.h / 2
        fit = min(1.0, self.doc.w / img.width(), self.doc.h / img.height())
        l.sx = l.sy = fit
        self.doc.add_layer(l)
        self.set_tool("move")

    def save_project(self, save_as=False):
        path = self.doc.path
        if save_as or not path:
            path, _ = QFileDialog.getSaveFileName(self, "Save project", str(PROJECTS_DIR / "Untitled"),
                                                  f"Photo Jerny project (*{PROJECT_EXT})")
            if not path:
                return False
            if not path.lower().endswith(PROJECT_EXT):
                path += PROJECT_EXT
        try:
            self.doc.save_project(path)
        except Exception as ex:
            QMessageBox.warning(self, APP_NAME, f"Could not save project:\n{ex}")
            return False
        self.update_title()
        self.statusBar().showMessage(f"Saved: {path}", 5000)
        return True

    def export(self, fmt):
        stem = Path(self.doc.path).stem if self.doc.path else "Untitled"
        filt = {"png": "PNG image (*.png)", "jpg": "JPEG image (*.jpg *.jpeg)",
                "webp": "WEBP image (*.webp)", "bmp": "BMP image (*.bmp)"}[fmt]
        path, _ = QFileDialog.getSaveFileName(self, f"Export as {fmt.upper()}", str(EXPORTS_DIR / f"{stem}.{fmt}"), filt)
        if not path:
            return
        if not path.lower().endswith("." + fmt) and not (fmt == "jpg" and path.lower().endswith(".jpeg")):
            path += "." + fmt
        quality = -1
        if fmt in ("jpg", "webp"):
            quality, ok = QInputDialog.getInt(self, "Quality", "Quality (1 - 100):", 92, 1, 100)
            if not ok:
                return
        img = self.doc.render()
        if fmt in ("jpg", "bmp"):                      # these formats have no transparency
            flat = QImage(img.size(), QImage.Format.Format_RGB32)
            flat.fill(QColor("white"))
            p = QPainter(flat)
            p.drawImage(0, 0, img)
            p.end()
            img = flat
        ok = img.save(path, {"jpg": "JPG"}.get(fmt, fmt.upper()), quality)
        if ok:
            self.statusBar().showMessage(f"Exported: {path}", 6000)
        else:
            QMessageBox.warning(self, APP_NAME, "Export failed.")

    # ---- clipboard ------------------------------------------------------
    def copy_layer(self):
        l = self.doc.current()
        if l:
            QApplication.clipboard().setImage(self.doc.render(False, [l]))
            self.statusBar().showMessage("Layer copied to clipboard", 3000)

    def copy_merged(self):
        QApplication.clipboard().setImage(self.doc.render())
        self.statusBar().showMessage("Merged image copied to clipboard", 3000)

    def paste(self):
        img = QApplication.clipboard().image()
        if img.isNull():
            self.statusBar().showMessage("Clipboard has no image", 3000)
            return
        self.add_image_layer(img.convertToFormat(FMT), "Pasted")

    # ---- layer operations ----------------------------------------------
    def new_layer(self):
        self.doc.checkpoint()
        self.doc.add_layer(new_raster_layer(self.doc))

    def new_text_layer(self):
        self.doc.checkpoint()
        l = Layer("text", name="Text", text="Your text", font_family=self.opts.font_family,
                  font_size=float(self.opts.text_size), color=QColor(self.opts.fg))
        l.cx, l.cy = self.doc.w / 2, self.doc.h / 2
        self.doc.add_layer(l)
        self.props.focus_text()

    def duplicate_layer(self):
        self.doc.duplicate_layer()

    def delete_layer(self):
        self.doc.delete_layer()

    def shift_layer(self, d):
        self.doc.move_layer(self.doc.sel + d)

    def toggle_lock(self):
        l = self.doc.current()
        if l:
            self.doc.set_attrs({"locked": not l.locked}, key=("lock", id(l), time.time()))
            self.layers_panel.update_thumbs()

    def rename_layer(self):
        l = self.doc.current()
        if not l:
            return
        name, ok = QInputDialog.getText(self, "Rename layer", "Name:", text=l.name)
        if ok and name.strip():
            self.doc.set_attrs({"name": name.strip()}, layer=l)
            self.doc.structure.emit()

    def rasterize_layer(self):
        l = self.doc.current()
        if l and l.kind != "image":
            self.doc.checkpoint()
            l.rasterize()
            self.doc.structure.emit()
            self.doc.changed.emit()

    def align(self, mode):
        l = self.doc.current()
        if l:
            d = {}
            if "h" in mode:
                d["cx"] = self.doc.w / 2
            if "v" in mode:
                d["cy"] = self.doc.h / 2
            self.doc.set_attrs(d, key=("align", time.time()))

    def fit_layer(self):
        l = self.doc.current()
        if l and l.kind == "image":
            c = l.content()
            s = min(self.doc.w / c.width(), self.doc.h / c.height())
            self.doc.set_attrs({"sx": s, "sy": s, "cx": self.doc.w / 2, "cy": self.doc.h / 2, "rot": 0.0},
                               key=("fit", time.time()))

    def flip_layer(self, attr):
        l = self.doc.current()
        if l:
            self.doc.set_attrs({attr: not getattr(l, attr)}, key=("flipl", time.time()))

    # ---- image menu -----------------------------------------------------
    def canvas_op(self, fn, *args):
        fn(*args)
        self.canvas.fit()

    def image_size(self):
        dlg = SizeDialog(self, "Image Size", self.doc.w, self.doc.h, True)
        if dlg.exec():
            w, h = dlg.values()
            self.doc.resize_image(w, h)
            self.canvas.fit()

    def canvas_size(self):
        dlg = SizeDialog(self, "Canvas Size", self.doc.w, self.doc.h, False)
        if dlg.exec():
            w, h = dlg.values()
            self.doc.resize_canvas(w, h)
            self.canvas.fit()

    def canvas_bg(self):
        c = QColorDialog.getColor(self.doc.bg, self, "Canvas background",
                                  QColorDialog.ColorDialogOption.ShowAlphaChannel |
                                  QColorDialog.ColorDialogOption.DontUseNativeDialog)
        if c.isValid():
            self.doc.checkpoint()
            self.doc.bg = c
            self.doc.changed.emit()

    # ---- filters / adjustments -----------------------------------------
    def require_image_layer(self):
        l = self.doc.current()
        if not l:
            self.statusBar().showMessage("Select a layer first.", 3000)
            return None
        if l.locked:
            self.statusBar().showMessage("This layer is locked.", 3000)
            return None
        if l.kind != "image":
            ans = QMessageBox.question(self, APP_NAME, "This layer must be rasterized first.\nContinue?")
            if ans != QMessageBox.StandardButton.Yes:
                return None
            self.doc.checkpoint()
            l.rasterize()
            self.doc.structure.emit()
        return l

    def apply_filter(self, fn):
        l = self.require_image_layer()
        if not l:
            return
        self.doc.checkpoint()
        l.image = fn(l.image, [100])
        l.touch()
        self.doc.changed.emit()
        self.doc.structure.emit()

    def param_filter(self, title, params, fn):
        l = self.require_image_layer()
        if not l:
            return
        orig = QImage(l.image)
        self.doc.checkpoint()

        def preview(vals):
            l.image = fn(orig, vals)
            l.touch()
            self.doc.changed.emit()

        dlg = ParamDialog(self, title, params, preview)
        preview(dlg.values())
        if dlg.exec():
            self.doc.structure.emit()
        else:
            l.image = orig
            l.touch()
            self.doc.discard_checkpoint()
            self.doc.changed.emit()

    def adjustments(self):
        self.param_filter("Adjustments",
                          [("Brightness", -100, 100, 0), ("Contrast", -100, 100, 0),
                           ("Saturation", -100, 100, 0), ("Hue", -180, 180, 0)], f_adjust)

    # ---- fonts ----------------------------------------------------------
    def add_font(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Add font(s)", str(Path.home()),
                                                "Fonts (*.ttf *.otf *.ttc)")
        last = None
        for src in paths:
            try:
                dst = FONTS_DIR / Path(src).name
                if Path(src).resolve() != dst.resolve():
                    shutil.copy2(src, dst)
                fid = QFontDatabase.addApplicationFont(str(dst))
                fams = QFontDatabase.applicationFontFamilies(fid) if fid != -1 else []
                if fams:
                    last = fams[0]
                else:
                    QMessageBox.warning(self, APP_NAME, f"{Path(src).name} is not a valid font.")
            except Exception as ex:
                QMessageBox.warning(self, APP_NAME, f"Could not add font:\n{ex}")
        if last:
            self.props.reload_fonts(select=last)
            self.opts.font_family = last
            l = self.doc.current()
            if l and l.kind == "text":
                self.doc.set_attrs({"font_family": last})
            self.statusBar().showMessage(f"Font added: {last}  (saved in {FONTS_DIR})", 6000)

    # ---- help -----------------------------------------------------------
    def show_shortcuts(self):
        QMessageBox.information(self, "Keyboard Shortcuts", (
            "Tools:  V Move  ·  B Brush  ·  E Eraser  ·  T Type  ·  U Shape  ·  C Crop  ·  I Eyedropper  ·  H Hand\n\n"
            "Ctrl+N New   Ctrl+O Open   Ctrl+Shift+P Place image   Ctrl+S Save project\n"
            "Ctrl+Alt+S Export PNG   Ctrl+Alt+J Export JPG\n"
            "Ctrl+Z Undo   Ctrl+Shift+Z / Ctrl+Y Redo   Ctrl+J Duplicate layer   Delete: remove layer\n"
            "Ctrl+E Merge down   Ctrl+Shift+E Flatten   Ctrl+[ / ]  Arrange layers\n"
            "Ctrl+U Adjustments   Ctrl+0 Fit   Ctrl+1 100%   Mouse wheel: zoom\n"
            "Space + drag (or middle mouse): pan   Arrow keys: nudge layer (Shift = 10px)"))

    def about(self):
        QMessageBox.about(self, f"About {APP_NAME}",
                          f"<h3>{APP_NAME}</h3>Layer based photo editor built with PyQt6.<br><br>"
                          f"Data folder:<br><b>{DATA_DIR}</b><br>"
                          "Fonts · Projects · Exports · settings.ini")

    # ---- drag & drop / close -------------------------------------------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        projects = [f for f in files if f.lower().endswith(PROJECT_EXT)]
        fonts = [f for f in files if f.lower().endswith((".ttf", ".otf", ".ttc"))]
        images = [f for f in files if f.lower().endswith(IMAGE_EXTS)]
        if projects:
            self.open_path(projects[0])
        elif images:
            self.place_images(images)
        if fonts:
            for f in fonts:
                shutil.copy2(f, FONTS_DIR / Path(f).name)
                QFontDatabase.addApplicationFont(str(FONTS_DIR / Path(f).name))
            self.props.reload_fonts()

    def closeEvent(self, e):
        if not self.maybe_save():
            e.ignore()
            return
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("state", self.saveState())
        e.accept()


# =============================================================================
def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    load_fonts()
    win = MainWindow()
    win.show()
    if len(sys.argv) > 1 and os.path.exists(sys.argv[1]):
        win.open_path(sys.argv[1])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()