from __future__ import annotations

import math

from PIL import Image, ImageChops, ImageFilter
from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtGui import QImage

from .engine import from_pil, to_pil


def cutout(image: QImage, box: tuple[int, int, int, int] | None = None) -> QImage:
    """Estimate foreground with GrabCut; box, when provided, is in image pixels."""
    import cv2
    import numpy as np

    source = to_pil(image)
    small = source.copy()
    small.thumbnail((1152, 1152), Image.Resampling.LANCZOS)
    pixels = np.asarray(small)
    rgb = np.ascontiguousarray(pixels[:, :, :3])
    h, w = rgb.shape[:2]
    if min(w, h) < 8:
        raise ValueError("The image is too small for object selection.")
    labels = np.full((h, w), cv2.GC_BGD, dtype=np.uint8)
    if box is None:
        mx, my = max(1, round(w * .035)), max(1, round(h * .035))
        labels[my:h-my, mx:w-mx] = cv2.GC_PR_FGD
        labels[:1, :] = labels[-1:, :] = cv2.GC_BGD
        labels[:, :1] = labels[:, -1:] = cv2.GC_BGD
    else:
        x0, y0, x1, y1 = box
        left = max(0, math.floor(x0 * w / source.width))
        top = max(0, math.floor(y0 * h / source.height))
        right = min(w, math.ceil(x1 * w / source.width))
        bottom = min(h, math.ceil(y1 * h / source.height))
        if min(right - left, bottom - top) < 5 or (right - left) * (bottom - top) == w * h:
            raise ValueError("Draw a box around the subject, leaving some background outside the box.")
        labels[top:bottom, left:right] = cv2.GC_PR_FGD
    labels[pixels[:, :, 3] < 12] = cv2.GC_BGD
    if int(np.count_nonzero(labels)) < 12:
        raise ValueError("The selected box contains too few visible pixels.")
    bg, fg = (np.zeros((1, 65), dtype=np.float64) for _ in range(2))
    cv2.grabCut(rgb, labels, None, bg, fg, 4, cv2.GC_INIT_WITH_MASK)
    mask = (labels == cv2.GC_FGD) | (labels == cv2.GC_PR_FGD)
    if not mask.any():
        raise ValueError("No distinct subject found. Try a tighter box around it using Object select.")
    matte = Image.fromarray((mask * 255).astype(np.uint8))
    matte = matte.filter(ImageFilter.GaussianBlur(.55)).resize(source.size, Image.Resampling.BILINEAR)
    source.putalpha(ImageChops.multiply(source.getchannel("A"), matte))
    return from_pil(source)


class CutoutJob(QThread):
    result = pyqtSignal(QImage)
    failed = pyqtSignal(str)

    def __init__(self, image: QImage, box, parent=None):
        super().__init__(parent)
        self.image = QImage(image)
        self.box = box

    def run(self):
        try:
            result = cutout(self.image, self.box)
            if result.isNull():
                raise ValueError("Not enough memory to create the cutout.")
        except ImportError:
            self.failed.emit("Install the dependencies from requirements.txt to enable offline selection.")
        except Exception as exc:
            self.failed.emit(str(exc) or "Could not separate the subject.")
        else:
            self.result.emit(result)
