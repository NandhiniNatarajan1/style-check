"""Command line: `python -m style_check <folder>` prints the folder report."""

import argparse
import sys
from pathlib import Path

from style_check.fingerprint import Reference, StyleReferenceError
from style_check.report import FolderError, build_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="style_check", description="Check every image in a folder and print a report."
    )
    parser.add_argument(
        "folder", type=Path, help="the folder to check (subfolders are not searched)"
    )
    parser.add_argument(
        "--style-ref",
        type=Path,
        help="a reference made by `python -m style_check.fingerprint fit`; adds a style score",
    )
    args = parser.parse_args(argv)
    try:
        style_ref = Reference.from_file(args.style_ref) if args.style_ref else None
        report = build_report(args.folder, style_ref)
    except (FolderError, StyleReferenceError) as error:
        print(f"style_check: {error}", file=sys.stderr)
        raise SystemExit(2) from error
    for line in report.lines:
        print(line)
    print(report.summary)
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
