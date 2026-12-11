"""Rule checks for one illustration file: size, color profile, location data."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError

MIN_SIDE_PIXELS = 1024
GPS_IFD = 0x8825


@dataclass(frozen=True)
class Verdict:
    name: str
    passed: bool
    detail: str


def check_resolution(image: Image.Image, min_side: int = MIN_SIDE_PIXELS) -> Verdict:
    side = min(image.size)
    return Verdict("resolution", side >= min_side, f"shortest side {side}px, need {min_side}px")


def check_color_profile(image: Image.Image) -> Verdict:
    has_profile = bool(image.info.get("icc_profile"))
    return Verdict(
        "color_profile", has_profile, "embedded ICC profile" if has_profile else "no ICC profile"
    )


def check_no_location(image: Image.Image) -> Verdict:
    gps = image.getexif().get_ifd(GPS_IFD)
    clean = len(gps) == 0
    return Verdict("location_stripped", clean, "no GPS data" if clean else "GPS data present")


class UnreadableImageError(Exception):
    """The file is not an image this tool can read. Raised, never turned into a default."""


class ImageTooLargeError(ValueError):
    """The image has more pixels than is safe to decode (a possible decompression bomb)."""


# Only these readers ever run, whatever a file's name or content claims (a multi-picture
# JPEG from a phone opens through the JPEG reader).
ALLOWED_FORMATS = ("JPEG", "PNG", "TIFF")


IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".tif", ".tiff"})


@contextmanager
def open_image(path: Path) -> Iterator[Image.Image]:
    """Open, size-check and fully load an image. Any failure raises UnreadableImageError."""
    try:
        with Image.open(path, formats=ALLOWED_FORMATS) as image:
            pixels = image.width * image.height
            limit = Image.MAX_IMAGE_PIXELS
            if limit is not None and pixels > limit:
                raise ImageTooLargeError(f"{pixels} pixels, limit {limit}")
            image.load()
            yield image
    except (OSError, UnidentifiedImageError, ValueError, Image.DecompressionBombError) as error:
        raise UnreadableImageError(f"cannot read {path.name}: {type(error).__name__}") from error


def check_file(path: Path) -> list[Verdict]:
    """Run every check. An unreadable or unsafely large file raises UnreadableImageError."""
    with open_image(path) as image:
        return [check_resolution(image), check_color_profile(image), check_no_location(image)]
