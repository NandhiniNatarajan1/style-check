"""Tests for the folder report: `python -m style_check <folder>`."""

import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from style_check.report import FolderError, build_report
from style_check.synth import make_image

SRC = Path(__file__).resolve().parents[1] / "src"
ALL_PASS = "resolution: PASS; color_profile: PASS; location_stripped: PASS"


def add(folder: Path, name: str, size: int = 1024, icc: bool = True, gps: bool = False) -> None:
    fmt = "PNG" if name.lower().endswith(".png") else "JPEG"
    (folder / name).write_bytes(make_image(size, icc, gps, fmt))


def command(*args: str) -> list[str]:
    return [sys.executable, "-m", "style_check", *args]


def run_failing(*args: str) -> subprocess.CalledProcessError:
    with pytest.raises(subprocess.CalledProcessError) as caught:
        subprocess.run(
            command(*args), capture_output=True, text=True, check=True, env={"PYTHONPATH": str(SRC)}
        )
    return caught.value


def test_all_images_pass(tmp_path: Path) -> None:
    add(tmp_path, "b.jpg")
    add(tmp_path, "a.png")
    report = build_report(tmp_path)
    assert report.exit_code == 0
    assert report.lines == [f"a.png: PASS - {ALL_PASS}", f"b.jpg: PASS - {ALL_PASS}"]
    assert (
        report.summary
        == "2 images checked: 2 passed, 0 failed, 0 skipped (subfolders not searched)"
    )


def test_a_failing_image_gives_the_reason_and_exit_1(tmp_path: Path) -> None:
    add(tmp_path, "small.jpg", size=500)
    add(tmp_path, "located.jpg", gps=True)
    report = build_report(tmp_path)
    assert report.exit_code == 1
    assert report.lines == [
        "located.jpg: FAIL - resolution: PASS; color_profile: PASS; "
        "location_stripped: FAIL (GPS data present)",
        "small.jpg: FAIL - resolution: FAIL (shortest side 500px, need 1024px); "
        "color_profile: PASS; location_stripped: PASS",
    ]
    assert (
        report.summary
        == "2 images checked: 0 passed, 2 failed, 0 skipped (subfolders not searched)"
    )


def test_an_unreadable_image_is_a_failure_not_skipped_and_not_a_crash(tmp_path: Path) -> None:
    add(tmp_path, "good.jpg")
    (tmp_path / "broken.jpg").write_bytes(b"not an image")
    report = build_report(tmp_path)
    assert report.exit_code == 1
    assert report.lines == [
        "broken.jpg: FAIL (cannot read: UnidentifiedImageError)",
        f"good.jpg: PASS - {ALL_PASS}",
    ]


@pytest.mark.parametrize(
    ("limit", "cause"),
    [(600_000, "ImageTooLargeError"), (1_000, "DecompressionBombError")],
    ids=["over the limit", "far over the limit"],
)
def test_an_image_too_large_to_decode_safely_is_a_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, limit: int, cause: str
) -> None:
    add(tmp_path, "huge.jpg", size=1024)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", limit)
    report = build_report(tmp_path)
    assert report.lines == [f"huge.jpg: FAIL (cannot read: {cause})"]


def test_a_file_in_another_format_is_a_failure(tmp_path: Path) -> None:
    (tmp_path / "disguised.jpg").write_bytes(make_image(1024, icc=True, gps=False, fmt="BMP"))
    report = build_report(tmp_path)
    assert report.exit_code == 1
    assert report.lines == ["disguised.jpg: FAIL (cannot read: UnidentifiedImageError)"]


def test_a_broken_link_named_like_an_image_is_a_failure_not_dropped(tmp_path: Path) -> None:
    add(tmp_path, "good.jpg")
    (tmp_path / "gone.png").symlink_to(tmp_path / "does-not-exist.png")
    report = build_report(tmp_path)
    assert report.lines[0] == "gone.png: FAIL (not a regular file: a broken link or a special file)"
    assert report.summary.startswith("2 images checked: 1 passed, 1 failed")


