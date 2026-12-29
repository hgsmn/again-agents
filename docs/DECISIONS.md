# Décisions

## Décisions d'architecture (tranchées)

| # | Décision | Raison |
| --- | --- | --- |
| D1 | OpenShell comme runtime et frontière de sécurité de chaque agent | Policies centralisées, credentials jamais visibles par l'agent |
| D2 | LiteLLM comme seule destination LLM, MCPoral comme seule destination MCP | Quotas, audit, choix des modèles en un point |
| D3 | Orchestrateur maison (FastAPI + Postgres), pas de produit tiers | Aucun orchestrateur existant ne s'intègre à OpenShell |
| D4 | Un workspace OpenShell par équipe, plusieurs projets par équipe | Simplicité ; un workspace par projet seulement pour les projets sensibles |
| D5 | Une tâche = un dépôt ; les changements multi-dépôts se découpent en cartes liées | Droits et PR simples |
| D6 | Credentials par projet : clé LiteLLM, jeton MCPoral, GitHub App limitée aux dépôts du projet | Cloisonnement entre projets, suivi des coûts |
| D7 | L'agent ne rappelle pas l'orchestrateur en V1 ; suivi par statut de sandbox + webhooks GitHub (branche `agent/task-<id>`). Seul le service de mémoire, séparé de l'API, est joignable depuis les sandboxes | L'API de l'orchestrateur reste hors de portée des agents |
| D8 | Front : fork du vite-insee-starter, OIDC par oidc-spa, jeton Bearer, filtrage côté API | Standard interne, OIDC déjà intégré |
| D9 | Polling (react-query, 3 s) au lieu du temps réel | Les tâches durent des minutes ; plus simple |
| D10 | GitHub crée les tâches (label `agent`), le kanban porte l'exécution ; un sens d'écriture par champ | Pas de conflit de synchronisation |
| D11 | Seul un utilisateur avec droit d'écriture sur le dépôt peut déclencher un agent via label | Le contenu d'issue est une entrée non fiable |
| D12 | Toute dépendance externe derrière un port avec fake, fake par défaut en dev et test | Développement et tests sans infrastructure |
| D13 | Un seul processus scheduler actif via verrou consultatif Postgres | Évite les doubles démarrages sans composant en plus |
| D14 | Pas de zero trust en V1 (SPIFFE, mTLS) | Reporté en V2 |
| D15 | Mémoire partagée par projet : service MCP interne sur PostgreSQL, recherche plein texte, contrat stable derrière un port | Pas de nouvelle brique ; OpenViking évalué en V2 comme moteur du même contrat |
| D16 | Les entrées écrites par un agent restent `proposed` tant qu'un humain ne les approuve pas ; seules les `approved` vont dans les prompts ; épisodes auto-approuvés à la fusion d'une PR | Limiter l'empoisonnement de la mémoire par injection de prompt |
| D17 | Développement sur Onyxia sans Docker : PostgreSQL via CloudNativePG dans le namespace, schéma jetable par session de test, images construites en CI | Environnement de dev standard de l'équipe |
| D18 | MCPoral non prioritaire : optionnel partout, absent par défaut | Peu d'outils exposés, la plateforme doit fonctionner sans |

## Valeurs par défaut pour les points ouverts

Applique-les sans attendre de validation ; elles sont faciles à changer ensuite.

| Point ouvert | Valeur retenue en attendant |
| --- | --- |
| API de MCPoral | Port + fake uniquement, désactivé par défaut (`MCPORAL_URL` vide) |
| SDK OpenShell vs CLI | SDK Python si son API couvre création, état, suppression, providers et policies ; sinon CLI `openshell` |
| Une ou deux GitHub Apps | Une seule app en V1 ; le jeton de sandbox est restreint par le champ `permissions` du provider |
| Agent dans l'image | Claude Code CLI en mode non interactif ; la commande est dans le profil, donc remplaçable |
| Modèle par défaut | `default` (alias à définir dans LiteLLM) |
| Budget LLM par projet | `PROJECT_LLM_BUDGET=100` (unité LiteLLM, USD) |
| Concurrence par projet | 3 exécutions simultanées |
| Timeout d'une exécution | 60 minutes |
| Rôle platform admin | `agents-platform-admin` dans `realm_access.roles` |
| Claim des groupes | `groups`, avec ou sans `/` initial |
| Label déclencheur | `agent` |
| Personnages de la vue jeu | Mineurs originaux en formes géométriques, une couleur par rôle |
| Nom du cluster CNPG de dev | Release Helm `agents-pg` ; nom exact du Cluster et du Secret lus dans la sortie du chart |
| Expiration des épisodes | 180 jours |
| Entrées de mémoire injectées dans le prompt | 5 |

## Décisions prises pendant le dev

<!-- Claude Code : ajoute ici chaque choix non couvert par la spec, avec la date, la tâche et la raison. -->

- **2026-12-10, T01** — Cluster CNPG de dev : release `agents-pg` → Cluster `agents-pg-cluster`, Secret `agents-pg-cluster-app`
  (clé `uri`, convertie en `postgresql+asyncpg://` par `scripts/db-env.sh`). Raison : nommage du chart `cnpg/cluster`.
