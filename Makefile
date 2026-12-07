PYTHON ?= python3

.PHONY: setup dev build start test lint
setup:
	$(PYTHON) -m venv .venv
	.venv/bin/python -m pip install --upgrade pip
	.venv/bin/python -m pip install -e '.[dev]'
	cd frontend && npm ci

dev:
	.venv/bin/python scripts/dev.py

build:
	cd frontend && npm run build

start: build
	.venv/bin/python -m uvicorn agentflow.api:create_app --factory --host 127.0.0.1 --port 8000

test:
	.venv/bin/python -m pytest -q
	cd frontend && npm test

lint:
	.venv/bin/ruff check backend tests scripts
