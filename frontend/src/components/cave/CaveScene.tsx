/**
 * PixiJS rendering of the cave (SPEC §8.3). Isolated here and lazy-loaded; all logic is in caveModel.ts.
 * Characters are original: round little miners with a head lamp, one colour per role.
 */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Application, Circle, Container, Graphics, Text } from "pixi.js";
import type { AgentOut } from "@/api";
import {
    ENTRANCE,
    LEDGES,
    isGone,
    minerPose,
    minerPosition,
    reconcile,
    roleColor,
    spawnSparks,
    stepParticles,
    type Miner,
    type MinerPose,
    type Particle
} from "./caveModel";

type Props = {
    agents: AgentOut[];
    onSelect: (agent: AgentOut) => void;
    /** Renders the hover bubble (DOM, so it uses the app's fonts and i18n). */
    renderTooltip: (agent: AgentOut) => ReactNode;
    /** Miners can be clicked (not in demo mode). */
    interactive: boolean;
    /** Shown when the browser cannot render the scene (no WebGL). */
    unavailableMessage: string;
};

/** Tooltip width budget, to flip it left of the cursor near the right edge. */
const TOOLTIP_WIDTH = 320;

type MinerView = {
    root: Container;
    body: Graphics;
    bubble: Text;
    label: Text;
    hitArea: Circle;
    lastSpark: number;
};

const ROCK = 0x2b2420;
const LEDGE = 0x54443a;
const LEDGE_EDGE = 0x6b584b;
const HELMET = 0xf2c94c;
const ALERT = 0xd64545;

export default function CaveScene(props: Props) {
    const hostRef = useRef<HTMLDivElement>(null);
    const minersRef = useRef<Miner[]>([]);
    const onSelectRef = useRef(props.onSelect);
    const interactiveRef = useRef(props.interactive);
    const [failed, setFailed] = useState(false);
    const [hover, setHover] = useState<{ key: string; agent: AgentOut; left: number; top: number }>();

    useEffect(() => {
        onSelectRef.current = props.onSelect;
        interactiveRef.current = props.interactive;
    }, [props.onSelect, props.interactive]);

    useEffect(() => {
        minersRef.current = reconcile(minersRef.current, props.agents, performance.now());
    }, [props.agents]);

    useEffect(() => {
        const host = hostRef.current;
        if (!host) return;
        const app = new Application();
        let ready = false;
        let disposed = false;

        const background = new Graphics();
        const layer = new Container();
        const sparks = new Graphics();
        const views = new Map<string, MinerView>();
        let particles: Particle[] = [];

        const frame = (deltaMs: number) => {
            const now = performance.now();
            const { width, height } = app.screen;
            const size = Math.max(10, Math.min(22, height * 0.035));
            minersRef.current = minersRef.current.filter(miner => !isGone(miner, now));
            const shown = new Set<string>();

            for (const miner of minersRef.current) {
                shown.add(miner.key);
                let view = views.get(miner.key);
                if (!view) {
                    view = createView(miner.key);
                    views.set(miner.key, view);
                    layer.addChild(view.root);
                }
                const position = minerPosition(miner, now);
                // Offset per miner so they do not all swing in sync.
                const pose = minerPose(miner.agent.activity, now + phaseOffset(miner.key));
                view.root.position.set(position.x * width, position.y * height + pose.bob);
                view.root.alpha = position.alpha;
                view.root.zIndex = Math.round(position.y * 1000);
                view.hitArea.y = -size;
                view.hitArea.radius = size * 1.6;
                view.root.cursor = interactiveRef.current ? "pointer" : "default";
                drawMiner(view, miner, pose, size, position.walking);

                if (pose.sparks && !position.walking && now - view.lastSpark > 300) {
                    view.lastSpark = now;
                    const tip = {
                        x: position.x + (size * 1.9) / width,
                        y: position.y - (size * 0.4) / height
                    };
                    particles.push(...spawnSparks(tip, Math.random));
                }
            }
            for (const [key, view] of views) {
                if (!shown.has(key)) {
                    view.root.destroy({ children: true });
                    views.delete(key);
                    // Destroyed under the cursor: no pointerout will come.
                    setHover(current => (current?.key === key ? undefined : current));
                }
            }

            particles = stepParticles(particles, deltaMs);
            sparks.clear();
            for (const particle of particles) {
                sparks
                    .circle(particle.x * width, particle.y * height, 1.6)
                    .fill({ color: 0xffd166, alpha: Math.min(1, particle.life * 2) });
            }
        };

        const createView = (key: string): MinerView => {
            const root = new Container();
            root.eventMode = "static";
            const hitArea = new Circle(0, 0, 1);
            root.hitArea = hitArea;
            const body = new Graphics();
            const bubble = new Text({
                text: "",
                style: { fontFamily: "sans-serif", fontSize: 14, fontWeight: "bold", fill: 0x1e1e1e }
            });
            bubble.anchor.set(0.5);
            const label = new Text({
                text: "",
                style: { fontFamily: "sans-serif", fontSize: 11, fill: 0xf4efe9 }
            });
            label.anchor.set(0.5, 0);
            root.addChild(body, bubble, label);
            root.on("pointerover", event => {
                const miner = minersRef.current.find(candidate => candidate.key === key);
                if (!miner) return;
                // Near the right edge, show the bubble on the left of the cursor.
                const flip = event.global.x + 16 + TOOLTIP_WIDTH > host.clientWidth;
                const left = flip
                    ? Math.max(8, event.global.x - 16 - TOOLTIP_WIDTH)
                    : event.global.x + 16;
                setHover({ key, agent: miner.agent, left, top: Math.max(8, event.global.y - 72) });
            });
            root.on("pointerout", () =>
                setHover(current => (current?.key === key ? undefined : current))
            );
            root.on("pointertap", () => {
                const miner = minersRef.current.find(candidate => candidate.key === key);
                if (miner) onSelectRef.current(miner.agent);
            });
            return { root, body, bubble, label, hitArea, lastSpark: 0 };
        };

        // Pixi's resizeTo only follows the window; the host can change size on its own (scrollbar, layout).
        const observer = new ResizeObserver(() => {
            if (ready && !disposed) app.resize();
        });

        void (async () => {
            try {
                await app.init({
                    resizeTo: host,
                    antialias: true,
                    background: ROCK,
                    preference: "webgl"
                });
            } catch {
                if (!disposed) setFailed(true);
                return;
            }
            ready = true;
            if (disposed) {
                app.destroy(true, { children: true });
                return;
            }
            app.canvas.setAttribute("aria-hidden", "true");
            host.appendChild(app.canvas);
            layer.sortableChildren = true;
            app.stage.addChild(background, layer, sparks);
            drawBackground(background, app.screen.width, app.screen.height);
            app.renderer.on("resize", (width: number, height: number) =>
                drawBackground(background, width, height)
            );
            app.ticker.add(ticker => frame(ticker.deltaMS));
            observer.observe(host);
        })();

        return () => {
            disposed = true;
            observer.disconnect();
            if (ready) app.destroy(true, { children: true });
        };
    }, []);

    // The latest state of the hovered agent, not the one when the pointer came in.
    const hovered = hover && (props.agents.find(agent => agent.run_id === hover.key) ?? hover.agent);

    return (
        <div
            ref={hostRef}
            style={{ position: "relative", width: "100%", height: "100%", overflow: "hidden" }}
        >
            {failed && <p style={{ color: "#f4efe9", padding: "1rem" }}>{props.unavailableMessage}</p>}
            {hover && hovered && (
                <div
                    role="tooltip"
                    style={{
                        position: "absolute",
                        left: hover.left,
                        top: hover.top,
                        width: TOOLTIP_WIDTH,
                        pointerEvents: "none",
                        zIndex: 1
                    }}
                >
                    {props.renderTooltip(hovered)}
                </div>
            )}
        </div>
    );
}

