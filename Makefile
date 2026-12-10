.PHONY: check guard fmt-check lint types test eval

UV ?= uv

# The fast check. Same command runs locally, in the stop hook and in CI.
# --locked makes every step fail if uv.lock is missing or out of date.
check: guard fmt-check lint types test

guard:
	$(UV) run --locked python scripts/guard.py

fmt-check:
	$(UV) run --locked ruff format --check .

lint:
	$(UV) run --locked ruff check .

types:
	$(UV) run --locked basedpyright

test:
	$(UV) run --locked pytest -q

# Full evals run on demand on your Mac, never inside the hook.
# The synthetic eval: labels come from how each image is made, and it fails below 100%.
eval:
	PYTHONPATH=src $(UV) run --locked python scripts/eval.py
