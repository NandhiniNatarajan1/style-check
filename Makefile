.PHONY: check fmt-check lint types test eval

UV ?= uv

# The fast check. Same command runs locally, in the stop hook and in CI.
check: fmt-check lint types test

fmt-check:
	$(UV) run ruff format --check .

lint:
	$(UV) run ruff check .

types:
	$(UV) run basedpyright

test:
	$(UV) run pytest -q

# Full evals run on demand on your Mac, never inside the hook. No eval set exists yet.
eval:
	@echo "No eval set yet. This target will run the labeled-set eval once it exists."
