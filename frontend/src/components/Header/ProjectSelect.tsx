import { fr } from "@codegouvfr/react-dsfr";
import { useLocation, useNavigate, useParams } from "@tanstack/react-router";
import { useListProjects } from "@/api";
import { declareComponentKeys, useTranslation } from "@/i18n";
import { sortProjects } from "@/components/projects/sortProjects";
import { currentScreen } from "./currentScreen";

/** Header project selector (SPEC §8.1): jumps to the same screen of the selected project. */
export function ProjectSelect() {
    const { t } = useTranslation("ProjectSelect");
    const projects = useListProjects();
    const { projectId } = useParams({ strict: false });
    const pathname = useLocation({ select: location => location.pathname });
    const navigate = useNavigate();

    if (!projects.data || projects.data.length === 0) {
        return null;
    }

    return (
        <select
            className={fr.cx("fr-select", "fr-mb-0")}
            aria-label={t("label")}
            value={projectId ?? ""}
            onChange={event => {
                const selected = event.target.value;
                if (!selected) {
                    void navigate({ to: "/" });
                    return;
                }
                void navigate({
                    to: `/projects/$projectId/${currentScreen(pathname)}`,
                    params: { projectId: selected }
                });
            }}
        >
            <option value="">{t("all projects")}</option>
            {sortProjects(projects.data).map(project => (
                <option key={project.id} value={project.id}>
                    {project.team_slug} / {project.name}
                </option>
            ))}
        </select>
    );
}

const { i18n } = declareComponentKeys<"label" | "all projects">()("ProjectSelect");

export type I18n = typeof i18n;