function phaseOffset(key: string): number {
    let hash = 0;
    for (const char of key) hash = (hash * 33 + char.charCodeAt(0)) >>> 0;
    return hash % 1000;
}

function drawMiner(view: MinerView, miner: Miner, pose: MinerPose, s: number, walking: boolean) {
    const g = view.body;
    const color = pose.alert ? ALERT : roleColor(miner.agent.role);
    const step = walking ? Math.sin(performance.now() / 90) * s * 0.25 : 0;
    g.clear();

    if (pose.halo > 0) {
        g.circle(0, -s, s * 1.9 * pose.halo).fill({ color: 0xfff3b0, alpha: 0.22 });
    }
    // Lamp beam, ahead of the miner.
    g.poly([s * 0.55, -s * 1.55, s * 4.2, -s * 2.4, s * 4.2, -s * 0.6]).fill({
        color: 0xfff6d5,
        alpha: 0.1
    });

    // Legs (hidden when seated).
    if (!pose.seated) {
        g.roundRect(-s * 0.55 + step, -s * 0.35, s * 0.38, s * 0.45, s * 0.12).fill(0x3b3b3b);
        g.roundRect(s * 0.17 - step, -s * 0.35, s * 0.38, s * 0.45, s * 0.12).fill(0x3b3b3b);
    }
    // Round body.
    const bodyY = pose.seated ? -s * 0.75 : -s;
    if (pose.seated) {
        g.ellipse(0, bodyY, s * 1.05, s * 0.8).fill(color);
    } else {
        g.circle(0, bodyY, s).fill(color);
    }
    // Helmet with head lamp. Explicit moveTo: arc() would otherwise continue the previous path.
    const helmetY = bodyY - s * 0.35;
    g.moveTo(-s * 0.95, helmetY)
        .arc(0, helmetY, s * 0.95, Math.PI, 2 * Math.PI)
        .closePath()
        .fill(HELMET);
    g.rect(-s, helmetY - s * 0.07, s * 2, s * 0.14).fill(0xd4a72c);
    g.circle(s * 0.62, bodyY - s * 0.9, s * 0.22).fill(0xfffbe6);
    // Eyes, under the helmet brim.
    g.circle(s * 0.2, bodyY + s * 0.05, s * 0.12).fill(0x1e1e1e);
    g.circle(s * 0.55, bodyY + s * 0.05, s * 0.12).fill(0x1e1e1e);

    // Pickaxe: handle from the hand, head across it.
    if (!pose.seated) {
        const angle = -0.7 + pose.pickaxe;
        const hand = { x: s * 0.8, y: bodyY + s * 0.2 };
        const tip = { x: hand.x + Math.cos(angle) * s * 1.4, y: hand.y + Math.sin(angle) * s * 1.4 };
        g.moveTo(hand.x, hand.y)
            .lineTo(tip.x, tip.y)
            .stroke({ width: Math.max(2, s * 0.14), color: 0x8b5a2b });
        const head = {
            x: Math.cos(angle + Math.PI / 2) * s * 0.5,
            y: Math.sin(angle + Math.PI / 2) * s * 0.5
        };
        g.moveTo(tip.x - head.x, tip.y - head.y)
            .lineTo(tip.x + head.x, tip.y + head.y)
            .stroke({ width: Math.max(2, s * 0.18), color: 0xb8bcc2 });
    }

    // Speech bubble ("?" waiting for review, "!" blocked).
    view.bubble.visible = pose.bubble !== null;
    if (pose.bubble) {
        const bx = s * 0.9;
        const by = bodyY - s * 2.1;
        g.roundRect(bx - s * 0.55, by - s * 0.55, s * 1.1, s * 1.1, s * 0.3).fill(0xffffff);
        g.poly([
            bx - s * 0.3,
            by + s * 0.5,
            bx - s * 0.05,
            by + s * 0.5,
            bx - s * 0.45,
            by + s * 0.9
        ]).fill(0xffffff);
        view.bubble.text = pose.bubble;
        view.bubble.style.fontSize = Math.round(s * 0.9);
        view.bubble.style.fill = pose.bubble === "!" ? ALERT : 0x1e1e1e;
        view.bubble.position.set(bx, by);
    }

    view.label.text = `#${miner.agent.task_number}`;
    view.label.style.fontSize = Math.max(10, Math.round(s * 0.6));
    view.label.position.set(0, s * 0.2);
}

