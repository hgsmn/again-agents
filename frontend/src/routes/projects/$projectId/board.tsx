import { createFileRoute } from "@tanstack/react-router";
import { useGetProject } from "@/api";
import { Board } from "@/components/board/Board";
import { TaskDetailPanel } from "@/components/board/TaskDetailPanel";

type BoardSearch = { task?: string };

export const Route = createFileRoute("/projects/$projectId/board")({
    // `?task=<id>` opens the task detail (also used by the cave).
    validateSearch: (search: Record<string, unknown>): BoardSearch =>
        typeof search.task === "string" && search.task !== "" ? { task: search.task } : {},
    component: BoardPage
});

function BoardPage() {
    const { projectId } = Route.useParams();
    const { task } = Route.useSearch();
    const navigate = Route.useNavigate();
    // Already loaded by the project layout.
    const project = useGetProject(projectId);

    return (
        <>
            <Board
                key={projectId}
                projectId={projectId}
                repositories={project.data?.repositories ?? []}
                onOpenTask={taskId => void navigate({ search: { task: taskId } })}
            />
            <TaskDetailPanel taskId={task} onClose={() => void navigate({ search: {} })} />
        </>
    );
}
