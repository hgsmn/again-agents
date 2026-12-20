import { declareComponentKeys, useTranslation } from "@/i18n";
import type { ProvisioningStatus, RunStatus, TaskStatus } from "@/api";

export function useTaskStatusLabel(): (status: TaskStatus) => string {
    const { t } = useTranslation("TaskStatus");
    return status => t(status);
}

export function useProvisioningStatusLabel(): (status: ProvisioningStatus) => string {
    const { t } = useTranslation("ProvisioningStatus");
    return status => t(status);
}

const RUN_STATUSES: readonly string[] = [
    "creating",
    "running",
    "succeeded",
    "failed",
    "lost",
    "timeout",
    "deleted"
];

export function useRunStatusLabel(): (status: string) => string {
    const { t } = useTranslation("RunStatus");
    // Unknown statuses (newer backend) are shown as is.
    return status => (RUN_STATUSES.includes(status) ? t(status as RunStatus) : status);
}

const { i18n: i18nTaskStatus } = declareComponentKeys<TaskStatus>()("TaskStatus");
const { i18n: i18nProvisioningStatus } =
    declareComponentKeys<ProvisioningStatus>()("ProvisioningStatus");
const { i18n: i18nRunStatus } = declareComponentKeys<RunStatus>()("RunStatus");

export type I18n = typeof i18nTaskStatus | typeof i18nProvisioningStatus | typeof i18nRunStatus;
