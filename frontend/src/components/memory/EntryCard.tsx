import { useRef } from "react";
import { Badge } from "@codegouvfr/react-dsfr/Badge";
import { Button } from "@codegouvfr/react-dsfr/Button";
import { Alert } from "@codegouvfr/react-dsfr/Alert";
import { fr } from "@codegouvfr/react-dsfr";
import { Link } from "@tanstack/react-router";
import type { MemoryEntryOut, MemoryStatus } from "@/api";
import { declareComponentKeys, useLang, useTranslation } from "@/i18n";
import { SafeMarkdown } from "@/components/SafeMarkdown";
import { tss } from "@/tss";
import {
    useMemoryErrorMessage,
    useMemoryKindLabel,
    useMemorySourceLabel,
    useMemoryStatusLabel
} from "./labels";
import { entryActions } from "./memoryRules";
import { useMemoryMutations } from "./useMemoryMutations";

const STATUS_SEVERITY = {
    proposed: "new",
    approved: "success",
    archived: undefined
} as const satisfies Record<MemoryStatus, string | undefined>;

type Props = {
    entry: MemoryEntryOut;
    projectId: string;
    onEdit: (entry: MemoryEntryOut, approve: boolean) => void;
};

/** One memory entry with its provenance and actions (SPEC §8.4). */
export function EntryCard(props: Props) {
    const { entry, projectId, onEdit } = props;
    const { t } = useTranslation("EntryCard");
    const kindLabel = useMemoryKindLabel();
    const statusLabel = useMemoryStatusLabel();
    const sourceLabel = useMemorySourceLabel();
    const errorMessage = useMemoryErrorMessage();
    const headingRef = useRef<HTMLHeadingElement>(null);
    const { lang } = useLang();
    const { classes } = useStyles();
    const { update } = useMemoryMutations(projectId);
    const actions = entryActions(entry);
    const headingId = `memory-entry-${entry.id}`;
    const date = (iso: string) =>
        new Intl.DateTimeFormat(lang, { dateStyle: "medium" }).format(new Date(iso));

    const patch = (data: Parameters<typeof update.mutate>[0]["data"], confirmText?: string) => {
        if (confirmText && !window.confirm(confirmText)) return;
        // The clicked button disappears and the card may move: keep the focus on the card.
        update.mutate({ entryId: entry.id, data }, { onSuccess: () => headingRef.current?.focus() });
    };

    return (
        <article className={classes.card} aria-labelledby={headingId}>
            <ul className={fr.cx("fr-badges-group")}>
                <li>
                    <Badge small noIcon severity={STATUS_SEVERITY[entry.status]}>
                        {statusLabel(entry.status)}
                    </Badge>
                </li>
                <li>
                    <Badge small noIcon>
                        {kindLabel(entry.kind)}
                    </Badge>
                </li>
                {entry.scope === "team" && (
                    <li>
                        <Badge small noIcon severity="info">
                            {t("team scope")}
                        </Badge>
                    </li>
                )}
            </ul>
            <h2 id={headingId} ref={headingRef} tabIndex={-1} className={fr.cx("fr-h6", "fr-mb-1w")}>
                {entry.title}
            </h2>
            {entry.content.trim() && (
                <div className={classes.content}>
                    <SafeMarkdown>{entry.content}</SafeMarkdown>
                </div>
            )}
            {entry.tags.length > 0 && (
                <ul className={fr.cx("fr-tags-group")} aria-label={t("tags")}>
                    {entry.tags.map(tag => (
                        <li key={tag}>
                            <p className={fr.cx("fr-tag", "fr-tag--sm")}>{tag}</p>
                        </li>
                    ))}
                </ul>
            )}
            <p className={classes.provenance}>
                {t("source", {
                    source: sourceLabel(entry.source_kind),
                    author: entry.created_by,
                    date: date(entry.created_at)
                })}
                {entry.source_task_id && (
                    <>
                        {" · "}
                        {entry.project_id === projectId ? (
                            <Link
                                to="/projects/$projectId/board"
                                params={{ projectId }}
                                search={{ task: entry.source_task_id }}
                            >
                                {t("source task")}
                            </Link>
                        ) : (
                            // A team entry: its task may belong to another project of the team.
                            t("source task elsewhere")
                        )}
                    </>
                )}
                {entry.approved_by && entry.approved_at && (
                    <>
                        {" "}
                        ·{" "}
                        {t("approved by", { author: entry.approved_by, date: date(entry.approved_at) })}
                    </>
                )}
            </p>
            {actions.length > 0 && (
                <ul
                    className={fr.cx(
                        "fr-btns-group",
                        "fr-btns-group--inline",
                        "fr-btns-group--sm",
                        "fr-btns-group--icon-left"
                    )}
                >
                    {actions.includes("approve") && (
                        <li>
                            <Button
                                iconId="fr-icon-check-line"
                                disabled={update.isPending}
                                onClick={() => patch({ status: "approved" })}
                            >
                                {t("approve")}
                            </Button>
                        </li>
                    )}
                    {actions.includes("edit and approve") && (
                        <li>
                            <Button
                                priority="secondary"
                                iconId="fr-icon-edit-line"
                                onClick={() => onEdit(entry, true)}
                            >
                                {t("edit and approve")}
                            </Button>
                        </li>
                    )}
                    {actions.includes("edit") && (
                        <li>
                            <Button
                                priority="secondary"
                                iconId="fr-icon-edit-line"
                                onClick={() => onEdit(entry, false)}
                            >
                                {t("edit")}
                            </Button>
                        </li>
                    )}
                    {actions.includes("promote") && (
                        <li>
                            <Button
                                priority="secondary"
                                iconId="fr-icon-team-line"
                                disabled={update.isPending}
                                onClick={() => patch({ scope: "team" }, t("promote confirm"))}
                            >
                                {t("promote")}
                            </Button>
                        </li>
                    )}
                    {actions.includes("restore") && (
                        <li>
                            <Button
                                priority="secondary"
                                iconId="fr-icon-refresh-line"
                                disabled={update.isPending}
                                onClick={() => patch({ status: "approved" })}
                            >
                                {t("restore")}
                            </Button>
                        </li>
                    )}
                    {actions.includes("archive") && (
                        <li>
                            <Button
                                priority="tertiary"
                                iconId="fr-icon-archive-line"
                                disabled={update.isPending}
                                onClick={() => patch({ status: "archived" }, t("archive confirm"))}
                            >
                                {t("archive")}
                            </Button>
                        </li>
                    )}
                </ul>
            )}
            <div role="alert">
                {update.isError && (
                    <Alert severity="error" small description={errorMessage(update.error)} />
                )}
            </div>
        </article>
    );
}

const useStyles = tss.withName({ EntryCard }).create(() => ({
    card: {
        border: `1px solid ${fr.colors.decisions.border.default.grey.default}`,
        borderRadius: "0.25rem",
        ...fr.spacing("padding", { topBottom: "4v", rightLeft: "4v" })
    },
    content: {
        overflowWrap: "anywhere",
        "& pre": { overflowX: "auto" }
    },
    provenance: {
        fontSize: "0.875rem",
        color: fr.colors.decisions.text.mention.grey.default
    }
}));

const { i18n } = declareComponentKeys<
    | "team scope"
    | "tags"
    | { K: "source"; P: { source: string; author: string; date: string } }
    | "source task"
    | "source task elsewhere"
    | { K: "approved by"; P: { author: string; date: string } }
    | "approve"
    | "edit and approve"
    | "edit"
    | "promote"
    | "promote confirm"
    | "archive"
    | "archive confirm"
    | "restore"
>()("EntryCard");

export type I18n = typeof i18n;
