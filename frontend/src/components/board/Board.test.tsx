import { describe, expect, it, vi } from "vitest";
import { act, fireEvent, screen, within } from "@testing-library/react";
import { apiError, mockApi } from "@/test/apiMock";
import { makeProject, makeTask } from "@/test/fixtures";
import { renderWithProviders } from "@/test/render";
import { Board } from "./Board";

vi.mock("@/api/axiosInstance", () => import("@/test/apiMock"));

const project = makeProject();
const tasks = [
    makeTask({ id: "t2", number: 2, title: "Deuxième", position: 2 }),
    makeTask({ id: "t1", number: 1, title: "Première", position: 1 }),
    makeTask({
        id: "t3",
        number: 3,
        title: "Avec PR",
        status: "review",
        pr_number: 12,
        pr_url: "https://github.com/org/demo/pull/12",
        github_issue_number: 5,
        github_issue_url: "https://github.com/org/demo/issues/5",
        attempts: 2,
        role: "reviewer"
    }),
    makeTask({ id: "t4", number: 4, title: "En cours", status: "running" }),
    makeTask({ id: "t5", number: 5, title: "Abandonnée", status: "cancelled" })
];
const agents = [
    {
        run_id: "r",
        task_id: "t4",
        task_number: 4,
        task_title: "En cours",
        project_id: project.id,
        project_slug: project.slug,
        role: "worker",
        status: "running",
        activity: "working",
        started_at: null
    }
];

function renderBoard(onOpenTask = vi.fn()) {
    mockApi({ [`GET /api/projects/${project.id}/tasks`]: tasks, "GET /api/agents": agents });
    const { queryClient } = renderWithProviders(
        <Board projectId={project.id} repositories={project.repositories} onOpenTask={onOpenTask} />
    );
    return { onOpenTask, queryClient };
}

const column = (name: string) => screen.getByRole("region", { name: new RegExp(`^${name}`) });

describe("Board", () => {
    it("shows the five columns with their cards in position order", async () => {
        renderBoard();

        await screen.findByText("Première");
        expect(screen.getAllByRole("heading", { level: 2 }).map(heading => heading.textContent)).toEqual(
            ["À faire 2", "En cours 1", "En review 1", "À décider 0", "Terminé 0"]
        );
        const cards = within(column("À faire")).getAllByRole("listitem");
        expect(
            cards.map(
                card => within(card).getByRole("button", { name: /^(Première|Deuxième)$/ }).textContent
            )
        ).toEqual(["Première", "Deuxième"]);
        // Keyboard dragging goes through a dedicated handle per card.
        expect(
            within(cards[0]).getByRole("button", { name: "Déplacer la tâche #1 Première" })
        ).toHaveAttribute("aria-roledescription", "sortable");
    });

    it("keeps cancelled tasks in a collapsible panel", async () => {
        renderBoard();

        const summary = await screen.findByText("Annulées (1)");
        expect(summary.closest("details")).not.toHaveAttribute("open");
        expect(
            within(summary.closest("details") as HTMLElement).getByText("Abandonnée")
        ).toBeInTheDocument();
    });

    it("shows number, repository, role, issue, PR, attempts and agent activity on cards", async () => {
        renderBoard();

        const review = within(await screen.findByRole("region", { name: /^En review/ }));
        expect(review.getByText("#3")).toBeInTheDocument();
        expect(review.getByText("reviewer")).toBeInTheDocument();
        expect(review.getByText("org/demo")).toBeInTheDocument();
        expect(review.getByTitle("Issue GitHub #5")).toHaveAttribute(
            "href",
            "https://github.com/org/demo/issues/5"
        );
        expect(review.getByRole("link", { name: "PR #12" })).toHaveAttribute(
            "href",
            "https://github.com/org/demo/pull/12"
        );
        expect(review.getByText("2 tentatives")).toBeInTheDocument();
        expect(within(column("En cours")).getByText("travaille")).toBeInTheDocument();
    });

    it("opens the task detail from a card", async () => {
        const { onOpenTask } = renderBoard();

        fireEvent.click(await screen.findByRole("button", { name: "Avec PR" }));
        expect(onOpenTask).toHaveBeenCalledWith("t3");
    });

    it("keeps the board when a later poll fails", async () => {
        const { queryClient } = renderBoard();
        await screen.findByText("Première");
        mockApi({
            [`GET /api/projects/${project.id}/tasks`]: () => {
                throw apiError(400, "bad_request", "boom");
            },
            "GET /api/agents": agents
        });
        // What the 3 s poll does.
        await act(() => queryClient.refetchQueries());

        expect(await screen.findByText(/Rafraîchissement impossible/)).toBeInTheDocument();
        expect(screen.getByText("Première")).toBeInTheDocument();
    });

    it("opens the new task form", async () => {
        renderBoard();

        fireEvent.click(await screen.findByRole("button", { name: "Nouvelle tâche" }));
        expect(await screen.findByRole("dialog")).toHaveTextContent("Nouvelle tâche");
    });
});
