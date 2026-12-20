import { declareComponentKeys, useTranslation } from "@/i18n";

/** Placeholder for a screen delivered by a later task. */
export function ComingSoon() {
    const { t } = useTranslation("ComingSoon");
    return <p>{t("text")}</p>;
}

const { i18n } = declareComponentKeys<"text">()("ComingSoon");

export type I18n = typeof i18n;
