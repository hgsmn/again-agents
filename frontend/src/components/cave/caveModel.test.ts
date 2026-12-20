import { describe, expect, it } from "vitest";
import type { Activity, AgentOut } from "@/api";
import {
    DEMO_CYCLE_MS,
    ENTER_MS,
    ENTRANCE,
    LEAVE_MS,
    demoAgents,
    formatDuration,
    isGone,
    minerPose,
    minerPosition,
    reconcile,
    roleColor,
    slotPosition,
    spawnSparks,
    stepParticles
} from "./caveModel";

function agent(runId: string, overrides: Partial<AgentOut> = {}): AgentOut {
    return {
        run_id: runId,
        task_id: `task-${runId}`,
        task_number: 1,
        task_title: "Tâche",
        project_id: "p",
        project_slug: "demo",
        role: "worker",
        status: "running",
        activity: "working",
        started_at: "2026-12-20T10:00:00Z",
        ...overrides
    };
}

describe("reconcile", () => {
    it("brings new agents in at the first free slots", () => {
        const miners = reconcile(
            [],
            [agent("b", { started_at: "2026-12-20T10:05:00Z" }), agent("a")],
            1000
        );
        expect(miners.map(m => [m.key, m.slot, m.phase, m.enteredAt])).toEqual([
            ["a", 0, "present", 1000],
            ["b", 1, "present", 1000]
        ]);
    });

    it("keeps known miners at their slot and refreshes their data", () => {
        const first = reconcile([], [agent("a"), agent("b")], 0);
        const next = reconcile(first, [agent("b", { activity: "blocked" })], 5000);
        const b = next.find(m => m.key === "b");
        expect(b).toMatchObject({ slot: 1, phase: "present", enteredAt: 0 });
        expect(b?.agent.activity).toBe("blocked");
    });

    it("walks vanished agents out, then drops them after LEAVE_MS", () => {
        const first = reconcile([], [agent("a"), agent("b")], 0);
        const leaving = reconcile(first, [agent("b")], 1000);
        expect(leaving.find(m => m.key === "a")).toMatchObject({
            phase: "leaving",
            since: 1000,
            slot: 0
        });

        // Still leaving: its slot stays reserved.
        const meanwhile = reconcile(leaving, [agent("b"), agent("c")], 1000 + LEAVE_MS / 2);
        expect(meanwhile.find(m => m.key === "c")?.slot).toBe(2);
        expect(meanwhile.find(m => m.key === "a")?.phase).toBe("leaving");

        const later = reconcile(meanwhile, [agent("b"), agent("c")], 1000 + LEAVE_MS);
        expect(later.map(m => m.key)).toEqual(["b", "c"]);
        // The freed slot is reused by the next arrival.
        expect(
            reconcile(later, [agent("b"), agent("c"), agent("d")], 9000).find(m => m.key === "d")?.slot
        ).toBe(0);
    });

    it("lets a leaving miner come back without a jump", () => {
        const first = reconcile([], [agent("a")], 0);
        const leaving = reconcile(first, [], 3000);
        const at = 3000 + LEAVE_MS / 2;
        const before = minerPosition(leaving[0], at);
        const back = reconcile(leaving, [agent("a")], at);
        expect(back).toEqual([expect.objectContaining({ key: "a", phase: "present", slot: 0 })]);
        // Same place right after coming back (the old enteredAt would teleport it to its slot)...
        const after = minerPosition(back[0], at);
        expect(after.x).toBeCloseTo(before.x, 6);
        expect(after.y).toBeCloseTo(before.y, 6);
        // ...then it walks back to its slot.
        expect(minerPosition(back[0], at + ENTER_MS)).toMatchObject(slotPosition(0));
    });

    it("isGone only after the exit walk", () => {
        const leaving = reconcile(reconcile([], [agent("a")], 0), [], 100)[0];
        expect(isGone(leaving, 100 + LEAVE_MS - 1)).toBe(false);
        expect(isGone(leaving, 100 + LEAVE_MS)).toBe(true);
    });
});

describe("minerPosition", () => {
    const [miner] = reconcile([], [agent("a")], 0);
    const slot = slotPosition(0);

    it("walks in from the entrance to the slot", () => {
        expect(minerPosition(miner, 0)).toMatchObject({
            x: ENTRANCE.x,
            y: ENTRANCE.y,
            alpha: 0,
            walking: true
        });
        const midway = minerPosition(miner, ENTER_MS / 2);
        expect(midway.x).toBeGreaterThan(ENTRANCE.x);
        expect(midway.x).toBeLessThan(slot.x);
        expect(minerPosition(miner, ENTER_MS)).toMatchObject({
            x: slot.x,
            y: slot.y,
            alpha: 1,
            walking: false
        });
        expect(minerPosition(miner, ENTER_MS * 10)).toMatchObject({ x: slot.x, y: slot.y, alpha: 1 });
    });

    it("walks out and fades away", () => {
        const leaving = { ...miner, phase: "leaving" as const, since: 10_000 };
        expect(minerPosition(leaving, 10_000)).toMatchObject({ x: slot.x, y: slot.y, alpha: 1 });
        expect(minerPosition(leaving, 10_000 + LEAVE_MS)).toMatchObject({
            x: ENTRANCE.x,
            y: ENTRANCE.y,
            alpha: 0,
            walking: false
        });
    });
});

