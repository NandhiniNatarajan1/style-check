"""Tests for the fingerprint measures. Every image is drawn in the tests; none is real."""

import pytest
from PIL import Image, ImageDraw

from style_check.fingerprint import MAX_SIDE, Measures, measure
from style_check.synth import KRAFT, TINT, WHITE, blocks, cartoon, grainy, hatching


def test_tinted_paper_is_not_ink() -> None:
    white, tinted = measure(blocks(WHITE)), measure(blocks(TINT))
    assert abs(white.ink - tinted.ink) < 0.02
    assert abs(white.bold - tinted.bold) < 0.05
    empty = measure(Image.new("RGB", (300, 300), TINT))
    assert empty == Measures(ink=0.0, bold=0.0, pinholes=0.0)


def test_dark_paper_is_removed_before_ink_is_found() -> None:
    white, kraft = measure(blocks(WHITE)), measure(blocks(KRAFT))
    assert abs(white.ink - kraft.ink) < 0.02
    assert measure(Image.new("RGB", (300, 300), KRAFT)).ink == 0.0


def test_coloured_paint_is_not_ink() -> None:
    # Deep green and deep blue are below the ink limit by brightness, but not near-black.
    drawing = measure(cartoon())
    assert drawing.ink < 0.05  # only the thin outlines are ink
    assert measure(blocks()).ink > 0.3


def test_ink_rises_with_more_black() -> None:
    small = Image.new("RGB", (400, 400), WHITE)
    ImageDraw.Draw(small).rectangle((50, 50, 150, 150), fill=(0, 0, 0))
    assert measure(small).ink < measure(blocks()).ink


def test_solid_blocks_are_bolder_than_hatching() -> None:
    assert measure(blocks()).bold > 0.7
    assert measure(hatching()).bold < 0.1


def test_grainy_strokes_have_more_pinholes_than_clean_ones() -> None:
    assert measure(grainy()).pinholes > 0.1
    assert measure(blocks()).pinholes < 0.02


def test_large_images_are_measured_at_the_same_scale() -> None:
    lines = Image.new("RGB", (MAX_SIDE, MAX_SIDE), WHITE)
    draw = ImageDraw.Draw(lines)
    for x in range(20, MAX_SIDE - 20, 16):
        draw.line((x, 20, x, MAX_SIDE - 20), fill=(0, 0, 0), width=3)
    small, large = measure(lines), measure(lines.resize((2048, 2048), Image.Resampling.NEAREST))
    assert small.bold < 0.1
    assert abs(small.ink - large.ink) < 0.02
    assert abs(small.bold - large.bold) < 0.05


@pytest.mark.parametrize("paper", [WHITE, TINT, KRAFT])
@pytest.mark.parametrize("share", [0.8, 0.95])
def test_mostly_black_pictures_keep_their_ink(paper: tuple[int, int, int], share: float) -> None:
    # A heavy woodcut or a white-line linocut: most of the picture is ink, some paper remains.
    image = Image.new("RGB", (400, 400), (12, 10, 8))
    side = round(400 * (1 - share) ** 0.5)
    ImageDraw.Draw(image).rectangle((0, 0, side - 1, side - 1), fill=paper)
    assert abs(measure(image).ink - share) < 0.03


def test_a_transparent_background_is_paper_not_ink() -> None:
    image = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    ImageDraw.Draw(image).rectangle((100, 100, 199, 199), fill=(10, 10, 10, 255))
    assert abs(measure(image).ink - 0.0625) < 0.01


def test_a_huge_image_is_shrunk_before_it_is_converted(monkeypatch: pytest.MonkeyPatch) -> None:
    big = Image.new("L", (6000, 6000), 255)
    ImageDraw.Draw(big).rectangle((0, 0, 2999, 5999), fill=0)
    sizes: list[tuple[int, int]] = []
    convert = Image.Image.convert

    def recording(self: Image.Image, *args: object, **kwargs: object) -> Image.Image:
        sizes.append(self.size)
        return convert(self, *args, **kwargs)  # pyright: ignore[reportArgumentType]

    monkeypatch.setattr(Image.Image, "convert", recording)
    assert abs(measure(big).ink - 0.5) < 0.02
    assert sizes
    assert max(max(size) for size in sizes) <= MAX_SIDE


@pytest.mark.parametrize("paper_share", [0.0, 0.01])
@pytest.mark.parametrize("black", [(0, 0, 0), (5, 5, 5)])
def test_a_picture_with_almost_no_paper_is_almost_all_ink(
    paper_share: float, black: tuple[int, int, int]
) -> None:
    image = Image.new("RGB", (400, 400), black)
    side = round(400 * paper_share**0.5)
    if side:
        ImageDraw.Draw(image).rectangle((0, 0, side - 1, side - 1), fill=WHITE)
    assert abs(measure(image).ink - (1 - paper_share)) < 0.01


def test_sixteen_bit_greyscale_is_measured_like_eight_bit() -> None:
    eight = blocks().convert("L")
    sixteen = Image.eval(eight.convert("I"), lambda v: v * 257)
    assert max(sixteen.getextrema()) > 255  # type: ignore[operator]
    assert abs(measure(sixteen).ink - measure(eight).ink) < 0.01
    stored_wide = eight.convert("I")  # 8-bit values held in a 32-bit mode
    assert abs(measure(stored_wide).ink - measure(eight).ink) < 0.01
