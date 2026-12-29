import { oidcSpa } from "oidc-spa/react-spa";
import { z } from "zod";
import { getIsDark } from "@codegouvfr/react-dsfr/useIsDark";
import { $lang } from "@/i18n";
import { authMode, devIdentity } from "@/authMode";

export const { bootstrapOidc, OidcInitializationGate, enforceLogin, getOidc, useOidc } = oidcSpa
    .withExpectedDecodedIdTokenShape({
        decodedIdTokenSchema: z.object({
            sub: z.string(),
            preferred_username: z.string().optional(),
            name: z.string().optional()
        }),
        decodedIdToken_mock: {
            sub: devIdentity.user,
            preferred_username: devIdentity.user
        }
    })
    .createUtils();

const issuerUri = import.meta.env.VITE_OIDC_ISSUER_URI;

bootstrapOidc(
    authMode === "oidc" && issuerUri
        ? {
              implementation: "real",
              issuerUri,
              clientId: import.meta.env.VITE_OIDC_CLIENT_ID,
              extraQueryParams: {
                  get dark() {
                      return getIsDark() ? "true" : "false";
                  },
                  get ui_locales() {
                      return $lang.current;
                  }
              }
          }
        : {
              // Dev mode (or OIDC not configured): a mock session, the API gets X-Dev-* headers.
              implementation: "mock",
              isUserInitiallyLoggedIn: authMode === "dev"
          }
);
