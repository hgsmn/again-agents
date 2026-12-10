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

## Au réveil

1. `docs/PROGRESS.md` : bilan de la nuit.
2. `docs/BLOCKERS.md` et la section « Décisions prises pendant le dev » de `docs/DECISIONS.md` : ce qu'il faut valider.
3. `git log --oneline` : un commit par tâche.
4. `eval "$(make -s db-env)" && make dev`, puis le port 5173 : kanbans de démo, mémoire et vue jeu, avec le runtime simulé.

## Ce que la nuit ne peut pas faire

- Brancher le vrai OpenShell, LiteLLM et la GitHub App : il faut le cluster cible et les credentials.
  Le code d'intégration est écrit et testé avec des mocks ; `docs/OPENSHELL_INTEGRATION.md` listera ce qui reste à valider.
- Construire les images : c'est le rôle de la CI (`.github/workflows/images.yml`), après un `git push` que tu feras toi-même.
- MCPoral : non prioritaire, seuls un port et un fake sont prévus ; la plateforme fonctionne sans.
