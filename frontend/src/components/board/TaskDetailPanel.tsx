import { useState } from "react";
import Drawer from "@mui/material/Drawer";
import { Alert } from "@codegouvfr/react-dsfr/Alert";
import { Badge } from "@codegouvfr/react-dsfr/Badge";
import { Button } from "@codegouvfr/react-dsfr/Button";
import { fr } from "@codegouvfr/react-dsfr";
import Markdown from "react-markdown";
import { useQueryClient } from "@tanstack/react-query";
import { useGetTask, useListTaskEvents, useTransitionTask, type TaskDetail } from "@/api";
import { apiErrorMessage, apiErrorStatus } from "@/api/errors";
import { invalidateTask } from "@/api/invalidate";
import { declareComponentKeys, useLang, useTranslation } from "@/i18n";
import { useRunStatusLabel, useTaskStatusLabel } from "@/components/labels";
import { tss } from "@/tss";
import { RelaunchDialog } from "./RelaunchDialog";
import { allowedTargets } from "./boardRules";
import { summarizeEvent } from "./taskEvents";

const REFRESH_MS = 3000;

type Props = {
    /** The task shown; the panel is open while it is set. */
    taskId: string | undefined;
    onClose: () => void;
};

/** Task detail (SPEC §8.2): description, history, runs, links, relaunch and cancel. */
export function TaskDetailPanel(props: Props) {
    const { taskId, onClose } = props;
    const { classes } = useStyles();
    return (
        <Drawer
            anchor="right"
            open={taskId !== undefined}
            onClose={onClose}
            classes={{ paper: classes.paper }}
            slotProps={{ paper: { role: "dialog", "aria-labelledby": "task-detail-title" } }}
        >
            {taskId && <TaskDetailContent key={taskId} taskId={taskId} onClose={onClose} />}
        </Drawer>
    );
}

function TaskDetailContent(props: { taskId: string; onClose: () => void }) {
    const { taskId, onClose } = props;
    const { t } = useTranslation("TaskDetailPanel");
    const task = useGetTask(taskId, { query: { refetchInterval: REFRESH_MS } });

    return (
        <section aria-labelledby="task-detail-title">
            <div className={fr.cx("fr-grid-row", "fr-grid-row--right")}>
                <Button
                    priority="tertiary no outline"
                    iconId="fr-icon-close-line"
                    size="small"
                    onClick={onClose}
                >
                    {t("close")}
                </Button>
            </div>
            {task.isPending && <p role="status">{t("loading")}</p>}
            {task.isError && (
                <Alert
                    severity="error"
                    small
                    description={
                        apiErrorStatus(task.error) === 404
                            ? t("not found")
                            : (apiErrorMessage(task.error) ?? t("error"))
                    }
                />
            )}
            {task.data && <TaskDetailBody task={task.data} />}
        </section>
    );
}

