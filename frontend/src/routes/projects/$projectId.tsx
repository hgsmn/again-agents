import { createFileRoute, Outlet } from "@tanstack/react-router";
import { enforceLogin } from "@/oidc";
import { ProjectLayout } from "@/components/projects/ProjectLayout";

export const Route = createFileRoute("/projects/$projectId")({
    beforeLoad: enforceLogin,
    component: ProjectRoute
});

function ProjectRoute() {
    const { projectId } = Route.useParams();

    return (
        <ProjectLayout projectId={projectId}>
            <Outlet />
        </ProjectLayout>
    );
}
