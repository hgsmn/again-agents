import { apiErrorCode, apiErrorMessage } from "@/api/errors";
import { declareComponentKeys, useTranslation } from "@/i18n";
import type { MemoryKind, MemorySourceKind, MemoryStatus } from "@/api";

export function useMemoryKindLabel(): (kind: MemoryKind) => string {
    const { t } = useTranslation("MemoryKind");
    return kind => t(kind);
}

export function useMemoryStatusLabel(): (status: MemoryStatus) => string {
    const { t } = useTranslation("MemoryStatus");
    return status => t(status);
}

export function useMemorySourceLabel(): (source: MemorySourceKind) => string {
    const { t } = useTranslation("MemorySource");
    return source => t(source);
}

const TRANSLATED_ERRORS = ["secret_detected", "invalid_memory_change", "validation_error"] as const;
type TranslatedError = (typeof TRANSLATED_ERRORS)[number];

/** Message for a refused memory write: the codes a human meets are translated, others keep the API message. */
export function useMemoryErrorMessage(): (error: unknown) => string {
    const { t } = useTranslation("MemoryError");
    return error => {
        const code = apiErrorCode(error);
        if (TRANSLATED_ERRORS.includes(code as TranslatedError)) return t(code as TranslatedError);
        return apiErrorMessage(error) ?? t("fallback");
    };
}

const { i18n: i18nKind } = declareComponentKeys<MemoryKind>()("MemoryKind");
const { i18n: i18nStatus } = declareComponentKeys<MemoryStatus>()("MemoryStatus");
const { i18n: i18nSource } = declareComponentKeys<MemorySourceKind>()("MemorySource");

const { i18n: i18nError } = declareComponentKeys<TranslatedError | "fallback">()("MemoryError");

export type I18n = typeof i18nKind | typeof i18nStatus | typeof i18nSource | typeof i18nError;
