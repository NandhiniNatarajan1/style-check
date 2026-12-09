"""Eval: do the checks agree with labels fixed by construction?

Every case is generated with known properties, so the expected verdict comes from the
generator, not from the checker. Exits 1 below 100% because these are exact rules.
Run: uv run python scripts/eval.py
"""

from __future__ import annotations

import itertools
import sys
import tempfile
from pathlib import Path

from style_check.checks import MIN_SIDE_PIXELS, UnreadableImageError, check_file
from style_check.synth import make_image

SIZES = (256, MIN_SIDE_PIXELS - 1, MIN_SIDE_PIXELS, 2048)
FORMATS = {"JPEG": ".jpg", "PNG": ".png"}


def cases() -> list[tuple[str, int, bool, bool, str]]:
    grid = itertools.product(SIZES, (True, False), (True, False), FORMATS)
    return [
        (f"{fmt}-{size}-icc{int(icc)}-gps{int(gps)}", size, icc, gps, fmt)
        for size, icc, gps, fmt in grid
    ]


def main() -> int:
    wrong: list[str] = []
    total = 0
    with tempfile.TemporaryDirectory() as folder:
        for name, size, icc, gps, fmt in cases():
            path = Path(folder) / (name + FORMATS[fmt])
            path.write_bytes(make_image(size, icc, gps, fmt))
            got = {v.name: v.passed for v in check_file(path)}
            expected = {
                "resolution": size >= MIN_SIDE_PIXELS,
                "color_profile": icc,
                "location_stripped": not gps,
            }
            for check, want in expected.items():
                total += 1
                if got.get(check) != want:
                    wrong.append(f"{name}: {check} expected {want}, got {got.get(check)}")
        broken = Path(folder) / "broken.jpg"
        broken.write_bytes(b"not an image")
        total += 1
        raised = False
        try:
            check_file(broken)
        except UnreadableImageError:
            raised = True
        if not raised:
            wrong.append("broken.jpg: expected UnreadableImageError")
    print(f"eval: {total - len(wrong)}/{total} correct")
    for line in wrong:
        print(f"  WRONG {line}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
