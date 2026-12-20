import { createFileRoute } from "@tanstack/react-router";
import { MemoryScreen } from "@/components/memory/MemoryScreen";

export const Route = createFileRoute("/projects/$projectId/memory")({
    component: MemoryPage
});

function MemoryPage() {
    const { projectId } = Route.useParams();
    return <MemoryScreen projectId={projectId} />;
}
