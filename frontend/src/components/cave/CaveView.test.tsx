import { describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { AgentOut } from "@/api";
import { apiCalls, mockApi } from "@/test/apiMock";
import { renderWithProviders } from "@/test/render";
import { CaveView } from "./CaveView";
import { validateCaveSearch } from "./caveSearch";

vi.mock("@/api/axiosInstance", () => import("@/test/apiMock"));

// The PixiJS scene needs WebGL: replace it with a list of clickable miners.
vi.mock("./CaveScene", () => ({
    default: (props: { agents: AgentOut[]; onSelect: (agent: AgentOut) => void }) => (
        <ul data-testid="scene">
            {props.agents.map(agent => (
                <li key={agent.run_id}>
                    <button type="button" onClick={() => props.onSelect(agent)}>
                        mineur {agent.task_number}
                    </button>
                </li>
            ))}
        </ul>
    )
}));

const agent: AgentOut = {
    run_id: "run-1",
    task_id: "task-1",
    task_number: 12,
    task_title: "Paginer /search",
    project_id: "11111111-1111-4111-8111-111111111111",
    project_slug: "api-stats",
    role: "worker",
    status: "running",
    activity: "working",
    started_at: "2026-12-20T10:00:00Z"
};

describe("CaveView", () => {
    it("shows the visible agents of /api/agents, filtered by project", async () => {
        mockApi({ "GET /api/agents": [agent] });
        renderWithProviders(<CaveView projectId={agent.project_id} demo={false} />);

        expect(await screen.findByText("1 agent au travail")).toBeInTheDocument();
        expect(await screen.findByRole("button", { name: "mineur 12" })).toBeInTheDocument();
        expect(apiCalls[0]).toMatchObject({
            url: "/api/agents",
            params: { project_id: agent.project_id }
        });
    });

    it("opens the task detail on the board when a miner is clicked", async () => {
        mockApi({ "GET /api/agents": [agent] });
        const { router } = renderWithProviders(<CaveView demo={false} />, { path: "/cave" });

        fireEvent.click(await screen.findByRole("button", { name: "mineur 12" }));
        await waitFor(() =>
            expect(router.state.location.pathname).toBe(`/projects/${agent.project_id}/board`)
        );
        expect(router.state.location.search).toEqual({ task: agent.task_id });
        expect(apiCalls[0]).toMatchObject({ url: "/api/agents", params: undefined });
    });

    it("lists the agents as text with links to their task", async () => {
        mockApi({ "GET /api/agents": [agent] });
        renderWithProviders(<CaveView demo={false} />, { path: "/cave" });

        const list = (await screen.findByText("Liste des agents (1)")).closest("details") as HTMLElement;
        const link = await within(list).findByRole("link", { name: "#12 Paginer /search" });
        expect(link).toHaveAttribute(
            "href",
            `/projects/${agent.project_id}/board?task=${agent.task_id}`
        );
        expect(within(list).getByText(/api-stats · worker · creuse/)).toBeInTheDocument();
    });

    it("runs on demo agents without calling the backend", async () => {
        mockApi({});
        renderWithProviders(<CaveView demo />, { path: "/cave" });

        expect(await screen.findByText("Démo")).toBeInTheDocument();
        const miners = await screen.findAllByRole("button", { name: /^mineur / });
        expect(miners.length).toBeGreaterThanOrEqual(5);
        expect(screen.getByRole("status")).toHaveTextContent(`${miners.length} agents au travail`);
        expect(apiCalls).toEqual([]);
        // Demo tasks do not exist: no link to a board.
        const list = screen.getByText(/^Liste des agents/).closest("details") as HTMLElement;
        expect(within(list).queryAllByRole("link")).toEqual([]);
    });
});

describe("validateCaveSearch", () => {
    it("turns demo on for ?demo=1 only", () => {
        expect(validateCaveSearch({ demo: 1 })).toEqual({ demo: true });
        expect(validateCaveSearch({ demo: "1" })).toEqual({ demo: true });
        expect(validateCaveSearch({ demo: "true" })).toEqual({ demo: true });
        expect(validateCaveSearch({ demo: "0" })).toEqual({});
        expect(validateCaveSearch({})).toEqual({});
    });
});
