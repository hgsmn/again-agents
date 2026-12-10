# Plan de développement — V1

Prends les tâches **dans l'ordre**. Une tâche n'est cochée que si tous ses critères
d'acceptation passent. Après chaque tâche : `make lint`, `make test`, mise à jour de
`docs/PROGRESS.md`, commit `T<nn>: …`.

Environnement : service VS Code d'Onyxia, **sans Docker** (voir `CLAUDE.md`). PostgreSQL = cluster
CloudNativePG dans le namespace.

Objectif de la nuit : jalons M0 à M8 au minimum, soit une plateforme qui tourne dans le pod
(`make dev`) avec le runtime fake, un kanban par projet, la mémoire partagée, la vue jeu et la synchro
GitHub testée avec des fakes. M9 (OpenShell réel) et M10 (déploiement) viennent ensuite.

---

## M0 — Socle du dépôt

- [x] **T01 — Squelette, outillage et base de dev**
  Crée l'arborescence de `CLAUDE.md`, `backend/pyproject.toml` (uv, Python 3.12, dépendances de la stack,
  ruff, mypy, pytest, pytest-asyncio, respx), `.env.example`, `.gitignore`, `Makefile`
  (cibles `setup`, `db-up`, `db-env`, `dev`, `lint`, `test`, `test-front`, `api-client`, `helm-check`).
  `deploy/dev/postgres-values.yaml` pour le chart `cnpg/cluster` (repo `https://cloudnative-pg.github.io/charts`) :
  release `agents-pg`, 1 instance, PostgreSQL 16, 2 Gi, base `agents`, propriétaire `agents`.
  `make db-up` : `helm repo add` + `helm upgrade --install agents-pg cnpg/cluster -f deploy/dev/postgres-values.yaml`
  puis attente (`kubectl wait --for=condition=Ready cluster/agents-pg-cluster --timeout=300s`, nom à vérifier dans
  la sortie du chart). `make db-env` : lit le Secret `<cluster>-app` et affiche
  `export DATABASE_URL=postgresql+asyncpg://…` et `export TEST_DATABASE_URL=…` (même base). Les cibles `test` et `dev`
  calculent elles-mêmes ces variables depuis le Secret si elles ne sont pas définies : chaque session de Claude Code
  repart d'un shell neuf. App FastAPI minimale avec `/healthz`.
  Si l'opérateur CNPG n'est pas installé sur le cluster (CRD `clusters.postgresql.cnpg.io` absente), note-le dans
  `docs/BLOCKERS.md` et continue en utilisant `DATABASE_URL`/`TEST_DATABASE_URL` s'ils sont définis.
  *Acceptation* : `make setup && make lint && make test` passent ; un test appelle `/healthz` → 200 ;
  `make db-up` a créé le cluster (ou le blocage est documenté).

- [x] **T02 — Configuration et logs**
  `app/config.py` (pydantic-settings, toutes les variables de SPEC §9), refus de démarrer si
  `ENV=prod` et `AUTH_MODE=dev`. Logs JSON.
  *Acceptation* : tests de config (valeurs par défaut, garde-fou prod).

- [x] **T03 — CI**
  `.github/workflows/ci.yml` : job backend (service conteneur `postgres:16`, `TEST_DATABASE_URL` pointant dessus,
  `make lint`, `make test`) et job front (`npm ci`, lint, test, build) — le job front sera vert une fois `frontend/` créé.
  *Acceptation* : YAML valide (`python -c "import yaml…"`), commandes identiques au Makefile.

## M1 — Base de données et domaine

