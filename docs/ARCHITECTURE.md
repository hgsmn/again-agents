# Architecture — résumé pour le développement

Version complète : document d'architecture (DAT) « Plateforme d'agents de code autonomes
sur Kubernetes ». Ce fichier en garde ce qui sert pour coder.

## Principe

Chaque tâche d'un kanban s'exécute dans **sa propre sandbox OpenShell**. L'agent
(Claude Code, Codex, OpenCode…) n'a aucun accès réseau direct et ne voit aucun secret :
tout passe par le **superviseur OpenShell**, qui applique la policy et injecte les
credentials uniquement vers les destinations prévues.

```
 Front (vite-insee-starter, OIDC)
        │  Bearer JWT, polling
        ▼
 Orchestrateur (FastAPI + Postgres)  ◄──── webhooks GitHub (issues, pull_request)
        │  SDK / CLI OpenShell                │
        ▼                                     │ API GitHub (labels, commentaires)
 Gateway OpenShell (workspaces, policies, providers)
        │
        ▼
 Sandbox (namespace du workspace)
   ├─ pod superviseur : proxy, policies, injection de credentials
   └─ pod workload    : agent  ──►  (via superviseur uniquement)
                                     ├─ LiteLLM  (AI gateway, clé virtuelle par projet)
                                     ├─ Service de mémoire (MCP, jeton par projet)
                                     ├─ MCPoral  (MCP gateway, optionnel, non prioritaire)
                                     ├─ GitHub   (GitHub App, dépôts du projet)
                                     └─ miroir de paquets (lecture seule)
```

## Composants

| Composant | Rôle | Dans ce dépôt ? |
| --- | --- | --- |
| OpenShell + Agent Sandbox + Cilium | Isolation, policies, credentials | Non (prérequis cluster). On fournit l'adaptateur et les templates de policy. |
| LiteLLM | AI gateway | Non (existant). On fournit un adaptateur d'admin pour créer les clés virtuelles. |
| MCPoral | MCP gateway interne, peu d'outils | Non (existant). Non prioritaire : port + fake, désactivé par défaut. |
| Service de mémoire | Mémoire partagée par projet, exposée aux agents en MCP | **Oui** (`backend/app/memory*`), process séparé de l'orchestrateur |
| Orchestrateur | Projets, kanbans, scheduler, réconciliation, synchro GitHub, API | **Oui** (`backend/`) |
| Front | Kanban par projet + vue jeu | **Oui** (`frontend/`) |
| Image d'agent | Image exécutée dans la sandbox, avec le runner | **Oui** (`agent-image/`) |
| Déploiement | Helm, kind | **Oui** (`deploy/`) |

## Modèle d'organisation

- **Équipe** = groupe Keycloak = **un workspace OpenShell** (donc un namespace).
- **Projet** = un ou plusieurs dépôts GitHub + un kanban + un budget + une limite de
  sandboxes simultanées. Plusieurs projets par équipe.
- **Tâche** = une carte, qui cible **un seul** dépôt du projet = une sandbox par tentative.

## Sécurité (ce qui contraint le code)

- L'orchestrateur s'authentifie auprès d'OpenShell comme **client OIDC de service**
  (client credentials) et agit dans les workspaces dont il est membre.
- Les utilisateurs s'authentifient sur le front via OIDC (oidc-spa). L'API valide le JWT
  et **filtre tout** selon l'appartenance aux équipes (claim `groups`).
- Credentials par projet, créés comme **providers OpenShell** :
  clé virtuelle LiteLLM, jeton MCPoral, GitHub App (`github_app_installation`,
  `repository_ids` du projet, permissions `contents:write`, `pull_requests:write`).
- La mémoire partagée est un **service séparé** (serveur MCP sur PostgreSQL) : c'est la seule partie de la plateforme
  que les sandboxes peuvent joindre, avec un jeton par projet injecté par OpenShell. Les entrées écrites par un agent
  restent `proposed` jusqu'à validation humaine, pour éviter l'empoisonnement de la mémoire.
- L'agent ne parle **pas** à l'orchestrateur en V1. L'orchestrateur suit l'agent par :
  le statut de la sandbox (OpenShell), et les webhooks GitHub (PR ouverte sur la branche
  `agent/task-<id>`).
- Les droits « issues » de la GitHub App ne servent qu'à l'orchestrateur, jamais à l'agent.
- Une issue ne déclenche un agent que si le label `agent` est posé par quelqu'un ayant
  les droits d'écriture sur le dépôt (contenu d'issue = entrée non fiable).

## Environnement de développement

Onyxia (service VS Code dans le namespace de l'utilisateur), sans Docker. PostgreSQL via CloudNativePG dans le
namespace ; images construites par la CI ; démo déployée dans le namespace avec le runtime simulé.

## Ce qui est hors V1

OpenViking comme moteur de mémoire, recherche sémantique, SPIFFE / token exchange, mTLS, propagation de l'identité de l'humain jusqu'aux outils,
agents qui créent des tâches, synchro GitHub Projects, déclencheurs Slack/Jira, SSE.
