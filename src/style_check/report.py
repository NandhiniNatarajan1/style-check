"""Folder report: run the image checks on every image directly in a folder."""

from dataclasses import dataclass
from pathlib import Path

from style_check.checks import IMAGE_SUFFIXES, UnreadableImageError, check_file, open_image
from style_check.fingerprint import Reference, measure, score, shrunk


class FolderError(Exception):
    """The folder cannot be reported on: it is missing, not a folder, or holds no images."""


@dataclass(frozen=True)
class Report:
    lines: list[str]
    summary: str
    exit_code: int


def safe_name(name: str) -> str:
    """A file name that cannot fake report lines or send control codes to the terminal."""
    return "".join(
        ch if ch.isprintable() else ch.encode("unicode_escape").decode("ascii") for ch in name
    )


def _check_one(path: Path, name: str, style_ref: Reference | None) -> tuple[bool, str]:
    """One report line. An unreadable image becomes an explicit FAIL line so it is never skipped.

    The style score, when a reference is given, is appended as information and never changes
    whether the line passes.
    """
    if not path.is_file():
        return False, f"{name}: FAIL (not a regular file: a broken link or a special file)"
    pixels = None
    try:
        verdicts = check_file(path)
        if style_ref is not None:
            with open_image(path) as image:
                pixels = shrunk(image).copy()
    except UnreadableImageError as error:
        cause = type(error.__cause__).__name__ if error.__cause__ else "unknown"
        return False, f"{name}: FAIL (cannot read: {cause})"
    # Measured and scored outside the opener, which would report any error as an unreadable image.
    style = ""
    if style_ref is not None and pixels is not None:
        style = f"; style: {score(style_ref, measure(pixels)):.2f} (info)"
    passed = all(v.passed for v in verdicts)
    parts = [f"{v.name}: PASS" if v.passed else f"{v.name}: FAIL ({v.detail})" for v in verdicts]
    return passed, f"{name}: {'PASS' if passed else 'FAIL'} - " + "; ".join(parts) + style


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def build_report(folder: Path, style_ref: Reference | None = None) -> Report:
    """Check every image directly in `folder` (subfolders are not searched)."""
    if not folder.exists():
        raise FolderError(f"{folder} does not exist")
    if not folder.is_dir():
        raise FolderError(f"{folder} is not a folder")
    try:
        entries = sorted(folder.iterdir())
    except OSError as error:
        raise FolderError(f"cannot list {folder}: {type(error).__name__}") from error
    entries = [p for p in entries if not p.is_dir()]
    images = [p for p in entries if p.suffix.lower() in IMAGE_SUFFIXES]
    if not images:
        raise FolderError(f"no images in {folder} (looked for {', '.join(sorted(IMAGE_SUFFIXES))})")
    results = [_check_one(p, safe_name(p.name), style_ref) for p in images]
    passed = sum(1 for ok, _ in results if ok)
    failed = len(results) - passed
    summary = (
        f"{_plural(len(images), 'image')} checked: {passed} passed, {failed} failed, "
        f"{len(entries) - len(images)} skipped (subfolders not searched)"
    )
    return Report([line for _, line in results], summary, 0 if failed == 0 else 1)
