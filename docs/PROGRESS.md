# Journal de progression

## 2026-12-10 — T01 Squelette, outillage et base de dev

- Fait : arborescence `backend/app/*`, `backend/pyproject.toml` (uv, Python 3.12, ruff, mypy strict, pytest-asyncio, respx),
  `Makefile` (setup, db-up, db-env, dev, lint, test, test-front, api-client, helm-check, dev-deploy), `.env.example`,
  `.gitignore`, `scripts/db-env.sh`, `scripts/dev.sh`, app FastAPI minimale avec `/healthz` (+ test), stub du service mémoire.
- Base : opérateur CNPG présent dans le namespace ; `make db-up` a créé le cluster `agents-pg-cluster` (Secret `agents-pg-cluster-app`).
  `make test` et `make dev` calculent `DATABASE_URL`/`TEST_DATABASE_URL` depuis le Secret si elles sont absentes.
- Outils : Python système = 3.14 ; Python 3.12 installé par `uv python install 3.12` (géré par uv). Node 22, helm 4, kubectl présents.
- Reste : rien pour T01. Les cibles `api-client`, `helm-check`, `dev-deploy` attendent les fichiers des tâches T12, T32, T33.

## 2026-12-10 — T02 Configuration et logs

- Fait : `app/config.py` (pydantic-settings, toutes les variables de SPEC §9, `CORS_ORIGINS` séparées par virgules),
  refus de démarrer si `ENV=prod` et `AUTH_MODE=dev` (validation au chargement des Settings, appelée par `create_app`).
  `app/logs.py` : formatter JSON, `log_context(task_id=…, project_id=…)` via contextvars, handler idempotent.
- Décision : les URL de base et tous les secrets sont des `SecretStr` (jamais dans `repr`/logs) — testé.
- Reste : rien.

## 2026-12-10 — T03 CI

