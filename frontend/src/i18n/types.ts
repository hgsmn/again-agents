import type { GenericTranslations } from "i18nifty";

//List the languages you with to support
export const languages = ["en", "fr"] as const;

//If the user's browser language doesn't match any
//of the languages above specify the language to fallback to:
export const fallbackLanguage = "fr";

export type Language = (typeof languages)[number];

export type ComponentKey =
    | import("@/components/Header/Header").I18n
    | import("@/components/Header/AuthButtons").I18n
    | import("@/components/Footer").I18n
    | import("@/components/AutoLogoutWarningOverlay").I18n
    | import("@/routes/index.lazy").I18n
    | import("@/routes/account.lazy").I18n
    | import("@/routes/__root").I18n
    | import("@/components/labels").I18n
    | import("@/components/Header/ProjectSelect").I18n
    | import("@/components/projects/ProjectCard").I18n
    | import("@/components/projects/ProjectList").I18n
    | import("@/components/projects/ProjectLayout").I18n
    | import("@/components/board/Board").I18n
    | import("@/components/board/TaskCard").I18n
    | import("@/components/board/NewTaskDialog").I18n
    | import("@/components/board/RelaunchDialog").I18n
    | import("@/components/board/TaskDetailPanel").I18n
    | import("@/components/cave/CaveView").I18n
    | import("@/components/memory/labels").I18n
    | import("@/components/memory/MemoryScreen").I18n
    | import("@/components/memory/EntryCard").I18n
    | import("@/components/memory/EntryDialog").I18n
    | import("@/components/memory/ProposedBadge").I18n
    | import("@/routes/cave").I18n;

export type Translations<L extends Language> = GenericTranslations<
    ComponentKey,
    Language,
    typeof fallbackLanguage,
    L
>;
