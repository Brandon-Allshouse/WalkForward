# Progress

## Milestone 0: repo setup (2026-12-15)

### Built
- `.gitignore` per SPEC §12.7, committed with the spec before any code. **Spec change:** the
  data/output rules are anchored to the root (`/data/`, `/models/`, `/reports/`, ...); unanchored, they
  would also have ignored the `walkforward/data`, `walkforward/models` and `walkforward/reports`
  source packages. §12.7 updated to match.
- `.gitattributes` forcing LF line endings (Windows checkouts, Docker builds).
- `walkforward.tooling.tracked_files`: fails if git tracks any Claude/agent file or secret. Runs as a
  pre-commit hook and as the first CI job. Its "claude" match is case-insensitive (stricter than
  `.gitignore`).
- `walkforward.tooling.protected_paths`: fails agent PRs (`agent/*` branches) that touch protected
  paths (SPEC §9.4), diffing with `--no-renames` so moving a protected file out of place is caught.
  Runs in `.github/workflows/protected-paths.yml`. Beyond the spec's list it also protects
  `walkforward/agent/`, `walkforward/tooling/`, `configs/system.yaml` (holds the agent budget),
  `pyproject.toml` (holds the coverage threshold), `uv.lock`, `Dockerfile`, `docker-compose.yml`
  and `.pre-commit-config.yaml`.
- Full package skeleton from SPEC §16. Unbuilt modules are docstring-only stubs naming their milestone.
- `walkforward.config`: pydantic models for `configs/system.yaml` (universe, live data cap, portfolio
  limits, agent cost caps, evaluator budget); unknown keys rejected; configs frozen; `config_hash`
  for run IDs. Validation enforces no leverage, max 5-day holds and per-run caps ≤ monthly budget.
- `wf` CLI (typer): `--version`, `wf config check`, and every SPEC §15 command registered as a stub
  that exits 2 with its milestone.
- `tests/test_layout.py` enforces "every module with code has a matching test file".
- `pyproject.toml` + `uv.lock` (Python ≥ 3.11; `.python-version` 3.12), ruff, `mypy --strict`
  (pydantic plugin), pytest with branch coverage ≥ 90% and warnings as errors.
- Multi-stage `Dockerfile` (`dev`, `prod`, `agent`), base images pinned by digest, non-root user,
  `TZ=America/New_York`. `docker-compose.yml` with all SPEC §14 services, `Makefile`, `.dockerignore`.
- CI: tracked-files check, ruff, mypy, pytest on 3.11 and 3.12, Docker builds (dev runs the suite
  with networking disabled; prod smoke test; agent build).
- README stub, MIT license, `.env.example`, local `CLAUDE.md` (git-ignored).

### Dependency note
- Added `pyyaml` (+ `types-pyyaml` for mypy), which the spec's list doesn't name but its
  "YAML configs validated with pydantic" rule requires.

### Results
- `make test` (Docker, dev image, no network): ruff clean, `mypy --strict` clean on 111 files,
  117 passed / 1 skipped (the repo self-check, which needs `.git`; it runs on the host and in CI),
  **coverage 100%** lines+branches (207 statements, 50 branches).
- Host, Python 3.12 and 3.11: 118 passed, 100% coverage. `pre-commit run --all-files` passes.
- `prod` image: runs as non-root `wf`, `wf config check` ok. `agent` image: Claude Code CLI, gh,
  Node 20, git present. `docker compose config` valid.
- `git ls-files`: 133 files, none matching the Claude/agent/secret patterns.
- CI not yet run on GitHub (branch not pushed at time of writing).

### Deferred / decisions
- Long-running services (`collector`, `runner`, `evaluator`, `retrainer`, `dashboard`) sit behind
  the `services` compose profile until their milestone, so `docker compose up` doesn't crash-loop
  placeholders. `runner-live` is behind `live`; `agent` behind `agent`.
- Agent container network restriction and its own git clone: milestone 7.
- Coverage badge needs an external service (e.g. Codecov account); CI badge only for now. CI uploads
  `coverage.xml` as an artifact.

### Needs a human (GitHub settings)
- Branch protection on `main`: require the `CI` jobs and `Protected paths` check, no force-pushes,
  no direct pushes (SPEC §9.4).