function TaskDetailBody(props: { task: TaskDetail }) {
    const { task } = props;
    const { t } = useTranslation("TaskDetailPanel");
    const statusLabel = useTaskStatusLabel();
    const runStatusLabel = useRunStatusLabel();
    const formatDate = useFormatDate();
    const { classes } = useStyles();
    const queryClient = useQueryClient();
    const transition = useTransitionTask();
    const [relaunching, setRelaunching] = useState(false);
    const targets = allowedTargets(task);

    const cancel = () => {
        if (!window.confirm(t("cancel confirm", { number: task.number }))) return;
        transition.mutate(
            { taskId: task.id, data: { to: "cancelled" } },
            {
                onSuccess: () => {
                    void invalidateTask(queryClient, { projectId: task.project_id, taskId: task.id });
                }
            }
        );
    };

    return (
        <>
            {/* DSFR badges render <p>: keep them out of a paragraph. */}
            <ul className={fr.cx("fr-badges-group", "fr-mb-1v")}>
                <li>
                    <Badge small noIcon severity="info">
                        {statusLabel(task.status)}
                    </Badge>
                </li>
                <li>
                    <Badge small noIcon>
                        {task.role}
                    </Badge>
                </li>
            </ul>
            <h2 id="task-detail-title" className={fr.cx("fr-h4")}>
                #{task.number} {task.title}
            </h2>

            {/* --icon-left: without it, DSFR shrinks small icon buttons to their icon. */}
            <ul
                className={fr.cx(
                    "fr-btns-group",
                    "fr-btns-group--inline",
                    "fr-btns-group--sm",
                    "fr-btns-group--icon-left"
                )}
            >
                {targets.includes("todo") && (
                    <li>
                        <Button iconId="fr-icon-refresh-line" onClick={() => setRelaunching(true)}>
                            {t("relaunch")}
                        </Button>
                    </li>
                )}
                {targets.includes("cancelled") && (
                    <li>
                        <Button
                            priority="secondary"
                            iconId="fr-icon-close-circle-line"
                            onClick={cancel}
                            disabled={transition.isPending}
                        >
                            {t("cancel task")}
                        </Button>
                    </li>
                )}
            </ul>
            {transition.isError && (
                <Alert
                    severity="error"
                    small
                    description={apiErrorMessage(transition.error) ?? t("error")}
                />
            )}

            <dl className={classes.facts}>
                <dt>{t("repository")}</dt>
                <dd>{task.repository_full_name}</dd>
                <dt>{t("branch")}</dt>
                <dd>
                    <code>{task.branch_name}</code>
                </dd>
                <dt>{t("attempts")}</dt>
                <dd>{task.attempts}</dd>
                {task.github_issue_url && (
                    <>
                        <dt>{t("issue")}</dt>
                        <dd>
                            <a href={task.github_issue_url} target="_blank" rel="noreferrer">
                                #{task.github_issue_number}
                            </a>
                        </dd>
                    </>
                )}
                {task.pr_url && (
                    <>
                        <dt>{t("pull request")}</dt>
                        <dd>
                            <a href={task.pr_url} target="_blank" rel="noreferrer">
                                #{task.pr_number}
                            </a>
                        </dd>
                    </>
                )}
            </dl>

            {task.feedback && (
                <>
                    <h3 className={fr.cx("fr-h6")}>{t("feedback")}</h3>
                    <p className={classes.preserve}>{task.feedback}</p>
                </>
            )}

            <h3 className={fr.cx("fr-h6")}>{t("description")}</h3>
            <div className={classes.markdown}>
                {task.description.trim() ? (
                    <SafeMarkdown>{task.description}</SafeMarkdown>
                ) : (
                    <p>{t("no description")}</p>
                )}
            </div>

            <h3 className={fr.cx("fr-h6")}>{t("runs")}</h3>
            {task.runs.length === 0 ? (
                <p>{t("no runs")}</p>
            ) : (
                <ul className={classes.list}>
                    {[...task.runs]
                        .sort((a, b) => b.attempt - a.attempt)
                        .map(run => (
                            <li key={run.id}>
                                <strong>{t("attempt", { attempt: run.attempt })}</strong> —{" "}
                                {runStatusLabel(run.status)}
                                {run.started_at && <> · {formatDate(run.started_at)}</>}
                                {run.ended_at && <> → {formatDate(run.ended_at)}</>}
                                {run.exit_reason && (
                                    <div className={classes.muted}>{run.exit_reason}</div>
                                )}
                            </li>
                        ))}
                </ul>
            )}

            <h3 className={fr.cx("fr-h6")}>{t("history")}</h3>
            <TaskHistory taskId={task.id} />

            <RelaunchDialog
                task={relaunching ? task : undefined}
                onClose={() => setRelaunching(false)}
            />
        </>
    );
}

