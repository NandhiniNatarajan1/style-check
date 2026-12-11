"""Style fingerprint: a few explainable ink measurements of an illustration.

Ink and boldness are fractions from 0 to 1 and pinholes a ratio to the ink, all taken after the
paper colour is found and made white.
`fit` writes a reference from labelled samples kept outside this repo; `eval` prints counts only.
`python -m style_check FOLDER --style-ref REF.json` adds the score to the report as information.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter

from style_check.checks import IMAGE_SUFFIXES, UnreadableImageError, open_image

MAX_SIDE = 512
# The paper is the colour of the brightest 0.5% of pixels, whatever its tint. Small, so a heavy
# woodcut or white-line linocut, mostly ink with a little paper showing, still finds its paper.
PAPER_SHARE = 0.005
# If even the brightest pixels are this dark, no paper is in view: the picture is all ink.
PAPER_MIN = 64
# A pixel is ink when every channel, after the paper is made white, is below this: near-black,
# so coloured paint or crayon is not counted as ink.
INK_MAX = 102
BOLD_FILTER = 5
PINHOLE_FILTER = 3
# Spreads below one point are noise and would make a score explode.
MIN_SPREAD = 0.01
REF_VERSION = 1
# Centres are in standardised units; with spreads of at least MIN_SPREAD they stay below 100.
MAX_CENTRE = 1000.0
NAMES = ("ink", "bold", "pinholes")
LABELS = ("on", "near")
# The largest each measure can be: pinholes counts filled gaps per ink pixel on a shrunk image.
MAX_MEASURE = (1.0, 1.0, float(MAX_SIDE * MAX_SIDE))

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
    """The paper colour: per channel, the level that the brightest PAPER_SHARE of pixels reach."""
    levels = []
    for band in image.split():
        hist = band.histogram()
        wanted, seen = PAPER_SHARE * sum(hist), 0
        for level in range(255, -1, -1):
            seen += hist[level]
            if seen >= wanted:
                levels.append(level)
                break
    if max(levels) < PAPER_MIN:
        return (255, 255, 255)
    return (max(levels[0], 1), max(levels[1], 1), max(levels[2], 1))


PREMULTIPLIED = {"La": "LA", "RGBa": "RGBA"}


def shrunk(image: Image.Image) -> Image.Image:
    """At most MAX_SIDE on the longest side; an image already that small is returned as is."""
    if max(image.size) <= MAX_SIDE:
        return image
    scale = MAX_SIDE / max(image.size)
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    return image.resize(size, Image.Resampling.BICUBIC, reducing_gap=2.0)


def _prepared(image: Image.Image) -> Image.Image:
    """Shrunk to at most MAX_SIDE first, so a huge image is never copied at full size, then RGB.

    Transparent areas are laid on white paper; converting them straight to RGB makes them black.
    """
    small = shrunk(image)
    if small.mode in ("I", "F") or small.mode.startswith("I;"):
        # 16-bit scans: converting straight to RGB clips everything above 255 to white.
        wide = small.convert("I")
        top = wide.getextrema()[1]
        scale = 1 / 257 if isinstance(top, int | float) and top > 255 else 1.0
        small = wide.point(lambda v: v * scale, "L")
    if small.mode in PREMULTIPLIED:
        # Pillow cannot convert La to RGB, and RGBa to RGB drops the alpha, leaving paper black.
        small = small.convert(PREMULTIPLIED[small.mode])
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


class StyleReferenceError(ValueError):
    """The reference file is missing, unreadable or not a valid reference."""


def _vector(data: dict[str, object], key: str) -> Vector:
    value = data.get(key)
    if not isinstance(value, list) or len(value) != len(NAMES):
        raise StyleReferenceError(f"'{key}' must be a list of {len(NAMES)} numbers")
    numbers: list[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int | float):
            raise StyleReferenceError(f"'{key}' must be a list of {len(NAMES)} numbers")
        try:
            number = float(item)
        except OverflowError as error:
            raise StyleReferenceError(f"'{key}' holds a number too large to use") from error
        if not math.isfinite(number):
            raise StyleReferenceError(f"'{key}' must be a list of {len(NAMES)} numbers")
        numbers.append(number)
    return (numbers[0], numbers[1], numbers[2])


@dataclass(frozen=True)
class Reference:
    mean: Vector
    sd: Vector
    on: Vector  # class centres, in standardised units
    near: Vector

    def to_json(self) -> str:
        data = {"version": REF_VERSION, "mean": self.mean, "sd": self.sd}
        return json.dumps({**data, "on": self.on, "near": self.near}, indent=2) + "\n"

    @classmethod
    def from_file(cls, path: Path) -> Reference:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            raise StyleReferenceError(f"cannot read {path}: {type(error).__name__}") from error
        try:
            data = json.loads(text)
        except json.JSONDecodeError as error:
            raise StyleReferenceError(f"{path} is not JSON") from error
        if not isinstance(data, dict):
            raise StyleReferenceError(f"{path} is not a style reference")
        if set(data) != {"version", "mean", "sd", "on", "near"}:
            raise StyleReferenceError(f"{path} must have exactly: version, mean, sd, on, near")
        version = data["version"]
        if isinstance(version, bool) or version != REF_VERSION:
            raise StyleReferenceError(f"{path} is version {version!r}, need {REF_VERSION}")
        ref = cls(
            _vector(data, "mean"), _vector(data, "sd"), _vector(data, "on"), _vector(data, "near")
        )
        if min(ref.sd) < MIN_SPREAD:
            raise StyleReferenceError(f"'sd' must be at least {MIN_SPREAD}")
        # Beyond what a measure can reach, the reference was not made by fit, and it could push
        # a score past what a float holds.
        bounds = zip(ref.mean, ref.sd, MAX_MEASURE, strict=True)
        if not all(0 <= m <= top and s <= top for m, s, top in bounds):
            raise StyleReferenceError(f"'mean' and 'sd' must be within 0 to {MAX_MEASURE}")
        if max(abs(v) for v in ref.on + ref.near) > MAX_CENTRE:
            raise StyleReferenceError(f"'on' and 'near' must be within {MAX_CENTRE} of zero")
        if ref.on == ref.near:
            raise StyleReferenceError("'on' and 'near' are the same, so nothing can be scored")
        return ref


Sample = tuple[str, Measures]


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)


def fit(samples: list[Sample]) -> Reference:
    """Standardise each measure over all samples and keep the centre of each class."""
    groups = {label: [m.vector() for lab, m in samples if lab == label] for label in LABELS}
    if any(len(group) < 2 for group in groups.values()):
        raise ValueError("need at least 2 on-style and 2 near-miss samples")
    vectors = [m.vector() for _, m in samples]
    mean = tuple(_mean([v[i] for v in vectors]) for i in range(len(NAMES)))
    sd = tuple(
        max(math.sqrt(_mean([(v[i] - mean[i]) ** 2 for v in vectors])), MIN_SPREAD)
        for i in range(len(NAMES))
    )

    def centre(group: list[Vector]) -> Vector:
        z = [_mean([(v[i] - mean[i]) / sd[i] for v in group]) for i in range(len(NAMES))]
        return (z[0], z[1], z[2])

    on, near = centre(groups["on"]), centre(groups["near"])
    if on == near:
        raise ValueError("on-style and near-miss samples cannot be told apart by these measures")
    return Reference((mean[0], mean[1], mean[2]), (sd[0], sd[1], sd[2]), on, near)


def score(ref: Reference, measures: Measures) -> float:
    """1.0 at the on-style centre, 0.0 at the near-miss centre, 0.5 halfway between."""
    z = [(v - m) / s for v, m, s in zip(measures.vector(), ref.mean, ref.sd, strict=True)]
    to_on, to_near = math.dist(z, ref.on), math.dist(z, ref.near)
    result = to_near / (to_on + to_near)
    if not math.isfinite(result):
        raise ValueError("not a finite score: the reference holds unusable numbers")
    return result


def load_samples(root: Path) -> list[Sample]:
    """Measure every image in `root/on` and `root/near`. Errors never name a sample."""
    samples: list[Sample] = []
    for label in LABELS:
        folder = root / label
        if not folder.is_dir():
            raise ValueError(f"the samples folder needs '{LABELS[0]}' and '{LABELS[1]}' subfolders")
        for path in sorted(folder.iterdir()):
            # Hidden files include the "._" copies macOS leaves on external drives.
            if path.name.startswith(".") or path.suffix.lower() not in IMAGE_SUFFIXES:
                continue
            if not path.is_file():
                continue
            try:
                with open_image(path) as image:
                    samples.append((label, measure(image)))
            except UnreadableImageError as error:
                raise ValueError(f"an unreadable image in '{label}'") from error
    return samples


@dataclass(frozen=True)
class LeaveOneOut:
    on_correct: int
    on_total: int
    near_correct: int
    near_total: int

    @property
    def correct(self) -> int:
        return self.on_correct + self.near_correct


def leave_one_out(samples: list[Sample]) -> LeaveOneOut:
    """Score each sample with a reference fitted on all the others."""
    hits = {label: 0 for label in LABELS}
    for i, (label, measures) in enumerate(samples):
        ref = fit(samples[:i] + samples[i + 1 :])
        predicted = "on" if score(ref, measures) > 0.5 else "near"
        hits[label] += predicted == label
    totals = {label: sum(1 for lab, _ in samples if lab == label) for label in LABELS}
    return LeaveOneOut(hits["on"], totals["on"], hits["near"], totals["near"])


def _means_line(label: str, samples: list[Sample]) -> str:
    vectors = [m.vector() for lab, m in samples if lab == label]
    parts = [f"{name}={_mean([v[i] for v in vectors]):.2f}" for i, name in enumerate(NAMES)]
    return f"{label} means: " + " ".join(parts)


def write_reference(samples: list[Sample], root: Path, out: Path) -> None:
    """Write the reference, never inside the samples folder or a git repository."""
    target = out.resolve()
    if target.is_relative_to(root.resolve()):
        raise ValueError("write the reference outside the samples folder")
    if any((folder / ".git").exists() for folder in target.parents):
        raise ValueError("write the reference outside any git repository, so it is never committed")
    out.write_text(fit(samples).to_json(), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="style_check.fingerprint", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    fit_cmd = commands.add_parser("fit", help="write a reference from labelled samples")
    fit_cmd.add_argument("samples", type=Path, help="a folder with 'on' and 'near' subfolders")
    fit_cmd.add_argument("--out", type=Path, required=True, help="where to write the reference")
    eval_cmd = commands.add_parser("eval", help="leave-one-out counts; never prints file names")
    eval_cmd.add_argument("samples", type=Path, help="a folder with 'on' and 'near' subfolders")
    args = parser.parse_args(argv)
    try:
        samples = load_samples(args.samples)
        if args.command == "fit":
            write_reference(samples, args.samples, args.out)
            print(f"reference written from {len(samples)} samples")
            return 0
        result = leave_one_out(samples)
    except (ValueError, OSError) as error:
        print(f"fingerprint: {error}", file=sys.stderr)
        raise SystemExit(2) from error
    print(f"samples: {result.on_total} on, {result.near_total} near")
    print(
        f"leave-one-out: {result.correct} of {result.on_total + result.near_total} correct "
        f"(on {result.on_correct} of {result.on_total}, "
        f"near {result.near_correct} of {result.near_total})"
    )
    for label in LABELS:
        print(_means_line(label, samples))
    return 0


if __name__ == "__main__":
    sys.exit(main())