- Fait : `.github/workflows/ci.yml` (job backend avec service `postgres:16`, `uv sync --frozen`, lint, `make test` ;
  job front npm ci/lint/vitest/build, conditionné à l'existence de `frontend/`). Test de cohérence CI ↔ Makefile.
- Reste : le job front deviendra actif à T23 (prévoir `package-lock.json`).

## 2026-12-10 — T04 Modèles, migrations et fixture de test

- Fait : modèles SQLAlchemy de toutes les tables de SPEC §2 (`app/db/models.py`), Alembic (`backend/alembic.ini`,
  `app/db/migrations`, révisions `0001` schéma initial et `0002` seed du profil global `worker`), `app/db/migrate.py`
  (upgrade programmatique, vérification « à jour »), `/readyz` (200 si migrations à jour, 503 sinon).
- Tests : fixture de session qui crée `test_<uuid court>`, applique les migrations (search_path), le supprime en fin de session ;
  chaque test dans une transaction annulée. Test upgrade/downgrade sur un schéma vide, colonne tsvector, `/readyz`.
  `alembic check` : aucune dérive modèles ↔ migrations. Aucun schéma `test_` restant après `make test` (vérifié avec psql).
- Reste : lifespan pour fermer l'engine (avec les boucles du scheduler, T15) ; format des tags vérifié par les garde-fous (T20).

## 2026-12-10 — T05 Machine à états

- Fait : `app/domain/tasks.py` (`transition()`, table `TRANSITIONS` avec acteurs, `InvalidTransition` code `invalid_transition`,
  `FeedbackRequired`, `allowed_targets`), hook d'outbox `app/github/outbox.py`, marquage des exécutions pour suppression.
- Tests : une transition autorisée par cas (paramétré), toutes les transitions interdites (produit état × état × acteur),
  événements, outbox, feedback, exécutions. Fabriques de test dans `tests/factories.py`.
- Décision : ajout de `needs_decision → review` (github), exigé par SPEC §7.1 (voir DECISIONS).

## 2026-12-10 — T06 Résolution de profil et nommage

- Fait : `app/domain/profiles.py` (profil du projet, sinon global, sinon `ProfileNotFound`), `app/domain/naming.py`
  (`agent/task-<id court>`, `t-<id court>-<attempt>` DNS ≤ 50), `app/domain/task_creation.py` (`create_task` : numéro sans trou
  sous verrou du projet, dépôt du projet obligatoire, position, événement `created`).
- Tests : unitaires + 20 créations concurrentes dans 20 transactions → numéros 1..20 (le test échoue bien sans le verrou).

## 2026-12-10 — T07 Validation JWT

- Fait : `app/auth/` (`CurrentUser`, `JwksCache` avec découverte, cache 10 min, rechargement sur `kid` inconnu, `validate_token`,
  claims imbriqués configurables, dépendance `current_user` → 401 + `WWW-Authenticate: Bearer`). JWKS créé par `create_app` en mode oidc.
- Tests (`respx`, clés RSA générées) : valide, expiré (+ tolérance 30 s), mauvais `aud`/`iss`, signature forgée, `alg=none`,
  `kid` inconnu, rotation, panne de l'IdP, groupes avec/sans `/`.
- Reste : fermer le client httpx du JWKS dans un lifespan (avec T15) ; le mode dev se branche en T08.

## 2026-12-10 — T08 Mode dev et visibilité

- Fait : `app/domain/visibility.py` (règle unique : membre du groupe ou platform admin ; requêtes de listes filtrées ; chargeurs
  qui lèvent `NotFound`), mode dev dans `current_user`, `app/api/deps.py` (session, `VisibleProject`, `VisibleTask`),
  `app/api/errors.py` (format d'erreur SPEC §5 pour toute l'API).
- Tests : matrice membre / membre avec `/` / non-membre / sans groupe / admin, au niveau domaine et HTTP ; format des erreurs.
  Fixtures `app`, `app_client` (session de test partagée), `make_user` (en-têtes du mode dev).

## 2026-12-10 — T09 /api/me, équipes, projets

- Fait : routers `app/api/me.py` (`/api/me`, `/api/teams`) et `app/api/projects.py` (liste avec compteurs par état, création
  admin + provisioning via port, détail, PATCH admin, ajout de dépôt) ; logique dans `app/domain/projects.py` ; port
  `ProjectProvisioner` + `FakeProvisioner` ; OpenAPI sur `/api/openapi.json`.
- Tests : chaque endpoint, 404 pour une autre équipe, 403 pour un non-admin, 409 (doublons), 422 (validation).

## 2026-12-10 — T10 Tâches

- Fait : router `app/api/tasks.py` (liste triée état/position avec `status` et `q`, création, détail avec exécutions et liens,
  PATCH, transition humaine via `domain.tasks.transition()`, historique du plus récent au plus ancien) ; schémas
  `app/api/task_schemas.py` ; requêtes et vues `app/domain/task_views.py`.
- Tests : chaque endpoint, 409 `invalid_transition`, 422 relance depuis `review` sans feedback, 404 inter-équipes sur les
  6 endpoints, recherche avec caractères spéciaux.
- Décisions : `task_not_editable`, `allowed_transitions` (voir DECISIONS). Commit limité aux fichiers de T10 : le travail
  en cours de T11/T12 et `scripts/overnight.sh` (modifié par l'utilisateur) n'y sont pas inclus.

## 2026-12-10 — T11 Agents

- Fait : `app/domain/agents.py` (`activity_for` + `list_agents`, filtrés par la règle de visibilité), router `GET /api/agents`
  (`project_id` invisible → 404).
- Tests : table de calcul de `activity` (14 cas), filtre par projet, visibilité membre / autre équipe / admin, tâche relancée
  (l'ancienne exécution en échec n'apparaît pas), sandbox marquée pour suppression ignorée.

## 2026-12-10 — T12 Export OpenAPI et seed de démo

- Fait : `backend/scripts/export_openapi.py` (sans base ni réseau, utilisé par `make api-client`), `app/demo_seed.py` +
  `backend/scripts/seed_demo.py` (équipe `equipe-demo`, projets `portail` et `api-stats`, 2 dépôts chacun, 10 tâches dans
  les 6 états via `transition()`, 5 entrées de mémoire approuvées/proposées) ; `scripts/dev.sh` applique les migrations
  puis le seed (sans effet si `equipe-demo` existe déjà).
- Tests : export JSON contenant `/api/projects/{project_id}/tasks`, seed idempotent, données visibles par l'utilisateur dev.
- Reste : le seed insère la mémoire sans les garde-fous §10.5 (à brancher en T20) ; les exécutions de démo `running` sont
  inconnues du `FakeRuntime` : à enregistrer dans le fake en T13/T15, sinon le réconciliateur les passera en `lost`.
- **Aucun commit** cette session : identité git absente (voir `docs/BLOCKERS.md`). T10 est indexée, T11/T12 non.

## 2026-12-10 — T13 Port `SandboxRuntime` et `FakeRuntime`

- Fait : `app/runtime/ports.py` (`SandboxSpec`, `SandboxState`, `SandboxRuntime`, `SandboxRuntimeError`, `TERMINAL_STATES`),
  `app/runtime/fake.py` (cycle `creating → running → succeeded|failed`, `FAKE_OUTCOME=random`, simulation de PR par hook,
  aides de test `set_state`/`finish`/`register`/`fail_next_create`, `aclose`).
- Tests : cycle de vie, issue forcée et aléatoire, suppression idempotente, filtre `list`, hook `opened` puis `merged`
  (y compris après suppression), échec du hook sans effet sur l'exécution.
- Reste : branchement du runtime dans l'app et enregistrement des exécutions de démo (`register`) en T15 ; hook PR → traitement
  des webhooks en T17. Le blocage « identité git » est levé (T10–T12 commités).

## 2026-12-10 — T14 Prompt et policies

- Fait : `app/prompts/task.md.j2` + `app/prompts/render.py` (`TaskPromptContext`, `render_task_prompt`, bloc
  `<project-memory>` toujours présent, entrées `approved` seulement) ; `policies/worker.yaml.j2` +
  `app/runtime/policy.py` (`PolicyContext` validé, `render_policy` qui vérifie le YAML produit).
- Tests : prompt avec/sans issue, avec retours, avec/sans MCPoral, mémoire vide ou non, délimiteurs non contournables ;
  policy YAML valide, règles git limitées à `/<org>/<repo>.git/`, hôte mémoire, pas de bloc MCPoral sans `mcp_host`,
  entrées dangereuses rejetées, template hors dossier refusé.
- Reste : construire les contextes depuis la base et les réglages dans le scheduler (T15). Décisions : voir DECISIONS (T14).

## 2026-12-10 — T15 Scheduler et réconciliateur

- Fait : `app/scheduler/service.py` (`Scheduler.schedule_once`, `reconcile_once`, `tick`), `app/scheduler/loop.py` (boucle
  sous `pg_try_advisory_lock`, `adopt_active_runs` pour le fake), `app/runtime/factory.py`, lifespan dans `app/main.py`,
  `FakeRuntime.adopt`.
- Tests (`tests/test_scheduler.py`, schéma dédié car données commitées) : limite 2 sur 5 tâches, spec complète, MCPoral,
  projets non prêts, échec de `create` et profil absent → `needs_decision`, timeout, `succeeded` sans PR, `lost`,
  suppression après `review`/`done`/annulation, 4 `schedule_once()` concurrents, relance (tentative 2 + retours),
  erreurs runtime sans plantage, verrou consultatif, lifespan.
- Reste : hook PR du fake → webhooks (T17) ; mémoire dans le prompt (T22) ; `OpenShellRuntime` (T29).

## 2026-12-10 — T16 Outbox et client GitHub

- Fait : port `app/github/ports.py` (`GitHubClient`, `GitHubError.retryable`, validation repo/login), fake en mémoire
  (`app/github/fake.py`), client httpx `app/github/app_client.py` (JWT RS256, installation par dépôt, cache du jeton),
  `app/github/factory.py`, worker `app/github/worker.py` (backoff, échec définitif, ordre par tâche via `seq`,
  migration 0003) lancé dans le lifespan ; `app.state.github` prêt pour les webhooks.
- Tests : `test_github_client.py` (respx : JWT signé, cache et renouvellement, 401, classement des erreurs, chemins
  refusés), `test_outbox_worker.py` (succès, retry, échec définitif, erreur non retentable, ordre, concurrence, boucle).
- Reste : webhooks entrants et scénario complet (T17). Décisions : voir DECISIONS (T16).

## 2026-12-20 — T17 Webhooks

- Fait : `app/github/webhooks.py` (`verify_signature`, `WebhookProcessor` : tableau de SPEC §7.1, dédoublonnage des
  livraisons, repli sur le nom pour les dépôts d'id 0), `POST /api/webhooks/github` (`app/api/webhooks.py`), PR simulées du
  `FakeRuntime` injectées dans le même traitement (`_fake_pr_hook` dans `app/main.py`).
- Tests : `test_webhooks.py` (signature, rejeu, dépôt inconnu, chaque ligne du tableau, droits insuffisants, délai de
  vérification des droits), `test_github_scenario.py` (issue → tâche → exécution → PR → `review` → fusion → `done`, labels
  sortants vérifiés ; label sans droit d'écriture → aucune tâche).
- Environnement : session cloud sans CNPG ; tests lancés sur un PostgreSQL 16 local (`DATABASE_URL`/`TEST_DATABASE_URL`
  exportées). Reste : épisode de mémoire sur fusion (T22).

## 2026-12-20 — T18 Provisioning des projets

- Fait : ports `OpenShellAdmin`, `LiteLLMAdmin`, `MCPoralAdmin` et `ProviderSpec` (`app/provisioning/ports.py`), fakes
  (`fakes.py`), adaptateur HTTP LiteLLM (`litellm.py`), `ProvisioningService` et `BackgroundProvisioner` (`service.py`),
  `build_provisioner` (`factory.py`) branché dans `create_app`/lifespan ; `GitHubClient.get_installation_id`.
- Tests : `test_provisioning.py` (providers et jetons, idempotence, ajout de dépôt, `error` puis reprise, annulation du
  travail partiel, MCPoral absent/présent/en échec, aucun secret en base ni dans les logs, création par l'API en
  arrière-plan, reprise des projets `pending`) ; `test_litellm_admin.py` (respx).
- Reste : client d'admin OpenShell réel (T29).

## 2026-12-20 — T19 Image d'agent

- Fait : `agent-image/Dockerfile` (non root, aucun secret, CLI épinglé) et `agent-image/run.sh` (validation des entrées,
  identité git, clone, branche nouvelle ou reprise, serveurs MCP `project-memory` et `tools` si `MCP_URL`, agent en mode
  non interactif vers LiteLLM, code de sortie propagé). Binaire natif du CLI ajouté aux binaires autorisés de la policy.
- Tests : `bash -n` + shellcheck (installé par `pip install shellcheck-py`), `tests/test_agent_image.py` (stubs).
  Dockerfile relu par le sous-agent reviewer ; l'image sera construite par la CI (T31).
- Reste (T29) : noms des variables de credentials et substitution du placeholder GitHub par le proxy OpenShell.

## 2026-12-20 — T20 Store et garde-fous de la mémoire

- Fait : `app/memory/guards.py` (secrets, tailles, tags, débit), `app/memory/store.py` (port `MemoryStore`,
  `PgMemoryStore` : création avec garde-fous, lecture, recherche plein texte classée, filtres, expiration, portées).
- Tests : `test_memory_guards.py` (un cas par motif, faux positifs évités), `test_memory_store.py` (pertinence,
  `approved` avant `proposed`, expirées/archivées exclues, équipe visible, autre équipe et projet frère invisibles,
  requêtes hostiles, comptage du débit).
- Reste : service MCP (T21), prompt, épisodes et endpoints humains (T22).

## 2026-12-20 — T21 Service MCP de mémoire

- Fait : `app/memory/service.py` (`resolve_token`, `MemoryService` : search, read, write, overview), `app/memory_main.py`
  (FastAPI + serveur MCP `project-memory` monté sur `/mcp`, middleware d'authentification, `/healthz` seul autre chemin).
- Tests : `test_memory_service.py` en JSON-RPC HTTP (401 sans jeton ou jeton inconnu, liste des outils, écriture
  `proposed` avec provenance, tâche d'un autre projet / sans exécution active / inconnue refusée, garde-fous et débit,
  lecture d'une entrée d'une autre équipe introuvable, entrée d'équipe lisible depuis un projet frère, aucune route `/api`).
- Reste : T22 (prompt, épisodes, endpoints humains).

## 2026-12-20 — T22 Mémoire dans le cycle de vie

- Fait : injection des entrées approuvées dans le prompt (`Scheduler._prompt_memory`), épisode à la fusion
  (`app/memory/episodes.py`, appelé par le webhook `pull_request.closed`), endpoints §5.7 (`app/api/memory.py`,
  `app/memory/admin.py`, `get_visible_memory_entry`).
- Tests : `test_memory_lifecycle.py` (prompt : seulement `approved`, pertinentes, limite ; épisode ; corps ressemblant à un
  secret ; échec sans effet sur la fusion), `test_memory_api.py` (liste, création, approbation, archivage, promotion
  refusée depuis `proposed`, 404 inter-équipes), épisode vérifié dans `test_webhooks.py` et le scénario GitHub.
- Jalon M7 terminé. Reste : front (M8), OpenShell réel (T29), déploiement (M10).

## 2026-12-20 — T23 Fork du starter

- Fait : `frontend/` copié de `vite-insee-starter` (sans historique), démo « todos », chat et page MUI retirées ; mutator
  Orval (`src/api/axiosInstance.ts`, en-têtes calculés par `authHeaders.ts`), mode `VITE_AUTH_MODE=dev` (`X-Dev-*`),
  proxy Vite `/api`, client généré `src/api/client.gen.ts` versionné avec `openapi.json`.
- Tests : `authHeaders.test.ts`, `authMode.test.ts`, présence des opérations des tâches dans le client généré.
  `make lint` inclut `npm run format:check` ; la CI front construit aussi l'application (Node 22).
- Outillage : npm 10 plante à la résolution initiale des peer deps (`edgesOut`), le lockfile a été créé avec `npx npm@11 install` ;
  `npm ci` fonctionne ensuite avec npm 10. Reste : T24 à T28.

## 2026-12-20 — T24 Liste des projets et navigation

- Fait : routes §8.1 (`/`, `/cave`, `/projects/$projectId/{board,cave,memory}`, protégées par `enforceLogin`), cartes
  projet (compteurs par colonne, provisionnement, dépôts, liens), en-tête du projet avec onglets, sélecteur de projet
  et nom de l'utilisateur (`/api/me`) dans l'en-tête ; écrans board, cave et mémoire en attente de T25–T27.
- Tests : `ProjectList`, `ProjectLayout` (404, 422, erreur serveur), `ProjectSelect`, politique de retry ; réponses
  d'API simulées par `src/test/apiMock.ts` (aucun appel réseau), routeur mémoire dans `src/test/render.tsx`.

## 2026-12-20 — T25 Kanban

- Fait : `components/board/` : colonnes §8.2 et panneau « Annulées » repliable, cartes (numéro, rôle, dépôt, issue, PR,
  tentatives, activité de l'agent), glisser-déposer dnd-kit (souris sur la carte, clavier par une poignée), colonnes
  interdites grisées, relance avec retour, annulation confirmée, formulaire « Nouvelle tâche », panneau de détail
  (`?task=`) avec description markdown, exécutions, historique ; rafraîchissement 3 s des tâches et des agents.
- Tests : `boardRules.test.ts` (colonnes, cibles autorisées, `planDrop`), formulaire de création, boîte de relance,
  tableau, panneau de détail (markdown sûr, actions), résumé des événements. Vérifié aussi dans un navigateur.
- Reste : le câblage `onDragEnd` n'a pas de test de composant (jsdom ne calcule pas de géométrie) ; `planDrop` est testé.

## 2026-12-20 — T26 Vue jeu

- Fait : `components/cave/` : `caveModel.ts` (arrivées et départs interpolés, emplacements stables, animations par
  activité, étincelles, équipe de démo), `CaveScene.tsx` (PixiJS v8 chargé à la demande, mineurs ronds originaux à
  lampe frontale, bulle au survol, clic vers le détail de la tâche), `CaveView.tsx` (rafraîchissement 3 s, liste
  textuelle des agents), routes `/cave` et `/projects/$projectId/cave`, `?demo=1` sans backend.
- Tests : `caveModel.test.ts`, `CaveView.test.tsx` (scène simulée : filtre par projet, clic, liste, démo sans appel).
  Vérifié dans un navigateur : démo sans backend, et caverne réelle (tâche créée → mineur → clic → détail).

## 2026-12-20 — T27 Écran Mémoire

- Fait : `components/memory/` : `MemoryScreen` (filtres statut, type et recherche différée de 300 ms ; propositions en
  tête), `EntryCard` (badges statut, type et équipe, contenu markdown sûr, tags, provenance avec lien vers la tâche
  d'origine, actions selon le statut et la portée), `EntryDialog` (création manuelle, modification, « modifier puis
  approuver », validation des limites de l'API), `ProposedBadge` (nombre de propositions sur l'onglet Mémoire, 30 s).
- `SafeMarkdown` extrait du panneau de tâche ; les paramètres de liste sont sérialisés en clés répétées
  (`status=proposed&status=approved`), comme FastAPI les attend.
- Tests : `memoryRules.test.ts`, `params.test.ts`, `MemoryScreen.test.tsx` (liste, filtres, approuver, archiver,
  promouvoir, erreurs, boîte de dialogue, badge). Vérifié dans un navigateur sur le backend de dev.

## 2026-12-20 — T28 Démo de bout en bout

- Fait : `tests/test_demo_scenario.py` : l'app tourne avec son vrai lifespan (runtime, GitHub simulé, boucles du
  scheduler et de l'outbox construits depuis les réglages de `make dev`, durées raccourcies) ; le test n'appelle que l'API.
  Tâche créée (auth dev) → `todo → running → review → done` avec le runtime simulé seul (PR ouverte puis fusionnée par le fake), transitions vérifiées dans l'historique, épisode
  approuvé lu par l'API mémoire, sandbox supprimée et caverne vide ensuite.
- `make dev` remplissait déjà le critère (T23) ; ajout de `DEV_ALLOWED_HOSTS` pour que Vite accepte le domaine du port
  personnalisé Onyxia (sinon 403). Section « Démarrer sur Onyxia » dans `README.md`.
- `scripts/dev.sh` : `exec npm run dev`, pour que l'arrêt de `make dev` stoppe bien Vite.
- Corrigé : le job front de la CI enchaînait lint et format en une étape, ce que `test_ci_workflow.py` refusait
  depuis T23 ; deux étapes séparées.

## 2026-12-21 — T29 `OpenShellRuntime` et `OpenShellAdmin`

- Fait : `app/runtime/openshell_client.py` (canal authentifié via le SDK, appels du stub gRPC dans un thread,
  traduction des erreurs, conversion policy YAML → `SandboxPolicy`), `app/runtime/openshell.py` (runtime),
  `app/provisioning/openshell.py` (workspaces, providers statiques et GitHub App), branchés dans les factories.
  `openshell` en extra optionnel du backend et dans le groupe dev (les tests utilisent ses vrais messages protobuf).
- Tests : `tests/test_openshell.py` (44 tests, stub gRPC simulé) ; un test vérifie qu'en mode fake ni `openshell` ni
  `grpc` ne sont importés.
- Profils de providers à importer dans `deploy/openshell/profiles/`, liste de ce qui reste à valider sur un vrai
  cluster dans `docs/OPENSHELL_INTEGRATION.md`.

## 2026-12-21 — T30 Dockerfiles

- Fait : `backend/Dockerfile` (multi-stage, non root, orchestrateur par défaut, mémoire et migrations par surcharge de la
  commande), `.dockerignore` racine ; front : Dockerfile du starter (seul `as` → `AS`).
- Relu par le sous-agent `reviewer` : rien de bloquant ; remarques appliquées (port 8001 exposé, `HOME=/tmp`, bytecode
  précompilé). `tests/test_images.py` : vérifications statiques (non root, étapes, fichiers copiés, pas de secret).
- Reste : build réel en CI (T31).

## 2026-12-21 — T31 Construction des images en CI

- Fait : `.github/workflows/images.yml` (push sur `main` et tags `v*`, `docker/build-push-action`), tests dans
  `tests/test_ci_workflow.py` (déclencheurs, matrice, contextes existants, noms d'images). actionlint : aucune erreur.
- Reste : premier passage réel sur GitHub (les images n'existent pas tant que les commits ne sont pas poussés).

## 2026-12-21 — T32 Chart Helm

- Fait : `deploy/helm/agents-platform` (Deployments orchestrateur, mémoire et front, Services, Ingress facultatif,
  ConfigMap, NetworkPolicies, ServiceAccounts sans droits, Secrets seulement référencés). `values.yaml` commenté.
- Backend : `DATABASE_URL` accepte l'URI du Secret CNPG telle quelle, `AGENT_IMAGE` remplace l'image de seed du profil
  `worker`. CI : helm installé, `make helm-check` lancé.
- Vérifié : `make helm-check` (lint + template), kubeconform strict sur le rendu (14 ressources valides),
  `tests/test_helm_chart.py` (rendu, sécurité, secrets, NetworkPolicies, noms d'images = CI).
- Outil : helm 3.22.2 compilé avec `go install` dans `~/.local/bin` (pas d'accès à `get.helm.sh`).

## 2026-12-21 — T33 Déploiement de dev sur Onyxia

- Fait : `deploy/dev/values.yaml`, `make dev-deploy` (`--wait`), option `orchestrator.demoSeed` du chart,
  `CORSMiddleware` (le front en port-forward appelle l'API sur un autre port), section « Déployer sur Onyxia » du README.
- Vérifié : `helm template` avec les valeurs de dev (dans `make helm-check`), kubeconform strict (10 ressources),
  `tests/test_helm_chart.py::test_dev_values_for_onyxia`.
- **Déploiement réel en attente de la CI** : les images `ghcr.io/hgsmn/agents-platform-*:main` n'existent pas encore
  (registre interrogé le 2026-12-21 : accès refusé, rien n'a été poussé) et cette session n'a ni `kubectl` ni accès au
  cluster. Après le `git push` et le passage de `images.yml` : `make dev-deploy`, puis `/healthz` par
  `kubectl port-forward svc/agents-platform 8000:80`.
- Relecture T32 : rien de bloquant ; remarques intégrées (voir DECISIONS).

## 2026-12-21 — Audit du back et du front

- Fait : relecture de `backend/app` et de `frontend/src`, chaque bug backend reproduit par un test avant correction
  (détail dans DECISIONS). Aussi : fermeture du client JWKS et du pool SQL à l'arrêt, groupe OIDC vide refusé.
- Front : un rafraîchissement raté ne remplace plus l'écran (saisie perdue), historique conservé, délai de 30 s sur les
  appels, filtres mémoire propres à chaque projet, bulle de la caverne à jour, en-têtes de sécurité nginx.
- Vérifié : tests, lint, types, build, nginx sur le build, parcours navigateur avec coupure de l'API.
- Reste : `ProvisioningService.provision()` garde la ligne du projet verrouillée pendant ses appels réseau : créer une
  tâche dans ce projet attend la fin du provisioning.
