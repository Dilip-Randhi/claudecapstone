# POS Feed Reconciliation Pipeline: developer workflow. Requires GNU make, uv, Node 20+. Database: SQLite (no server needed).
# On Windows use Git Bash or WSL for make (see README). Targets marked "pending Txx" are stubs that exit non-zero.

.DEFAULT_GOAL := help
SHELL := /usr/bin/env bash

-include .env
export

PY      ?= uv run
SEED    ?= 42
DATABASE_PATH ?= data/posrecon.db

.PHONY: help setup db-init db-reset api dev fmt lint typecheck boundaries frontend-lint frontend-typecheck frontend-build \
        test test-cov test-unit test-prop test-int scenarios chaos eval-report \
        validate docs-check hooks-test migrate-check schema-docs security verify start dataset-list dataset-generate dataset-regenerate rollback restore

help: ## List targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  %-14s %s\n", $$1, $$2}'

# ---------------------------------------------------------------- environment
setup: ## Install Python (uv) and frontend (npm) deps, create .env from template, install pre-commit
	uv venv --prompt venv --allow-existing
	uv sync --all-extras --group dev
	@test -f .env || cp .env.example .env
	cd frontend && npm ci
	$(PY) pre-commit install

db-init: ## Create/upgrade the SQLite database to Alembic head (data/posrecon.db)
	$(PY) python -c "from posrecon.db.init import init_database; init_database('$(DATABASE_PATH)')"

db-reset: ## Delete the local SQLite database and recreate it (local data only)
	$(PY) python -c "from pathlib import Path; [p.unlink(missing_ok=True) for s in ('', '-wal', '-shm') for p in [Path('$(DATABASE_PATH)' + s)]]"
	$(MAKE) db-init

api: ## Run the Flask API service (needs DATABASE_PATH; python run.py starts everything)
	$(PY) python -m backend.api

dev: ## Run the frontend dev server
	cd frontend && npm run dev

# ---------------------------------------------------------------- quality
fmt: ## Format Python (ruff) and frontend (eslint --fix)
	$(PY) ruff format .
	$(PY) ruff check --fix .
	cd frontend && npm run lint -- --fix

lint: boundaries frontend-lint ## ruff format check + ruff check + boundaries + migration lint + eslint
	$(PY) ruff format --check .
	$(PY) ruff check .
	$(PY) python scripts/check_migration_expand_only.py

typecheck: frontend-typecheck ## mypy --strict on src/posrecon + tsc
	$(PY) mypy

boundaries: ## Architecture boundaries: core purity, no truth/ access, Clock, money
	$(PY) python scripts/check_boundaries.py

frontend-lint:
	cd frontend && npm run lint

frontend-typecheck:
	cd frontend && npm run typecheck

frontend-build:
	cd frontend && npm run build

# ---------------------------------------------------------------- tests
test: test-cov ## Unit + property + SQLite integration tests with the coverage gate (>= 85% on src/posrecon)

test-cov:
	$(PY) pytest backend/tests/unit backend/tests/property backend/tests/integration generator/tests --cov --cov-report=term-missing

test-unit:
	$(PY) pytest backend/tests/unit generator/tests

test-prop:
	$(PY) pytest backend/tests/property

test-int: ## Integration tests on real SQLite files (migrations, transactions, concurrency, roles)
	$(PY) pytest backend/tests/integration -m integration

scenarios: ## Scenario gate S01-S25 (runner is a stub until T09, so the gate is vacuous)
	$(PY) python -m eval.runner

FAULTS  ?= 40
PROFILE ?= standard
DAYS    ?= 30

chaos: ## Chaos mix + scorecard; accepted baseline = standard profile, 40 faults (override: make chaos FAULTS=200 PROFILE=eval)
	$(PY) python -m eval.chaos --seed $(SEED) --faults $(FAULTS) --profile $(PROFILE) --days $(DAYS)

eval-report: ## Generate docs/evaluation-report.md from real results (pending T24)
	$(PY) python -m eval.report

# ---------------------------------------------------------------- docs, validation, security
validate: docs-check hooks-test ## Validate repo foundation: structure, docs, ADRs, settings, hooks

docs-check:
	$(PY) python scripts/validate_foundation.py

hooks-test:
	$(PY) pytest backend/tests/hooks -q

migrate-check: ## Alembic up, down, up on a scratch SQLite file
	$(PY) pytest backend/tests/integration/test_db_migrations.py -q

schema-docs: ## Dump the current SQLite schema to docs/reference/schema-current.sql
	$(PY) python scripts/dump_schema.py > docs/reference/schema-current.sql

security: ## Local scans: bandit, pip-audit, npm audit, gitleaks, trivy (last two need the binaries)
	$(PY) bandit -q -r backend/src backend/api backend/orchestration generator eval -c pyproject.toml
	$(PY) pip-audit
	cd frontend && npm audit --audit-level=high
	gitleaks detect --no-banner --redact
	trivy fs --severity HIGH,CRITICAL --exit-code 1 .

verify: lint typecheck test scenarios validate ## Everything a task needs before "done"

# ---------------------------------------------------------------- run / operations
start: ## Single command: ensure the synthetic dataset, start the Flask API and the React frontend (START_ARGS="--days 30 --faults 20")
	$(PY) python run.py $(START_ARGS)

dataset-list: ## List generated synthetic datasets
	$(PY) python -m eval.dataset list

dataset-generate: ## Generate a dataset if missing (DATASET_ARGS="--days 90 --faults 60")
	$(PY) python -m eval.dataset generate $(DATASET_ARGS)

dataset-regenerate: ## Rebuild a dataset even if it exists (DATASET_ARGS="--days 90 --faults 60")
	$(PY) python -m eval.dataset regenerate $(DATASET_ARGS)

rollback: ## Redeploy a previous image tag on non-prod: make rollback TAG=<sha> (HUMAN ONLY; pending T27)
	@test -n "$(TAG)" || { echo "usage: make rollback TAG=<git-sha>" >&2; exit 2; }
	bash deploy/rollback.sh "$(TAG)"

restore: ## Restore a pg_dump: make restore DUMP=<file> (HUMAN ONLY; pending T27/T28)
	@test -n "$(DUMP)" || { echo "usage: make restore DUMP=<file>" >&2; exit 2; }
	@echo "make restore is not implemented yet (pending T27/T28)." >&2; exit 1
