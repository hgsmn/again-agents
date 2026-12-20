import { Suspense, lazy, useCallback, useEffect, useState } from "react";
import { Alert } from "@codegouvfr/react-dsfr/Alert";
import { Badge } from "@codegouvfr/react-dsfr/Badge";
import { fr } from "@codegouvfr/react-dsfr";
import { Link, useNavigate } from "@tanstack/react-router";
import { useListAgents, type AgentOut } from "@/api";
import { apiErrorMessage } from "@/api/errors";
import { declareComponentKeys, useTranslation } from "@/i18n";
import { tss } from "@/tss";
import { demoAgents, formatDuration, roleColor } from "./caveModel";

// PixiJS is only downloaded when a cave is shown.
const CaveScene = lazy(() => import("./CaveScene"));

/** SPEC §8.2: `/agents` is polled every 3 s. */
export const CAVE_REFRESH_MS = 3000;
const NO_AGENTS: AgentOut[] = [];

/** `?demo=1`: a changing fake crew, no backend call. */
function useDemoAgents(enabled: boolean): AgentOut[] {
    const [agents, setAgents] = useState(() => demoAgents(Date.now()));
    useEffect(() => {
        if (!enabled) return;
        const timer = setInterval(() => setAgents(demoAgents(Date.now())), CAVE_REFRESH_MS);
        return () => clearInterval(timer);
    }, [enabled]);
    return enabled ? agents : NO_AGENTS;
}

/** Current time, refreshed every `intervalMs` (durations shown in the cave). */
function useNow(intervalMs: number): number {
    const [now, setNow] = useState(() => Date.now());
    useEffect(() => {
        const timer = setInterval(() => setNow(Date.now()), intervalMs);
        return () => clearInterval(timer);
    }, [intervalMs]);
    return now;
}

type Props = {
    /** Only this project's agents; all visible agents when absent (`/cave`). */
    projectId?: string;
    demo: boolean;
};

/** The game view (SPEC §8.3): one miner per active run. */
export function CaveView(props: Props) {
    const { projectId, demo } = props;
    const { t } = useTranslation("CaveView");
    const { classes } = useStyles();
    const navigate = useNavigate();

    const live = useListAgents(projectId ? { project_id: projectId } : undefined, {
        query: { refetchInterval: CAVE_REFRESH_MS, enabled: !demo }
    });
    const fake = useDemoAgents(demo);
    const agents = demo ? fake : (live.data ?? NO_AGENTS);

    const onSelect = useCallback(
        (agent: AgentOut) => {
            if (demo) return;
            void navigate({
                to: "/projects/$projectId/board",
                params: { projectId: agent.project_id },
                search: { task: agent.task_id }
            });
        },
        [demo, navigate]
    );

    return (
        <>
            <div className={classes.status}>
                {demo && (
                    <Badge severity="new" small>
                        {t("demo")}
                    </Badge>
                )}
                <span role="status">{t("count", { count: agents.length })}</span>
            </div>
            {!demo && live.isError && (
                <Alert
                    className={fr.cx("fr-mb-2w")}
                    severity="warning"
                    small
                    description={t("refresh failed", { message: apiErrorMessage(live.error) ?? "" })}
                />
            )}
            <div className={classes.stage}>
                <Suspense fallback={<p className={classes.loading}>{t("loading")}</p>}>
                    <CaveScene
                        agents={agents}
                        onSelect={onSelect}
                        renderTooltip={agent => <AgentTooltip agent={agent} />}
                        interactive={!demo}
                        unavailableMessage={t("unavailable")}
                    />
                </Suspense>
            </div>
            <AgentList agents={agents} demo={demo} />
        </>
    );
}

function useActivityLabel() {
    const { t } = useTranslation("CaveView");
    return (activity: AgentOut["activity"]) => t(`activity ${activity}`);
}

