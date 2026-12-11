"""Tests for the style score in the folder report: information only, never a verdict."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from style_check.fingerprint import (
    MAX_SIDE,
    Reference,
    StyleReferenceError,
    fit,
    ink_mask,
    load_samples,
    measure,
    shrunk,
    write_reference,
)
from style_check.report import build_report
from style_check.synth import blocks, hatching, sample_folder, save

SRC = Path(__file__).resolve().parents[1] / "src"


def run_failing(*args: str) -> subprocess.CalledProcessError:
    with pytest.raises(subprocess.CalledProcessError) as caught:
        subprocess.run(
            [sys.executable, "-m", "style_check", *args],
            capture_output=True,
            text=True,
            check=True,
            env={"PYTHONPATH": str(SRC)},
        )
    return caught.value


def report_folder(root: Path) -> Path:
    """Images that pass the existing checks, plus one that fails them (too small)."""
    folder = root / "art"
    save(blocks(size=1100), folder / "bold.png")
    save(hatching(size=1100), folder / "fine.png")
    save(blocks(size=300), folder / "small.png")
    return folder


def test_the_report_adds_the_score_as_information_only(tmp_path: Path) -> None:
    folder = report_folder(tmp_path)
    ref = fit(load_samples(sample_folder(tmp_path / "samples")))
    plain, scored = build_report(folder), build_report(folder, style_ref=ref)
    assert scored.exit_code == plain.exit_code == 1
    assert scored.summary == plain.summary
    for before, after in zip(plain.lines, scored.lines, strict=True):
        assert after.startswith(before + "; style: ")
        assert after.endswith(" (info)")
    bold = float(scored.lines[0].rsplit("style: ", 1)[1].split()[0])
    fine = float(scored.lines[1].rsplit("style: ", 1)[1].split()[0])
    assert bold > 0.5 > fine


def test_an_unreadable_image_gets_no_score_and_still_fails(tmp_path: Path) -> None:
    folder = report_folder(tmp_path)
    (folder / "broken.png").write_bytes(b"not an image")
    ref = fit(load_samples(sample_folder(tmp_path / "samples")))
    lines = build_report(folder, style_ref=ref).lines
    assert "broken.png: FAIL (cannot read: UnidentifiedImageError)" in lines


def test_a_scoring_error_is_not_reported_as_an_unreadable_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = report_folder(tmp_path)
    ref = fit(load_samples(sample_folder(tmp_path / "samples")))

    def broken_score(*_: object) -> float:
        raise ValueError("scoring broke")

    monkeypatch.setattr("style_check.report.score", broken_score)
    with pytest.raises(ValueError, match="scoring broke"):
        build_report(folder, style_ref=ref)


@pytest.mark.parametrize("mode", Image.MODES)
def test_every_image_mode_can_be_shrunk_and_measured(mode: str) -> None:
    big = Image.new(mode, (MAX_SIDE * 2, MAX_SIDE + 1))
    assert max(shrunk(big).size) == MAX_SIDE
    measure(big)
    measure(Image.new(mode, (64, 64)))


def test_the_report_never_copies_an_image_at_full_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = report_folder(tmp_path)
    ref = fit(load_samples(sample_folder(tmp_path / "samples")))
    sizes: list[tuple[int, int]] = []
    real_copy = Image.Image.copy

    def recording_copy(image: Image.Image) -> Image.Image:
        sizes.append(image.size)
        return real_copy(image)

    monkeypatch.setattr(Image.Image, "copy", recording_copy)
    build_report(folder, style_ref=ref)
    assert sizes
    assert max(max(size) for size in sizes) <= MAX_SIDE


@pytest.mark.parametrize("mode", ["La", "RGBa"])
def test_premultiplied_transparency_is_laid_on_white(mode: str) -> None:
    assert ink_mask(Image.new(mode, (64, 64))).getextrema() == (0, 0)


def test_a_measuring_error_is_not_reported_as_an_unreadable_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = report_folder(tmp_path)
    ref = fit(load_samples(sample_folder(tmp_path / "samples")))

    def broken_measure(*_: object) -> None:
        raise ValueError("measuring broke")

    monkeypatch.setattr("style_check.report.measure", broken_measure)
    with pytest.raises(ValueError, match="measuring broke"):
        build_report(folder, style_ref=ref)


def test_the_command_takes_a_style_reference(tmp_path: Path) -> None:
    folder = report_folder(tmp_path)
    ref = tmp_path / "ref.json"
    ref.write_text(fit(load_samples(sample_folder(tmp_path / "samples"))).to_json())
    failure = run_failing(str(folder), "--style-ref", str(ref))
    assert failure.returncode == 1
    assert "bold.png: PASS" in failure.stdout
    assert "style: " in failure.stdout


def test_the_command_refuses_a_bad_style_reference(tmp_path: Path) -> None:
    folder = report_folder(tmp_path)
    bad = tmp_path / "ref.json"
    bad.write_text("{}")
    failure = run_failing(str(folder), "--style-ref", str(bad))
    assert failure.returncode == 2
    assert "style_check:" in failure.stderr
    assert failure.stdout == ""


@pytest.mark.parametrize(
    "change",
    [
        {"mean": [1.5, 0.3, 0.1]},
        {"mean": [0.2, 0.3, MAX_SIDE**2 + 1]},
        {"sd": [0.2, 0.3, MAX_SIDE**2 + 1]},
        {"mean": [-0.1, 0.3, 0.1]},
        {"sd": [0.2, 2.0, 0.1]},
        {"sd": [5e-324, 0.1, 0.1]},
        {"sd": [0.2, 0.009, 0.1]},
        {"on": [0, 0, 1e9]},
    ],
)
def test_a_reference_fit_could_not_have_made_is_refused(tmp_path: Path, change: dict) -> None:
    good = json.loads(fit(load_samples(sample_folder(tmp_path / "samples"))).to_json())
    path = tmp_path / "ref.json"
    path.write_text(json.dumps({**good, **change}))
    with pytest.raises(StyleReferenceError):
        Reference.from_file(path)


def dotted(size: int) -> Image.Image:
    """Grainy ink: one dot every other pixel, so pinholes are well above 1."""
    image = Image.new("RGB", (size, size), "white")
    for x in range(0, size, 2):
        for y in range(0, size, 2):
            image.putpixel((x, y), (0, 0, 0))
    return image


def test_a_reference_fit_writes_from_grainy_samples_loads(tmp_path: Path) -> None:
    root = sample_folder(tmp_path / "samples")
    for i in range(3):
        save(dotted(200 + 20 * i), root / "near" / f"d{i}.png")
    samples = load_samples(root)
    assert max(m.pinholes for _, m in samples) > 1
    write_reference(samples, root, tmp_path / "ref.json")
    assert Reference.from_file(tmp_path / "ref.json") == fit(samples)


def test_fit_refuses_to_write_inside_a_git_repository(tmp_path: Path) -> None:
    samples = load_samples(sample_folder(tmp_path / "samples"))
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    with pytest.raises(ValueError, match="git repository"):
        write_reference(samples, tmp_path / "samples", repo / "deep" / "ref.json")
    assert not (repo / "deep" / "ref.json").exists()
    write_reference(samples, tmp_path / "samples", tmp_path / "ref.json")
    assert Reference.from_file(tmp_path / "ref.json") == fit(samples)


def test_hidden_files_in_the_samples_folder_are_skipped(tmp_path: Path) -> None:
    root = sample_folder(tmp_path / "samples")
    before = load_samples(root)
    (root / "on" / "._o0.png").write_bytes(b"macOS resource fork, not an image")
    assert load_samples(root) == before
