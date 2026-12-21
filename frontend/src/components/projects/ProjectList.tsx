import { Alert } from "@codegouvfr/react-dsfr/Alert";
import { fr } from "@codegouvfr/react-dsfr";
import { useListProjects } from "@/api";
import { apiErrorMessage } from "@/api/errors";
import { declareComponentKeys, useTranslation } from "@/i18n";
import { ProjectCard } from "./ProjectCard";
import { sortProjects } from "./sortProjects";

export function ProjectList() {
    const { t } = useTranslation("ProjectList");
    const projects = useListProjects();

    if (projects.isPending) {
        return <p role="status">{t("loading")}</p>;
    }

    // A failed background refresh keeps the last list.
    if (projects.isError && !projects.data) {
        return (
            <Alert
                severity="error"
                small
                title={t("error")}
                description={apiErrorMessage(projects.error) ?? t("error")}
            />
        );
    }

    if (projects.data.length === 0) {
        return <p>{t("empty")}</p>;
    }

    const sorted = sortProjects(projects.data);

    return (
        <ul className={fr.cx("fr-grid-row", "fr-grid-row--gutters", "fr-raw-list")}>
            {sorted.map(project => (
                <li key={project.id} className={fr.cx("fr-col-12", "fr-col-md-6", "fr-col-lg-4")}>
                    <ProjectCard project={project} />
                </li>
            ))}
        </ul>
    );
}

const { i18n } = declareComponentKeys<"loading" | "error" | "empty">()("ProjectList");

export type I18n = typeof i18n;
