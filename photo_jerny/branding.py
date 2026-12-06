from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap

from .engine import load_image
from .theme import icon


def app_icons() -> tuple[QIcon, QIcon, bool]:
    bundled = Path(__file__).resolve().parent.parent / "logo.png"
    paths = (Path(sys.executable).resolve().with_name("logo.png"), bundled) if getattr(sys, "frozen", False) else (bundled,)
    for path in paths:
        if not path.is_file():
            continue
        try:
            logo = load_image(path)
        except (ValueError, MemoryError):
            continue
        result = QIcon()
        for n in (16, 24, 32, 48, 64, 96, 128, 256):
            img = logo.scaled(n, n, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            tile = QPixmap(n, n)
            tile.fill(Qt.GlobalColor.transparent)
            painter = QPainter(tile)
            painter.drawImage(QPointF((n - img.width()) / 2, (n - img.height()) / 2), img)
            painter.end()
            result.addPixmap(tile)
        return result, result, True
    return icon("brand", 24, "#b0a5ff"), icon("brand", 30, "#ffffff"), False
