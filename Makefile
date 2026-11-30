.PHONY: test demo lint

test:
	uv run pytest -q

demo:
	uv run python -m verified_pipeline

lint:
	uv run ruff check .

all: lint test
