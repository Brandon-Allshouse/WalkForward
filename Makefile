# Shortcuts (SPEC §14). Everything runs in Docker; `*-local` targets use uv on the host.
COMPOSE ?= docker compose
ARGS ?=

.PHONY: help build test lint fetch collect-up runner-up retrain-up agent-run agent-up dashboard logs down \
        test-local lint-local check-tracked

help:
	@echo "build test lint fetch collect-up runner-up retrain-up agent-run agent-up dashboard logs down"
	@echo "test-local lint-local check-tracked  (host, needs uv)"

build:
	$(COMPOSE) --profile tools --profile services build

test:
	$(COMPOSE) build test
	$(COMPOSE) run --rm test

lint:
	$(COMPOSE) build test
	$(COMPOSE) run --rm test sh -c "ruff check . && ruff format --check . && mypy"

fetch:
	$(COMPOSE) run --rm cli fetch $(ARGS)

collect-up:
	$(COMPOSE) --profile services up -d --build --force-recreate collector

runner-up:
	$(COMPOSE) --profile services up -d --build --force-recreate runner

retrain-up:
	$(COMPOSE) --profile services up -d --build --force-recreate retrainer

agent-run:
	$(COMPOSE) --profile agent run --rm agent

agent-up:
	$(COMPOSE) --profile agent up -d agent

dashboard:
	$(COMPOSE) --profile services up -d dashboard

logs:
	$(COMPOSE) --profile services --profile agent logs -f --tail=200

down:
	$(COMPOSE) --profile tools --profile services --profile agent down

test-local:
	uv run pytest

lint-local:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy

check-tracked:
	uv run python -m walkforward.tooling.tracked_files
