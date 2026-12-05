from __future__ import annotations

import math
import random

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QLinearGradient, QPainter, QPolygonF, QRadialGradient

from .engine import Layer, Scene, blank


def demo_scene() -> Scene:
    w, h = 1200, 760
    image = blank(w, h)
    rng = random.Random(72)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    sky = QLinearGradient(0, 0, 940, 680)
    for at, rgb in ((0, "#151236"), (.45, "#323260"), (.78, "#7a456f"), (1, "#fa947c")):
        sky.setColorAt(at, QColor(rgb))
    p.fillRect(image.rect(), sky)
    glow = QRadialGradient(QPointF(892, 278), 275)
    for at, c in ((0, QColor(255, 167, 135, 210)), (.45, QColor(237, 128, 152, 88)), (1, QColor(224, 121, 164, 0))):
        glow.setColorAt(at, c)
    p.fillRect(image.rect(), glow)
    for _ in range(184):
        x, y = rng.uniform(25, w - 25), rng.uniform(22, h * .63)
        r = rng.uniform(.35, 1.65)
        p.setBrush(QColor(250, 225, 244, rng.randint(45, 185)))
        p.drawEllipse(QPointF(x, y), r, r)
    for count, height, hue, phase in (
        (17, 392, "#594167", .5), (19, 484, "#433b63", 2.1),
        (16, 567, "#333255", -1.0), (18, 654, "#252846", .1),
    ):
        points = [QPointF(i * w / count, height + math.sin(i * 0.59 + phase) * 31 + rng.uniform(-37, 37)) for i in range(count + 1)]
        points.extend((QPointF(w, h), QPointF(0, h)))
        p.setBrush(QColor(hue))
        p.drawPolygon(QPolygonF(points))
    for i in range(29):
        y = 671 + 2.3 * i
        x = 835 + math.sin(i) * 112 + rng.uniform(-20, 90)
        p.fillRect(QRectF(x, y, rng.uniform(35, 235), 1.25), QColor(210, 156, 223, rng.randrange(12, 55)))
    p.end()
    fonts = QFontDatabase.families()
    sans = next((f for f in ("DejaVu Sans", "Segoe UI", "Arial") if f in fonts), QFont().defaultFamily())
    scene = Scene(w, h)
    for layer in (
        Layer("image", "Mountain illustration", image=image, locked=True),
        Layer("ellipse", "Sun disc", x=794, y=124, width=206, height=206, fill="#fffad5bc",
              shadow=True, shadow_color="#ffffabac", shadow_opacity=85, shadow_blur=33, shadow_x=0, shadow_y=0),
        Layer("rectangle", "Edition badge", x=77, y=151, width=218, height=46, radius=18, fill="#884c426c", stroke="#bbb4a7f7", stroke_width=1),
        Layer("text", "Edition label", x=93, y=158, text="FIELD NOTES   /   01", font_size=17, family=sans, bold=True, fill="#ffe7dcff"),
        Layer("text", "Poster subtitle", x=74, y=355, text="A study in light and distance", font_size=28, family=sans, fill="#ffe6d9f2"),
        Layer("text", "Afterlight", x=56, y=213, text="Afterlight", family=sans, font_size=108, bold=True, fill="#fff9f4ff",
              shadow=True, shadow_blur=15, shadow_x=3, shadow_y=9, shadow_color="#ff111029", shadow_opacity=77),
    ):
        scene.add(layer)
    return scene
