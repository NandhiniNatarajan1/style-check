"""Synthetic test images with known properties. Never real or personal images."""

from __future__ import annotations

import io
import random
from pathlib import Path

from PIL import Image, ImageCms, ImageDraw

GPS_IFD = 0x8825


def make_image(size: int, icc: bool, gps: bool, fmt: str = "JPEG") -> bytes:
    """A flat-color square image with exactly the requested properties."""
    image = Image.new("RGB", (size, size), (120, 160, 200))
    kwargs: dict[str, object] = {}
    if icc:
        kwargs["icc_profile"] = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    if gps:
        exif = Image.Exif()
        exif.get_ifd(GPS_IFD).update({1: "N", 2: (42.0, 21.0, 36.0), 3: "W", 4: (71.0, 3.0, 28.0)})
        # PNG writes EXIF only when the main table is non-empty, so give it one harmless tag.
        exif[0x010E] = "synthetic test image"
        kwargs["exif"] = exif
    buffer = io.BytesIO()
    image.save(buffer, format=fmt, **kwargs)
    return buffer.getvalue()


WHITE = (255, 255, 255)
TINT = (226, 205, 160)  # aged, yellowed paper
KRAFT = (96, 84, 66)  # dark brown paper: every channel below the ink limit before it is removed
Colour = tuple[int, int, int]


def at(size: int, *box: int) -> tuple[int, ...]:
    """A box drawn on a 400 pixel canvas, scaled to `size`."""
    return tuple(round(v * size / 400) for v in box)


def blocks(paper: Colour = WHITE, size: int = 400) -> Image.Image:
    """Bold woodcut-like drawing: solid black shapes."""
    image = Image.new("RGB", (size, size), paper)
    draw = ImageDraw.Draw(image)
    draw.rectangle(at(size, 40, 40, 180, 360), fill=(10, 10, 10))
    draw.ellipse(at(size, 220, 60, 360, 200), fill=(15, 12, 10))
    draw.rectangle(at(size, 230, 250, 350, 330), fill=(5, 5, 5))
    return image


def hatching(paper: Colour = WHITE, size: int = 400) -> Image.Image:
    """Fine etching-like drawing: one-pixel lines."""
    image = Image.new("RGB", (size, size), paper)
    draw = ImageDraw.Draw(image)
    step = max(6, round(6 * size / 400))
    for x in range(20, size - 20, step):
        draw.line((x, 20, x + size // 7, size - 20), fill=(20, 20, 20), width=max(1, size // 400))
    return image


def grainy(size: int = 400, seed: int = 1) -> Image.Image:
    """Crayon-like drawing: the same bold area, but full of paper showing through."""
    rng = random.Random(seed)
    image = blocks(size=size)
    pixels = image.load()
    assert pixels is not None
    for _ in range(size * size // 6):
        x, y = rng.randrange(size), rng.randrange(size)
        pixels[x, y] = WHITE
    return image


def cartoon(paper: Colour = WHITE, size: int = 400) -> Image.Image:
    """Flat colour cartoon: big coloured areas with thin dark outlines."""
    image = Image.new("RGB", (size, size), paper)
    draw = ImageDraw.Draw(image)
    draw.ellipse(at(size, 40, 40, 360, 360), fill=(20, 110, 40), outline=(20, 20, 20), width=2)
    draw.rectangle(at(size, 120, 150, 280, 250), fill=(30, 40, 160), outline=(20, 20, 20), width=2)
    return image


SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def save(image: Image.Image, path: Path) -> Path:
    """Save a drawing as PNG with an sRGB profile, so it passes the colour profile check."""
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, icc_profile=SRGB)
    return path


def sample_folder(root: Path) -> Path:
    """A labelled samples folder: bold drawings in `on`, hatching and cartoons in `near`."""
    for i in range(4):
        save(blocks(size=360 + 20 * i), root / "on" / f"o{i}.png")
        save(hatching(size=360 + 20 * i), root / "near" / f"h{i}.png")
        save(cartoon(size=360 + 20 * i), root / "near" / f"c{i}.png")
    return root
