import { createLazyFileRoute } from "@tanstack/react-router";
import { useOidc } from "@/oidc";
import { createKeycloakUtils } from "oidc-spa/keycloak";
import { declareComponentKeys, useLang, useTranslation } from "@/i18n";
import { fr } from "@codegouvfr/react-dsfr";
import { useGetMe } from "@/api";
import { authMode } from "@/authMode";

export const Route = createLazyFileRoute("/account")({
    component: Page
});

function Page() {
    const { t } = useTranslation("AccountPage");
    const me = useGetMe();

    return (
        <>
            <h1 className={fr.cx("fr-h3")}>{me.data?.name ?? t("title")}</h1>
            {me.data && (
                <ul>
                    <li>{t("identifier", { sub: me.data.sub })}</li>
                    <li>
                        {t("teams", {
                            teams: me.data.teams.map(team => team.name).join(", ") || "—"
                        })}
                    </li>
                    {me.data.is_platform_admin && <li>{t("platform admin")}</li>}
                </ul>
            )}
            {authMode === "dev" ? <p>{t("dev mode")}</p> : <KeycloakAccountLink />}
        </>
    );
}

function KeycloakAccountLink() {
    const { t } = useTranslation("AccountPage");
    const { issuerUri, clientId, validRedirectUri } = useOidc({ assert: "user logged in" });
    const { lang } = useLang();

    return (
        <a
            className={fr.cx("fr-link")}
            href={createKeycloakUtils({ issuerUri }).getAccountUrl({
                clientId,
                validRedirectUri,
                locale: lang
            })}
        >
            {t("manage account")}
        </a>
    );
}

const { i18n } = declareComponentKeys<
    | "title"
    | { K: "identifier"; P: { sub: string } }
    | { K: "teams"; P: { teams: string } }
    | "platform admin"
    | "dev mode"
    | "manage account"
>()("AccountPage");

export type I18n = typeof i18n;
