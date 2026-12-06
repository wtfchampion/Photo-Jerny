from __future__ import annotations

import os
import tempfile
from pathlib import Path

from PIL import Image, features

from .engine import Renderer, Scene, to_pil

# (label, filename suffixes, description)
FORMATS = {
    "PNG": ("PNG", (".png",), "Lossless · supports transparency"),
    "JPEG": ("JPEG", (".jpg", ".jpeg"), "Smaller photographs · transparent areas become white"),
    "WEBP": ("WebP", (".webp",), "Adjustable quality · supports transparency"),
    "BMP": ("BMP", (".bmp",), "Uncompressed · transparent areas become white"),
    "TIFF": ("TIFF", (".tif", ".tiff"), "Lossless with ZIP compression · supports transparency"),
    "GIF": ("GIF", (".gif",), "One frame · up to 256 colors · hard-edged transparency"),
    "ICO": ("ICO", (".ico",), "Windows icon · 7 sizes from 16×16 to 256×256 · transparent padding"),
}
ICO_SIZES = [(n, n) for n in (16, 24, 32, 48, 64, 128, 256)]


def available_formats():
    return [fmt for fmt in FORMATS if fmt != "WEBP" or features.check("webp")]


def save_ico(path: str | Path, img: Image.Image) -> None:
    image = img.convert("RGBA")
    scale = 256 / max(image.size)
    dims = tuple(max(1, round(v * scale)) for v in image.size)
    thumb = image.resize(dims, Image.Resampling.LANCZOS)
    square = Image.new("RGBA", (256, 256))
    square.paste(thumb, ((256 - dims[0]) // 2, (256 - dims[1]) // 2))
    square.save(path, format="ICO", sizes=ICO_SIZES)


def export_image(path: str | Path, scene: Scene, renderer: Renderer, fmt: str, quality: int = 94) -> None:
    fmt = fmt.upper()
    if fmt not in available_formats():
        raise ValueError(f"Unsupported image format: {fmt}")
    destination = Path(path)
    img = to_pil(renderer.composite(scene))
    options = {}
    if fmt in ("JPEG", "BMP"):
        flat = Image.new("RGB", img.size, "white")
        flat.paste(img, mask=img.getchannel("A"))
        img = flat
    if fmt in ("JPEG", "WEBP"):
        options["quality"] = quality
    elif fmt == "TIFF":
        options["compression"] = "tiff_adobe_deflate"
    elif fmt == "GIF":
        alpha = img.getchannel("A").point([255 if x < 128 else 0 for x in range(256)])
        img = img.convert("RGB").quantize(colors=255)
        img.paste(255, mask=alpha)
        options.update(transparency=255, optimize=False)
    with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".tmp", delete=False) as handle:
        temp = Path(handle.name)
    try:
        if fmt == "ICO":
            save_ico(temp, img)
        else:
            img.save(temp, format=fmt, **options)
        os.replace(temp, destination)
    finally:
        temp.unlink(missing_ok=True)
