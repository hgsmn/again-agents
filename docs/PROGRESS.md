# Journal de progression

## 2026-12-10 — T01 Squelette, outillage et base de dev

- Fait : arborescence `backend/app/*`, `backend/pyproject.toml` (uv, Python 3.12, ruff, mypy strict, pytest-asyncio, respx),
  `Makefile` (setup, db-up, db-env, dev, lint, test, test-front, api-client, helm-check, dev-deploy), `.env.example`,
  `.gitignore`, `scripts/db-env.sh`, `scripts/dev.sh`, app FastAPI minimale avec `/healthz` (+ test), stub du service mémoire.
- Base : opérateur CNPG présent dans le namespace ; `make db-up` a créé le cluster `agents-pg-cluster` (Secret `agents-pg-cluster-app`).
  `make test` et `make dev` calculent `DATABASE_URL`/`TEST_DATABASE_URL` depuis le Secret si elles sont absentes.
- Outils : Python système = 3.14 ; Python 3.12 installé par `uv python install 3.12` (géré par uv). Node 22, helm 4, kubectl présents.
- Reste : rien pour T01. Les cibles `api-client`, `helm-check`, `dev-deploy` attendent les fichiers des tâches T12, T32, T33.
