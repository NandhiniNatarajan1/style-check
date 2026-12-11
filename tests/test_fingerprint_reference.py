"""Tests for the fingerprint reference, scoring, leave-one-out and its command line."""

import json
from pathlib import Path

import pytest

from style_check.fingerprint import (
    Measures,
    Reference,
    StyleReferenceError,
    fit,
    leave_one_out,
    load_samples,
    main,
    measure,
    score,
)
from style_check.synth import blocks, cartoon, hatching, sample_folder, save


def test_fit_and_score_put_on_style_above_near_misses(tmp_path: Path) -> None:
    samples = load_samples(sample_folder(tmp_path))
    ref = fit(samples)
    assert score(ref, measure(blocks(size=410))) > 0.5
    assert score(ref, measure(hatching(size=410))) < 0.5
    assert 0.0 <= score(ref, measure(cartoon())) <= 1.0


def test_leave_one_out_never_uses_the_scored_sample(tmp_path: Path) -> None:
    samples = load_samples(sample_folder(tmp_path))
    result = leave_one_out(samples)
    assert (result.on_total, result.near_total) == (4, 8)
    assert result.correct == 12
    # Two on-style samples: once one is left out, only one remains, so leave-one-out must
    # refuse. If it scored a sample against a reference that included it, it would not.
    pair = [s for s in samples if s[0] == "near"] + [s for s in samples if s[0] == "on"][:2]
    assert len(fit(pair).on) == 3
    with pytest.raises(ValueError, match="at least 2"):
        leave_one_out(pair)


def test_fit_needs_two_of_each(tmp_path: Path) -> None:
    samples = load_samples(sample_folder(tmp_path))
    with pytest.raises(ValueError, match="at least 2"):
        fit([s for s in samples if s[0] == "near"] + [s for s in samples if s[0] == "on"][:1])


def test_reference_round_trips_through_json(tmp_path: Path) -> None:
    ref = fit(load_samples(sample_folder(tmp_path)))
    path = tmp_path / "ref.json"
    path.write_text(ref.to_json())
    assert Reference.from_file(path) == ref


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        '{"version": 2}',
        '{"version": 1, "mean": [0, 0, 0], "sd": [1, 1, 1], "on": [0, 0, 0]}',
        '{"version": 1, "mean": [0, 0], "sd": [1, 1], "on": [0, 0], "near": [0, 0]}',
        '{"version": 1, "mean": [0, 0, 0], "sd": [1, 0, 1], "on": [0, 0, 0], "near": [1, 1, 1]}',
        '{"version": 1, "mean": [0, 0, "x"], "sd": [1, 1, 1], "on": [0, 0, 0], "near": [1, 1, 1]}',
        '{"version": 1, "mean": [0, 0, NaN], "sd": [1, 1, 1], "on": [0, 0, 0], "near": [1, 1, 1]}',
        '{"version": 1, "mean": [0, 0, 0], "sd": [1, 1, 1], "on": [0, 0, 0], "near": [0, 0, 0]}',
        '{"version": true, "mean": [0, 0, 0], "sd": [1, 1, 1], "on": [0, 0, 0], "near": [1, 1, 1]}',
        '{"version": 1, "mean": [0, 0, 1' + "0" * 400 + '], "sd": [1, 1, 1], "on": [0, 0, 0], '
        '"near": [1, 1, 1]}',
    ],
)
def test_a_bad_reference_is_an_error_not_a_default(tmp_path: Path, text: str) -> None:
    path = tmp_path / "ref.json"
    path.write_text(text)
    with pytest.raises(StyleReferenceError):
        Reference.from_file(path)


def test_a_missing_reference_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(StyleReferenceError, match="cannot read"):
        Reference.from_file(tmp_path / "missing.json")


def test_unreadable_samples_stop_the_load_without_naming_them(tmp_path: Path) -> None:
    root = sample_folder(tmp_path)
    (root / "on" / "secret-name.png").write_bytes(b"not an image")
    with pytest.raises(ValueError, match="an unreadable image in 'on'") as caught:
        load_samples(root)
    assert "secret-name" not in str(caught.value)


def test_samples_folder_needs_on_and_near(tmp_path: Path) -> None:
    save(blocks(), tmp_path / "on" / "a.png")
    with pytest.raises(ValueError, match="near"):
        load_samples(tmp_path)


def test_eval_prints_counts_and_no_file_names(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = sample_folder(tmp_path / "samples")
    assert main(["eval", str(root)]) == 0
    done = capsys.readouterr()
    assert "samples: 4 on, 8 near" in done.out
    assert "leave-one-out: 12 of 12 correct (on 4 of 4, near 8 of 8)" in done.out
    for name in ("o0", "h1", "c2", ".png", str(tmp_path)):
        assert name not in done.out + done.err


def test_fit_writes_a_reference_the_report_can_use(tmp_path: Path) -> None:
    root, out = sample_folder(tmp_path / "samples"), tmp_path / "ref.json"
    assert main(["fit", str(root), "--out", str(out)]) == 0
    assert json.loads(out.read_text())["version"] == 1
    assert Reference.from_file(out) == fit(load_samples(root))


@pytest.mark.parametrize("inside", [True, False])
def test_command_errors_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], inside: bool
) -> None:
    root = sample_folder(tmp_path / "samples")
    args = (
        ["fit", str(root), "--out", str(root / "ref.json")]
        if inside
        else ["eval", str(tmp_path / "no")]
    )
    with pytest.raises(SystemExit) as caught:
        main(args)
    assert caught.value.code == 2
    assert "fingerprint:" in capsys.readouterr().err
    assert not (root / "ref.json").exists()


def test_a_measure_that_never_varies_still_gives_a_usable_reference(tmp_path: Path) -> None:
    flat = [
        ("on", Measures(0.5, 0.9, 0.0)),
        ("on", Measures(0.4, 0.8, 0.0)),
        ("near", Measures(0.1, 0.1, 0.0)),
        ("near", Measures(0.05, 0.2, 0.0)),
    ]
    ref = fit(flat)
    assert min(ref.sd) > 0
    path = tmp_path / "ref.json"
    path.write_text(ref.to_json())
    assert Reference.from_file(path) == ref
    assert score(ref, Measures(0.45, 0.85, 0.3)) > 0.5


def test_identical_classes_cannot_be_fitted() -> None:
    same = [(label, Measures(0.1, 0.1, 0.0)) for label in ("on", "on", "near", "near")]
    with pytest.raises(ValueError, match="cannot be told apart"):
        fit(same)


def test_a_score_that_is_not_a_number_is_an_error() -> None:
    extreme = Reference((1e308, 0.0, 0.0), (1e-300, 1.0, 1.0), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0))
    with pytest.raises(ValueError, match="not a finite score"):
        score(extreme, Measures(0.5, 0.5, 0.5))
