# syntax=docker/dockerfile:1.7
# Multi-stage image (SPEC §14). Targets: dev (tests + lint), prod (runtime), agent (prod + Claude Code CLI).
# No secrets are ever baked in: .env is supplied at runtime via env_file.

ARG PYTHON_IMAGE=python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.15@sha256:9e1afff0fa28872489c48436636abdb8b81f1a7cb4ad2052e73cb28b834f0027

FROM ${UV_IMAGE} AS uv

# ---------------------------------------------------------------- base
FROM ${PYTHON_IMAGE} AS base
# WF_IN_CONTAINER: databases shared with the services may be opened here (walkforward/data/container.py).
ENV TZ=America/New_York \
    WF_IN_CONTAINER=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    VIRTUAL_ENV=/app/.venv \
    PATH=/app/.venv/bin:$PATH
# libgomp1: OpenMP runtime needed by LightGBM.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 1000 wf \
    && useradd --uid 1000 --gid wf --create-home --shell /bin/bash wf
WORKDIR /app

# ---------------------------------------------------------------- builder (runtime deps only)
FROM base AS builder
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project
COPY README.md LICENSE ./
COPY walkforward ./walkforward
# --reinstall-package: uv's cache keys a local project's wheel on pyproject.toml only, so without it a
# code change with an unchanged pyproject would ship the previously built (stale) package.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --reinstall-package walkforward

# ---------------------------------------------------------------- prod
FROM base AS prod
COPY --from=builder --chown=wf:wf /app/.venv /app/.venv
COPY --chown=wf:wf configs ./configs
RUN mkdir -p data experiments models reports logs && chown -R wf:wf /app
USER wf
CMD ["wf", "--help"]

# ---------------------------------------------------------------- dev (tests, lint, type checks)
FROM base AS dev
# git: the hygiene checks and their tests shell out to git.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project
COPY README.md LICENSE ./
COPY walkforward ./walkforward
COPY tests ./tests
COPY configs ./configs
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen \
    && chown -R wf:wf /app
USER wf
CMD ["sh", "-c", "ruff check . && ruff format --check . && mypy && pytest"]

# ---------------------------------------------------------------- agent (deps + dev tools + Node + Claude Code + git + gh)
# The launcher (`wf agent run`) is this image's installed package; the agent's own code is its clone
# at /work/WalkForward, put first on PYTHONPATH for the agent's process only (walkforward/agent/runner.py).
# Dev dependencies are installed so the agent can run the tests, ruff and mypy on its changes.
FROM base AS agent
# Explicit, not "latest": Docker caches that layer and never updates it. It decides which model `opus` is.
ARG CLAUDE_CODE_VERSION=2.1.356
# gh from GitHub's official apt repository; Claude Code from Anthropic's npm package (Node 18+).
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl git gnupg nodejs npm \
    && install -d -m 0755 /etc/apt/keyrings \
    && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
        -o /etc/apt/keyrings/githubcli-archive-keyring.gpg \
    && chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg \
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
        > /etc/apt/sources.list.d/github-cli.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends gh \
    && npm install -g "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" \
    && npm cache clean --force \
    && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project
COPY README.md LICENSE ./
COPY walkforward ./walkforward
COPY configs ./configs
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-editable --reinstall-package walkforward \
    && mkdir -p data experiments logs /work/WalkForward \
    && chown -R wf:wf /app /work
# WF_AUTHOR: whose runs these are; it also makes the config ignore a cost table (walkforward/config.py).
ENV WF_AUTHOR=agent \
    DISABLE_AUTOUPDATER=1 \
    CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1
USER wf
CMD ["wf", "agent", "--help"]
