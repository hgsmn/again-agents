import type { QueryClient } from "@tanstack/react-query";
import {
    getGetProjectQueryKey,
    getGetTaskQueryKey,
    getListAgentsQueryKey,
    getListProjectsQueryKey,
    getListTaskEventsQueryKey,
    getListTasksQueryKey
} from "./client.gen";

/** After a task was created or moved: everything that shows it (board, detail, history, agents, counters). */
export function invalidateTask(
    queryClient: QueryClient,
    task: { projectId: string; taskId?: string }
): Promise<unknown> {
    const keys: readonly (readonly unknown[])[] = [
        getListTasksQueryKey(task.projectId),
        getListAgentsQueryKey(),
        getGetProjectQueryKey(task.projectId),
        getListProjectsQueryKey(),
        ...(task.taskId ? [getGetTaskQueryKey(task.taskId), getListTaskEventsQueryKey(task.taskId)] : [])
    ];
    // Prefix match: also refreshes the variants with query params (e.g. agents of one project).
    return Promise.all(keys.map(queryKey => queryClient.invalidateQueries({ queryKey: [queryKey[0]] })));
}
