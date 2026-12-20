import { createFileRoute } from "@tanstack/react-router";
import { CaveView } from "@/components/cave/CaveView";
import { validateCaveSearch } from "@/components/cave/caveSearch";

export const Route = createFileRoute("/projects/$projectId/cave")({
    validateSearch: validateCaveSearch,
    component: ProjectCavePage
});

function ProjectCavePage() {
    const { projectId } = Route.useParams();
    const { demo } = Route.useSearch();

    return <CaveView projectId={projectId} demo={demo === true} />;
}
