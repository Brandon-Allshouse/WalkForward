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

agent-run:  # one weekly run now (budget-gated), then exit
	$(COMPOSE) --profile agent run --rm agent wf agent run --workdir /work/WalkForward --root /app/agent \
		--clone-url https://github.com/Brandon-Allshouse/WalkForward.git

agent-up:  # the weekly service (agent.weekday/hour) and its egress proxy
	$(COMPOSE) --profile agent up -d --build --force-recreate agent agent-proxy

dashboard:  # the read-only UI at http://127.0.0.1:8501
	$(COMPOSE) --profile services up -d --build --force-recreate dashboard

logs:
	$(COMPOSE) --profile services --profile agent logs -f --tail=200

down:
	$(COMPOSE) --profile tools --profile services --profile agent down

# One process by default: paper trading runs on this computer. With the market closed: `make test-local WORKERS=4`.
WORKERS ?= 0
test-local: export OMP_NUM_THREADS = 1
test-local: export OPENBLAS_NUM_THREADS = 1
test-local:
	uv run pytest -n $(WORKERS) --dist worksteal

lint-local:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy

check-tracked:
	uv run python -m walkforward.tooling.tracked_files
