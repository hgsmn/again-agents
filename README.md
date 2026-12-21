# Kit de pilotage Claude Code — agents-platform

Ce kit contient tout ce qu'il faut pour que Claude Code développe la V1 de la plateforme
d'agents de code en autonomie, pendant la nuit, depuis un service VS Code d'Onyxia.

## Contenu

| Fichier | Rôle |
| --- | --- |
| `CLAUDE.md` | Mémoire du projet, lue automatiquement par Claude Code : contexte, environnement Onyxia, stack, règles d'autonomie, boucle de travail |
| `docs/ARCHITECTURE.md` | Résumé du DAT utile au développement |
| `docs/SPEC.md` | Spécification détaillée : données, états, API, scheduler, GitHub, mémoire partagée, front, configuration |
| `docs/PLAN.md` | 33 tâches ordonnées en 11 jalons, avec critères d'acceptation vérifiables |
| `docs/DECISIONS.md` | Décisions tranchées + valeurs par défaut pour les points ouverts |
| `docs/TESTING.md` | Stratégie de test (PostgreSQL CNPG, sans Docker) et scénarios obligatoires |
| `docs/KICKOFF_PROMPT.md` | Prompt pour une session interactive unique |
| `.claude/settings.json` | Permissions : commandes autorisées, `git push` et `.env` interdits |
| `.claude/commands/next-task.md` | Commande `/next-task` : réalise la prochaine tâche de bout en bout |
| `.claude/agents/reviewer.md` | Sous-agent qui relit chaque tâche avant commit |
| `scripts/overnight.sh` | Boucle de sessions Claude Code non interactives jusqu'à la fin du plan |

## Préparer Onyxia

1. Lance un service **VS Code** (Python) avec, dans l'onglet Kubernetes, le rôle **`admin`** sur ton namespace
   (nécessaire pour `helm` et pour créer le cluster PostgreSQL). Si tu veux ouvrir le front depuis ton navigateur,
   active aussi un port personnalisé (5173) dans l'onglet réseau du service.
