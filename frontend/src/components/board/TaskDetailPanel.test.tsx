import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { apiCalls, apiError, mockApi } from "@/test/apiMock";
import { makeTask } from "@/test/fixtures";
import { renderWithProviders } from "@/test/render";
import { TaskDetailPanel } from "./TaskDetailPanel";

vi.mock("@/api/axiosInstance", () => import("@/test/apiMock"));

const task = {
    ...makeTask({
        number: 9,
        title: "Corriger le cache",
        status: "review" as const,
        description: "## Contexte\n\nLe cache **expire** trop tôt.",
        feedback: "Ajoute un test",
        pr_number: 3,
        pr_url: "https://github.com/org/demo/pull/3",
        attempts: 1
    }),
    runs: [
        {
            id: "run-1",
            attempt: 1,
            runtime: "fake",
            sandbox_name: "t-1",
            status: "succeeded" as const,
            started_at: "2026-12-01T10:00:00Z",
            ended_at: "2026-12-01T10:20:00Z",
            exit_reason: null
        }
    ]
};
const events = [
    {
        id: "e2",
        at: "2026-12-01T10:21:00Z",
        kind: "status_changed",
        actor: "github",
        data: { from: "running", to: "review" }
    },
    { id: "e1", at: "2026-12-01T09:00:00Z", kind: "created", actor: "alice", data: {} }
];

function renderPanel(detail = task) {
    mockApi({
        [`GET /api/tasks/${detail.id}`]: detail,
        [`GET /api/tasks/${detail.id}/events`]: events,
        [`POST /api/tasks/${detail.id}/transition`]: { ...detail, status: "cancelled" }
    });
    renderWithProviders(<TaskDetailPanel taskId={detail.id} onClose={vi.fn()} />);
}

describe("TaskDetailPanel", () => {
    afterEach(() => {
        vi.restoreAllMocks();
    });

    it("renders the description as markdown, the links, runs and history", async () => {
        renderPanel();

        expect(await screen.findByRole("heading", { name: "#9 Corriger le cache" })).toBeInTheDocument();
        // Markdown headings are demoted to bold text, under the panel's own heading.
        expect(screen.getByText("Contexte").tagName).toBe("STRONG");
        expect(screen.getByText("expire").tagName).toBe("STRONG");
        expect(screen.getByText("Ajoute un test")).toBeInTheDocument();
        expect(screen.getByRole("link", { name: "#3" })).toHaveAttribute(
            "href",
            "https://github.com/org/demo/pull/3"
        );
        expect(screen.getByText("Tentative 1").closest("li")).toHaveTextContent("Tentative 1 — réussie");

        const history = await screen.findByRole("list", { name: "Historique" });
        const items = within(history).getAllByRole("listitem");
        expect(items[0]).toHaveTextContent("Changement d'état En cours → En review");
        expect(items[1]).toHaveTextContent("Création");
    });

    it("does not render raw HTML from the description", async () => {
        renderPanel({ ...task, description: "<img src=x onerror=alert(1)> texte" });

        await screen.findByRole("heading", { name: "#9 Corriger le cache" });
        expect(document.querySelector("img[src=x]")).toBeNull();
    });

    it("neutralises javascript: links and shows remote images as links", async () => {
        renderPanel({
            ...task,
            description:
                "[clic](javascript:alert(1)) [doc](https://example.org/doc) ![pixel](https://tracker.example/p.gif)"
        });

        await screen.findByRole("heading", { name: "#9 Corriger le cache" });
        expect(screen.getByText("clic").closest("a")?.getAttribute("href") ?? "").not.toMatch(
            /javascript/i
        );
        expect(screen.getByRole("link", { name: "doc" })).toHaveAttribute("target", "_blank");
        expect(document.querySelector("img")).toBeNull();
        expect(screen.getByRole("link", { name: "pixel" })).toHaveAttribute(
            "href",
            "https://tracker.example/p.gif"
        );
    });

    it("offers relaunch (with the feedback dialog) and cancel from review", async () => {
        renderPanel();

        fireEvent.click(await screen.findByRole("button", { name: "Relancer" }));
        expect(await screen.findByLabelText(/Retour pour l'agent \(obligatoire\)/)).toBeInTheDocument();
    });

    it("cancels after confirmation", async () => {
        const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
        renderPanel();

        fireEvent.click(await screen.findByRole("button", { name: "Annuler la tâche" }));

        expect(confirm).toHaveBeenCalled();
        await waitFor(() =>
            expect(apiCalls.filter(call => call.method === "POST").map(call => call.data)).toEqual([
                { to: "cancelled" }
            ])
        );
    });

    it("does nothing when cancellation is not confirmed", async () => {
        vi.spyOn(window, "confirm").mockReturnValue(false);
        renderPanel();

        fireEvent.click(await screen.findByRole("button", { name: "Annuler la tâche" }));
        expect(apiCalls.filter(call => call.method === "POST")).toEqual([]);
    });

    it("offers no action on a done task", async () => {
        renderPanel({ ...task, status: "done", allowed_transitions: [] });

        await screen.findByRole("heading", { name: "#9 Corriger le cache" });
        expect(screen.queryByRole("button", { name: "Relancer" })).not.toBeInTheDocument();
        expect(screen.queryByRole("button", { name: "Annuler la tâche" })).not.toBeInTheDocument();
    });

    it("keeps the history when a poll fails", async () => {
        renderPanel();
        await screen.findByRole("list", { name: "Historique" });
        mockApi({
            [`GET /api/tasks/${task.id}`]: task,
            [`GET /api/tasks/${task.id}/events`]: () => {
                throw apiError(400, "bad_request", "boom");
            }
        });

        expect(await screen.findByText("boom", undefined, { timeout: 4500 })).toBeInTheDocument();
        expect(screen.getByRole("list", { name: "Historique" })).toBeInTheDocument();
    });
});
