# Intégration OpenShell

État au 2026-12-21 (T29). Le code a été écrit contre le SDK Python `openshell` **0.1.13** (PyPI,
dépôt `ai-openshell/sdk-python`) et le proto `openshell.v1` du dépôt OpenShell (commit du 2026-12-19).
Aucun test ne joint un vrai gateway : les tests (`backend/tests/test_openshell.py`) construisent les
vrais messages protobuf du SDK et remplacent le stub gRPC par un faux.

## Ce que fait la plateforme

| Port | Appel gateway | Remarques |
| --- | --- | --- |
| `SandboxRuntime.create` | `CreateSandbox` | `spec.template.image`, `spec.command`, `spec.environment`, `spec.providers`, `spec.policy` (YAML converti), `spec.restart_policy = NEVER`, `labels` |
| `SandboxRuntime.get_state` | `GetSandbox` | `status.phase` (+ `exit_code` pour `STOPPED`) ; `NOT_FOUND` → `lost` |
| `SandboxRuntime.delete` | `DeleteSandbox(allow_missing=true)` | délai de 120 s (`OPENSHELL_DELETE_TIMEOUT_SECONDS`) |
| `SandboxRuntime.list` | `ListSandboxes` | sélecteur `clé=valeur,…`, toutes les pages |
| `OpenShellAdmin.ensure_workspace` | `GetWorkspace`, `CreateWorkspace`, `GetCurrentUser`, `AddWorkspaceMember(ADMIN)` | `ALREADY_EXISTS` = succès |
| `OpenShellAdmin.provider_exists` | `GetProvider` | |
| `OpenShellAdmin.ensure_provider` (LLM, mémoire, MCPoral) | `CreateProvider`, sinon `UpdateProvider` | une credential, nommée comme la variable lue par l'agent |
| `OpenShellAdmin.ensure_provider` (GitHub) | `CreateProvider` (sans credential), `ConfigureProviderRefresh(GITHUB_APP_INSTALLATION)`, `RotateProviderCredential` (statut vérifié) | clé privée de l'App envoyée en `secret_material_keys` ; profil sans endpoint, lié au dépôt de la tâche par `credential_binding` dans la policy |

Correspondance des phases : `PROVISIONING`, `STARTING`, `UNSPECIFIED` → `creating` ; `READY`, `UNKNOWN`,
`STOPPING` → `running` ; `COMPLETED` → `succeeded` ; `ERROR` → `failed` ; `STOPPED` → `succeeded` si
`exit_code = 0`, sinon `failed` ; `DELETING`, `SUSPENDING`, `SUSPENDED` et toute phase inconnue → `lost`.

Authentification : `ClientCredentialsAuth` du SDK (`OPENSHELL_OIDC_ISSUER`, `OPENSHELL_CLIENT_ID`,
`OPENSHELL_CLIENT_SECRET`, `OPENSHELL_OIDC_AUDIENCE` facultatif) sur un canal TLS vers `OPENSHELL_GATEWAY`
(`hôte:port`), avec la CA système ou `OPENSHELL_CA_FILE`.

## Prérequis côté OpenShell (opérateur)

1. Un client OIDC de service pour l'orchestrateur, autorisé à créer des workspaces (rôle de plateforme),
   ou des workspaces d'équipe créés à l'avance avec l'orchestrateur comme administrateur.
2. Les profils de providers de `deploy/openshell/profiles/`, adaptés (hôtes, chemins des binaires) puis
   importés au niveau plateforme :

   ```shell
   openshell profile lint -f deploy/openshell/profiles/agents-llm.yaml
   openshell profile import --from deploy/openshell/profiles --global
   ```

   Un profil lie la credential à ses hôtes : la plateforme n'envoie pas l'hôte du `ProviderSpec`, c'est le
   profil qui fait foi. Les identifiants sont réglables (`OPENSHELL_PROFILE_LLM`, `…_MEMORY`, `…_MCP`,
   `…_GITHUB`).
3. Une GitHub App installée sur les dépôts des projets, avec `GITHUB_APP_CLIENT_ID` (ou `GITHUB_APP_ID`) et
   `GITHUB_APP_PRIVATE_KEY` fournis à l'orchestrateur.
4. L'image d'agent (`agent-image/`) accessible au cluster. Sur Kubernetes, OpenShell exécute l'agent en 1000:1000 et
   monte l'espace de travail sur `/sandbox` : l'image utilise ce compte et ce répertoire. Si le gateway règle
   `sandbox_uid` / `sandbox_gid`, ou sur OpenShift, l'UID n'a pas de compte dans l'image : à tester.

## Reste à valider sur un vrai cluster

- [ ] Création d'un workspace par un client de service, et adhésion de ce client : rôle de plateforme
      nécessaire ? le créateur est-il déjà membre (l'appel `AddWorkspaceMember` renvoie alors `ALREADY_EXISTS`) ?
- [ ] La policy convertie par `policy_to_proto` est acceptée telle quelle (validation du gateway, noms des
      champs, `landlock.compatibility: best_effort`, `process.run_as_user: sandbox`).
- [ ] Les profils importés contribuent leurs endpoints à la policy de chaque sandbox : vérifier que la
      combinaison reste celle attendue (`openshell sandbox get <nom> --policy-only`).
- [ ] Credentials : placeholders reçus dans `LLM_API_KEY`, `MEMORY_TOKEN`, `MCP_TOKEN`, `GH_TOKEN`,
      résolus par le proxy vers LiteLLM, la mémoire (HTTP en clair sur le port 80 du Service) et GitHub.
      La doc OpenShell indique que l'en-tête `Authorization: Basic` utilisé par git (`gh auth setup-git`)
      est décodé et résolu : à confirmer pour un push.
- [ ] `credential_binding` accepté pour une credential **rafraîchie** par le gateway (la doc le décrit pour les
      credentials statiques) ; sinon, repli : profil GitHub avec endpoints, en acceptant que le jeton serve sur
      tous les dépôts du projet.
- [ ] Ajout d'un dépôt à un projet : la reconfiguration du refresh GitHub retire leur jeton aux sandboxes en
      cours ; mesurer l'effet (push refusé → tâche `needs_decision`) et, si besoin, ne reconfigurer que si la
      liste des dépôts change.
- [ ] Provider GitHub : `client_id` accepté avec l'identifiant numérique de l'App si `GITHUB_APP_CLIENT_ID`
      est vide ; jeton émis par `RotateProviderCredential` ; mise à jour des dépôts par un nouvel appel à
      `ConfigureProviderRefresh` sur un provider existant.
- [ ] Phases réelles d'une exécution : `PROVISIONING` → `READY` → `COMPLETED`/`ERROR` avec
      `restart_policy = NEVER` ; comportement de `UNKNOWN` lors d'un redémarrage du gateway.
- [ ] `DeleteSandbox` sur Kubernetes : délai réel avant la réponse (120 s configurés).
- [ ] Noms de sandbox et valeurs de labels acceptés (UUID, `task-<id>-a<n>`).
- [ ] LiteLLM (T18) : chemins `/key/generate`, `/key/info`, `/key/delete` et format des erreurs sur la
      version déployée.
- [ ] Label des namespaces de workspaces OpenShell, utilisé par la NetworkPolicy du service de mémoire
      (`networkPolicy.sandboxNamespaces` du chart, `openshell.io/workspace: "true"` par défaut, supposé).
- [ ] Compatibilité de version : SDK et gateway de la même version d'OpenShell ; épinglage à revoir
      (`openshell>=0.1.13,<0.2`).