function drawBackground(g: Graphics, width: number, height: number) {
    g.clear();
    g.rect(0, 0, width, height).fill(ROCK);

    // Stalactites along the ceiling.
    for (let i = 0; i < 24; i++) {
        const x = ((i + 0.5) / 24) * width;
        const length = height * (0.04 + 0.05 * Math.abs(Math.sin(i * 12.9898)));
        g.poly([x - width * 0.012, 0, x + width * 0.012, 0, x, length]).fill(0x221c19);
    }

    // Ledges the miners stand on, with an uneven top edge.
    for (const [index, y] of LEDGES.entries()) {
        const top = y * height;
        const left = 0.06 * width;
        const right = 0.99 * width;
        const points: number[] = [left, top];
        for (let k = 1; k < 12; k++) {
            const x = left + ((right - left) * k) / 12;
            points.push(x, top + Math.sin(k * 3.7 + index) * height * 0.006);
        }
        points.push(right, top, right, top + height * 0.05, left + width * 0.02, top + height * 0.06);
        g.poly(points).fill(LEDGE);
        g.moveTo(left, top).lineTo(right, top).stroke({ width: 2, color: LEDGE_EDGE, alpha: 0.6 });
    }

    // Tunnel where miners come in and go out.
    g.ellipse(0, ENTRANCE.y * height - height * 0.06, width * 0.06, height * 0.09).fill(0x0e0b0a);

    // A few crystals.
    const crystals = [0x6ec6ff, 0xb38cff, 0x7ee0b5];
    for (let i = 0; i < 9; i++) {
        const x = (0.1 + ((i * 0.37) % 0.85)) * width;
        const y = (0.12 + ((i * 0.23) % 0.2) + Math.floor(i / 3) * 0.24) * height;
        const r = Math.max(4, height * 0.012);
        g.poly([x, y - r * 1.6, x + r, y, x, y + r * 0.6, x - r, y]).fill({
            color: crystals[i % 3],
            alpha: 0.55
        });
    }
}
