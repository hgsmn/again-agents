import type { ReactNode } from "react";
import { Badge } from "@codegouvfr/react-dsfr/Badge";
import { fr } from "@codegouvfr/react-dsfr";
import type { Activity, TaskOut } from "@/api";
import { declareComponentKeys, useTranslation } from "@/i18n";
import { tss } from "@/tss";

const ACTIVITY_SEVERITY = {
    starting: "info",
    working: "new",
    waiting_review: "warning",
    blocked: "error"
} as const satisfies Record<Activity, string>;

type Props = {
    task: TaskOut;
    /** Activity of the task's live agent, if any (`/api/agents`). */
    activity?: Activity;
    onOpen: (taskId: string) => void;
    /** Keyboard drag handle, on board cards. */
    dragHandle?: ReactNode;
};

/** Kanban card (SPEC §8.2): number, title, repository, role, issue, PR, attempts. */
export function TaskCard(props: Props) {
    const { task, activity, onOpen, dragHandle } = props;
    const { t } = useTranslation("TaskCard");
    const { classes, cx } = useStyles();

    return (
        <div className={classes.card}>
            <div className={classes.top}>
                <span className={classes.number}>#{task.number}</span>
                <Badge small noIcon severity="info">
                    {task.role}
                </Badge>
                {activity && (
                    <Badge small noIcon severity={ACTIVITY_SEVERITY[activity]}>
                        {t(`activity ${activity}`)}
                    </Badge>
                )}
                {dragHandle && <span className={classes.handle}>{dragHandle}</span>}
            </div>
            <button
                type="button"
                className={classes.title}
                // Open on click/Enter; drag listeners live on the card wrapper.
                onClick={() => onOpen(task.id)}
            >
                {task.title}
            </button>
            <p className={classes.repository}>{task.repository_full_name}</p>
            <div className={classes.bottom}>
                {task.github_issue_url && (
                    <a
                        className={cx(
                            fr.cx("fr-link", "fr-link--sm", "ri-github-line", "fr-link--icon-left")
                        )}
                        href={task.github_issue_url}
                        target="_blank"
                        rel="noreferrer"
                        title={t("issue", { number: task.github_issue_number ?? 0 })}
                        onPointerDown={event => event.stopPropagation()}
                    >
                        #{task.github_issue_number}
                    </a>
                )}
                {task.pr_url && (
                    <a
                        className={fr.cx(
                            "fr-link",
                            "fr-link--sm",
                            "ri-git-pull-request-line",
                            "fr-link--icon-left"
                        )}
                        href={task.pr_url}
                        target="_blank"
                        rel="noreferrer"
                        onPointerDown={event => event.stopPropagation()}
                    >
                        {t("pull request", { number: task.pr_number ?? 0 })}
                    </a>
                )}
                {task.attempts > 0 && (
                    <span className={classes.attempts}>{t("attempts", { count: task.attempts })}</span>
                )}
            </div>
        </div>
    );
}

const useStyles = tss.withName({ TaskCard }).create(() => ({
    card: {
        backgroundColor: fr.colors.decisions.background.default.grey.default,
        border: `1px solid ${fr.colors.decisions.border.default.grey.default}`,
        borderRadius: "0.25rem",
        ...fr.spacing("padding", { topBottom: "2v", rightLeft: "3v" })
    },
    top: {
        display: "flex",
        alignItems: "center",
        flexWrap: "wrap",
        gap: fr.spacing("1v")
    },
    handle: {
        marginLeft: "auto"
    },
    number: {
        fontWeight: 700,
        color: fr.colors.decisions.text.mention.grey.default,
        fontSize: "0.875rem"
    },
    title: {
        display: "block",
        width: "100%",
        textAlign: "left",
        fontWeight: 700,
        ...fr.spacing("padding", { topBottom: "1v", rightLeft: 0 }),
        "&:hover": { textDecoration: "underline" }
    },
    repository: {
        fontSize: "0.75rem",
        margin: 0,
        color: fr.colors.decisions.text.mention.grey.default
    },
    bottom: {
        display: "flex",
        flexWrap: "wrap",
        alignItems: "center",
        gap: fr.spacing("2v"),
        "&:empty": { display: "none" }
    },
    attempts: {
        fontSize: "0.75rem"
    }
}));

const { i18n } = declareComponentKeys<
    | { K: "issue"; P: { number: number } }
    | { K: "pull request"; P: { number: number } }
    | { K: "attempts"; P: { count: number } }
    | "activity starting"
    | "activity working"
    | "activity waiting_review"
    | "activity blocked"
>()("TaskCard");

export type I18n = typeof i18n;
