import { createLazyFileRoute } from "@tanstack/react-router";
import { fr } from "@codegouvfr/react-dsfr";
import { declareComponentKeys, useTranslation } from "@/i18n";
import { ProjectList } from "@/components/projects/ProjectList";

export const Route = createLazyFileRoute("/")({
    component: Page
});

function Page() {
    const { t } = useTranslation("HomePage");

    return (
        <>
            <h1 className={fr.cx("fr-h3")}>{t("title")}</h1>
            <ProjectList />
        </>
    );
}

const { i18n } = declareComponentKeys<"title">()("HomePage");

export type I18n = typeof i18n;
