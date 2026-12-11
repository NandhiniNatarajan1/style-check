"""Style fingerprint: a few explainable ink measurements of an illustration.

Each measure is a fraction from 0 to 1, taken after the paper colour is found and made white.
"""

from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageChops, ImageFilter

MAX_SIDE = 512
# Brightest share of pixels taken as the paper, whatever its tint. Small, so a heavy woodcut
# or white-line linocut, mostly ink with a little paper showing, still finds its paper.
PAPER_SHARE = 0.02
# A pixel is ink when every channel, after the paper is made white, is below this: near-black,
# so coloured paint or crayon is not counted as ink.
INK_MAX = 102
BOLD_FILTER = 5
PINHOLE_FILTER = 3
NAMES = ("ink", "bold", "pinholes")

Vector = tuple[float, float, float]


@dataclass(frozen=True)
class Measures:
    ink: float  # share of the picture that is near-black ink
    bold: float  # share of ink left after a 5 by 5 erosion (2 pixels off every edge)
    pinholes: float  # gaps inside the ink that a 3 pixel closing fills, relative to the ink

    def vector(self) -> Vector:
        return (self.ink, self.bold, self.pinholes)


def _count(mask: Image.Image) -> int:
    return mask.histogram()[255]


def _paper(image: Image.Image) -> tuple[int, int, int]:
    """The paper colour: the per-channel median of the brightest pixels."""
    gray = image.convert("L")
    hist = gray.histogram()
    wanted, seen, cut = PAPER_SHARE * sum(hist), 0, 255
    for level in range(255, -1, -1):
        seen += hist[level]
        if seen >= wanted:
            cut = level
            break
    bright = gray.point([255 if v >= cut else 0 for v in range(256)])
    medians = []
    for band in image.split():
        band_hist = band.histogram(mask=bright)
        half, running = sum(band_hist) / 2, 0
        for level, n in enumerate(band_hist):
            running += n
            if running >= half:
                medians.append(max(level, 1))
                break
    return (medians[0], medians[1], medians[2])


def _prepared(image: Image.Image) -> Image.Image:
    """Shrunk to at most MAX_SIDE first, so a huge image is never copied at full size, then RGB.

    Transparent areas are laid on white paper; converting them straight to RGB makes them black.
    """
    small = image
    if max(image.size) > MAX_SIDE:
        scale = MAX_SIDE / max(image.size)
        size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
        small = image.resize(size, Image.Resampling.BICUBIC, reducing_gap=2.0)
    if "A" in small.mode or "transparency" in small.info:
        paper = Image.new("RGBA", small.size, (255, 255, 255, 255))
        return Image.alpha_composite(paper, small.convert("RGBA")).convert("RGB")
    return small.convert("RGB")


def ink_mask(image: Image.Image) -> Image.Image:
    """255 where the pixel is near-black ink once the paper colour is made white."""
    rgb = _prepared(image)
    paper = _paper(rgb)
    bands = [
        band.point([min(255, round(v * 255 / p)) for v in range(256)])
        for band, p in zip(rgb.split(), paper, strict=True)
    ]
    darkest_channel_max = ImageChops.lighter(ImageChops.lighter(bands[0], bands[1]), bands[2])
    return darkest_channel_max.point([255 if v < INK_MAX else 0 for v in range(256)])


def measure(image: Image.Image) -> Measures:
    ink = ink_mask(image)
    n = _count(ink)
    if n == 0:
        return Measures(0.0, 0.0, 0.0)
    eroded = ink.filter(ImageFilter.MinFilter(BOLD_FILTER))
    closed = ink.filter(ImageFilter.MaxFilter(PINHOLE_FILTER)).filter(
        ImageFilter.MinFilter(PINHOLE_FILTER)
    )
    return Measures(
        ink=n / (ink.width * ink.height),
        bold=_count(eroded) / n,
        pinholes=max(_count(closed) - n, 0) / n,
    )
