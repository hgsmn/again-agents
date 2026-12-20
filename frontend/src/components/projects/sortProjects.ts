import type { ProjectOut } from "@/api";

/** Display order of projects everywhere: by team, then by name. */
export function sortProjects(projects: readonly ProjectOut[]): ProjectOut[] {
    return [...projects].sort(
        (a, b) => a.team_slug.localeCompare(b.team_slug) || a.name.localeCompare(b.name)
    );
}
