import type { TaskEventOut, TaskStatus } from "@/api";

type Data = Record<string, unknown>;

const str = (value: unknown): string | undefined =>
    typeof value === "string" && value !== "" ? value : undefined;
const num = (value: unknown): number | undefined => (typeof value === "number" ? value : undefined);

export type EventSummary = {
    /** For `status_changed`: the move, as statuses to label. */
    move?: { from: TaskStatus; to: TaskStatus };
    /** Short facts to show after the kind (reason, attempt, PR number...). */
    details: {
        key: "reason" | "feedback" | "attempt" | "run status" | "pull request" | "detail";
        value: string;
    }[];
};

/** The parts of an event's `data` worth showing, whatever the backend adds later. */
export function summarizeEvent(event: Pick<TaskEventOut, "kind" | "data">): EventSummary {
    const data = (event.data ?? {}) as Data;
    const details: EventSummary["details"] = [];
    const push = (key: EventSummary["details"][number]["key"], value: string | number | undefined) => {
        if (value !== undefined) details.push({ key, value: String(value) });
    };

    let move: EventSummary["move"];
    switch (event.kind) {
        case "status_changed": {
            const from = str(data.from);
            const to = str(data.to);
            if (from && to) move = { from: from as TaskStatus, to: to as TaskStatus };
            push("reason", str(data.reason));
            push("feedback", str(data.feedback));
            break;
        }
        case "run_started":
            push("attempt", num(data.attempt));
            break;
        case "run_ended":
            push("run status", str(data.status));
            push("reason", str(data.reason));
            push("detail", str(data.detail));
            break;
        case "pr_opened":
        case "pr_merged":
        case "pr_closed":
            push("pull request", num(data.pr_number));
            break;
        default:
            break;
    }
    return { move, details };
}