def test_names_cannot_fake_lines_or_send_control_codes(tmp_path: Path) -> None:
    add(tmp_path, "bad\nfake.jpg: PASS - x\x1b[2J.jpg", size=500)
    report = build_report(tmp_path)
    assert len(report.lines) == 1
    line = report.lines[0]
    assert "\n" not in line
    assert "\x1b" not in line
    assert line.startswith("bad\\nfake.jpg: PASS - x\\x1b[2J.jpg: FAIL")


def test_non_image_files_are_skipped_and_counted(tmp_path: Path) -> None:
    add(tmp_path, "a.jpg")
    (tmp_path / "notes.txt").write_text("hello")
    (tmp_path / "data.csv").write_text("x")
    report = build_report(tmp_path)
    assert report.lines == [f"a.jpg: PASS - {ALL_PASS}"]
    assert (
        report.summary == "1 image checked: 1 passed, 0 failed, 2 skipped (subfolders not searched)"
    )


def test_upper_case_extensions_count_as_images(tmp_path: Path) -> None:
    add(tmp_path, "PHOTO.JPG")
    assert build_report(tmp_path).lines == [f"PHOTO.JPG: PASS - {ALL_PASS}"]


def test_subfolders_are_not_searched_even_if_named_like_images(tmp_path: Path) -> None:
    add(tmp_path, "top.jpg")
    (tmp_path / "inner").mkdir()
    add(tmp_path / "inner", "hidden.jpg", size=10)
    (tmp_path / "album.jpg").mkdir()
    report = build_report(tmp_path)
    assert report.exit_code == 0
    assert report.lines == [f"top.jpg: PASS - {ALL_PASS}"]
    assert (
        report.summary == "1 image checked: 1 passed, 0 failed, 0 skipped (subfolders not searched)"
    )


def test_an_empty_folder_is_never_a_pass(tmp_path: Path) -> None:
    (tmp_path / "readme.txt").write_text("no images here")
    with pytest.raises(FolderError, match="no images"):
        build_report(tmp_path)


@pytest.mark.parametrize("kind", ["missing", "file"])
def test_a_missing_folder_or_a_file_is_refused(tmp_path: Path, kind: str) -> None:
    target = tmp_path / "nope"
    if kind == "file":
        target.write_text("x")
    with pytest.raises(FolderError):
        build_report(target)


def test_a_folder_that_cannot_be_listed_is_refused_not_a_crash(tmp_path: Path) -> None:
    locked = tmp_path / "locked"
    locked.mkdir()
    add(locked, "a.jpg")
    locked.chmod(0o000)
    try:
        with pytest.raises(FolderError, match="cannot list"):
            build_report(locked)
    finally:
        locked.chmod(0o700)


def test_the_command_prints_the_report_and_exits_1_on_failure(tmp_path: Path) -> None:
    add(tmp_path, "small.jpg", size=500)
    failure = run_failing(str(tmp_path))
    assert failure.returncode == 1
    assert failure.stdout.splitlines() == [
        "small.jpg: FAIL - resolution: FAIL (shortest side 500px, need 1024px); "
        "color_profile: PASS; location_stripped: PASS",
        "1 image checked: 0 passed, 1 failed, 0 skipped (subfolders not searched)",
    ]


@pytest.mark.parametrize("kind", ["empty", "missing", "file"])
def test_the_command_exits_2_for_a_folder_it_cannot_report_on(tmp_path: Path, kind: str) -> None:
    target = tmp_path
    if kind == "missing":
        target = tmp_path / "nope"
    elif kind == "file":
        target = tmp_path / "file.txt"
        target.write_text("x")
    failure = run_failing(str(target))
    assert failure.returncode == 2
    assert failure.stderr.startswith("style_check: ")
    assert failure.stdout == ""


def test_the_command_exits_2_without_a_folder() -> None:
    assert run_failing().returncode == 2


def test_the_command_exits_0_when_everything_passes(tmp_path: Path) -> None:
    add(tmp_path, "good.jpg")
    done = subprocess.run(
        command(str(tmp_path)),
        capture_output=True,
        text=True,
        check=True,
        env={"PYTHONPATH": str(SRC)},
    )
    assert done.stdout.splitlines() == [
        f"good.jpg: PASS - {ALL_PASS}",
        "1 image checked: 1 passed, 0 failed, 0 skipped (subfolders not searched)",
    ]
