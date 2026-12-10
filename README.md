# style-check

A command-line tool that checks a folder of illustrations (color profile, resolution, stripped location data, originals untouched) and scores how close a new illustration is to an approved set.

Status: three rule checks (size, color profile, location data) and a synthetic eval exist; the style score is not built yet.

This repo is meant to become public. It holds code and synthetic test images only. No personal data, secrets or personal images.

## Checks and eval

Rules: shortest side at least 1024 px, an embedded ICC color profile, no GPS location data. An unreadable file is a failed verdict, not a crash.

Eval: `PYTHONPATH=src uv run python scripts/eval.py` builds 97 synthetic cases whose expected results come from how each image was generated, not from the checker, and requires 100%.
The `make eval` target still says "no eval set yet"; pointing it at `scripts/eval.py` is a Makefile change, so a human makes it.

## How changes get in

Agents open pull requests as the workshop bot. Every pull request needs the owner's approval before it merges.
