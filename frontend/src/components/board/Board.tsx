import { useMemo, useState, type KeyboardEventHandler } from "react";
import {
    DndContext,
    DragOverlay,
    KeyboardSensor,
    PointerSensor,
    closestCorners,
    useDroppable,
    useSensor,
    useSensors,
    type Announcements,
    type DragEndEvent,
    type Over
} from "@dnd-kit/core";
import {
    SortableContext,
    sortableKeyboardCoordinates,
    useSortable,
    verticalListSortingStrategy
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { Alert } from "@codegouvfr/react-dsfr/Alert";
import { Button } from "@codegouvfr/react-dsfr/Button";
import { fr } from "@codegouvfr/react-dsfr";
import { useQueryClient } from "@tanstack/react-query";
import {
    getListTasksQueryKey,
    useListAgents,
    useListTasks,
    useTransitionTask,
    useUpdateTask,
    type Activity,
    type RepositoryOut,
    type TaskOut,
    type TaskStatus
} from "@/api";
import { apiErrorMessage } from "@/api/errors";
import { invalidateTask } from "@/api/invalidate";
import { declareComponentKeys, useTranslation } from "@/i18n";
import { useTaskStatusLabel } from "@/components/labels";
import { tss } from "@/tss";
import { BOARD_COLUMNS, canDropOn, groupByStatus, planDrop, type DropTarget } from "./boardRules";
import { NewTaskDialog } from "./NewTaskDialog";
import { RelaunchDialog } from "./RelaunchDialog";
import { TaskCard } from "./TaskCard";

/** SPEC §8.2: tasks and agents are polled every 3 s. */
export const BOARD_REFRESH_MS = 3000;

type Props = {
    projectId: string;
    repositories: RepositoryOut[];
    onOpenTask: (taskId: string) => void;
};

function dropTarget(over: Over | null): DropTarget | null {
    const data = over?.data.current;
    if (data?.type === "column") return { type: "column", status: data.status as TaskStatus };
    if (data?.type === "task") return { type: "task", taskId: data.taskId as string };
    return null;
}

export function Board(props: Props) {
    const { projectId, repositories, onOpenTask } = props;
    const { t } = useTranslation("Board");
    const statusLabel = useTaskStatusLabel();
    const { classes } = useStyles();
    const queryClient = useQueryClient();
    const tasksKey = getListTasksQueryKey(projectId);

    const tasks = useListTasks(projectId, undefined, { query: { refetchInterval: BOARD_REFRESH_MS } });
    const agents = useListAgents(
        { project_id: projectId },
        { query: { refetchInterval: BOARD_REFRESH_MS } }
    );
    const updateTask = useUpdateTask();
    const transition = useTransitionTask();

    const [activeId, setActiveId] = useState<string>();
    const [relaunchTask, setRelaunchTask] = useState<TaskOut>();
    const [creating, setCreating] = useState(false);

    const sensors = useSensors(
        useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
        useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates })
    );

    const taskList = useMemo(() => tasks.data ?? [], [tasks.data]);
    const groups = useMemo(() => groupByStatus(taskList), [taskList]);
    const activities = useMemo(
        () =>
            new Map<string, Activity>((agents.data ?? []).map(agent => [agent.task_id, agent.activity])),
        [agents.data]
    );
    const byId = (id: unknown) => taskList.find(task => task.id === id);
    const activeTask = byId(activeId);

    const refresh = (taskId: string) => invalidateTask(queryClient, { projectId, taskId });

    const describe = (id: unknown) => {
        const task = byId(id);
        return task ? `#${task.number} ${task.title}` : "";
    };

    const onDragEnd = async (event: DragEndEvent) => {
        setActiveId(undefined);
        const plan = planDrop(taskList, String(event.active.id), dropTarget(event.over));
        if (plan.kind === "reorder") {
            // Optimistic: the card stays where it was dropped while the PATCH runs. A poll already in
            // flight would bring the old position back: cancel it first.
            await queryClient.cancelQueries({ queryKey: tasksKey });
            queryClient.setQueryData(tasksKey, old =>
                old?.map(task => (task.id === plan.taskId ? { ...task, position: plan.position } : task))
            );
            updateTask.mutate(
                { taskId: plan.taskId, data: { position: plan.position } },
                { onSettled: () => refresh(plan.taskId) }
            );
        } else if (plan.kind === "transition") {
            const task = byId(plan.taskId);
            if (plan.dialog) {
                setRelaunchTask(task);
            } else {
                // Cancelling is final and stops a running agent: confirm, as in the detail panel.
                if (
                    plan.to === "cancelled" &&
                    !window.confirm(t("cancel confirm", { task: describe(plan.taskId) }))
                ) {
                    return;
                }
                transition.mutate(
                    { taskId: plan.taskId, data: { to: plan.to } },
                    { onSettled: () => refresh(plan.taskId) }
                );
            }
        }
    };

    const announcements: Announcements = {
        onDragStart: ({ active }) => t("announce start", { task: describe(active.id) }),
        onDragOver: ({ active, over }) => {
            const target = dropTarget(over);
            const status = target?.type === "column" ? target.status : byId(target?.taskId)?.status;
            return status
                ? t("announce over", { task: describe(active.id), column: statusLabel(status) })
                : undefined;
        },
        onDragEnd: ({ active }) => t("announce end", { task: describe(active.id) }),
        onDragCancel: ({ active }) => t("announce cancel", { task: describe(active.id) })
    };

    if (tasks.isPending) return <p role="status">{t("loading")}</p>;
    // A failed poll keeps the last board (and any drag in progress); only a first load failure replaces it.
    if (tasks.isError && !tasks.data) {
        return (
            <Alert
                severity="error"
                small
                title={t("error")}
                description={apiErrorMessage(tasks.error) ?? ""}
            />
        );
    }

    const mutationError = transition.error ?? updateTask.error;
    const pollError = tasks.isError ? tasks.error : null;

    return (
        <>
            <div className={classes.toolbar}>
                <Button iconId="fr-icon-add-line" onClick={() => setCreating(true)}>
                    {t("new task")}
                </Button>
            </div>
            {pollError && (
                <Alert
                    className={fr.cx("fr-mb-2w")}
                    severity="warning"
                    small
                    description={t("refresh failed", { message: apiErrorMessage(pollError) ?? "" })}
                />
            )}
            {mutationError && (
                <Alert
                    className={fr.cx("fr-mb-2w")}
                    severity="error"
                    small
                    closable
                    description={apiErrorMessage(mutationError) ?? t("error")}
                    onClose={() => {
                        transition.reset();
                        updateTask.reset();
                    }}
                />
            )}
            <DndContext
                sensors={sensors}
                collisionDetection={closestCorners}
                accessibility={{
                    announcements,
                    screenReaderInstructions: { draggable: t("instructions") }
                }}
                onDragStart={event => setActiveId(String(event.active.id))}
                onDragCancel={() => setActiveId(undefined)}
                onDragEnd={event => void onDragEnd(event)}
            >
                <div className={classes.columns}>
                    {BOARD_COLUMNS.map(status => (
                        <BoardColumn
                            key={status}
                            status={status}
                            tasks={groups[status]}
                            activeTask={activeTask}
                            activities={activities}
                            onOpenTask={onOpenTask}
                        />
                    ))}
                </div>
                <CancelledPanel
                    tasks={groups.cancelled}
                    activeTask={activeTask}
                    onOpenTask={onOpenTask}
                />
                <DragOverlay>
                    {activeTask && (
                        <TaskCard
                            task={activeTask}
                            activity={activities.get(activeTask.id)}
                            onOpen={() => {}}
                        />
                    )}
                </DragOverlay>
            </DndContext>
            <NewTaskDialog
                open={creating}
                onClose={() => setCreating(false)}
                projectId={projectId}
                repositories={repositories}
            />
            <RelaunchDialog task={relaunchTask} onClose={() => setRelaunchTask(undefined)} />
        </>
    );
}