- **2026-12-10, T01** — Python 3.12 fourni par `uv python install 3.12` (le Python système du pod est en 3.14). Raison : stack imposée en 3.12.
- **2026-12-10, T03** — En CI, le job backend lance les commandes backend de `make lint` (ruff, ruff format, mypy) plutôt que
  `make lint` lui-même, qui lancerait aussi `npm run lint` dans un job sans Node. Un test (`tests/test_ci_workflow.py`)
  vérifie que ces commandes restent identiques à celles du Makefile. Le job front est conditionné à la présence de
  `frontend/package.json` (vert tant que le front n'existe pas). Au fork du starter (T23), générer un `package-lock.json`.
- **2026-12-10, T04** — Enums de SPEC §2 stockés en `varchar` + contrainte CHECK (SQLAlchemy `Enum(native_enum=False)`) plutôt
  qu'en enums PostgreSQL natifs. Raison : migrations plus simples (ajout de valeur sans `ALTER TYPE`).
- **2026-12-10, T04** — Colonne générée `memory_entries.search` : `array_to_string` n'étant que STABLE, la migration crée une
  fonction SQL IMMUTABLE `memory_tags_text(text[])` utilisée dans l'expression.
- **2026-12-10, T04** — Colonne ajoutée `runs.delete_requested_at` (timestamptz) : matérialise « marquer l'exécution pour suppression »
  (SPEC §4.2) que le réconciliateur consomme. Index unique partiel garantissant une seule exécution `creating|running` par tâche.
- **2026-12-10, T04** — `tasks.branch_name` unique (retrouver la tâche depuis la branche d'une PR sans ambiguïté). L'appartenance
  du dépôt au projet (`tasks.repository_id`) est vérifiée dans le domaine (T10), pas par une FK composite.
- **2026-12-10, T05** — Incohérence SPEC §4.2 / §7.1 : §7.1 fait passer en `review` une tâche `needs_decision` quand une PR est
  ouverte ou rouverte sur sa branche, transition absente du tableau §4.2. Ajoutée : `needs_decision → review` (acteur github).
- **2026-12-10, T05** — `transition()` vérifie aussi le type d'acteur (system / github / human) du tableau §4.2 : un humain ne peut
  pas déclencher `todo → running`, etc. Les appelants verrouillent la tâche (`FOR UPDATE`) avant d'appeler `transition()`.
- **2026-12-10, T05** — Relance vers `todo` : `feedback` est remplacé par la nouvelle consigne ; depuis `needs_decision` sans
  consigne, l'ancienne est effacée (évite de rejouer une consigne périmée).
- **2026-12-10, T05** — Vers `done`/`cancelled`, toutes les exécutions non supprimées sont marquées (`delete_requested_at`),
  pas seulement l'active : une exécution terminée garde sa sandbox jusqu'à suppression. `running → needs_decision` par github
  (label retiré) marque l'exécution active pour arrêter l'agent ; un échec détecté par le système ne marque rien
  (sandbox conservée pour diagnostic).
- **2026-12-10, T05** — Outbox (hook, détaillé en T16) : `set_label` avec `add`/`remove` (`agent:<état>`, `_` → `-` ; pas de label
  pour `todo`) et commentaire pour `running`, `review` (si `pr_url`) et `needs_decision`.
- **2026-12-10, T06** — Numéro de tâche = `max(number) + 1` sous verrou `SELECT … FOR UPDATE` de la ligne projet (pas de compteur
  dédié). Id court = 8 premiers caractères hexadécimaux de l'UUID (32 bits) : collision improbable mais possible au-delà de
  quelques dizaines de milliers de tâches ; elle se traduirait par une `IntegrityError` (unicité de `branch_name`) à la création.
- **2026-12-10, T06** — Une nouvelle tâche est placée en fin de colonne `todo` (`position = max + 1`). Les longueurs de titre et de
  description sont validées par l'API (T10) et par les CHECK en base.
- **2026-12-10, T07** — JWT : liste blanche d'algorithmes asymétriques (RS*, PS*, ES256/384) et clés JWKS `RSA`/`EC` uniquement
  (pas de confusion HMAC). Rechargement du JWKS sur `kid` inconnu limité à un toutes les 30 s ; si l'IdP est injoignable à
  l'expiration du cache, les clés précédentes restent utilisées et l'IdP est réinterrogé après 30 s.
- **2026-12-10, T08** — Mode dev : en plus de `X-Dev-User` et `X-Dev-Groups`, l'en-tête `X-Dev-Admin: true` donne le rôle platform admin
  (nécessaire pour créer équipes et projets en dev et dans les tests). Ignoré en mode `oidc` ; le mode dev est refusé si `ENV=prod`
  (le chart devra forcer `ENV=prod`).
- **2026-12-10, T08** — `teams.oidc_group` est comparé aux groupes de l'utilisateur avec ou sans `/` initial, des deux côtés.
- **2026-12-10, T08** — Toutes les erreurs de l'API (y compris 401, 404, 422 de validation et `HTTPException`) suivent le format
  `{"error": {"code", "message"}}` (SPEC §5), via `app/api/errors.py`. Codes : `not_found`, `unauthorized`, `forbidden`, `conflict`,
  `invalid_transition` (409), `feedback_required` (422), `validation_error` (422).
- **2026-12-10, T09** — `repositories.github_repo_id = 0` quand un dépôt est déclaré par son nom (`"org/repo"`) : l'id GitHub est
  inconnu à la création. Toute recherche par `github_repo_id` (webhooks T17) doit ignorer 0 et se rabattre sur `full_name`
  (insensible à la casse), puis renseigner l'id.
- **2026-12-10, T09** — Port `ProjectProvisioner.start(session, project)` appelé après le commit du projet en `pending` ; le fake
  passe le projet en `ready` dans la requête. Le vrai service (T18) lancera le travail en arrière-plan avec sa propre session et
  passera le projet en `error` en cas d'échec.
- **2026-12-10, T09** — `oidc_group` est stocké normalisé (sans `/` initial) à la création d'équipe. Les violations d'unicité en
  concurrence (`IntegrityError`) donnent 409 `conflict`. `/api/openapi.json` et `/api/docs` sont servis sans authentification
  (nécessaire à Orval ; ne contiennent aucune donnée).
- **2026-12-10, T10** — `PATCH /api/tasks/{id}` sur `title`/`description` hors `todo`/`needs_decision` → 409 code
  `task_not_editable` (`position` reste modifiable dans tous les états, pour le glisser-déposer). Les vues de tâche exposent
  `allowed_transitions` (cibles humaines autorisées depuis l'état courant, SPEC §4.2) et `repository_full_name`/`github_issue_url`
  pour que le front n'ait pas à recalculer la machine à états ni les liens. `q` cherche dans titre et description (ILIKE,
  jokers échappés) et accepte `12` / `#12` pour le numéro.
- **2026-12-10, T11** — Un « agent » (`GET /api/agents`) est la **dernière** exécution d'une tâche en `running` ou `review`,
  non marquée pour suppression. Une exécution `running` dont la tâche est revenue en `todo`/`needs_decision` (sandbox pas
  encore supprimée) n'est pas un agent ; une ancienne exécution en échec d'une tâche relancée non plus.
- **2026-12-10, T12** — `make dev` (`scripts/dev.sh`) applique `alembic upgrade head` puis le seed de démo, qui ne fait rien si
  l'équipe `equipe-demo` existe (« le seed n'a jamais tourné » = cette équipe est absente).
- **2026-12-10, T13** — `FakeRuntime` : le hook PR `opened` est appelé **avant** que la sandbox passe `succeeded` (un vrai agent
  ouvre sa PR avant de sortir ; sinon le réconciliateur verrait « succeeded sans PR »). Le `merged` (après `FAKE_MERGE_SECONDS`)
  est indépendant de la sandbox : sa suppression par le réconciliateur (tâche en `review`) ne l'annule pas. Pas de PR si
  l'issue est `failed` ou si la sandbox est supprimée avant la fin. Le hook reçoit un `FakePrEvent` (action, numéro de PR
  à partir de 1001, `SandboxSpec` avec `BRANCH_NAME`/`REPO_FULL_NAME` dans `env`) ; une exception du hook est journalisée.
  `create` d'un nom déjà présent dans le workspace → `SandboxRuntimeError`. `random` = une chance sur deux.
