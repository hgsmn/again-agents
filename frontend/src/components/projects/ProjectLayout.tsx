import type { ReactNode } from "react";
import { Alert } from "@codegouvfr/react-dsfr/Alert";
import { fr } from "@codegouvfr/react-dsfr";
import { Link } from "@tanstack/react-router";
import { useGetProject } from "@/api";
import { apiErrorMessage, apiErrorStatus } from "@/api/errors";
import { declareComponentKeys, useTranslation } from "@/i18n";
import { ProposedBadge } from "@/components/memory/ProposedBadge";

/** Project header (name, team, tabs) around a project screen (board, cave, memory). */
export function ProjectLayout(props: { projectId: string; children: ReactNode }) {
    const { projectId, children } = props;
    const { t } = useTranslation("ProjectLayout");
    const project = useGetProject(projectId);

    if (project.isPending) {
        return <p role="status">{t("loading")}</p>;
    }

    // 422: the id is not a UUID, which is as unknown as a project of another team.
    const status = apiErrorStatus(project.error);
    const notFound = status === 404 || status === 422;

    // A failed background refresh keeps the screen: replacing it would drop open dialogs and typed text.
    if (project.isError && (notFound || !project.data)) {
        return (
            <>
                <Alert
                    severity="error"
                    small
                    title={notFound ? t("not found") : t("error")}
                    description={
                        notFound ? t("not found details") : (apiErrorMessage(project.error) ?? "")
                    }
                />
                <p className={fr.cx("fr-mt-2w")}>
                    <Link
                        to="/"
                        className={fr.cx("fr-link", "fr-icon-arrow-left-line", "fr-link--icon-left")}
                    >
                        {t("back")}
                    </Link>
                </p>
            </>
        );
    }

    const params = { projectId };
    const tabClass = fr.cx("fr-btn", "fr-btn--sm");
    const inactiveProps = { className: fr.cx("fr-btn--secondary") };

    return (
        <>
            <p className={fr.cx("fr-mb-1v", "fr-text--sm")}>{project.data.team_slug}</p>
            <h1 className={fr.cx("fr-h3", "fr-mb-2w")}>{project.data.name}</h1>
            <nav aria-label={t("tabs")}>
                <ul className={fr.cx("fr-btns-group", "fr-btns-group--inline", "fr-btns-group--sm")}>
                    <li>
                        <Link
                            className={tabClass}
                            inactiveProps={inactiveProps}
                            to="/projects/$projectId/board"
                            params={params}
                        >
                            {t("board")}
                        </Link>
                    </li>
                    <li>
                        <Link
                            className={tabClass}
                            inactiveProps={inactiveProps}
                            to="/projects/$projectId/cave"
                            params={params}
                        >
                            {t("cave")}
                        </Link>
                    </li>
                    <li>
                        <Link
                            className={tabClass}
                            inactiveProps={inactiveProps}
                            to="/projects/$projectId/memory"
                            params={params}
                        >
                            {t("memory")}
                            <ProposedBadge projectId={projectId} />
                        </Link>
                    </li>
                </ul>
            </nav>
            {children}
        </>
    );
}

const { i18n } = declareComponentKeys<
    | "loading"
    | "error"
    | "not found"
    | "not found details"
    | "back"
    | "tabs"
    | "board"
    | "cave"
    | "memory"
>()("ProjectLayout");

export type I18n = typeof i18n;
