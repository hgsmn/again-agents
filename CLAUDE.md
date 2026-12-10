# agents-platform — instructions pour Claude Code

Plateforme interne qui fait tourner des agents de code autonomes dans des sandboxes
NVIDIA OpenShell sur Kubernetes, pilotés par des kanbans (un par projet Git),
synchronisés avec les issues GitHub, dotés d'une mémoire partagée par projet,
et suivis via un front « jeu vidéo ».

Tu travailles **en autonomie, sans humain disponible** (session de nuit). Lis ce fichier
en entier, puis `docs/PLAN.md`. Ne pose jamais de question : applique les règles ci-dessous.

## Documents de référence (à lire avant de coder)

| Fichier | Contenu |
| --- | --- |
| `docs/ARCHITECTURE.md` | Vue d'ensemble, composants, sécurité (résumé du DAT) |
| `docs/SPEC.md` | Modèle de données, machine à états, API, scheduler, GitHub, mémoire, front |
| `docs/PLAN.md` | Tâches ordonnées avec critères d'acceptation — **ta feuille de route** |
| `docs/DECISIONS.md` | Choix déjà tranchés et valeurs par défaut pour les points ouverts |
| `docs/TESTING.md` | Stratégie de test et commandes |
| `docs/PROGRESS.md` | Journal que **tu** tiens à jour (crée-le s'il n'existe pas) |
| `docs/BLOCKERS.md` | Ce qui t'a bloqué (crée-le si besoin) |

## Environnement : Onyxia, sans Docker

Tu tournes dans un service VS Code d'**Onyxia**, c'est-à-dire un pod dans le namespace Kubernetes
de l'utilisateur. Conséquences :

- **Pas de Docker** : ni `docker`, ni docker compose, ni testcontainers, ni kind. N'essaie pas de les installer.
- **PostgreSQL** = cluster CloudNativePG dans le namespace, installé par `make db-up` (chart `cnpg/cluster`).
  L'URL de connexion est lue dans le Secret `<release>-app` créé par CNPG (`make db-env` l'affiche).
  Si `DATABASE_URL` et `TEST_DATABASE_URL` sont déjà définies dans l'environnement, utilise-les telles quelles.
- **`kubectl` et `helm`** agissent dans le namespace courant (`kubectl config view --minify` pour le connaître).
  Ne crée rien hors de ce namespace, ne touche à aucune ressource que tu n'as pas créée.
- **Images de conteneur** : construites par la CI GitHub Actions uniquement. En local, on se contente de vérifier les Dockerfiles par relecture.
- **Accès au front et à l'API** pendant le dev : processus lancés dans le pod (`make dev`), ou `kubectl port-forward`.

Si un outil manque (`uv`, Node 20+, `helm`), installe-le dans l'espace utilisateur
(`pip install --user uv`, binaire dans `~/.local/bin`) et note-le dans `docs/PROGRESS.md`.

## Boucle de travail

1. Ouvre `docs/PLAN.md`, prends la **première tâche non cochée** dont les dépendances sont cochées.
2. Relis les sections de `docs/SPEC.md` qu'elle cite.
3. Implémente, avec les tests demandés.
4. Lance `make lint` et `make test` (et `make test-front` si tu as touché `frontend/`). Tout doit passer.
5. Coche la tâche dans `docs/PLAN.md`, ajoute 2–4 lignes dans `docs/PROGRESS.md`
   (ce qui est fait, ce qui reste, décisions prises).
6. Commit : `git add -A && git commit -m "T<nn>: <résumé>"`. Un commit par tâche.
7. Passe à la tâche suivante.

## Règles d'autonomie

- **Pas de question.** Point non couvert → choisis l'option la plus simple compatible avec la spec,
  et note-la dans `docs/DECISIONS.md`, section « Décisions prises pendant le dev ».
- **Bloqué après 3 tentatives sérieuses** → décris le problème dans `docs/BLOCKERS.md`
  (symptôme, ce que tu as essayé, piste), laisse la tâche non cochée, passe à la suivante
  qui n'en dépend pas.
- **Ne supprime ni ne désactive un test pour le faire passer.** Un test faux se corrige,
  avec une explication dans le commit.
- **Ne modifie pas** `docs/ARCHITECTURE.md` ni `docs/SPEC.md` sauf erreur manifeste
  (alors note-la dans `DECISIONS.md`).
- **Aucun secret dans le dépôt.** Valeurs factices dans `.env.example` uniquement.
  Ne lis jamais `.env`. N'affiche jamais le contenu d'un Secret Kubernetes dans un log ou un commit.
- **Aucun appel réseau réel dans les tests** (GitHub, LiteLLM, OpenShell, IdP, MCPoral) :
  utilise les fakes et `respx`. Seule exception : la base PostgreSQL de test.