type ColumnProps = {
    status: TaskStatus;
    tasks: TaskOut[];
    activeTask: TaskOut | undefined;
    activities: Map<string, Activity>;
    onOpenTask: (taskId: string) => void;
};

function useColumnDrop(status: TaskStatus, activeTask: TaskOut | undefined) {
    const droppable = useDroppable({ id: `column:${status}`, data: { type: "column", status } });
    const forbidden = activeTask !== undefined && !canDropOn(activeTask, status);
    return { ...droppable, forbidden };
}

function BoardColumn(props: ColumnProps) {
    const { status, tasks, activeTask, activities, onOpenTask } = props;
    const statusLabel = useTaskStatusLabel();
    const { classes, cx } = useStyles();
    const { setNodeRef, isOver, forbidden } = useColumnDrop(status, activeTask);
    const headingId = `board-column-${status}`;

    return (
        <section
            ref={setNodeRef}
            aria-labelledby={headingId}
            data-status={status}
            data-forbidden={forbidden || undefined}
            className={cx(
                classes.column,
                forbidden && classes.forbidden,
                isOver && !forbidden && classes.over
            )}
        >
            <h2 id={headingId} className={classes.columnTitle}>
                {statusLabel(status)} <span className={classes.count}>{tasks.length}</span>
            </h2>
            <SortableContext items={tasks.map(task => task.id)} strategy={verticalListSortingStrategy}>
                <ul className={classes.cards}>
                    {tasks.map(task => (
                        <SortableTask
                            key={task.id}
                            task={task}
                            activity={activities.get(task.id)}
                            onOpenTask={onOpenTask}
                        />
                    ))}
                </ul>
            </SortableContext>
        </section>
    );
}

