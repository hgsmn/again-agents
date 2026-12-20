import { beforeEach, describe, expect, it, vi } from "vitest";
import { screen, within } from "@testing-library/react";
import { apiCalls, apiError, mockApi } from "@/test/apiMock";
import { makeProject } from "@/test/fixtures";
import { renderWithProviders } from "@/test/render";
import { ProjectList } from "./ProjectList";

vi.mock("@/api/axiosInstance", () => import("@/test/apiMock"));

const alpha = makeProject({
    id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    name: "Alpha",
    team_slug: "equipe-b",
    task_counts: { todo: 2, running: 1, review: 3, cancelled: 4 }
});
const beta = makeProject({
    id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
    name: "Beta",
    team_slug: "equipe-a",
    provisioning_status: "error",
    provisioning_error: "LiteLLM unreachable",
    repositories: []
});

describe("ProjectList", () => {
    beforeEach(() => {
        mockApi({});
    });

    it("shows one card per visible project, sorted by team then name", async () => {
        mockApi({ "GET /api/projects": [alpha, beta] });
        renderWithProviders(<ProjectList />);

        const titles = await screen.findAllByRole("heading", { level: 2 });
        expect(titles.map(title => title.textContent)).toEqual(["Beta", "Alpha"]);
    });

    it("shows the task counters of the board columns, missing states as zero", async () => {
        mockApi({ "GET /api/projects": [alpha] });
        renderWithProviders(<ProjectList />);

        const counts = await screen.findByRole("list", { name: "Tâches par état" });
        // `cancelled` is not a board column.
        expect(
            within(counts)
                .getAllByRole("listitem")
                .map(item => item.textContent)
        ).toEqual(["2 À faire", "1 En cours", "3 En review", "0 À décider", "0 Terminé"]);
    });

    it("shows the provisioning status and error, and the repositories", async () => {
        mockApi({ "GET /api/projects": [alpha, beta] });
        renderWithProviders(<ProjectList />);

        expect(await screen.findByText("Prêt")).toBeInTheDocument();
        expect(screen.getByText("Provisionnement en erreur")).toBeInTheDocument();
        expect(screen.getByText("LiteLLM unreachable")).toBeInTheDocument();
        expect(screen.getByText("org/demo")).toBeInTheDocument();
        expect(screen.getByText("Aucun dépôt")).toBeInTheDocument();
    });

    it("links each card to the project's screens", async () => {
        mockApi({ "GET /api/projects": [alpha] });
        renderWithProviders(<ProjectList />);

        const title = await screen.findByRole("link", { name: "Alpha" });
        expect(title).toHaveAttribute("href", `/projects/${alpha.id}/board`);
        expect(screen.getByRole("link", { name: "Kanban" })).toHaveAttribute(
            "href",
            `/projects/${alpha.id}/board`
        );
        expect(screen.getByRole("link", { name: "Caverne" })).toHaveAttribute(
            "href",
            `/projects/${alpha.id}/cave`
        );
        expect(screen.getByRole("link", { name: "Mémoire" })).toHaveAttribute(
            "href",
            `/projects/${alpha.id}/memory`
        );
    });

    it("says so when no project is visible", async () => {
        mockApi({ "GET /api/projects": [] });
        renderWithProviders(<ProjectList />);

        expect(await screen.findByText(/Aucun projet visible/)).toBeInTheDocument();
    });

    it("shows the API error message", async () => {
        mockApi({
            "GET /api/projects": () => {
                throw apiError(500, "internal_error", "database unavailable");
            }
        });
        renderWithProviders(<ProjectList />);

        expect(await screen.findByText("Impossible de charger les projets")).toBeInTheDocument();
        expect(screen.getByText("database unavailable")).toBeInTheDocument();
        // Server errors are retried (app policy) before giving up.
        expect(apiCalls).toHaveLength(4);
    });
});
