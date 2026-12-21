SHELL := /bin/bash
.DEFAULT_GOAL := help

PG_RELEASE ?= agents-pg
PG_CLUSTER ?= $(PG_RELEASE)-cluster
export PG_SECRET ?= $(PG_CLUSTER)-app

BACKEND := backend
FRONTEND := frontend
UV ?= uv

# Load DATABASE_URL / TEST_DATABASE_URL from the CNPG Secret when they are not already defined.
# Every Claude Code session starts from a fresh shell, so targets compute them themselves.
LOAD_DB_ENV = if [ -z "$${TEST_DATABASE_URL:-}" ] || [ -z "$${DATABASE_URL:-}" ]; then \
	  _db_env="$$(scripts/db-env.sh)" || exit 1; eval "$$_db_env"; \
	fi

.PHONY: help setup db-up db-env dev lint test test-front api-client helm-check dev-deploy

help:
	@grep -E '^[a-z-]+:' Makefile | cut -d: -f1 | sort -u

setup:
	cd $(BACKEND) && $(UV) sync
	@if [ -f $(FRONTEND)/package.json ]; then cd $(FRONTEND) && npm ci; fi

db-up:
	helm repo add cnpg https://cloudnative-pg.github.io/charts >/dev/null 2>&1 || true
	helm repo update cnpg
	helm upgrade --install $(PG_RELEASE) cnpg/cluster -f deploy/dev/postgres-values.yaml
	kubectl wait --for=condition=Ready cluster/$(PG_CLUSTER) --timeout=300s

db-env:
	@scripts/db-env.sh

dev:
	@$(LOAD_DB_ENV); scripts/dev.sh

lint:
	cd $(BACKEND) && $(UV) run ruff check . && $(UV) run ruff format --check . && $(UV) run mypy
	@if [ -f $(FRONTEND)/package.json ]; then cd $(FRONTEND) && npm run lint && npm run format:check; fi

test:
	@$(LOAD_DB_ENV); cd $(BACKEND) && $(UV) run pytest

test-front:
	@if [ -f $(FRONTEND)/package.json ]; then cd $(FRONTEND) && npx vitest run; else echo "frontend/ not created yet"; fi

api-client:
	cd $(BACKEND) && $(UV) run python scripts/export_openapi.py ../$(FRONTEND)/openapi.json
	cd $(FRONTEND) && npx orval

helm-check:
	helm lint deploy/helm/agents-platform
	helm template agents-platform deploy/helm/agents-platform >/dev/null
	helm template agents-platform deploy/helm/agents-platform -f deploy/dev/values.yaml >/dev/null

dev-deploy:
	helm upgrade --install agents-platform deploy/helm/agents-platform -f deploy/dev/values.yaml --wait --timeout 5m
	@echo "Health: kubectl port-forward svc/agents-platform 8000:80, then curl http://localhost:8000/healthz"
