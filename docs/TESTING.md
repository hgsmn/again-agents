# Stratégie de test

## Principes

- Chaque tâche du plan livre ses tests. Une tâche sans test n'est pas terminée.
- Aucun appel réseau réel : GitHub, LiteLLM, IdP et OpenShell passent par des fakes
  ou par `respx` (mock httpx).
- La base est un vrai PostgreSQL : le scheduler repose sur `FOR UPDATE SKIP LOCKED`
  et les verrous consultatifs, que SQLite ne sait pas faire.
- Les tests doivent tenir en moins de 2 minutes au total en local.

## Backend

| Niveau | Outil | Portée |
| --- | --- | --- |
| Unitaire | pytest | Domaine (transitions, visibilité, nommage), rendu des prompts et policies, calcul d'`activity`, garde-fous de la mémoire |
| Base | pytest + Postgres | Migrations, numérotation concurrente, scheduler et réconciliateur |
| API | pytest + `httpx.AsyncClient` (ASGI) | Chaque endpoint : cas nominal, 401, 404 inter-équipes, 409 et 422 |
| Adaptateurs | pytest + respx | Client GitHub, admin LiteLLM, JWKS |
| Service de mémoire | pytest + client MCP | Outils MCP, authentification par jeton, isolement entre projets et équipes |
| Intégration | pytest | Scénarios complets avec `FakeRuntime` et `FakeGitHub` |

### Postgres en test

Pas de Docker sur Onyxia : les tests utilisent le cluster CloudNativePG du namespace.

1. `make db-up` (une fois), puis `eval "$(make -s db-env)"` pour définir `TEST_DATABASE_URL`.
2. La fixture de session crée un schéma `test_<uuid court>`, y applique les migrations, règle `search_path`
   sur ce schéma pour toutes les connexions de test, et le supprime à la fin (même en cas d'échec).
3. Chaque test tourne dans une transaction annulée à la fin ; les tests de concurrence (plusieurs connexions)
   utilisent des données préfixées et nettoient derrière eux.
4. Sans `TEST_DATABASE_URL`, la session de test s'arrête avec un message qui renvoie à `make db-env`.

En CI (GitHub Actions), `TEST_DATABASE_URL` pointe vers un service conteneur `postgres:16` : même code, même fixture.

### Fixtures communes (`backend/tests/conftest.py`)

- `db_session`, `app_client` (application avec runtime, GitHub et provisioning en fake) ;
- `make_user(groups=[...], admin=False)` : produit les en-têtes du mode dev, ou un JWT signé pour les tests d'auth ;
- `team_factory`, `project_factory`, `task_factory` ;
- `fake_runtime`, `fake_github`, `fake_provisioner`, accessibles pour forcer des états et inspecter les appels.

### Scénarios d'intégration obligatoires

1. Tâche créée dans le kanban → `running` → PR simulée → `review` → fusion → `done` → sandbox supprimée.
2. Issue labellisée par un mainteneur → tâche → exécution → PR → `done` ; labels `agent:*` et commentaires dans `fake_github`.
3. Issue labellisée par un utilisateur sans droit d'écriture → aucune tâche.
4. Exécution en échec → `needs_decision` → relance avec retour → nouvelle exécution (`attempt = 2`) dont le prompt contient le retour.
5. Utilisateur de l'équipe B : 404 sur toutes les ressources de l'équipe A, et rien de l'équipe A dans les listes.
6. Agent du projet A : `memory_write` crée une entrée `proposed` ; elle n'apparaît pas dans le prompt suivant tant qu'un humain ne l'a pas approuvée ; après approbation, elle y apparaît ; le jeton du projet B ne la voit pas.
7. PR fusionnée → épisode `approved` dans la mémoire du projet.

## Front

| Niveau | Outil | Portée |
| --- | --- | --- |
| Unitaire | vitest | `boardRules.ts` (colonnes, cibles autorisées), `caveModel.ts` (ajout, retrait, interpolation) |
| Composants | vitest + Testing Library | Liste des projets, carte, formulaire de création, dialogue de relance, écran Mémoire |

Les réponses d'API sont mockées au niveau du client généré par Orval (ou avec MSW si le starter l'utilise déjà).
Pas de test du rendu PixiJS lui-même : la logique vit dans `caveModel.ts`.

## Commandes

```bash
make test         # backend
make test-front   # front
make lint         # ruff, mypy, eslint
```
