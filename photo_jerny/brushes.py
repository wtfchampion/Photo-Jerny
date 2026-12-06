from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QRadialGradient

from .engine import blank, from_pil, load_image, to_pil

BRUSHES = {"solid": ("Hard round", "brush"), "soft": ("Soft airbrush", "soft"),
           "chisel": ("Calligraphy", "chisel"), "stamp": ("Custom stamp", "stamp")}


def load_tip(path: Path) -> QImage:
    image = to_pil(load_image(path))
    image.thumbnail((512, 512), Image.Resampling.LANCZOS)
    alpha = image.getchannel("A")
    # Transparent artwork uses its silhouette; opaque artwork uses dark-on-light intensity.
    if alpha.getextrema() == (255, 255):
        alpha = ImageOps.invert(ImageOps.grayscale(image))
    bounds = alpha.getbbox()
    if not bounds:
        raise ValueError("The brush tip is empty. Use a transparent PNG or a dark design on white.")
    result = Image.new("RGBA", alpha.crop(bounds).size, "white")
    result.putalpha(alpha.crop(bounds))
    return from_pil(result)


def dab_image(style: str, diameter: int, shade: QColor, tip: QImage | None = None) -> QImage:
    n = diameter + 2
    image = blank(n, n)
    painter = QPainter(image)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    painter.setPen(Qt.PenStyle.NoPen)
    if style == "stamp" and tip is not None:
        thumb = tip.scaled(diameter, diameter, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        painter.drawImage(QPointF((n - thumb.width()) / 2, (n - thumb.height()) / 2), thumb)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        painter.fillRect(image.rect(), shade)
    elif style == "chisel":
        painter.translate(n / 2, n / 2)
        painter.rotate(-38)
        height = max(1, diameter * .27)
        painter.setBrush(shade)
        painter.drawRoundedRect(QRectF(-diameter / 2, -height / 2, diameter, height), height * .2, height * .2)
    else:
        radius = diameter / 2
        g = QRadialGradient(n / 2, n / 2, radius)
        faint = QColor(shade)
        faint.setAlpha(0)
        g.setColorAt(0, shade)
        light = QColor(shade)
        light.setAlpha(round(shade.alpha() * .28))
        g.setColorAt(.55, light)
        g.setColorAt(1, faint)
        painter.setBrush(g)
        painter.drawEllipse(QRectF(1, 1, diameter, diameter))
    painter.end()
    return image