2. Vérifie que l'opérateur CloudNativePG est installé sur le cluster :
   `kubectl get crd clusters.postgresql.cnpg.io`. S'il ne l'est pas, demande-le aux administrateurs Onyxia
   (ses CRD sont globales au cluster, on ne peut pas l'installer dans un namespace).
3. Vérifie les outils : `python3 --version` (3.12), `node --version` (20+), `helm version`, `kubectl version`.
   Installe `uv` si besoin : `pip install --user uv`.
4. Installe et connecte Claude Code : `npm install -g @anthropic-ai/claude-code`, puis `claude` une première fois.

Docker n'est pas nécessaire : PostgreSQL tourne dans le namespace via CNPG, et les images sont construites par la CI.

## Lancer la nuit

```bash
mkdir agents-platform && cd agents-platform
git init
# copier le contenu du kit ici
git add -A && git commit -m "Kit de pilotage Claude Code"
chmod +x scripts/overnight.sh
scripts/overnight.sh 30
```

La première tâche crée le cluster PostgreSQL (`make db-up`) et les variables de connexion (`make db-env`).
Chaque session repart d'un contexte neuf et reprend là où la précédente s'est arrêtée,
grâce à `docs/PLAN.md`, `docs/PROGRESS.md` et l'historique Git. Le script s'arrête quand tout est coché,
ou après trois sessions sans progrès.

Variante interactive : `claude --permission-mode acceptEdits`, puis coller `docs/KICKOFF_PROMPT.md`.

Si le service VS Code est arrêté pendant la nuit (mise en veille, quota), relance simplement
`scripts/overnight.sh` : le travail reprend à la première tâche non cochée.
Si une commande nécessaire n'est pas dans la liste autorisée, Claude Code la verra refusée et la notera
dans `docs/BLOCKERS.md` : ajoute-la à `.claude/settings.json` pour la nuit suivante.

## Démarrer sur Onyxia

Pour essayer la plateforme dans le service VS Code, avec le runtime simulé (aucun agent réel, aucun appel à GitHub) :

```bash
make setup                 # dépendances backend (uv) et front (npm ci)
make db-up                 # cluster PostgreSQL CNPG dans ton namespace (une fois)
eval "$(make -s db-env)"   # DATABASE_URL et TEST_DATABASE_URL, lues dans le Secret CNPG (ne pas les afficher) ;
                           # facultatif : make dev et make test les calculent eux-mêmes si elles manquent
make dev
```

`make dev` applique les migrations, charge les données de démo (équipe `equipe-demo`, projets « Portail » et
« API Stats », sans rien écraser), puis lance :

| Processus | Port | Rôle |
| --- | --- | --- |
| Orchestrateur (`AUTH_MODE=dev`, `RUNTIME=fake`, `FAKE_SIMULATE_PR=true`) | 8000 | API, scheduler, synchro GitHub simulée |
| Service de mémoire | 8001 | Serveur MCP des agents |
| Front (Vite, `0.0.0.0`) | 5173 | Kanbans, caverne, mémoire ; relaie `/api` vers le port 8000 |

Seul le port 5173 doit être ouvert : le front appelle l'API par le même domaine. En mode dev, l'identité vient des
variables `VITE_DEV_USER` et `VITE_DEV_GROUPS` du front (`dev-user`, groupe `equipe-demo` par défaut).

Les tâches « À faire » des données de démo démarrent dès le lancement, et un projet exécute au plus 3 tâches à la fois :
dans « Portail », déjà plein, une nouvelle tâche attend qu'une place se libère ; dans « API Stats », elle démarre en
quelques secondes. Le runtime simulé « travaille » 20 s
(`FAKE_RUN_SECONDS`), ouvre une PR fictive (colonne En review), la fusionne 30 s plus tard (`FAKE_MERGE_SECONDS`)
et la tâche passe à Terminé, avec un épisode dans la mémoire du projet. `/cave?demo=1` montre la caverne sans backend.

**Ouvrir le front depuis ton navigateur**, au choix :

- *Port personnalisé Onyxia* : active le port 5173 dans l'onglet réseau du service, puis indique à Vite le domaine
  de l'URL obtenue (Vite refuse sinon la requête avec une erreur 403 « host is not allowed ») :
  `DEV_ALLOWED_HOSTS=.<domaine-de-l-url> make dev` (le point initial accepte tous les sous-domaines). Le
  rechargement à chaud peut ne pas traverser l'ingress : recharge la page après une modification.
- *`kubectl port-forward`* depuis ton poste, avec un `kubectl` configuré sur le namespace :
  `kubectl port-forward pod/<pod-du-service-vscode> 5173:5173`, puis http://localhost:5173.

Pour vérifier le même parcours sans navigateur : `make test` contient le scénario `tests/test_demo_scenario.py`
(tâche créée par l'API → `todo → running → review → done` avec le fake, puis épisode en mémoire).

## Déployer sur Onyxia (images de la CI)

Après un `git push` sur `main`, `.github/workflows/images.yml` publie les images
`ghcr.io/<owner>/agents-platform-{backend,frontend,agent}` (tags `main`, `latest`, `sha-<court>`). Si le dépôt est
privé, rends les paquets publics sur GitHub ou ajoute un `imagePullSecrets` au chart. Puis, depuis le service VS Code :

```bash
make db-up        # si la base agents-pg n'existe pas encore
make dev-deploy   # chart deploy/helm/agents-platform avec deploy/dev/values.yaml (runtime simulé, AUTH_MODE=dev)
kubectl port-forward svc/agents-platform 8000:80 &           # API : curl http://localhost:8000/healthz
kubectl port-forward svc/agents-platform-frontend 8080:80 &  # front : http://localhost:8080
```

Les valeurs de dev appliquent les migrations et les données de démo dans des initContainers, sans Secret à créer
(tout est simulé), sans ingress ni NetworkPolicy. Pour un vrai déploiement, partir de
`deploy/helm/agents-platform/values.yaml` (commenté) et de `docs/OPENSHELL_INTEGRATION.md`.

## Au réveil

1. `docs/PROGRESS.md` : bilan de la nuit.
2. `docs/BLOCKERS.md` et la section « Décisions prises pendant le dev » de `docs/DECISIONS.md` : ce qu'il faut valider.
3. `git log --oneline` : un commit par tâche.
4. `eval "$(make -s db-env)" && make dev`, puis le port 5173 : kanbans de démo, mémoire et vue jeu, avec le runtime
   simulé (voir « Démarrer sur Onyxia »).

## Ce que la nuit ne peut pas faire

- Brancher le vrai OpenShell, LiteLLM et la GitHub App : il faut le cluster cible et les credentials.
  Le code d'intégration est écrit et testé avec des mocks ; `docs/OPENSHELL_INTEGRATION.md` liste ce qui reste à valider.
- Construire les images : c'est le rôle de la CI (`.github/workflows/images.yml`), après un `git push` que tu feras toi-même.
- MCPoral : non prioritaire, seuls un port et un fake sont prévus ; la plateforme fonctionne sans.
