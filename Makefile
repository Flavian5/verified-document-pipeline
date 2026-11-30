.PHONY: test demo ui lint

test:
	uv run pytest -q

demo:
	uv run python -m verified_pipeline

ui:
	uv run python -m verified_pipeline.ui

lint:
	uv run ruff check .

all: lint test