- **2026-12-10, T14** — Schéma de policy OpenShell lu sur `https://docs.nvidia.com/openshell/how-it-works/policies/schema`
  (v0.1.12 ; l'URL citée en SPEC §6.5 renvoie 404). Chaque endpoint est en `protocol: rest`, `enforcement: enforce`
  (le défaut est `audit`) avec des `rules` explicites, jamais `access`.
- **2026-12-10, T14** — Écarts à la liste fermée de SPEC §6.5 : bloc `github_api` ajouté (`GET /repos/<repo>/**`,
  `POST /repos/<repo>/pulls` sur `api.github.com`), sans quoi l'agent ne peut pas ouvrir sa PR (§6.3) ; omis si
  `github_api_host` est vide. Ports : `git_host` et `github_api_host` en 443 fixe, LiteLLM et MCPoral 443 par défaut,
  mémoire 80 par défaut (Service interne en HTTP ; T15 devra dériver hôte et port de `MEMORY_PUBLIC_URL`).
  `mcp_path` par défaut `/**` (API MCPoral inconnue). Bloc du miroir de paquets omis si `package_mirror_host` est vide.
  Paramètres ajoutés au template : `memory_port`, `mcp_port`, `github_api_host`.
- **2026-12-10, T14** — `git-receive-pack` ne permet pas de filtrer les refs : l'interdiction de pousser sur la branche par
  défaut ne tient côté réseau qu'au dépôt (protection de branche GitHub à exiger sur les dépôts des projets) et au prompt.
- **2026-12-10, T14** — Entrées de la policy validées avant rendu (nom de dépôt sans joker, hôtes DNS, `**` seulement en
  segment entier, binaires absolus avec au plus un `*` final) et émises avec `tojson` ; liste de binaires par défaut
  (`git`, helpers `git-remote-http(s)`, `curl`, `gh`, `node`, `python3*`) à ajuster avec l'image d'agent (T19).
- **2026-12-10, T14** — Prompt en anglais (destiné à l'agent), note du bloc `<project-memory>` reprise telle quelle de §10.3.
  Le titre, la description et les retours sont placés dans des balises (`<task-title>`, `<task-description>`, `<feedback>`)
  et les délimiteurs du prompt y sont neutralisés (`<` → U+2039). Une entrée de mémoire est rendue
  `- [kind] titre (#entrée <id complet>)` (id complet pour `memory_read`). Le serveur MCP de mémoire s'appelle
  `project-memory` et celui de MCPoral `tools` : noms à reprendre dans le runner de l'image d'agent (T19).
- **2026-12-10, T15** — Concurrence : `schedule_once()` verrouille la ligne projet (`FOR NO KEY UPDATE`) pendant le comptage des
  exécutions actives, le choix de la tâche (`FOR UPDATE SKIP LOCKED`) et l'insertion du run ; deux appels concurrents ne
  dépassent donc ni `max_concurrent_runs` ni ne démarrent deux fois une tâche. Ordre des verrous partout : tâche, puis run.
- **2026-12-10, T15** — Un échec de préparation (profil introuvable, entrée de policy invalide) est traité comme un échec de
  `create` : run `failed`, tâche `todo → running → needs_decision` (seules transitions système possibles depuis `todo`).
  Le motif de la transition (qui part vers GitHub par l'outbox) est générique (`sandbox creation failed`…) ; le détail de
  l'erreur (tronqué à 500 caractères) reste dans `runs.exit_reason` et l'événement `run_ended`.
- **2026-12-10, T15** — `runs.started_at` est posé à la création de la ligne ; le timeout (profil résolu à la réconciliation,
  60 min par défaut) s'applique aux états `creating` et `running`. Un run en timeout garde le statut `timeout` (sandbox déjà
  supprimée) jusqu'à ce que la tâche passe en `review`/`done`/`cancelled`. Suppression : runs marqués (`delete_requested_at`)
  ou terminés dont la tâche est en `review`/`done`/`cancelled` ; un run encore actif supprimé reçoit un `run_ended`.
- **2026-12-10, T15** — Variables de sandbox : celles de §6.3 plus `LLM_MODEL` (modèle du profil, non secret). `LLM_BASE_URL =
  https://<LITELLM_PUBLIC_HOST>` (`localhost` si non défini, cas du dev). Port mémoire de la policy tiré de `MEMORY_PUBLIC_URL`,
  hôte de `MEMORY_HOST`. Providers `proj-<slug>-llm`, `-memory`, `-mcp` (si MCPoral), `-github`. MCPoral : chemin
  `/<mcp_profile>/**` si le profil en a un. Mémoire du prompt vide jusqu'à T22.
- **2026-12-10, T15** — La boucle tourne dans le lifespan de l'orchestrateur si `SCHEDULER_ENABLED` (désactivée dans les fixtures
  d'API des tests). Verrou consultatif pris sur une connexion AUTOCOMMIT (pas de transaction ouverte en continu) ; arrêt borné
  à 10 s. `RUNTIME=openshell` lève `NotImplementedError` au démarrage de la boucle jusqu'à T29. En mode fake, les runs actifs
  en base (redémarrage, seed de démo) sont « adoptés » par le `FakeRuntime` (`adopt`) au lieu de passer en `lost`.
- **2026-12-10, T16** — Client GitHub App : l'installation est retrouvée par dépôt (`GET /repos/{repo}/installation`, mise en
  cache) plutôt que par `projects.github_installation_id`, pour que le port reste « par dépôt » (SPEC §7.2). Jeton
  d'installation en cache par installation, renouvelé à moins de 5 min de l'expiration ou après un 401. Classement des
  erreurs : 401, 408, 429, 5xx, erreurs réseau et 403 de limite de débit (`X-RateLimit-Remaining: 0` ou `Retry-After`)
  sont retentés ; les autres 4xx (403 de droit manquant, 404, 422) font échouer la ligne d'outbox immédiatement.
  `remove_label` et `get_permission` traitent un 404 comme « absent » / `none`. `GITHUB_APP_PRIVATE_KEY` accepte des `\n` littéraux.
- **2026-12-10, T16** — Worker d'outbox : une ligne par transaction (`FOR UPDATE SKIP LOCKED`), donc plusieurs réplicas
  possibles ; il tourne avec la boucle du scheduler (même condition `SCHEDULER_ENABLED`) mais hors du verrou consultatif.
  Ordre garanti par tâche : une ligne attend qu'aucune ligne plus ancienne de la même tâche ne soit `pending` ; l'ordre est
  donné par une colonne identity `github_outbox.seq` (migration 0003) et non par `created_at` (horloges des réplicas).
  Backoff 5 s × 2^(n−1) plafonné à 1 h, 10 essais. Livraison « au moins une fois » : l'appel HTTP se fait dans la
  transaction, un commit raté après l'appel peut doubler un commentaire. Échec définitif → `failed` + événement
  `github_synced` (`data.status = "failed"`, action, erreur) ; les succès n'écrivent pas d'événement (bruit dans
  l'historique). Les lignes déjà en file partent même si `github_sync_enabled` est désactivé ensuite.
- **2026-12-20, T17** — Webhooks : réponses `200 {"status": "processed"|"duplicate"}` et `202 {"status": "ignored", "detail"}` ;
  en-têtes `X-GitHub-Event`/`X-GitHub-Delivery` absents ou corps non JSON → 400 (après la vérification de signature) ;
  sans `GITHUB_WEBHOOK_SECRET` configuré, tout est refusé en 401. La livraison est enregistrée (`INSERT … ON CONFLICT DO
  NOTHING`) dans la transaction de ses effets ; une erreur inattendue renvoie 500 et n'enregistre rien, ce qui permet de
  relivrer depuis GitHub. Endpoint absent du schéma OpenAPI (inutile au front).
- **2026-12-20, T17** — `issues.labeled` est ignoré si `github_sync_enabled` est faux pour le projet ; les événements de PR
  restent traités (ils font avancer le cycle de vie des tâches créées dans le kanban). La vérification de droits
  (`get_permission`) est bornée à 5 s au total (installation + jeton + appel peuvent s'enchaîner) ; dépassement ou erreur
  GitHub → aucune tâche. Titre tronqué à 200 caractères (titre vide → `Issue #<n>`), corps à 20 000, `body: null` → `""`.
- **2026-12-20, T17** — Une issue n'a qu'une tâche (`github_issue_node_id` unique) : retirer puis reposer le label après
  annulation ne recrée pas de tâche ; il faut relancer depuis le kanban ou ouvrir une nouvelle issue.
- **2026-12-20, T17** — `issues.edited` ne met à jour que titre et description d'une tâche `todo`, sans événement de tâche.
  `pull_request.opened` exige que la PR soit sur le dépôt de la tâche ; `closed` ne s'applique qu'à une tâche en `review`.
  Événements `pr_opened`, `pr_merged`/`pr_closed` écrits en plus du `status_changed`. L'épisode de mémoire sur fusion
  (§10.4) est reporté à T22 (pas encore de store de mémoire).
- **2026-12-20, T17** — Runtime fake : les PR simulées passent par le même `WebhookProcessor` (charge utile synthétique sans
  `repository.id`, retrouvée par nom ; id de livraison = hachage de sandbox, numéro de PR et action), sans HTTP ni
  signature. Un dépôt est retrouvé par nom quand l'id est absent (seul cas : le fake) ou quand son id stocké vaut 0.
- **2026-12-20, T18** — Idempotence sans stocker de secret : une clé LiteLLM, un jeton mémoire ou un jeton MCPoral n'est
  (ré)émis que si le provider OpenShell qui doit le porter n'existe pas (`OpenShellAdmin.provider_exists`). Le jeton mémoire
  est alors régénéré (empreinte remplacée, `rotated_at` posé). Le provider GitHub, sans secret, est réécrit à chaque passage
  (liste des dépôts à jour après un ajout).
- **2026-12-20, T18** — LiteLLM : `POST /key/generate` (`key_alias = proj-<project.id>`, modèles = modèles distincts des profils
  globaux et du projet, `max_budget = PROJECT_LLM_BUDGET`), puis `POST /key/info` (corps JSON, pas de clé dans l'URL) pour
  vérifier l'alias. Alias déjà existant (400 mentionnant l'alias) → `POST /key/delete {"key_aliases": [...]}` puis nouvelle
  génération : la clé précédente est perdue de toute façon. Chemins et formats à confirmer sur la version de LiteLLM
  déployée (à reporter dans `docs/OPENSHELL_INTEGRATION.md` en T29).
- **2026-12-20, T18** — Les dépôts déclarés par nom (`github_repo_id = 0`) sont résolus par `GitHubClient.get_repo`, et
  `github_installation_id` absent par la nouvelle méthode `get_installation_id` du port (`GET /repos/{repo}/installation`) ;
  échec → projet `error`. Un projet sans dépôt est en `error`.
- **2026-12-20, T18** — Échec : le travail partiel en base est annulé (savepoint) et le projet passe en `error`. Le message
  affiché est celui d'une `ProvisioningError` (rédigé sans secret) ; toute autre exception donne `unexpected error (<Type>)`.
  MCPoral en échec : avertissement journalisé, projet `ready` sans provider `-mcp`.
- **2026-12-20, T18** — `PROVISIONING=fake` garde le `FakeProvisioner` (projet `ready` immédiatement). `PROVISIONING=real`
  construit, dans le lifespan, un `BackgroundProvisioner` : la requête passe le projet en `pending`, le service tourne dans une
  tâche asyncio avec sa propre session (une tâche par projet, relancée une fois si un nouvel appel arrive pendant
  l'exécution) ; au démarrage, les projets restés `pending` sont repris. Le client d'admin OpenShell réel arrive en T29
  (`NotImplementedError` d'ici là), le client d'admin MCPoral réel n'est pas prévu en V1 (D18).
- **2026-12-20, T18** — Ordre d'exécution (écart à l'ordre de §6.4, même résultat) : lectures GitHub d'abord (aucun effet
  externe avant elles), puis workspace, LiteLLM, MCPoral, provider GitHub, et le jeton mémoire **en dernier** : une fois le
  provider mis à jour avec un nouveau jeton, aucune étape ne peut plus échouer et annuler l'empreinte écrite avec lui. Le
  jeton est aussi réémis si l'empreinte manque en base. `PROVISIONING=real` exige `LITELLM_PUBLIC_HOST` et `MEMORY_HOST`
  (chaque provider est lié à son hôte). Le verrou de la ligne projet est tenu pendant les appels externes : un ajout de
  dépôt concurrent attend la fin du provisioning (acceptable vu la fréquence). Le client OpenShell réel (T29) ne doit
  mettre aucun credential dans ses messages d'exception (les traces sont journalisées).
- **2026-12-20, T19** — Image d'agent : `node:22-bookworm-slim`, git/curl/python3 par apt, `gh` par le dépôt apt de GitHub,
  Claude Code CLI épinglé (`CLAUDE_CODE_VERSION=2.1.352`, tag `stable` au 2026-12-20), utilisateur `agent` (uid 10001),
  `COPY --chmod` (BuildKit requis en T31). Depuis la 2.1.x le paquet npm installe un **binaire natif**
  (`/usr/local/lib/node_modules/@anthropic-ai/claude-code/bin/claude.exe`) et non un script node : ajouté à
  `DEFAULT_AGENT_BINARIES` (la validation des chemins accepte désormais `@`). À revérifier à chaque montée de version.
- **2026-12-20, T19** — Noms des variables de credentials attendues dans la sandbox (placeholders des providers OpenShell),
  à confirmer en T29 : `LLM_API_KEY` (→ `ANTHROPIC_AUTH_TOKEN`), `MEMORY_TOKEN`, `MCP_TOKEN` (optionnel), `GH_TOKEN`
  (repli `GITHUB_TOKEN` ; recopié en `GH_ENTERPRISE_TOKEN` hors github.com). git obtient le jeton via `gh auth setup-git`
  (HTTP Basic, donc placeholder encodé en base64) : vérifier en T29 que le proxy OpenShell sait le substituer, sinon passer
  par un en-tête `Authorization: Bearer` (`http.extraHeader`).
- **2026-12-20, T19** — Le serveur MCP de mémoire est déclaré sous le nom `project-memory` (DECISIONS T14, nom utilisé par le
  prompt) et non `memory` comme dans l'exemple de PLAN T19. Le prompt est passé à `claude -p` sur l'entrée standard
  (un prompt commençant par `-` ne peut pas être lu comme une option). Relance : si `BRANCH_NAME` existe sur le dépôt
  distant, l'agent repart de cette branche ; une erreur de `git ls-remote` autre que « absente » arrête le run (code 2,
  comme toute entrée invalide). `run.sh` est testé avec des commandes `git`/`gh`/`claude` factices
  (`tests/test_agent_image.py`, shellcheck si installé).
- **2026-12-20, T20** — Garde-fous : motifs de secrets de §10.5 plus `ghu_`/`ghr_`, `ASIA…` (clés AWS temporaires) et clés
  PEM OpenSSH/chiffrées ; JWT = trois segments dont les deux premiers commencent par `eyJ`. « Précédée de » : mot
  `key|token|secret|password|passwd` (éventuellement préfixé, `api_key`, `GITHUB_TOKEN`) **terminé** par un séparateur
  (espace, `:`, `=`, `=>`, guillemet), puis 41+ caractères hexadécimaux ou base64 **contenant au moins un chiffre** : ainsi
  les chemins et URL (`token/refresh…`, `api_key_rotation…`) ne sont pas refusés. Expressions sans quantificateurs
  imbriqués (temps linéaire, testé). Le message d'erreur nomme la famille, jamais le texte trouvé. Titre nettoyé
  (`strip`) avant le contrôle de longueur ; tags dédoublonnés (ordre conservé), refus si hors `[a-z0-9-]{1,30}`. Le
  store refuse une entrée d'agent non `proposed` ou sans `source_run_id` (D16, limite de débit).
- **2026-12-20, T20** — Visibilité d'un projet : ses entrées + entrées `team` de son équipe ; les entrées expirées ne sont
  ni cherchées ni lues. Recherche : `websearch_to_tsquery('simple')` (tous les mots) pour les outils et l'API ; mode
  `any` (mots du texte joints par `|`, lettres et chiffres seulement, 30 mots max) pour le prompt (T22), où le texte de
  la tâche est long. Sans requête : tri par statut puis récence. `recent()` ne renvoie que les entrées du projet
  (`memory_overview` dit « du projet »). Le débit est compté en base (écritures `agent` par `source_run_id`) : deux
  écritures concurrentes d'une même exécution peuvent dépasser la limite d'une unité (le service MCP verrouillera la
  ligne `runs` en T21).
- **2026-12-20, T21** — SDK `mcp` 2.3 (verrouillé par `uv.lock`) : `FastMCP` y est renommé `MCPServer`. Transport Streamable
  HTTP **sans état** et réponses JSON (`stateless_http`, `json_response`) : pas d'affinité de session entre réplicas.
  Protection DNS rebinding du SDK désactivée : chaque requête exige un jeton de projet, qu'une page tierce ne peut pas
  fournir (et l'hôte vu par le service varie selon l'accès : Service, port-forward).
- **2026-12-20, T21** — Authentification en deux temps : un middleware ASGI refuse en 401 (`WWW-Authenticate: Bearer`) toute
  requête `/mcp` dont le jeton n'est pas connu, puis chaque outil résout à nouveau le projet depuis l'en-tête (pas d'état
  partagé entre la requête HTTP et la tâche du serveur MCP). La portée (projet, équipe) vient toujours de la ligne projet
  trouvée par l'empreinte, jamais d'un paramètre.
- **2026-12-20, T21** — Erreurs d'outil (`isError`) au format `<code>: <message>` : `invalid_task` (tâche d'un autre projet,
  inconnue ou sans exécution active : même réponse pour ne rien révéler), `validation_error`, `secret_detected`,
  `rate_limited`, `not_found`. Une écriture verrouille l'exécution active (`FOR UPDATE`) : les écritures concurrentes d'une
  même exécution sont sérialisées et la limite de débit est exacte. Pas d'OpenAPI ni de `/docs` sur ce service.
- **2026-12-20, T21** — Le SDK MCP journalise en INFO le message de toute erreur d'outil : aucun message d'erreur ne reprend
  une valeur envoyée par l'agent (« invalid tag at index N », « unknown kind »), et la recherche de secrets passe avant
  les contrôles de format (testé avec `caplog`). Le middleware compare le chemin vu par le routeur (sans `root_path`) et lit
  le premier en-tête `Authorization`, comme les outils.
- **2026-12-20, T22** — Prompt : recherche en mode `any` sur `titre + description` de la tâche, entrées `approved` du projet
  et de l'équipe, `MEMORY_PROMPT_ENTRIES` au plus (0 = pas de mémoire) ; une tâche sans mot commun avec la mémoire reçoit
  un bloc vide.
- **2026-12-20, T22** — Épisode : écrit dans la transaction du webhook, après la transition vers `done`, dans un savepoint : un
  refus des garde-fous (titre de tâche ressemblant à un secret) est journalisé et n'empêche jamais la fusion. Si le titre
  ou le corps de la PR ressemble à un secret, le corps est remplacé par une mention « non repris ». Contenu : titre et
  corps de la PR tronqués à 4 000 caractères, puis `Dépôt · PR #n · tentatives`. Expiration 180 jours.
- **2026-12-20, T22** — API mémoire : `status` répétable dans `GET` (défaut `proposed` + `approved`), tri `proposed` d'abord
  puis récence, 200 entrées au plus, entrées expirées exclues. `PATCH` : `status` ∈ {`approved`, `archived`} (retour à
  `proposed` refusé en 422 par le schéma), promotion `scope=team` seulement si l'entrée était **déjà** `approved` avant la
  requête (409 `invalid_memory_change` sinon, y compris « approuver et promouvoir » d'un coup) ; une entrée d'équipe ne
  redescend pas vers un projet. Une entrée est visible (et modifiable) par tout membre de son équipe ; sinon 404. Les
  limites de taille sont vérifiées par les garde-fous (codes `validation_error`/`secret_detected`), le schéma ne fixe que
  des bornes larges.
- **2026-12-20, T22** — Un humain peut changer le `kind` d'une entrée (journalisé) et réapprouver une entrée `archived`
  (l'archivage n'est pas une suppression). `PATCH` atteint aussi une entrée expirée (pour la réapprouver ou l'archiver),
  alors que `GET` les masque. Toute erreur à l'écriture d'un épisode (garde-fous ou base) n'annule que son savepoint.
- **2026-12-20, T23** — Front : npm (lockfile `package-lock.json`) au lieu de yarn du starter, pour suivre `make setup`
  (`npm ci`) ; Dockerfile du front passé à `npm ci` / `npm run build`. DPoP retiré du client oidc-spa (jeton Bearer
  simple, SPEC §3.1).
- **2026-12-20, T23** — `frontend/.env` est versionné (exception dans `.gitignore`) : c'est le fichier de déclaration des
  variables publiques `VITE_*` de vite-envs, sans aucun secret ; les surcharges locales vont dans `.env.local` (ignoré).
- **2026-12-20, T23** — Authentification du front : `VITE_AUTH_MODE=oidc` par défaut ; sans `VITE_OIDC_ISSUER_URI`,
  oidc-spa est simulé. `make dev` lance le front avec `VITE_AUTH_MODE=dev` (en-têtes `X-Dev-User`, `X-Dev-Groups`,
  `X-Dev-Admin`, mêmes valeurs par défaut que le backend). `VITE_API_URL` vide = même origine (proxy Vite `/api` en dev,
  ingress en prod).
- **2026-12-20, T23** — `openapi.json` et `src/api/client.gen.ts` sont versionnés (le front se construit sans backend) et
  régénérés par `make api-client` ; ils sont exclus de Prettier/ESLint au besoin.
- **2026-12-20, T24** — Requêtes du front : pas de nouvelle tentative sur une réponse 4xx (une 404 de visibilité est
  définitive), jusqu'à 3 sur erreur serveur ou réseau (`src/api/queryClient.ts`). Une 422 sur l'identifiant de projet
  (pas un UUID) s'affiche comme « Projet introuvable ».
- **2026-12-20, T24** — Libellés des états alignés sur SPEC §4.1 (« En review », « À décider »). Le sélecteur de projet
  de l'en-tête garde l'écran courant (kanban, caverne, mémoire) ; projets triés par équipe puis nom partout. En mode
  dev, l'en-tête affiche « nom (dev) » sans bouton de déconnexion.
- **2026-12-20, T24** — Tests de composants : `vi.mock("@/api/axiosInstance", () => import("@/test/apiMock"))` remplace
  le mutator Orval par une table de routes `"METHODE /url"` ; les tests affirment les libellés français.
- **2026-12-20, T25** — Kanban : les cibles autorisées viennent de `allowed_transitions` renvoyé par l'API (mêmes règles
  que §4.2). Réordonner calcule une `position` à mi-chemin des voisines (flottant, pas de renumérotation) avec mise à
  jour optimiste. Déposer sur « Annulées » demande confirmation, comme le bouton du panneau. Relancer depuis
  `needs_decision` ouvre aussi la boîte de dialogue, avec un retour facultatif.
- **2026-12-20, T25** — Description rendue par `react-markdown` (dépendance ajoutée) sans HTML brut ; les liens s'ouvrent
  dans un nouvel onglet et les images distantes sont affichées comme liens (pas de pixel de suivi).
- **2026-12-20, T25** — Le détail d'une tâche est un paramètre de recherche `?task=<id>` de la route du kanban, ce qui
  permet à la caverne (T26) d'y renvoyer. Rôle libre dans le formulaire (`worker` par défaut, suggestions `worker`,
  `reviewer`), l'API n'exposant pas de liste de profils.
- **2026-12-20, T26** — Caverne : coordonnées normalisées dans `caveModel.ts`, emplacements fixes sur trois corniches
  (un mineur ne bouge pas quand d'autres arrivent ou partent), entrée et sortie par un tunnel à gauche en 1,5 s ; un
  mineur qui revient pendant sa sortie repart de là où il est. PixiJS est chargé à la demande (bloc séparé) ; sans
  WebGL, un message remplace la scène et la liste textuelle des agents reste disponible. En démo, les mineurs ne sont
  pas cliquables (tâches fictives).
- **2026-12-20, T27** — Mémoire : filtre par défaut « proposées + approuvées », au moins un statut toujours coché (un
  filtre vide reviendrait au défaut de l'API sans que l'écran le montre). Archiver et promouvoir demandent
  confirmation ; la promotion à l'équipe est irréversible côté API. Le type « épisode » n'est pas proposé à la création
  (écrit par l'orchestrateur), mais reste affiché pour une entrée existante. Les tags saisis sont mis en minuscules.
- **2026-12-20, T27** — Une entrée archivée peut être restaurée (l'API l'autorise). Les codes d'erreur qu'un humain
  rencontre (`secret_detected`, `invalid_memory_change`, `validation_error`) sont traduits ; la liste est rechargée
  même après un refus. Le lien vers la tâche d'origine n'est affiché que pour une entrée du projet courant (une entrée
  d'équipe peut venir d'un autre projet). Les titres markdown d'un contenu sont rendus en gras, pour ne pas casser la
  hiérarchie des titres de l'écran. Le badge des propositions relit la liste filtrée (pas de compteur dédié côté API).
- **2026-12-20, T28** — Derrière l'ingress Onyxia, le serveur de dev Vite refuse un en-tête Host inconnu (403) :
  `DEV_ALLOWED_HOSTS` (liste séparée par des virgules, `.domaine` pour les sous-domaines) l'autorise explicitement,
  plutôt que d'accepter tous les hôtes. Le front relaie `/api` : seul le port 5173 est à ouvrir.
- **2026-12-21, T29** — OpenShell par le **SDK Python** (`openshell` 0.1.13, extra `openshell` du backend, importé
  paresseusement), mais tous les appels passent par le stub gRPC généré (`OpenShellStub`) : le `SandboxClient` du SDK
  sert seulement à construire le canal authentifié (TLS, `ClientCredentialsAuth`), car ses aides ne couvrent ni les
  providers (création, refresh) ni l'adhésion à un workspace. Stub synchrone, appelé dans un thread. Correspondance
  exacte dans `docs/OPENSHELL_INTEGRATION.md`. La documentation a été lue dans les dépôts `NVIDIA/OpenShell` (docs,
  proto, crate `openshell-policy`) et `ai-openshell/sdk-python` : `docs.nvidia.com` n'est pas joignable d'ici.
- **2026-12-21, T29** — L'API du gateway prend la policy en protobuf (`SandboxPolicy`) ; la conversion depuis le YAML est
  faite par la CLI. `policy_to_proto` reproduit cette conversion pour le sous-ensemble de nos templates (`ports`
  prioritaire sur `port`, énumérations `tls`/`enforcement`/`access`) et refuse tout champ inconnu plutôt que de
  l'ignorer.
- **2026-12-21, T29** — Providers : OpenShell n'accepte plus de provider sans **profil** ; c'est le profil qui lie une
  credential à ses hôtes et à ses binaires. Quatre profils (`deploy/openshell/profiles/`) sont importés par
  l'opérateur au niveau plateforme ; `ProviderSpec.kind` (nouveau champ : `llm`, `memory`, `mcp`, `github`) choisit le
  profil (`OPENSHELL_PROFILE_*`) et le nom de la variable (`LLM_API_KEY`, `MEMORY_TOKEN`, `MCP_TOKEN`, `GH_TOKEN`).
  Un provider existant est mis à jour (`UpdateProvider`). Le provider GitHub est créé sans credential et rafraîchi par
  le gateway (`github_app_installation`, matériel `client_id`, `installation_id`, `repository_ids`, `permissions`,
  `private_key` secret) : `GITHUB_APP_CLIENT_ID` ajouté, repli sur `GITHUB_APP_ID`. Les endpoints d'un profil
  s'ajoutent à la policy de la sandbox : le profil GitHub n'autorise que git smart HTTP et la création de PR, le
  périmètre des dépôts est tenu par le jeton d'installation.
- **2026-12-21, T29** — Phases → états : voir `docs/OPENSHELL_INTEGRATION.md` ; `UNKNOWN` et `STOPPING` comptent comme
  `running` (le délai d'exécution du réconciliateur s'applique), toute phase inconnue est `lost`. `restart_policy =
  NEVER`. OpenShell n'a pas de délai pour le processus principal : `timeout_seconds` reste appliqué par le
  réconciliateur. Les erreurs gRPC deviennent `SandboxRuntimeError` (message du gateway conservé : la spec de sandbox
  ne porte aucun secret) ou `ProvisioningError` (code seul : les requêtes de provider portent des secrets).
- **2026-12-21, T29** — Variables ajoutées (hors SPEC §9) : `OPENSHELL_OIDC_AUDIENCE`, `OPENSHELL_CA_FILE`,
  `OPENSHELL_TIMEOUT_SECONDS` (30), `OPENSHELL_DELETE_TIMEOUT_SECONDS` (120, Kubernetes peut tenir la suppression
  jusqu'à l'arrêt du pod), `OPENSHELL_PROFILE_*`, `GITHUB_APP_CLIENT_ID`. Point ouvert de T19 tranché par la doc :
  le proxy décode `Authorization: Basic` (`user:<placeholder>`) ; git peut garder `gh auth setup-git`.
- **2026-12-21, T30** — Image backend construite depuis la racine (`docker build -f backend/Dockerfile .`) : elle a besoin
  de `policies/` à côté de `backend/` (`DEFAULT_POLICIES_DIR`). `.dockerignore` racine en liste blanche. Trois étapes
  (`uv` officiel, build `uv sync --frozen --no-dev --extra openshell` dans `/opt/venv`, exécution sans uv) sur
  `python:3.12-slim-bookworm` ; utilisateur `app` (uid 10001), code en lecture seule, `HOME=/tmp` (racine en lecture
  seule possible avec un emptyDir sur `/tmp`). Même image pour la mémoire (`uvicorn app.memory_main:app --port 8001`) et
  les migrations (`alembic upgrade head`). Front : Dockerfile du starter inchangé (nginx non root, variables `VITE_`
  lues au démarrage par `vite-envs`) ; le chart route `/api` vers l'orchestrateur. Vérifié sans Docker : hadolint
  (aucune remarque sur l'image backend), `uv sync` de l'image rejoué dans un venv, import des deux apps depuis ce venv.
- **2026-12-21, T31** — `images.yml` : une matrice de trois images (`backend` avec la racine pour contexte, `frontend`,
  `agent`), poussées sur `ghcr.io/<owner>/agents-platform-<image>` (nom mis en minuscules par `docker/metadata-action`)
  avec `GITHUB_TOKEN` (`packages: write`). Tags : `latest` et `main` sur la branche par défaut, `sha-<court>` toujours,
  `X.Y.Z` et `X.Y` sur un tag `vX.Y.Z`. Cache BuildKit GitHub Actions par image. Pas de build sur les PR (non demandé).
  Vérifié avec actionlint 1.7.7.
- **2026-12-21, T29 (relecture)** — Remplace la phrase « le profil GitHub n'autorise que git smart HTTP… » ci-dessus :
  les endpoints d'un profil s'ajoutent à la policy de chaque sandbox, ce qui aurait ouvert les autres dépôts du projet
  (écart à SPEC §6.5). Le profil `agents-github-app` n'a donc **aucun endpoint** ; `worker.yaml.j2` lie le jeton aux
  endpoints `git` et `github_api` du dépôt de la tâche par `credential_binding: {provider: proj-<slug>-github}`
  (`PolicyContext.github_provider`, accepté par la conversion). Le premier jeton émis par `RotateProviderCredential`
  est vérifié (statut `error` ou `failure_code` → projet `error`, sans citer `last_error`). Les erreurs du SDK avant
  l'appel (échange OAuth) deviennent des erreurs d'appel `CLIENT_AUTH`, et aucune exception ne garde en contexte
  l'erreur gRPC d'origine (elle peut citer une requête qui porte un secret). `landlock.compatibility` est vérifiée.
  Limite connue : reconfigurer le refresh GitHub (à chaque provisionnement, donc à l'ajout d'un dépôt) ouvre une
  nouvelle époque et retire leur jeton aux sandboxes en cours du projet.
- **2026-12-21, T32** — Chart `deploy/helm/agents-platform` : orchestrateur (1 réplica, stratégie `Recreate`, migrations
  en initContainer), mémoire (Service `agents-memory`, port 80 → 8001), front ; un ConfigMap pour les variables non
  secrètes (`config:` de `values.yaml`, toute variable de `config.py` peut y être ajoutée), `MEMORY_HOST`,
  `MEMORY_PUBLIC_URL` et `AGENT_IMAGE` calculés s'ils sont vides. Le chart ne crée aucun Secret :
  `DATABASE_URL` vient de `database.existingSecret` (clé `uri` du Secret CNPG) et les autres secrets d'un Secret
  facultatif lu en `envFrom`. Le backend accepte désormais `postgresql://` et passe lui-même au pilote asyncpg.
  Ingress facultatif sur un seul hôte : `/api` (API et webhook GitHub) vers l'orchestrateur, le reste vers le front.
- **2026-12-21, T32** — NetworkPolicies : orchestrateur et front joignables depuis le contrôleur d'ingress seulement
  (`networkPolicy.ingressController`, défaut namespace `ingress-nginx`), sortie libre pour l'orchestrateur (GitHub,
  OpenShell, LiteLLM, IdP). Mémoire : entrée depuis les namespaces des workspaces OpenShell
  (`networkPolicy.sandboxNamespaces`, label à adapter à l'installation OpenShell) et depuis le namespace de la
  plateforme, sortie vers les pods PostgreSQL (`cnpg.io/cluster`) et le DNS seulement. Trois ServiceAccounts sans
  Role ni jeton monté. Conteneurs non root, `seccomp` par défaut, capacités retirées, racine en lecture seule pour le
  backend (emptyDir sur `/tmp`) ; pas pour le front (le script `vite-envs` réécrit les fichiers au démarrage).
  `FORWARDED_ALLOW_IPS=*` : seul l'ingress peut joindre l'orchestrateur.
- **2026-12-21, T32** — `AGENT_IMAGE` (nouvelle variable) : la migration de seed met l'image factice
  `agents-platform/agent:dev` au profil `worker` global ; quand `AGENT_IMAGE` est défini, il remplace cette image et
  seulement elle (un profil avec sa propre image la garde). Helm n'était pas installé : compilé depuis les sources
  (`go install helm.sh/helm/v3/cmd/helm@v3.22.2`, `get.helm.sh` inaccessible). La CI installe helm
  (`azure/setup-helm`) et lance `make helm-check`.
- **2026-12-21, T33** — `deploy/dev/values.yaml` : `ENV=dev` (le mode d'authentification dev est refusé en prod),
  `AUTH_MODE=dev`, runtime, provisioning et GitHub simulés, images `ghcr.io/hgsmn/...:main` en `pullPolicy: Always`,
  base `agents-pg` (Secret `agents-pg-cluster-app`), pas d'ingress ni de NetworkPolicy (namespaces du contrôleur
  d'ingress et d'OpenShell inconnus sur Onyxia). Accès par `kubectl port-forward` : front sur 8080, API sur 8000,
  donc `VITE_API_URL=http://localhost:8000` et `CORS_ORIGINS=http://localhost:8080`. `CORS_ORIGINS` (SPEC §9)
  n'était appliqué par aucun middleware : `CORSMiddleware` ajouté (origines listées, sans cookies). Option de chart
  `orchestrator.demoSeed` : initContainer `python -m app.demo_seed` (le seed de `make dev` devient un module de
  l'image). `make dev-deploy` attend les pods (`--wait`) ; `make helm-check` rend aussi les valeurs de dev.
- **2026-12-21, T32 (relecture)** — Remarques intégrées en T33 : DNS de la mémoire limité aux pods `k8s-app: kube-dns`,
  hypothèses documentées dans `values.yaml` (base dans le même namespace, un seul release par namespace à cause du
  Service `agents-memory`, contrôleur d'ingress en `hostNetwork`, label des namespaces OpenShell supposé, valeurs de
  prod à renseigner), test de `AGENT_IMAGE` avec un profil qui garde sa propre image.
- **2026-12-21, correctif** — Une exécution qui se termine avec succès alors que sa tâche n'est plus `running` (PR déjà
  ouverte, tâche en `review`) a pour raison « agent finished » et non « agent finished without opening a pull
  request » (message trompeur vu dans la démo, panneau de détail de la tâche).
- **2026-12-21, audit** — Relance pendant que l'ancienne sandbox vit encore (la PR est ouverte, l'agent n'a pas fini) :
  `transition()` vers `todo` marque l'exécution active pour suppression, et le scheduler ne prend une tâche que si elle n'a
  plus d'exécution active. Avant, l'index « une exécution active par tâche » faisait échouer le démarrage à chaque tour et
  bloquait toutes les tâches `todo` du projet.
- **2026-12-21, audit** — `pull_request.synchronize` (absent du tableau SPEC §7.1) : un push sur la PR liée d'une tâche
  `running` la fait passer en `review`. Après une relance depuis `review`, la PR existe déjà et GitHub n'envoie pas
  `opened` ; la tâche finissait en `needs_decision` alors que l'agent avait livré. Tout push compte, même humain.
- **2026-12-21, audit** — `pull_request.opened` est ignoré si `head.repo` n'est pas le dépôt de la tâche : n'importe qui peut
  ouvrir depuis un fork une PR dont la branche porte le nom d'une branche de tâche.
- **2026-12-21, audit** — Vérification de droits en échec (GitHub injoignable) : toujours aucune tâche et un 202, mais la
  livraison n'est plus enregistrée, donc « Redeliver » depuis GitHub fonctionne. Corps de webhook limité à 25 Mo (413).
- **2026-12-21, audit** — Erreur PostgreSQL de classe 22 (caractère NUL...) → 422 et non 500 ; les textes venus de GitHub
  sont nettoyés au lieu d'être refusés. La `position` d'une nouvelle tâche suit le maximum du projet, tous états confondus
  (remplace la règle de T06), pour qu'une tâche relancée n'ait pas la même position qu'une autre.
- **2026-12-29, correctif** — Image d'agent alignée sur OpenShell : compte `sandbox` (1000:1000, l'ancien compte `node` de
  l'image de base renommé) et espace de travail `/sandbox`, au lieu de `agent` (10001) et `/workspace` (T19). D'après la
  documentation et le code d'OpenShell, Kubernetes ignore `USER`, prend 1000 par défaut et ne monte que `/sandbox` en
  écriture : le `git clone` aurait échoué. Non vérifié sur un vrai gateway.
