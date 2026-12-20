/**
 * Cave view logic (SPEC §8.3), free of PixiJS so it can be unit-tested. Coordinates are normalised
 * (0..1 across the scene); `CaveScene` scales them to the canvas.
 */
import type { Activity, AgentOut } from "@/api";

export const ENTER_MS = 1500;
export const LEAVE_MS = 1500;
/** Where miners come in and go out: the tunnel on the left. */
export const ENTRANCE = { x: -0.04, y: 0.82 } as const;

/** Ledges (y) of the cave, bottom first, and miners per ledge. */
export const LEDGES = [0.82, 0.58, 0.34] as const;
const PER_LEDGE = 6;

export type Point = { x: number; y: number };

export type Miner = {
    /** One miner per run (`run_id`). */
    key: string;
    agent: AgentOut;
    /** Stable place in the cave while the miner is shown. */
    slot: number;
    phase: "present" | "leaving";
    /** When the current phase began. */
    since: number;
    /** When the miner started walking in. */
    enteredAt: number;
};

/** Position of a slot: fixed, so a miner never moves because others come or go. */
export function slotPosition(slot: number): Point {
    const ledge = Math.floor(slot / PER_LEDGE) % LEDGES.length;
    const index = slot % PER_LEDGE;
    // Beyond the capacity, later laps are nudged so miners do not overlap exactly.
    const lap = Math.floor(slot / (PER_LEDGE * LEDGES.length));
    const x = 0.14 + (index * 0.76) / (PER_LEDGE - 1) + lap * 0.04;
    return { x: Math.min(x, 0.96), y: LEDGES[ledge] };
}

/**
 * Next miners after a refresh of `/api/agents`: new runs walk in to the first free slot, known runs keep
 * their slot, vanished runs walk out and are dropped after `LEAVE_MS`.
 */
export function reconcile(
    previous: readonly Miner[],
    agents: readonly AgentOut[],
    now: number
): Miner[] {
    const byKey = new Map(agents.map(agent => [agent.run_id, agent]));
    const next: Miner[] = [];
    const usedSlots = new Set<number>();

    for (const miner of previous) {
        const agent = byKey.get(miner.key);
        if (agent) {
            if (miner.phase === "leaving") {
                // Back before it was gone: walk in again from where it is on the way out.
                next.push({
                    ...miner,
                    agent,
                    phase: "present",
                    since: now,
                    enteredAt: resumeEntry(miner, now)
                });
            } else {
                next.push({ ...miner, agent });
            }
        } else if (miner.phase === "present") {
            next.push({ ...miner, phase: "leaving", since: now });
        } else if (now - miner.since < LEAVE_MS) {
            next.push(miner);
        } else {
            continue;
        }
        usedSlots.add(miner.slot);
    }

    const known = new Set(previous.map(miner => miner.key));
    const arrivals = agents
        .filter(agent => !known.has(agent.run_id))
        .sort(
            (a, b) =>
                (a.started_at ?? "").localeCompare(b.started_at ?? "") ||
                a.run_id.localeCompare(b.run_id)
        );
    for (const agent of arrivals) {
        let slot = 0;
        while (usedSlots.has(slot)) slot++;
        usedSlots.add(slot);
        next.push({ key: agent.run_id, agent, slot, phase: "present", since: now, enteredAt: now });
    }
    return next;
}

/**
 * `enteredAt` that puts a returning miner where it is on its way out: the walk-in progress `t` with
 * easeOutCubic(t) = 1 - easeInCubic(leave progress), i.e. t = 1 - cbrt(easeInCubic(leave progress)).
 */
function resumeEntry(miner: Miner, now: number): number {
    const leave = clamp01((now - miner.since) / LEAVE_MS);
    const t = 1 - Math.cbrt(easeInCubic(leave));
    return now - t * ENTER_MS;
}

/** Whether a leaving miner is gone and can be dropped from the scene. */
export function isGone(miner: Miner, now: number): boolean {
    return miner.phase === "leaving" && now - miner.since >= LEAVE_MS;
}

const clamp01 = (value: number) => Math.min(1, Math.max(0, value));
const easeOutCubic = (t: number) => 1 - (1 - t) ** 3;
const easeInCubic = (t: number) => t ** 3;
// Exact at both ends (t = 0 and t = 1), unlike a + (b - a) * t.
const lerp = (a: number, b: number, t: number) => a * (1 - t) + b * t;

/** Where a miner is drawn at `now`: walking in, standing at its slot, or walking out. */
export function minerPosition(miner: Miner, now: number): Point & { alpha: number; walking: boolean } {
    const slot = slotPosition(miner.slot);
    if (miner.phase === "leaving") {
        const t = clamp01((now - miner.since) / LEAVE_MS);
        const e = easeInCubic(t);
        return {
            x: lerp(slot.x, ENTRANCE.x, e),
            y: lerp(slot.y, ENTRANCE.y, e),
            alpha: 1 - t,
            walking: t < 1
        };
    }
    const t = clamp01((now - miner.enteredAt) / ENTER_MS);
    const e = easeOutCubic(t);
    return {
        x: lerp(ENTRANCE.x, slot.x, e),
        y: lerp(ENTRANCE.y, slot.y, e),
        alpha: clamp01(t * 2),
        walking: t < 1
    };
}