function TaskHistory(props: { taskId: string }) {
    const { t } = useTranslation("TaskDetailPanel");
    const statusLabel = useTaskStatusLabel();
    const runStatusLabel = useRunStatusLabel();
    const formatDate = useFormatDate();
    const { classes } = useStyles();
    const events = useListTaskEvents(props.taskId, { query: { refetchInterval: REFRESH_MS } });

    if (events.isPending) return <p role="status">{t("loading")}</p>;
    if (events.isError)
        return (
            <Alert severity="error" small description={apiErrorMessage(events.error) ?? t("error")} />
        );
    if (events.data.length === 0) return <p>{t("no events")}</p>;

    return (
        <ol className={classes.list} aria-label={t("history")}>
            {events.data.map(event => {
                const summary = summarizeEvent(event);
                return (
                    <li key={event.id}>
                        <span className={classes.muted}>{formatDate(event.at)}</span> ·{" "}
                        <strong>{t(`event ${event.kind}`)}</strong>
                        {summary.move && (
                            <>
                                {" "}
                                {statusLabel(summary.move.from)} → {statusLabel(summary.move.to)}
                            </>
                        )}{" "}
                        <span className={classes.muted}>({event.actor})</span>
                        {summary.details.map(detail => (
                            <div key={detail.key} className={classes.preserve}>
                                {t(`detail ${detail.key}`)} :{" "}
                                {detail.key === "run status"
                                    ? runStatusLabel(detail.value)
                                    : detail.value}
                            </div>
                        ))}
                    </li>
                );
            })}
        </ol>
    );
}

/**
 * Descriptions come from humans, GitHub issues and agents: raw HTML is escaped (react-markdown default),
 * unsafe URLs are dropped, links open in a new tab, and remote images are shown as links (no tracking pixel).
 */
function SafeMarkdown(props: { children: string }) {
    return (
        <Markdown
            components={{
                a: ({ href, children }) => (
                    <a href={href} target="_blank" rel="noreferrer">
                        {children}
                    </a>
                ),
                img: ({ src, alt }) =>
                    typeof src === "string" && src ? (
                        <a href={src} target="_blank" rel="noreferrer">
                            {alt || src}
                        </a>
                    ) : null
            }}
        >
            {props.children}
        </Markdown>
    );
}

function useFormatDate(): (iso: string) => string {
    const { lang } = useLang();
    const format = new Intl.DateTimeFormat(lang, { dateStyle: "short", timeStyle: "short" });
    return iso => format.format(new Date(iso));
}

const useStyles = tss.withName({ TaskDetailPanel }).create(() => ({
    paper: {
        width: "min(40rem, 100vw)",
        ...fr.spacing("padding", { topBottom: "4v", rightLeft: "6v" })
    },
    facts: {
        display: "grid",
        gridTemplateColumns: "max-content 1fr",
        columnGap: fr.spacing("4v"),
        rowGap: fr.spacing("1v"),
        ...fr.spacing("margin", { bottom: "6v" }),
        "& dt": { fontWeight: 700 },
        "& dd": { margin: 0 }
    },
    markdown: {
        overflowWrap: "anywhere",
        "& pre": { overflowX: "auto" }
    },
    preserve: {
        whiteSpace: "pre-wrap",
        overflowWrap: "anywhere"
    },
    list: {
        paddingLeft: fr.spacing("4v"),
        "& > li": { ...fr.spacing("margin", { bottom: "2v" }) }
    },
    muted: {
        color: fr.colors.decisions.text.mention.grey.default,
        fontSize: "0.875rem"
    }
}));

const { i18n } = declareComponentKeys<
    | "close"
    | "loading"
    | "error"
    | "not found"
    | "relaunch"
    | "cancel task"
    | { K: "cancel confirm"; P: { number: number } }
    | "repository"
    | "branch"
    | "attempts"
    | "issue"
    | "pull request"
    | "feedback"
    | "description"
    | "no description"
    | "runs"
    | "no runs"
    | { K: "attempt"; P: { attempt: number } }
    | "history"
    | "no events"
    | "event created"
    | "event status_changed"
    | "event run_started"
    | "event run_ended"
    | "event pr_opened"
    | "event pr_merged"
    | "event pr_closed"
    | "event comment"
    | "event github_synced"
    | "detail reason"
    | "detail feedback"
    | "detail attempt"
    | "detail run status"
    | "detail pull request"
    | "detail detail"
>()("TaskDetailPanel");

export type I18n = typeof i18n;