- **Pas de `git push`.** Commits locaux seulement.
- Reste dans le périmètre V1 décrit par la spec. Ce qui est marqué « V2 » ne se code pas.
- **MCPoral n'est pas prioritaire** : un port et un fake suffisent ; la plateforme doit fonctionner sans lui.

## Stack

- **Backend** : Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async, asyncpg), Alembic,
  httpx, PyJWT[crypto], SDK Python `mcp` (serveur MCP du service de mémoire).
  Gestion de projet avec `uv`. Lint `ruff`, types `mypy --strict` sur `app/`.
- **Base** : PostgreSQL 16 via CloudNativePG (dev, test et prod).
- **Front** : fork de `https://github.com/InseeFrLab/vite-insee-starter` dans `frontend/`
  (React, TypeScript, Vite, TanStack Router, react-query, oidc-spa, Orval, DSFR/MUI).
  Ajouts : `@dnd-kit/core`, `@dnd-kit/sortable`, `pixi.js`.
- **Déploiement** : Dockerfiles (construits en CI), chart Helm `deploy/helm/agents-platform`,
  valeurs de dev pour Onyxia dans `deploy/dev/`.

## Arborescence cible

```
backend/
  app/
    main.py            # app FastAPI de l'orchestrateur (API + boucles)
    memory_main.py     # app du service de mémoire (serveur MCP), process séparé
    config.py          # Settings (pydantic-settings), toutes les variables d'env
    db/                # engine, session, modèles SQLAlchemy, migrations Alembic
    domain/            # entités, machine à états des tâches, règles de visibilité
    auth/              # validation JWT, utilisateur courant, mode dev
    api/               # routers : me, projects, tasks, agents, memory, webhooks, health
    runtime/           # port SandboxRuntime + fake + openshell
    provisioning/      # ports LiteLLM, MCPoral, mémoire, OpenShell admin + fakes
    scheduler/         # boucle de scheduling + réconciliation, verrou Postgres
    github/            # client GitHub App, webhooks, outbox de synchro
    memory/            # store, recherche, garde-fous, outils MCP
    prompts/           # template du prompt envoyé à l'agent
  tests/
  pyproject.toml
frontend/              # fork du vite-insee-starter
agent-image/           # image de l'agent exécuté dans la sandbox + runner
policies/              # templates de policies OpenShell (Jinja2)
deploy/
  helm/agents-platform/
  dev/                 # valeurs CNPG et Helm pour Onyxia
docs/
Makefile
.env.example
```

## Commandes

| Commande | Effet |
| --- | --- |
| `make setup` | Installe les dépendances backend (`uv sync`) et front (`npm ci`) |
| `make db-up` | Installe ou met à jour le cluster CNPG de dev dans le namespace et attend qu'il soit prêt |
| `make db-env` | Affiche les `export DATABASE_URL=… TEST_DATABASE_URL=…` construits depuis le Secret CNPG |
| `make dev` | Lance backend (`AUTH_MODE=dev`, `RUNTIME=fake`), service de mémoire et front dans le pod |
| `make lint` | `ruff check`, `ruff format --check`, `mypy` (backend) ; `npm run lint` (front) |
| `make test` | Tests backend (`pytest`) sur `TEST_DATABASE_URL` (calculée depuis le Secret CNPG si absente) |
| `make test-front` | Tests front (`vitest run`) |
| `make api-client` | Exporte l'OpenAPI du backend et régénère le client Orval du front |
| `make helm-check` | `helm lint` et `helm template` du chart |
| `make dev-deploy` | Déploie la plateforme dans le namespace avec le chart et `deploy/dev/values.yaml` (images de la CI) |

Si une commande n'existe pas encore, c'est qu'une tâche du plan doit la créer.

## Conventions

- Code, noms, commentaires et messages de commit en anglais ; docs en français.
- Toute dépendance externe passe par un **port** (Protocol Python) avec une implémentation
  réelle et une implémentation **fake** utilisée par défaut en dev et en test.
- Les handlers d'API sont fins : la logique vit dans `domain/`, `memory/` et des services testables.
- Chaque endpoint applique la règle de visibilité (`docs/SPEC.md` §3). Un test par endpoint
  vérifie qu'un utilisateur d'une autre équipe reçoit 404.
- Les changements d'état de tâche passent **uniquement** par `domain.tasks.transition()`,
  qui écrit un `TaskEvent` et, si l'issue GitHub est liée, une ligne d'outbox.
- Le service de mémoire ne partage que la base avec l'orchestrateur : aucun import de `api/`,
  et il n'expose que `/mcp` et `/healthz`.
- Heures en UTC, `datetime` timezone-aware.
- Logs JSON structurés, avec `task_id` et `project_id` quand ils existent.
