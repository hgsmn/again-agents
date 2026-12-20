import { createFileRoute } from "@tanstack/react-router";
import { fr } from "@codegouvfr/react-dsfr";
import { enforceLogin } from "@/oidc";
import { CaveView } from "@/components/cave/CaveView";
import { validateCaveSearch } from "@/components/cave/caveSearch";
import { declareComponentKeys, useTranslation } from "@/i18n";

export const Route = createFileRoute("/cave")({
    beforeLoad: enforceLogin,
    validateSearch: validateCaveSearch,
    component: CavePage
});

function CavePage() {
    const { t } = useTranslation("CavePage");
    const { demo } = Route.useSearch();

    return (
        <>
            <h1 className={fr.cx("fr-h3")}>{t("title")}</h1>
            <CaveView demo={demo === true} />
        </>
    );
}

const { i18n } = declareComponentKeys<"title">()("CavePage");

export type I18n = typeof i18n;
