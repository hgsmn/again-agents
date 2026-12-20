import { useListMemoryEntries } from "@/api";
import { declareComponentKeys, useTranslation } from "@/i18n";

/** Polled less often than the board: proposals are not urgent. */
export const PROPOSED_REFRESH_MS = 30_000;

/** Number of memory proposals waiting for a human, on the project's Memory tab (SPEC §8.4). */
export function ProposedBadge(props: { projectId: string }) {
    const { t } = useTranslation("ProposedBadge");
    const proposed = useListMemoryEntries(
        props.projectId,
        { status: ["proposed"] },
        { query: { refetchInterval: PROPOSED_REFRESH_MS, select: entries => entries.length } }
    );
    const count = proposed.data ?? 0;
    if (count === 0) return null;
    return (
        <>
            <span
                className="fr-badge fr-badge--sm fr-badge--new fr-badge--no-icon fr-ml-1v"
                aria-hidden="true"
            >
                {count}
            </span>
            <span className="fr-sr-only">{`, ${t("label", { count })}`}</span>
        </>
    );
}

const { i18n } = declareComponentKeys<{ K: "label"; P: { count: number } }>()("ProposedBadge");

export type I18n = typeof i18n;
