/**
 * Kanban rules (SPEC §4.2, §8.2), kept free of React so they can be unit-tested.
 */
import type { TaskOut, TaskStatus } from "@/api";

export const BOARD_COLUMNS = [
    "todo",
    "running",
    "review",
    "needs_decision",
    "done"
] as const satisfies readonly TaskStatus[];

/** Transitions a human may request, by current status (SPEC §4.2). */
export const HUMAN_TRANSITIONS: Record<TaskStatus, readonly TaskStatus[]> = {
    todo: ["cancelled"],
    running: ["cancelled"],
    review: ["todo", "cancelled"],
    needs_decision: ["todo", "cancelled"],
    done: [],
    cancelled: []
};

type BoardTask = Pick<TaskOut, "id" | "status" | "position" | "number" | "allowed_transitions">;

/** Statuses a task may be moved to: the server's `allowed_transitions` (same rules as `HUMAN_TRANSITIONS`). */
export function allowedTargets(task: Pick<BoardTask, "allowed_transitions">): readonly TaskStatus[] {
    return task.allowed_transitions;
}

/** Whether `status` accepts the dragged task: its own column (reorder) or an allowed human transition. */
export function canDropOn(
    task: Pick<BoardTask, "status" | "allowed_transitions">,
    status: TaskStatus
): boolean {
    return status === task.status || allowedTargets(task).includes(status);
}

/** Relaunching from `review` requires feedback for the agent (SPEC §4.2). */
export function requiresFeedback(from: TaskStatus, to: TaskStatus): boolean {
    return from === "review" && to === "todo";
}

/** Relaunches go through the dialog (feedback required from review, optional from needs_decision). */
export function opensRelaunchDialog(from: TaskStatus, to: TaskStatus): boolean {
    return to === "todo" && (from === "review" || from === "needs_decision");
}

export function compareTasks(a: BoardTask, b: BoardTask): number {
    return a.position - b.position || a.number - b.number;
}

/** Tasks per status, each list in board order. Every status has a (possibly empty) list. */
export function groupByStatus<T extends BoardTask>(tasks: readonly T[]): Record<TaskStatus, T[]> {
    const groups: Record<TaskStatus, T[]> = {
        todo: [],
        running: [],
        review: [],
        needs_decision: [],
        done: [],
        cancelled: []
    };
    for (const task of tasks) {
        groups[task.status].push(task);
    }
    for (const list of Object.values(groups)) {
        list.sort(compareTasks);
    }
    return groups;
}

/** A position strictly between two neighbours (either may be missing). */
export function positionBetween(before: number | undefined, after: number | undefined): number {
    if (before === undefined && after === undefined) return 1;
    if (before === undefined) return (after as number) - 1;
    if (after === undefined) return before + 1;
    return (before + after) / 2;
}

export type DropTarget = { type: "column"; status: TaskStatus } | { type: "task"; taskId: string };

export type DropPlan =
    | { kind: "none" }
    | { kind: "reorder"; taskId: string; position: number }
    | { kind: "transition"; taskId: string; from: TaskStatus; to: TaskStatus; dialog: boolean };

/** What dropping `activeId` on `target` should do. Forbidden drops plan nothing. */
export function planDrop(
    tasks: readonly BoardTask[],
    activeId: string,
    target: DropTarget | null
): DropPlan {
    const active = tasks.find(task => task.id === activeId);
    if (!active || !target) return { kind: "none" };

    const overTask = target.type === "task" ? tasks.find(task => task.id === target.taskId) : undefined;
    if (target.type === "task" && !overTask) return { kind: "none" };
    const status = target.type === "column" ? target.status : (overTask as BoardTask).status;

    if (status !== active.status) {
        if (!canDropOn(active, status)) return { kind: "none" };
        return {
            kind: "transition",
            taskId: active.id,
            from: active.status,
            to: status,
            dialog: opensRelaunchDialog(active.status, status)
        };
    }

    const column = tasks.filter(task => task.status === status).sort(compareTasks);
    const oldIndex = column.findIndex(task => task.id === active.id);
    const newIndex = overTask ? column.findIndex(task => task.id === overTask.id) : column.length - 1;
    if (oldIndex === newIndex) return { kind: "none" };

    const moved = column.filter(task => task.id !== active.id);
    moved.splice(newIndex, 0, active);
    const before = moved[newIndex - 1]?.position;
    const after = moved[newIndex + 1]?.position;
    return { kind: "reorder", taskId: active.id, position: positionBetween(before, after) };
}
