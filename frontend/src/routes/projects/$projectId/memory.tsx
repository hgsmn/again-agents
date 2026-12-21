import { createFileRoute } from "@tanstack/react-router";
import { MemoryScreen } from "@/components/memory/MemoryScreen";

export const Route = createFileRoute("/projects/$projectId/memory")({
    component: MemoryPage
});

function MemoryPage() {
    const { projectId } = Route.useParams();
    // One screen per project: filters, and the entries kept while loading, must not leak into another one.
    return <MemoryScreen key={projectId} projectId={projectId} />;
}
