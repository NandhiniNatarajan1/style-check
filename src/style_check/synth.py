"""Synthetic test images with known properties. Never real or personal images."""

from __future__ import annotations

import io

from PIL import Image, ImageCms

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
