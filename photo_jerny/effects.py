from __future__ import annotations

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

EFFECTS = ("None", "Sepia", "Film noir", "Cinematic cool", "Warm film", "Fade", "Gaussian blur", "Sharpen", "Pixelate", "Invert")


def apply_effect(image: Image.Image, name: str, strength: int) -> Image.Image:
    if name == "None" or strength == 0:
        return image
    grey = lambda: ImageOps.grayscale(image)
    if name == "Sepia":
        adjusted = ImageOps.colorize(grey(), "#28160e", "#fff0ca")
    elif name == "Film noir":
        adjusted = ImageEnhance.Contrast(grey()).enhance(1.65).convert("RGB")
    elif name in ("Cinematic cool", "Warm film", "Fade"):
        palette = {
            "Cinematic cool": ("#072632", "#ffdeac"),
            "Warm film": ("#35192c", "#ffe4b5"),
            "Fade": ("#383044", "#f4ebdf"),
        }
        adjusted = Image.blend(image, ImageOps.colorize(grey(), *palette[name]), 0.48)
    elif name == "Gaussian blur":
        return image.filter(ImageFilter.GaussianBlur(strength * .20))
    elif name == "Sharpen":
        return image.filter(ImageFilter.UnsharpMask(radius=2, percent=strength * 3, threshold=3))
    elif name == "Pixelate":
        step = max(1, round(strength * .45))
        return image.resize((max(1, image.width // step), max(1, image.height // step)), Image.Resampling.BOX).resize(image.size, Image.Resampling.NEAREST)
    elif name == "Invert":
        adjusted = ImageOps.invert(image)
    else:
        return image
    return Image.blend(image, adjusted, strength / 100)
