#!/usr/bin/env bash
# Prints `export DATABASE_URL=... TEST_DATABASE_URL=...` built from the CNPG app Secret.
# Usage: eval "$(scripts/db-env.sh)"   (never log the output: it contains a password)
set -euo pipefail

SECRET="${PG_SECRET:-agents-pg-cluster-app}"

if ! uri_b64="$(kubectl get secret "$SECRET" -o jsonpath='{.data.uri}' 2>/dev/null)" || [ -z "$uri_b64" ]; then
  echo "db-env: secret $SECRET not readable (run make db-up first)" >&2
  exit 1
fi

uri="$(printf '%s' "$uri_b64" | base64 -d)"
# CNPG gives postgresql://user:pass@host:port/db ; SQLAlchemy async needs the asyncpg driver.
async_uri="postgresql+asyncpg://${uri#*://}"

printf "export DATABASE_URL='%s'\n" "$async_uri"
printf "export TEST_DATABASE_URL='%s'\n" "$async_uri"
