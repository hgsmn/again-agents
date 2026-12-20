import { describe, expect, it } from "vitest";
import { summarizeEvent } from "./taskEvents";

describe("summarizeEvent", () => {
    it("shows the move, reason and feedback of a status change", () => {
        expect(
            summarizeEvent({
                kind: "status_changed",
                data: { from: "review", to: "todo", feedback: "Ajoute des tests", reason: "relaunch" }
            })
        ).toEqual({
            move: { from: "review", to: "todo" },
            details: [
                { key: "reason", value: "relaunch" },
                { key: "feedback", value: "Ajoute des tests" }
            ]
        });
    });

    it("keeps only known, well-typed fields", () => {
        expect(
            summarizeEvent({ kind: "run_started", data: { attempt: 2, sandbox: "t-1" } }).details
        ).toEqual([{ key: "attempt", value: "2" }]);
        expect(summarizeEvent({ kind: "pr_opened", data: { pr_number: "7" } }).details).toEqual([]);
        expect(summarizeEvent({ kind: "status_changed", data: { from: 1 } })).toEqual({
            move: undefined,
            details: []
        });
        expect(summarizeEvent({ kind: "created", data: {} })).toEqual({ move: undefined, details: [] });
    });
});
