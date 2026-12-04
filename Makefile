SHELL := /bin/bash
UV ?= uv

.PHONY: sync run test lint format type api fixtures bench docker-build docker-run clean

sync:
	$(UV) sync --frozen

run:
	$(UV) sync --frozen --no-dev
	$(UV) run --no-dev python -m app.cli demo

test:
	$(UV) sync --frozen
	$(UV) run pytest

lint:
	$(UV) run ruff check .
	$(UV) run ruff format --check .

format:
	$(UV) run ruff check --fix .
	$(UV) run ruff format .

type:
	$(UV) run mypy src tests

api:
	$(UV) run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

fixtures:
	$(UV) run python scripts/gen_quantlib_fixtures.py

bench:
	$(UV) run python benchmarks/benchmark.py

docker-build:
	docker build -t yubi-bond-pricing:local .

docker-run:
	docker run --rm -p 8000:8000 yubi-bond-pricing:local

clean:
	rm -rf .pytest_cache .ruff_cache .mypy_cache htmlcov dist build
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	find . -type f -name '*.pyc' -delete