function SortableTask(props: {
    task: TaskOut;
    activity: Activity | undefined;
    onOpenTask: (taskId: string) => void;
}) {
    const { task, activity, onOpenTask } = props;
    const { t } = useTranslation("Board");
    const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } =
        useSortable({
            id: task.id,
            data: { type: "task", taskId: task.id }
        });
    // Mouse/touch: the whole card drags. Keyboard: only the handle, so Enter on the title or a link
    // keeps its usual meaning and the <li> stays a plain list item.
    const { onKeyDown, ...pointerListeners } = listeners ?? {};

    return (
        <li
            ref={setNodeRef}
            style={{
                transform: CSS.Translate.toString(transform),
                transition,
                opacity: isDragging ? 0.4 : 1
            }}
            {...pointerListeners}
        >
            <TaskCard
                task={task}
                activity={activity}
                onOpen={onOpenTask}
                dragHandle={
                    <button
                        type="button"
                        ref={setActivatorNodeRef}
                        {...attributes}
                        onKeyDown={onKeyDown as KeyboardEventHandler | undefined}
                        className={fr.cx(
                            "fr-btn",
                            "fr-btn--tertiary-no-outline",
                            "fr-btn--sm",
                            "ri-draggable"
                        )}
                        title={t("move task", { task: `#${task.number}` })}
                        aria-label={t("move task", { task: `#${task.number} ${task.title}` })}
                    />
                }
            />
        </li>
    );
}

function CancelledPanel(props: {
    tasks: TaskOut[];
    activeTask: TaskOut | undefined;
    onOpenTask: (id: string) => void;
}) {
    const { tasks, activeTask, onOpenTask } = props;
    const { t } = useTranslation("Board");
    const { classes, cx } = useStyles();
    const { setNodeRef, isOver, forbidden } = useColumnDrop("cancelled", activeTask);

    return (
        <details
            ref={setNodeRef}
            data-status="cancelled"
            data-forbidden={forbidden || undefined}
            className={cx(
                classes.cancelled,
                forbidden && classes.forbidden,
                isOver && !forbidden && classes.over
            )}
        >
            <summary>{t("cancelled", { count: tasks.length })}</summary>
            <ul className={classes.cancelledCards}>
                {tasks.map(task => (
                    <li key={task.id}>
                        <TaskCard task={task} onOpen={onOpenTask} />
                    </li>
                ))}
            </ul>
        </details>
    );
}

const useStyles = tss.withName({ Board }).create(() => ({
    toolbar: {
        display: "flex",
        justifyContent: "flex-end",
        ...fr.spacing("margin", { bottom: "4v" })
    },
    columns: {
        display: "grid",
        gridTemplateColumns: `repeat(${BOARD_COLUMNS.length}, minmax(14rem, 1fr))`,
        gap: fr.spacing("3v"),
        overflowX: "auto",
        alignItems: "start"
    },
    column: {
        backgroundColor: fr.colors.decisions.background.alt.grey.default,
        borderRadius: "0.25rem",
        minHeight: "12rem",
        ...fr.spacing("padding", { topBottom: "3v", rightLeft: "2v" }),
        transition: "opacity 150ms, outline-color 150ms",
        outline: "2px solid transparent"
    },
    forbidden: {
        opacity: 0.35,
        filter: "grayscale(1)"
    },
    over: {
        outlineColor: fr.colors.decisions.border.active.blueFrance.default
    },
    columnTitle: {
        fontSize: "1rem",
        lineHeight: "1.5rem",
        ...fr.spacing("margin", { bottom: "2v" })
    },
    count: {
        fontWeight: 400,
        color: fr.colors.decisions.text.mention.grey.default
    },
    cards: {
        listStyle: "none",
        margin: 0,
        padding: 0,
        display: "flex",
        flexDirection: "column",
        gap: fr.spacing("2v"),
        minHeight: "4rem",
        "& > li": { padding: 0, touchAction: "none" }
    },
    cancelled: {
        ...fr.spacing("margin", { top: "6v" }),
        ...fr.spacing("padding", { topBottom: "2v", rightLeft: "3v" }),
        backgroundColor: fr.colors.decisions.background.alt.grey.default,
        borderRadius: "0.25rem",
        outline: "2px solid transparent"
    },
    cancelledCards: {
        listStyle: "none",
        padding: 0,
        display: "grid",
        gridTemplateColumns: "repeat(auto-fill, minmax(14rem, 1fr))",
        gap: fr.spacing("2v"),
        ...fr.spacing("margin", { top: "2v" })
    }
}));

const { i18n } = declareComponentKeys<
    | "loading"
    | "error"
    | "new task"
    | { K: "cancelled"; P: { count: number } }
    | "instructions"
    | { K: "announce start"; P: { task: string } }
    | { K: "announce over"; P: { task: string; column: string } }
    | { K: "announce end"; P: { task: string } }
    | { K: "announce cancel"; P: { task: string } }
    | { K: "move task"; P: { task: string } }
    | { K: "cancel confirm"; P: { task: string } }
    | { K: "refresh failed"; P: { message: string } }
>()("Board");

export type I18n = typeof i18n;
