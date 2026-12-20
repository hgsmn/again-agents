import { declareComponentKeys, useTranslation } from "@/i18n";
import type { ProvisioningStatus, TaskStatus } from "@/api";

/** Board columns, in display order (SPEC §8.2); `cancelled` lives in a collapsible panel. */
export const BOARD_STATUSES = [
    "todo",
    "running",
    "review",
    "needs_decision",
    "done"
] as const satisfies readonly TaskStatus[];

export function useTaskStatusLabel(): (status: TaskStatus) => string {
    const { t } = useTranslation("TaskStatus");
    return status => t(status);
}

export function useProvisioningStatusLabel(): (status: ProvisioningStatus) => string {
    const { t } = useTranslation("ProvisioningStatus");
    return status => t(status);
}

const { i18n: i18nTaskStatus } = declareComponentKeys<TaskStatus>()("TaskStatus");
const { i18n: i18nProvisioningStatus } =
    declareComponentKeys<ProvisioningStatus>()("ProvisioningStatus");

export type I18n = typeof i18nTaskStatus | typeof i18nProvisioningStatus;
