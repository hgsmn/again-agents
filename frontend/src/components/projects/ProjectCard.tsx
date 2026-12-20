import { Card } from "@codegouvfr/react-dsfr/Card";
import { Badge } from "@codegouvfr/react-dsfr/Badge";
import { fr } from "@codegouvfr/react-dsfr";
import { Link } from "@tanstack/react-router";
import type { ProjectOut, ProvisioningStatus } from "@/api";
import { declareComponentKeys, useTranslation } from "@/i18n";
import { useProvisioningStatusLabel, useTaskStatusLabel } from "@/components/labels";
import { BOARD_COLUMNS } from "@/components/board/boardRules";
import { tss } from "@/tss";

const BADGE_SEVERITY = {
    ready: "success",
    pending: "info",
    error: "error"
} as const satisfies Record<ProvisioningStatus, string>;

export function ProjectCard(props: { project: ProjectOut }) {
    const { project } = props;
    const { t } = useTranslation("ProjectCard");
    const statusLabel = useTaskStatusLabel();
    const provisioningLabel = useProvisioningStatusLabel();
    const { classes } = useStyles();
    const params = { projectId: project.id };

    return (
        <Card
            title={project.name}
            titleAs="h2"
            enlargeLink={false}
            linkProps={{ to: "/projects/$projectId/board", params }}
            start={
                <ul className={fr.cx("fr-badges-group")}>
                    <li>
                        <Badge small severity={BADGE_SEVERITY[project.provisioning_status]}>
                            {provisioningLabel(project.provisioning_status)}
                        </Badge>
                    </li>
                </ul>
            }
            detail={t("team", { team: project.team_slug })}
            desc={
                <>
                    <span className={classes.repositories}>
                        {project.repositories.length === 0
                            ? t("no repository")
                            : project.repositories.map(repository => repository.full_name).join(", ")}
                    </span>
                    {project.provisioning_status === "error" && project.provisioning_error && (
                        <span className={classes.error}>{project.provisioning_error}</span>
                    )}
                </>
            }
            end={
                <ul className={classes.counts} aria-label={t("task counts")}>
                    {BOARD_COLUMNS.map(status => {
                        const count = project.task_counts[status] ?? 0;
                        return (
                            <li key={status}>
                                <strong>{count}</strong> {statusLabel(status)}
                            </li>
                        );
                    })}
                </ul>
            }
            footer={
                <ul className={fr.cx("fr-btns-group", "fr-btns-group--inline", "fr-btns-group--sm")}>
                    <li>
                        <Link
                            className={fr.cx("fr-btn")}
                            to="/projects/$projectId/board"
                            params={params}
                        >
                            {t("board")}
                        </Link>
                    </li>
                    <li>
                        <Link
                            className={fr.cx("fr-btn", "fr-btn--secondary")}
                            to="/projects/$projectId/cave"
                            params={params}
                        >
                            {t("cave")}
                        </Link>
                    </li>
                    <li>
                        <Link
                            className={fr.cx("fr-btn", "fr-btn--tertiary")}
                            to="/projects/$projectId/memory"
                            params={params}
                        >
                            {t("memory")}
                        </Link>
                    </li>
                </ul>
            }
        />
    );
}

const useStyles = tss.withName({ ProjectCard }).create(() => ({
    counts: {
        listStyle: "none",
        display: "flex",
        flexWrap: "wrap",
        gap: fr.spacing("2v"),
        padding: 0,
        margin: 0,
        "& > li": { padding: 0 }
    },
    repositories: {
        display: "block",
        color: fr.colors.decisions.text.mention.grey.default
    },
    error: {
        display: "block",
        color: fr.colors.decisions.text.default.error.default
    }
}));

const { i18n } = declareComponentKeys<
    { K: "team"; P: { team: string } } | "task counts" | "no repository" | "board" | "cave" | "memory"
>()("ProjectCard");

export type I18n = typeof i18n;