function AgentTooltip(props: { agent: AgentOut }) {
    const { agent } = props;
    const { t } = useTranslation("CaveView");
    const activityLabel = useActivityLabel();
    const { classes } = useStyles();
    const now = useNow(1000);
    return (
        <div className={classes.tooltip}>
            <strong>
                #{agent.task_number} {agent.task_title}
            </strong>
            <div>{t("project", { project: agent.project_slug })}</div>
            <div>
                {t("duration", { duration: formatDuration(agent.started_at, now) })} ·{" "}
                {activityLabel(agent.activity)}
            </div>
        </div>
    );
}

/** The same agents as text: for screen readers, keyboard users and quick scanning. */
function AgentList(props: { agents: AgentOut[]; demo: boolean }) {
    const { agents, demo } = props;
    const { t } = useTranslation("CaveView");
    const activityLabel = useActivityLabel();
    const { classes } = useStyles();
    const now = useNow(30_000);
    const sorted = [...agents].sort(
        (a, b) => a.project_slug.localeCompare(b.project_slug) || a.task_number - b.task_number
    );

    return (
        <details className={fr.cx("fr-mt-2w")}>
            <summary>{t("list", { count: agents.length })}</summary>
            {sorted.length === 0 ? (
                <p>{t("empty")}</p>
            ) : (
                <ul className={classes.list}>
                    {sorted.map(agent => {
                        const label = `#${agent.task_number} ${agent.task_title}`;
                        return (
                            <li key={agent.run_id}>
                                <span
                                    aria-hidden="true"
                                    className={classes.swatch}
                                    style={{
                                        backgroundColor: `#${roleColor(agent.role).toString(16).padStart(6, "0")}`
                                    }}
                                />
                                {demo ? (
                                    <span>{label}</span>
                                ) : (
                                    <Link
                                        to="/projects/$projectId/board"
                                        params={{ projectId: agent.project_id }}
                                        search={{ task: agent.task_id }}
                                    >
                                        {label}
                                    </Link>
                                )}{" "}
                                — {agent.project_slug} · {agent.role} · {activityLabel(agent.activity)} ·{" "}
                                {formatDuration(agent.started_at, now)}
                            </li>
                        );
                    })}
                </ul>
            )}
        </details>
    );
}

const useStyles = tss.withName({ CaveView }).create(() => ({
    status: {
        display: "flex",
        alignItems: "center",
        gap: fr.spacing("2v"),
        ...fr.spacing("margin", { bottom: "2v" })
    },
    stage: {
        position: "relative",
        height: "max(26rem, calc(100vh - 22rem))",
        borderRadius: "0.5rem",
        overflow: "hidden",
        backgroundColor: "#2b2420"
    },
    loading: {
        color: "#f4efe9",
        ...fr.spacing("padding", { topBottom: "4v", rightLeft: "4v" })
    },
    tooltip: {
        backgroundColor: fr.colors.decisions.background.default.grey.default,
        color: fr.colors.decisions.text.default.grey.default,
        border: `1px solid ${fr.colors.decisions.border.default.grey.default}`,
        borderRadius: "0.25rem",
        boxShadow: "0 4px 12px rgba(0, 0, 0, 0.35)",
        maxWidth: "20rem",
        fontSize: "0.875rem",
        ...fr.spacing("padding", { topBottom: "2v", rightLeft: "3v" })
    },
    list: {
        listStyle: "none",
        paddingLeft: 0,
        "& > li": { display: "flex", alignItems: "center", gap: fr.spacing("1v"), flexWrap: "wrap" }
    },
    swatch: {
        display: "inline-block",
        width: "0.75rem",
        height: "0.75rem",
        borderRadius: "50%"
    }
}));

const { i18n } = declareComponentKeys<
    | "demo"
    | { K: "count"; P: { count: number } }
    | { K: "list"; P: { count: number } }
    | "empty"
    | "loading"
    | { K: "refresh failed"; P: { message: string } }
    | "unavailable"
    | { K: "project"; P: { project: string } }
    | { K: "duration"; P: { duration: string } }
    | "activity starting"
    | "activity working"
    | "activity waiting_review"
    | "activity blocked"
>()("CaveView");

export type I18n = typeof i18n;
