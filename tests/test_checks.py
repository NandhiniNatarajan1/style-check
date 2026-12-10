from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from style_check.checks import UnreadableImageError, check_file
from style_check.synth import make_image


def verdicts(tmp_path: Path, size: int, icc: bool, gps: bool) -> dict[str, bool]:
    path = tmp_path / "x.jpg"
    path.write_bytes(make_image(size, icc, gps))
    return {v.name: v.passed for v in check_file(path)}


def test_a_good_image_passes_everything(tmp_path: Path) -> None:
    assert verdicts(tmp_path, 1024, icc=True, gps=False) == {
        "resolution": True,
        "color_profile": True,
        "location_stripped": True,
    }


@pytest.mark.parametrize(
    ("kwargs", "failing"),
    [
        ((1023, True, False), "resolution"),
        ((1024, False, False), "color_profile"),
        ((1024, True, True), "location_stripped"),
    ],
)
def test_each_rule_fails_on_its_own(
    tmp_path: Path, kwargs: tuple[int, bool, bool], failing: str
) -> None:
    size, icc, gps = kwargs
    result = verdicts(tmp_path, size, icc, gps)
    assert [name for name, ok in result.items() if not ok] == [failing]


def test_an_unreadable_file_raises_a_clear_error(tmp_path: Path) -> None:
    path = tmp_path / "bad.jpg"
    path.write_bytes(b"nope")
    with pytest.raises(UnreadableImageError, match="bad.jpg"):
        check_file(path)


def test_location_is_detected_in_png_too(tmp_path: Path) -> None:
    path = tmp_path / "x.png"
    path.write_bytes(make_image(1024, True, True, "PNG"))
    assert {v.name: v.passed for v in check_file(path)}["location_stripped"] is False


@pytest.mark.parametrize("fmt", ["BMP", "GIF", "WEBP"])
def test_another_format_with_a_jpg_name_is_never_decoded(tmp_path: Path, fmt: str) -> None:
    path = tmp_path / "disguised.jpg"
    path.write_bytes(make_image(1024, icc=True, gps=False, fmt=fmt))
    with pytest.raises(UnreadableImageError, match="disguised.jpg: UnidentifiedImageError"):
        check_file(path)


@pytest.mark.parametrize(("fmt", "name"), [("JPEG", "a.jpg"), ("PNG", "a.png"), ("TIFF", "a.tif")])
def test_the_expected_formats_still_open(tmp_path: Path, fmt: str, name: str) -> None:
    path = tmp_path / name
    path.write_bytes(make_image(1024, icc=True, gps=False, fmt=fmt))
    assert all(v.passed for v in check_file(path))


def test_an_eps_file_with_a_jpg_name_never_reaches_ghostscript(tmp_path: Path) -> None:
    path = tmp_path / "disguised.jpg"
    path.write_bytes(b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 10 10\n%%EndComments\n")
    with pytest.raises(UnreadableImageError, match="disguised.jpg: UnidentifiedImageError"):
        check_file(path)


def test_a_phone_style_multi_picture_jpeg_still_opens(tmp_path: Path) -> None:
    frames = [Image.open(BytesIO(make_image(1024, icc=True, gps=False))) for _ in range(2)]
    path = tmp_path / "phone.jpg"
    frames[0].save(
        path,
        format="MPO",
        save_all=True,
        append_images=frames[1:],
        icc_profile=frames[0].info["icc_profile"],
    )
    assert all(v.passed for v in check_file(path))