- [x] **T04 — Modèles, migrations et fixture de test** (SPEC §2)
  Modèles SQLAlchemy de toutes les tables (dont `memory_entries` avec la colonne `tsvector` générée et son index GIN,
  et `memory_tokens`), migration Alembic initiale, migration de seed du profil global `worker`.
  Fixture de session pytest : crée un schéma `test_<uuid court>` dans `TEST_DATABASE_URL`, y applique les migrations
  (`search_path` réglé sur ce schéma), le supprime en fin de session. Aucun test ne s'exécute sans `TEST_DATABASE_URL`
  (message d'erreur clair qui renvoie à `make db-env`).
  *Acceptation* : test qui applique les migrations sur un schéma vide puis vérifie le profil `worker` ;
  `/readyz` → 200 quand la base est à jour ; aucun schéma `test_` ne reste après `make test`.

- [x] **T05 — Machine à états** (SPEC §4)
  `domain/tasks.py` : `transition(session, task, to, actor, feedback=None)` avec la table des transitions,
  écriture des `task_events`, des lignes d'outbox (contenu détaillé en T16, ici un hook), effets sur `runs`.
  *Acceptation* : un test paramétré par transition autorisée et un test qu'une transition interdite lève
  `InvalidTransition` ; vérification des événements écrits.

- [x] **T06 — Résolution de profil et nommage**
  Résolution du profil par rôle (projet puis global), génération `branch_name` et `sandbox_name` (SPEC §2.5–2.6),
  numérotation par projet sans doublon en concurrence.
  *Acceptation* : tests unitaires, dont création concurrente de 20 tâches → numéros 1..20 sans trou ni doublon.

## M2 — Authentification et visibilité

- [x] **T07 — Validation JWT** (SPEC §3.1)
  Dépendance `current_user`, JWKS avec cache et rechargement sur `kid` inconnu, claims imbriqués (`realm_access.roles`).
  *Acceptation* : tests avec une paire de clés RSA générée en test et un JWKS servi par `respx` :
  jeton valide, expiré, mauvais `aud`, mauvais `iss`, `kid` inconnu puis rotation, groupes avec et sans `/`.

- [x] **T08 — Mode dev et visibilité** (SPEC §3.2–3.3)
  *Acceptation* : tests de la matrice membre / non-membre / platform admin.

## M3 — API

- [x] **T09 — `/api/me`, équipes, projets** (SPEC §5.1–5.2)
  Le provisioning est appelé via un port injecté (fake qui passe le projet en `ready` immédiatement ; vrai service en T18).
  *Acceptation* : tests de chaque endpoint, dont 404 pour une autre équipe et 403 pour la création par un non-admin.

- [x] **T10 — Tâches** (SPEC §5.3)
  *Acceptation* : tests de chaque endpoint, transition interdite → 409 `invalid_transition`,
  relance depuis `review` sans `feedback` → 422, 404 inter-équipes.

- [x] **T11 — Agents** (SPEC §5.4)
  *Acceptation* : tests du calcul de `activity` et du filtre par projet et par visibilité.

- [x] **T12 — Export OpenAPI et seed de démo**
  `backend/scripts/export_openapi.py` ; `backend/scripts/seed_demo.py` : équipe `equipe-demo`, deux projets
  (`portail`, `api-stats`) avec chacun deux dépôts factices, une dizaine de tâches dans des états variés,
  et quelques entrées de mémoire (approuvées et proposées). `make dev` lance le seed s'il n'a jamais tourné.
  *Acceptation* : export JSON valide contenant `/api/projects/{project_id}/tasks` ; seed idempotent.

## M4 — Exécution

- [x] **T13 — Port `SandboxRuntime` et `FakeRuntime`** (SPEC §6.1)
  *Acceptation* : tests du fake (cycle de vie, issue forcée, suppression idempotente, simulation de PR via le hook).

- [x] **T14 — Prompt et policies** (SPEC §6.3, §6.5)
  `app/prompts/task.md.j2` (avec le bloc `<project-memory>` vide si aucune entrée), `policies/worker.yaml.j2`.
  *Acceptation* : tests de rendu (avec et sans issue, avec retours, avec et sans MCPoral) ; YAML de policy valide
  qui contient `/<org>/<repo>.git/git-receive-pack`, aucun autre dépôt, l'hôte mémoire, et pas de bloc MCPoral
  quand `mcp_host` est vide.

- [x] **T15 — Scheduler et réconciliateur** (SPEC §6.2)
  *Acceptation* : tests avec `FakeRuntime` : respect de `max_concurrent_runs` (5 tâches, limite 2 → 2 exécutions) ;
  échec de `create` → `needs_decision` ; timeout ; `succeeded` sans PR → `needs_decision` ; suppression après `done` ;
  deux appels concurrents de `schedule_once()` ne démarrent pas deux fois la même tâche.

## M5 — GitHub

- [x] **T16 — Outbox et client GitHub** (SPEC §7.2–7.3)
  *Acceptation* : tests `respx` (JWT d'application signé, cache et renouvellement du jeton d'installation) ;
  tests du worker (succès, retry, échec définitif).

- [ ] **T17 — Webhooks** (SPEC §7.1)
  *Acceptation* : un test par ligne du tableau de SPEC §7.1 ; signature invalide → 401 ; livraison rejouée → ignorée ;
  label posé sans droit d'écriture → pas de tâche ; scénario complet issue → tâche → exécution (fake) → PR → `review`
  → fusion → `done`, avec labels sortants vérifiés.

## M6 — Provisioning et image d'agent

- [ ] **T18 — Provisioning des projets** (SPEC §6.4)
  Ports `OpenShellAdmin`, `LiteLLMAdmin`, `MCPoralAdmin` (optionnel), `MemoryTokens`, avec fakes ; implémentation HTTP
  de `LiteLLMAdmin` (`/key/generate`, `/key/info`) ; service idempotent ; branchement sur `POST /api/projects`.
  *Acceptation* : tests avec fakes (idempotence, passage en `error`, projet `ready` sans MCPoral configuré,
  ni la clé LiteLLM ni le jeton mémoire n'apparaissent en base ou dans les logs — seule l'empreinte du jeton est en base) ;
  tests `respx` de l'adaptateur LiteLLM.

- [ ] **T19 — Image d'agent**
  `agent-image/Dockerfile` (base Node + git + gh + Claude Code CLI ; utilisateur non root) et `agent-image/run.sh` :
  configure git, clone `REPO_FULL_NAME`, crée `BRANCH_NAME`, déclare le serveur MCP de mémoire
  (`claude mcp add --transport http memory "$MEMORY_MCP_URL" --header "Authorization: Bearer $MEMORY_TOKEN"`,
  où `MEMORY_TOKEN` est le placeholder injecté par OpenShell), et MCPoral seulement si `MCP_URL` est défini ;
  lance l'agent en mode non interactif avec `TASK_PROMPT` et `LLM_BASE_URL` ; sort avec le code de l'agent.
  Pas de secret dans l'image. Docker n'est pas disponible : l'image sera construite par la CI (T31).
  *Acceptation* : `bash -n agent-image/run.sh` (et `shellcheck` s'il est installable sans Docker) ;
  le Dockerfile est relu par le sous-agent `reviewer`.

## M7 — Mémoire partagée

- [ ] **T20 — Store et garde-fous** (SPEC §2.10–2.11, §10.5)
  Port `MemoryStore` et implémentation PostgreSQL : création, lecture, recherche plein texte
  (`websearch_to_tsquery('simple', …)`, `ts_rank`, tri de SPEC §10.2), expiration, portées projet et équipe ;
  module de garde-fous (secrets, tailles, débit par exécution).
  *Acceptation* : tests de recherche (pertinence, `approved` avant `proposed`, expirées exclues, équipe visible,
  autre équipe invisible) ; un test par motif de secret refusé et des faux positifs évités (texte normal, URL) ;
  test de la limite de débit.

- [ ] **T21 — Service MCP de mémoire** (SPEC §10.2, §10.6)
  `app/memory_main.py` : application séparée, serveur MCP Streamable HTTP sur `/mcp` (SDK Python `mcp`),
  authentification par jeton de projet, outils `memory_search`, `memory_read`, `memory_write`, `memory_overview`.
  *Acceptation* : tests avec un client MCP en mémoire (ou appels HTTP JSON-RPC) : jeton inconnu → 401 ;
  écriture → `proposed` avec provenance ; `task_id` d'un autre projet ou sans exécution active → erreur ;
  lecture d'une entrée d'une autre équipe → introuvable ; l'app n'expose aucune route `/api`.

- [ ] **T22 — Mémoire dans le cycle de vie** (SPEC §5.7, §10.3, §10.4)
  Injection des entrées approuvées dans le prompt au démarrage d'une exécution ; épisode écrit à la fusion d'une PR ;
  endpoints humains de SPEC §5.7.
  *Acceptation* : test du prompt (seulement des `approved`, bloc délimité, limite respectée) ; scénario
  PR fusionnée → épisode `approved` ; tests des endpoints (approuver, archiver, promouvoir, 404 inter-équipes,
  promotion refusée depuis `proposed`).

## M8 — Front

- [ ] **T23 — Fork du starter**
  Copie de `vite-insee-starter` dans `frontend/` (sans son historique Git), suppression de la démo « todos »,
  configuration de l'API (`VITE_API_URL`) et du mutator Orval avec le jeton oidc-spa ; mode dev sans OIDC
  (`VITE_AUTH_MODE=dev` qui envoie `X-Dev-User`/`X-Dev-Groups`). `make api-client` fonctionne.
  *Acceptation* : `npm run lint`, `npm run build` et `vitest run` passent ; le client généré contient les opérations des tâches.

- [ ] **T24 — Liste des projets et navigation** (SPEC §8.1)
  *Acceptation* : tests de composants (vitest + Testing Library) avec réponses d'API mockées.

- [ ] **T25 — Kanban** (SPEC §8.2)
  *Acceptation* : tests de `boardRules.ts` (colonnes, cibles autorisées), du formulaire de création et de la boîte
  de relance (retour obligatoire depuis `review`).

- [ ] **T26 — Vue jeu** (SPEC §8.3)
  Scène PixiJS dans un composant isolé (`CaveScene`), logique dans `caveModel.ts`.
  *Acceptation* : tests de `caveModel.ts` ; `?demo=1` affiche des agents sans backend ; build OK.

- [ ] **T27 — Écran Mémoire** (SPEC §8.4)
  *Acceptation* : tests de composants (liste, filtres, approuver, archiver, promouvoir, badge des propositions).

- [ ] **T28 — Démo de bout en bout dans le pod**
  `make dev` lance backend (`AUTH_MODE=dev`, `RUNTIME=fake`, `FAKE_SIMULATE_PR=true`), service de mémoire et front
  (Vite sur `0.0.0.0`). Test d'intégration backend : tâche créée via l'API → `todo → running → review → done`
  avec le fake, puis épisode en mémoire. Section « Démarrer sur Onyxia » dans `README.md`
  (`make db-up`, `eval "$(make -s db-env)"`, `make dev`, accès par port personnalisé ou `kubectl port-forward`).
  *Acceptation* : le test d'intégration passe ; README à jour.

## M9 — OpenShell réel

- [ ] **T29 — `OpenShellRuntime` et `OpenShellAdmin`** (SPEC §6.1, §6.4)
  Lis la documentation OpenShell (SDK Python, CLI, policies, providers, workspaces). Implémente via le SDK si son API
  couvre le besoin, sinon via la CLI. Documente la correspondance exacte dans `docs/DECISIONS.md`.
  *Acceptation* : tests unitaires avec SDK ou sous-processus mockés ; import paresseux (aucune dépendance quand
  `RUNTIME=fake`) ; `docs/OPENSHELL_INTEGRATION.md` liste ce qui reste à valider sur un vrai cluster.

## M10 — Déploiement

- [ ] **T30 — Dockerfiles**
  `backend/Dockerfile` (multi-stage, non root ; commande par défaut orchestrateur, surchargée pour la mémoire),
  front servi par l'image nginx du starter.
  *Acceptation* : relecture par le sous-agent `reviewer` (pas de build local possible).

- [ ] **T31 — Construction des images en CI**
  `.github/workflows/images.yml` : construit et pousse sur `ghcr.io/<owner>/agents-platform-{backend,frontend,agent}`
  à chaque push sur `main` et sur tag, avec `docker/build-push-action`.
  *Acceptation* : YAML valide ; noms d'images cohérents avec le chart.

- [ ] **T32 — Chart Helm** (`deploy/helm/agents-platform`)
  Deployments orchestrateur (1 réplica, migrations en initContainer), service de mémoire (`agents-memory`) et front ;
  Services, Ingress optionnel, Secret référencé (pas créé), ConfigMap des variables non secrètes, NetworkPolicies
  (SPEC §10.6 pour la mémoire ; orchestrateur joignable depuis l'ingress uniquement), ServiceAccounts sans droits Kubernetes ;
  `database.existingSecret` pour lire l'URI depuis le Secret CNPG.
  *Acceptation* : `make helm-check` passe ; valeurs documentées dans `values.yaml`.

- [ ] **T33 — Déploiement de dev sur Onyxia**
  `deploy/dev/values.yaml` (runtime fake, `AUTH_MODE=dev`, images de la CI, base `agents-pg`), `make dev-deploy`.
  *Acceptation* : `helm template` avec ces valeurs passe ; si les images existent déjà sur le registre, déploiement réel
  et `/healthz` joignable par `kubectl port-forward` ; sinon, noter dans PROGRESS que le déploiement attend la CI.

---

## Après V1 (ne pas coder)

SSE, agents qui créent des tâches, synchro GitHub Projects, SPIFFE et token exchange, MCPoral réel,
OpenViking comme moteur de mémoire, recherche sémantique, déclencheurs Slack/Jira, warm pools.
