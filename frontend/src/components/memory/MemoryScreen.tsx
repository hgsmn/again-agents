import { useEffect, useState } from "react";
import { keepPreviousData } from "@tanstack/react-query";
import { Alert } from "@codegouvfr/react-dsfr/Alert";
import { Button } from "@codegouvfr/react-dsfr/Button";
import { Checkbox } from "@codegouvfr/react-dsfr/Checkbox";
import { Input } from "@codegouvfr/react-dsfr/Input";
import { Select } from "@codegouvfr/react-dsfr/Select";
import { fr } from "@codegouvfr/react-dsfr";
import { useListMemoryEntries, type MemoryEntryOut, type MemoryKind, type MemoryStatus } from "@/api";
import { apiErrorMessage } from "@/api/errors";
import { declareComponentKeys, useTranslation } from "@/i18n";
import { tss } from "@/tss";
import { EntryCard } from "./EntryCard";
import { EntryDialog, type EntryDialogMode } from "./EntryDialog";
import { useMemoryKindLabel, useMemoryStatusLabel } from "./labels";
import { ALL_KINDS, ALL_STATUSES, DEFAULT_STATUSES, sortEntries } from "./memoryRules";

const SEARCH_DEBOUNCE_MS = 300;
/** The API refuses a longer `q` (422). */
const SEARCH_MAX = 200;

function useDebounced<T>(value: T, delayMs: number): T {
    const [debounced, setDebounced] = useState(value);
    useEffect(() => {
        const timer = setTimeout(() => setDebounced(value), delayMs);
        return () => clearTimeout(timer);
    }, [value, delayMs]);
    return debounced;
}

/** Project memory (SPEC §8.4): filters, proposals first, approve / edit / promote / archive, manual entries. */
export function MemoryScreen(props: { projectId: string }) {
    const { projectId } = props;
    const { t } = useTranslation("MemoryScreen");
    const kindLabel = useMemoryKindLabel();
    const statusLabel = useMemoryStatusLabel();
    const { classes } = useStyles();

    const [statuses, setStatuses] = useState<MemoryStatus[]>([...DEFAULT_STATUSES]);
    const [kind, setKind] = useState<MemoryKind | "">("");
    const [search, setSearch] = useState("");
    const q = useDebounced(search.trim(), SEARCH_DEBOUNCE_MS);
    const [dialog, setDialog] = useState<EntryDialogMode>();

    const entries = useListMemoryEntries(
        projectId,
        { status: statuses, kind: kind || undefined, q: q || undefined },
        // Keep the current list on screen while another filter loads.
        { query: { placeholderData: keepPreviousData } }
    );

    const toggleStatus = (status: MemoryStatus, checked: boolean) =>
        setStatuses(current => {
            const next = checked ? [...current, status] : current.filter(value => value !== status);
            // At least one status: an empty filter would mean the API default, which is confusing.
            return next.length === 0 ? current : ALL_STATUSES.filter(value => next.includes(value));
        });

    return (
        <>
            <div className={classes.toolbar}>
                <Button iconId="fr-icon-add-line" onClick={() => setDialog({ kind: "create" })}>
                    {t("new entry")}
                </Button>
            </div>
            <div className={classes.filters} role="search" aria-label={t("filters")}>
                <Checkbox
                    legend={t("status")}
                    orientation="horizontal"
                    small
                    options={ALL_STATUSES.map(status => ({
                        label: statusLabel(status),
                        nativeInputProps: {
                            name: "memory-status",
                            value: status,
                            checked: statuses.includes(status),
                            onChange: event => toggleStatus(status, event.target.checked)
                        }
                    }))}
                />
                <Select
                    label={t("kind")}
                    nativeSelectProps={{
                        value: kind,
                        onChange: event => setKind(event.target.value as MemoryKind | "")
                    }}
                >
                    <option value="">{t("all kinds")}</option>
                    {ALL_KINDS.map(value => (
                        <option key={value} value={value}>
                            {kindLabel(value)}
                        </option>
                    ))}
                </Select>
                <Input
                    label={t("search")}
                    nativeInputProps={{
                        type: "search",
                        value: search,
                        maxLength: SEARCH_MAX,
                        onChange: event => setSearch(event.target.value)
                    }}
                />
            </div>

            {entries.isPending && <p role="status">{t("loading")}</p>}
            {entries.isError && (
                <Alert
                    severity="error"
                    small
                    title={t("error")}
                    description={apiErrorMessage(entries.error) ?? ""}
                />
            )}
            {entries.data &&
                (entries.data.length === 0 ? (
                    <p>{t("empty")}</p>
                ) : (
                    <ul className={classes.list} aria-label={t("entries")}>
                        {sortEntries(entries.data).map(entry => (
                            <li key={entry.id}>
                                <EntryCard
                                    entry={entry}
                                    projectId={projectId}
                                    onEdit={(target: MemoryEntryOut, approve: boolean) =>
                                        setDialog({ kind: "edit", entry: target, approve })
                                    }
                                />
                            </li>
                        ))}
                    </ul>
                ))}

            <EntryDialog projectId={projectId} mode={dialog} onClose={() => setDialog(undefined)} />
        </>
    );
}

const useStyles = tss.withName({ MemoryScreen }).create(() => ({
    toolbar: {
        display: "flex",
        justifyContent: "flex-end",
        ...fr.spacing("margin", { bottom: "4v" })
    },
    filters: {
        display: "grid",
        gridTemplateColumns: "minmax(18rem, 2fr) minmax(10rem, 1fr) minmax(12rem, 1.5fr)",
        gap: fr.spacing("4v"),
        alignItems: "start",
        "@media (max-width: 48em)": { gridTemplateColumns: "1fr" }
    },
    list: {
        listStyle: "none",
        padding: 0,
        display: "flex",
        flexDirection: "column",
        gap: fr.spacing("4v"),
        "& > li": { padding: 0 }
    }
}));

const { i18n } = declareComponentKeys<
    | "new entry"
    | "filters"
    | "status"
    | "kind"
    | "all kinds"
    | "search"
    | "loading"
    | "error"
    | "empty"
    | "entries"
>()("MemoryScreen");

export type I18n = typeof i18n;
