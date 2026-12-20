# Front de la plateforme d'agents

Fork de [vite-insee-starter](https://github.com/InseeFrLab/vite-insee-starter) : React, TypeScript, Vite,
TanStack Router, react-query, oidc-spa, Orval, DSFR/MUI, i18nifty, vite-envs.

## Commandes

| Commande                                      | Effet                                                                                     |
| --------------------------------------------- | ----------------------------------------------------------------------------------------- |
| `npm ci`                                      | Installe les dépendances (lockfile `package-lock.json`)                                   |
| `npm run dev`                                 | Serveur Vite ; `/api` est relayé vers `API_PROXY_TARGET` (défaut `http://localhost:8000`) |
| `npm run lint` / `npm run build` / `npm test` | ESLint, build de production, tests vitest                                                 |
| `make api-client` (racine)                    | Exporte l'OpenAPI du backend dans `openapi.json` puis régénère `src/api/client.gen.ts`    |

`openapi.json` et `src/api/client.gen.ts` sont générés mais versionnés : le front se construit sans backend.
Ne les modifiez pas à la main.

## Variables (`.env`, surchargées au démarrage du conteneur par vite-envs)

| Variable                                             | Rôle                                                                                                                               |
| ---------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `VITE_API_URL`                                       | URL de base de l'API ; vide = même origine (ingress ou proxy Vite)                                                                 |
| `VITE_AUTH_MODE`                                     | `oidc` (défaut) ou `dev` : envoie `X-Dev-User`/`X-Dev-Groups`/`X-Dev-Admin` au lieu d'un jeton (backend `AUTH_MODE=dev` seulement) |
| `VITE_DEV_USER`, `VITE_DEV_GROUPS`, `VITE_DEV_ADMIN` | Identité simulée en mode `dev` (groupes séparés par des virgules)                                                                  |
| `VITE_OIDC_ISSUER_URI`, `VITE_OIDC_CLIENT_ID`        | Fournisseur OIDC ; sans issuer, oidc-spa est simulé                                                                                |

Les surcharges locales vont dans `.env.local` (ignoré par Git), par exemple `VITE_AUTH_MODE=dev`.