export type MinerPose = {
    /** Pickaxe angle in radians (0 = resting). */
    pickaxe: number;
    /** Vertical offset in pixels (negative = up). */
    bob: number;
    seated: boolean;
    bubble: "?" | "!" | null;
    /** Red body while blinking (`blocked`). */
    alert: boolean;
    /** Glow ring radius factor while appearing (`starting`), 0 when none. */
    halo: number;
    /** The pickaxe hits the rock: spawn sparks. */
    sparks: boolean;
};

const BLINK_MS = 400;
const SWING_MS = 700;

/** Animation of a miner by activity (SPEC §8.3). */
export function minerPose(activity: Activity, now: number): MinerPose {
    const rest: MinerPose = {
        pickaxe: 0,
        bob: 0,
        seated: false,
        bubble: null,
        alert: false,
        halo: 0,
        sparks: false
    };
    switch (activity) {
        case "starting": {
            const phase = (now % 1200) / 1200;
            return {
                ...rest,
                halo: 0.6 + 0.4 * Math.sin(phase * 2 * Math.PI),
                bob: -2 * Math.abs(Math.sin(phase * Math.PI))
            };
        }
        case "working": {
            const phase = (now % SWING_MS) / SWING_MS;
            const swing = Math.sin(phase * 2 * Math.PI);
            return {
                ...rest,
                pickaxe: -0.9 * swing,
                bob: swing > 0 ? -1 : 0,
                sparks: phase >= 0.2 && phase < 0.3
            };
        }
        case "waiting_review":
            return { ...rest, seated: true, bubble: "?" };
        case "blocked":
            return { ...rest, bubble: "!", alert: Math.floor(now / BLINK_MS) % 2 === 0 };
    }
}

const ROLE_COLORS = [
    0x3a7bd5, 0xe1a400, 0x2e9e6b, 0xc0397a, 0x7b5cd6, 0xd9622b, 0x1f9bb0, 0x8a8f2a
] as const;

/** One colour per role, stable across sessions. */
export function roleColor(role: string): number {
    let hash = 0;
    for (const char of role) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
    return ROLE_COLORS[hash % ROLE_COLORS.length];
}

/** Elapsed time since `startedAt`, for the hover bubble. */
export function formatDuration(startedAt: string | null, now: number): string {
    if (!startedAt) return "—";
    const minutes = Math.floor((now - Date.parse(startedAt)) / 60_000);
    if (!(minutes >= 1)) return "< 1 min";
    if (minutes < 60) return `${minutes} min`;
    return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")}`;
}

export type Particle = { x: number; y: number; vx: number; vy: number; life: number };

const GRAVITY = 0.9; // normalised units per s²

/** A few sparks at the pickaxe tip. `random` returns values in [0, 1). */
export function spawnSparks(origin: Point, random: () => number, count = 4): Particle[] {
    return Array.from({ length: count }, () => ({
        x: origin.x,
        y: origin.y,
        vx: (random() - 0.5) * 0.12,
        vy: -0.05 - random() * 0.1,
        life: 0.4 + random() * 0.3
    }));
}

/** Advances particles by `dtMs` and drops the dead ones. */
export function stepParticles(particles: readonly Particle[], dtMs: number): Particle[] {
    const dt = dtMs / 1000;
    return particles
        .map(p => ({
            x: p.x + p.vx * dt,
            y: p.y + p.vy * dt,
            vx: p.vx,
            vy: p.vy + GRAVITY * dt,
            life: p.life - dt
        }))
        .filter(p => p.life > 0);
}

/** `?demo=1`: how often the demo crew changes. */
export const DEMO_CYCLE_MS = 12_000;

const DEMO_CREW = [
    { role: "worker", title: "Paginer l'endpoint /search", project: "api-stats" },
    { role: "worker", title: "Ajouter le mode sombre", project: "portail" },
    { role: "reviewer", title: "Relire la migration des tarifs", project: "api-stats" },
    { role: "worker", title: "Corriger le focus du menu", project: "portail" },
    { role: "doc", title: "Documenter l'API publique", project: "api-stats" },
    { role: "worker", title: "Mettre à jour FastAPI", project: "portail" },
    { role: "tester", title: "Couvrir l'export CSV", project: "portail" },
    { role: "worker", title: "Supprimer le code mort", project: "api-stats" }
] as const;

const DEMO_ACTIVITIES: readonly Activity[] = [
    "working",
    "working",
    "waiting_review",
    "starting",
    "working",
    "blocked"
];

/** Fake agents for `?demo=1` (no backend): a crew that changes every `DEMO_CYCLE_MS`, deterministic in `now`. */
export function demoAgents(now: number): AgentOut[] {
    const cycle = Math.floor(now / DEMO_CYCLE_MS);
    return DEMO_CREW.flatMap((member, index) => {
        // Each member is away one cycle out of four, not all at once.
        if ((index + cycle) % 4 === 0) return [];
        const activity = DEMO_ACTIVITIES[(index + cycle) % DEMO_ACTIVITIES.length];
        return [
            {
                run_id: `demo-run-${index}-${Math.floor((index + cycle) / 4)}`,
                task_id: `demo-task-${index}`,
                task_number: 100 + index,
                task_title: member.title,
                project_id: `demo-project-${member.project}`,
                project_slug: member.project,
                role: member.role,
                status: activity === "starting" ? "creating" : "running",
                activity,
                started_at: new Date(cycle * DEMO_CYCLE_MS - (index + 1) * 7 * 60_000).toISOString()
            }
        ];
    });
}
