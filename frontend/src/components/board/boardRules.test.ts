import { describe, expect, it } from "vitest";
import type { TaskStatus } from "@/api";
import {
    BOARD_COLUMNS,
    HUMAN_TRANSITIONS,
    allowedTargets,
    canDropOn,
    groupByStatus,
    opensRelaunchDialog,
    planDrop,
    positionBetween,
    requiresFeedback
} from "./boardRules";

const ALL: TaskStatus[] = ["todo", "running", "review", "needs_decision", "done", "cancelled"];

function task(id: string, status: TaskStatus, position: number, number = 1, allowed?: TaskStatus[]) {
    return {
        id,
        status,
        position,
        number,
        allowed_transitions: allowed ?? [...HUMAN_TRANSITIONS[status]]
    };
}

describe("columns", () => {
    it("shows the five board states in order, cancelled apart", () => {
        expect(BOARD_COLUMNS).toEqual(["todo", "running", "review", "needs_decision", "done"]);
        expect(BOARD_COLUMNS).not.toContain("cancelled");
    });

    it("groups tasks by status in position then number order, with every status present", () => {
        const groups = groupByStatus([
            task("b", "todo", 2, 2),
            task("a", "todo", 1, 5),
            task("c", "todo", 2, 1),
            task("x", "cancelled", 1)
        ]);
        expect(groups.todo.map(t => t.id)).toEqual(["a", "c", "b"]);
        expect(groups.cancelled.map(t => t.id)).toEqual(["x"]);
        expect(groups.running).toEqual([]);
        expect(Object.keys(groups).sort()).toEqual([...ALL].sort());
    });
});

describe("allowed drop targets (SPEC §4.2 human transitions)", () => {
    it.each<[TaskStatus, TaskStatus[]]>([
        ["todo", ["todo", "cancelled"]],
        ["running", ["running", "cancelled"]],
        ["review", ["review", "todo", "cancelled"]],
        ["needs_decision", ["needs_decision", "todo", "cancelled"]],
        ["done", ["done"]],
        ["cancelled", ["cancelled"]]
    ])("a %s task may go to %j", (status, expected) => {
        const t = task("t", status, 1);
        expect(ALL.filter(target => canDropOn(t, target)).sort()).toEqual([...expected].sort());
    });

    it("never offers system-only transitions", () => {
        expect(canDropOn(task("t", "todo", 1), "running")).toBe(false);
        expect(canDropOn(task("t", "running", 1), "review")).toBe(false);
        expect(canDropOn(task("t", "review", 1), "done")).toBe(false);
        expect(canDropOn(task("t", "running", 1), "needs_decision")).toBe(false);
    });

    it("follows the server's allowed_transitions when they differ", () => {
        const t = task("t", "review", 1, 1, ["cancelled"]);
        expect(allowedTargets(t)).toEqual(["cancelled"]);
        expect(canDropOn(t, "todo")).toBe(false);
    });
});

describe("relaunch", () => {
    it("requires feedback only from review", () => {
        expect(requiresFeedback("review", "todo")).toBe(true);
        expect(requiresFeedback("needs_decision", "todo")).toBe(false);
        expect(requiresFeedback("review", "cancelled")).toBe(false);
    });

    it("opens the dialog for relaunches only", () => {
        expect(opensRelaunchDialog("review", "todo")).toBe(true);
        expect(opensRelaunchDialog("needs_decision", "todo")).toBe(true);
        expect(opensRelaunchDialog("todo", "cancelled")).toBe(false);
    });
});

describe("positionBetween", () => {
    it("is strictly between its neighbours", () => {
        expect(positionBetween(1, 2)).toBe(1.5);
        expect(positionBetween(undefined, 3)).toBeLessThan(3);
        expect(positionBetween(3, undefined)).toBeGreaterThan(3);
        expect(positionBetween(undefined, undefined)).toBe(1);
    });
});

describe("planDrop", () => {
    const tasks = [
        task("a", "todo", 1, 1),
        task("b", "todo", 2, 2),
        task("c", "todo", 3, 3),
        task("r", "review", 1, 4),
        task("n", "needs_decision", 1, 5),
        task("d", "done", 1, 6)
    ];

    it("reorders within a column between the new neighbours", () => {
        expect(planDrop(tasks, "c", { type: "task", taskId: "a" })).toEqual({
            kind: "reorder",
            taskId: "c",
            position: 0
        });
        expect(planDrop(tasks, "a", { type: "task", taskId: "b" })).toEqual({
            kind: "reorder",
            taskId: "a",
            position: 2.5
        });
        expect(planDrop(tasks, "a", { type: "column", status: "todo" })).toEqual({
            kind: "reorder",
            taskId: "a",
            position: 4
        });
    });

    it("does nothing when dropped in place", () => {
        expect(planDrop(tasks, "b", { type: "task", taskId: "b" })).toEqual({ kind: "none" });
        expect(planDrop(tasks, "c", { type: "column", status: "todo" })).toEqual({ kind: "none" });
        expect(planDrop(tasks, "a", null)).toEqual({ kind: "none" });
    });

    it("refuses forbidden targets", () => {
        expect(planDrop(tasks, "a", { type: "column", status: "running" })).toEqual({ kind: "none" });
        expect(planDrop(tasks, "r", { type: "column", status: "done" })).toEqual({ kind: "none" });
        expect(planDrop(tasks, "d", { type: "task", taskId: "a" })).toEqual({ kind: "none" });
    });

    it("plans human transitions, through the dialog for relaunches", () => {
        expect(planDrop(tasks, "r", { type: "column", status: "todo" })).toEqual({
            kind: "transition",
            taskId: "r",
            from: "review",
            to: "todo",
            dialog: true
        });
        expect(planDrop(tasks, "n", { type: "task", taskId: "a" })).toMatchObject({
            to: "todo",
            dialog: true
        });
        expect(planDrop(tasks, "a", { type: "column", status: "cancelled" })).toEqual({
            kind: "transition",
            taskId: "a",
            from: "todo",
            to: "cancelled",
            dialog: false
        });
    });
});