describe("slotPosition", () => {
    it("gives distinct places inside the scene", () => {
        const points = Array.from({ length: 18 }, (_, slot) => slotPosition(slot));
        expect(new Set(points.map(p => `${p.x},${p.y}`)).size).toBe(18);
        for (const point of points) {
            expect(point.x).toBeGreaterThan(0);
            expect(point.x).toBeLessThan(1);
            expect(point.y).toBeGreaterThan(0);
            expect(point.y).toBeLessThan(1);
        }
    });
});

describe("minerPose", () => {
    it("digs with sparks when working", () => {
        const angles = Array.from({ length: 10 }, (_, i) => minerPose("working", i * 70).pickaxe);
        expect(Math.max(...angles) - Math.min(...angles)).toBeGreaterThan(1);
        expect(Array.from({ length: 70 }, (_, i) => minerPose("working", i * 10).sparks)).toContain(
            true
        );
    });

    it("sits with a question mark while waiting for review", () => {
        expect(minerPose("waiting_review", 123)).toMatchObject({
            seated: true,
            bubble: "?",
            pickaxe: 0,
            sparks: false
        });
    });

    it("blinks red when blocked", () => {
        expect(minerPose("blocked", 0).alert).toBe(true);
        expect(minerPose("blocked", 450).alert).toBe(false);
        expect(minerPose("blocked", 850).alert).toBe(true);
        expect(minerPose("blocked", 0).bubble).toBe("!");
    });

    it("appears with a halo when starting", () => {
        const halos = [0, 300, 600, 900].map(t => minerPose("starting", t).halo);
        expect(Math.min(...halos)).toBeGreaterThan(0);
        expect(minerPose("working", 0).halo).toBe(0);
    });

    it("covers every activity", () => {
        for (const activity of ["starting", "working", "waiting_review", "blocked"] as Activity[]) {
            expect(minerPose(activity, 0)).toBeDefined();
        }
    });
});

describe("roleColor", () => {
    it("is stable per role and differs between common roles", () => {
        expect(roleColor("worker")).toBe(roleColor("worker"));
        expect(new Set(["worker", "reviewer", "doc", "tester"].map(roleColor)).size).toBeGreaterThan(1);
    });
});

describe("formatDuration", () => {
    const start = "2026-12-20T10:00:00Z";
    const at = (minutes: number) => Date.parse(start) + minutes * 60_000;

    it("formats minutes and hours", () => {
        expect(formatDuration(start, at(0.5))).toBe("< 1 min");
        expect(formatDuration(start, at(12))).toBe("12 min");
        expect(formatDuration(start, at(125))).toBe("2 h 05");
        expect(formatDuration(null, at(5))).toBe("—");
        expect(formatDuration("not a date", at(5))).toBe("< 1 min");
    });
});

describe("particles", () => {
    it("fall and die out", () => {
        let random = 0;
        const sparks = spawnSparks({ x: 0.5, y: 0.5 }, () => (random = (random + 0.37) % 1), 3);
        expect(sparks).toHaveLength(3);
        const later = stepParticles(sparks, 100);
        expect(later.every((p, i) => p.vy > sparks[i].vy && p.life < sparks[i].life)).toBe(true);
        expect(stepParticles(sparks, 2000)).toEqual([]);
    });
});

describe("demoAgents", () => {
    it("is deterministic within a cycle and shows a varied crew", () => {
        const now = 5 * DEMO_CYCLE_MS + 10;
        expect(demoAgents(now)).toEqual(demoAgents(now + 1000));
        const crew = demoAgents(now);
        expect(crew.length).toBeGreaterThanOrEqual(5);
        expect(new Set(crew.map(a => a.run_id)).size).toBe(crew.length);
        expect(new Set(crew.map(a => a.activity)).size).toBeGreaterThan(1);
    });

    it("changes between cycles: some leave, some arrive", () => {
        const before = new Set(demoAgents(0).map(a => a.run_id));
        const after = new Set(demoAgents(DEMO_CYCLE_MS).map(a => a.run_id));
        expect([...after].some(id => !before.has(id))).toBe(true);
        expect([...before].some(id => !after.has(id))).toBe(true);
    });
});
