import { createLazyFileRoute } from "@tanstack/react-router";
import { declareComponentKeys, useTranslation } from "@/i18n";

export const Route = createLazyFileRoute("/")({
    component: Page
});

function Page() {
    const { t } = useTranslation("HomePage");

    return <h1>{t("title")}</h1>;
}

const { i18n } = declareComponentKeys<"title">()("HomePage");

export type I18n = typeof i18n;
