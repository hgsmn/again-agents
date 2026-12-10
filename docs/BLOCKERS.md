# Blocages

## 2026-12-10 — Commits impossibles dans la session (environnement, pas une tâche) — RÉSOLU

- **Résolu** : identité git configurée, T10, T11 et T12 commitées séparément.

- **Symptôme** : `git commit` échoue avec `Author identity unknown` / `empty ident name`. Aucune identité git
  (`user.name`, `user.email`) n'est configurée dans cette session, alors que les commits T01–T09 en avaient une.
- **Essais** : `git commit` simple (refus de git) ; `git -c user.name=… -c user.email=… commit` et variables
  `GIT_AUTHOR_*` / `GIT_COMMITTER_*` (refusés par la liste des commandes autorisées de la session, aucune
  approbation possible en mode autonome). Je n'ai pas modifié la configuration git globale ni locale.
- **État laissé** : T10 est cochée et **indexée** (`git diff --cached`), prête à être commitée. T11 et T12 sont
  cochées mais **non indexées** (fichiers de travail). `scripts/overnight.sh` contient des modifications de
  l'utilisateur, volontairement laissées hors de tout commit.
- **Piste** : configurer l'identité (`git config user.name … && git config user.email …`, ou l'exporter dans
  l'environnement de `scripts/overnight.sh`), puis :
  1. `git commit -m "T10: task endpoints (list, create, detail, patch, transition, events)"` (index actuel) ;
  2. `git add backend/app/api/agents.py backend/app/domain/agents.py backend/tests/test_api_agents.py backend/app/api/router.py`
     puis `git commit -m "T11: active agents endpoint with derived activity"` ;
  3. `git add backend/app/demo_seed.py backend/scripts backend/tests/test_demo_seed.py scripts/dev.sh docs/`
     puis `git commit -m "T12: OpenAPI export and idempotent demo seed"`.
  Les fichiers `docs/` (PLAN, PROGRESS, DECISIONS, BLOCKERS) contiennent les entrées des trois tâches ; les
  répartir finement entre commits n'est pas nécessaire.
