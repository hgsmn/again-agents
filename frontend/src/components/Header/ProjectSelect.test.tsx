import { describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { apiCalls, mockApi } from "@/test/apiMock";
import { makeProject } from "@/test/fixtures";
import { renderWithProviders } from "@/test/render";
import { ProjectSelect } from "./ProjectSelect";
import { currentScreen } from "./currentScreen";

vi.mock("@/api/axiosInstance", () => import("@/test/apiMock"));

const alpha = makeProject({
    id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    name: "Alpha",
    team_slug: "equipe-b"
});
const beta = makeProject({
    id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
    name: "Beta",
    team_slug: "equipe-a"
});

describe("ProjectSelect", () => {
    it("lists the visible projects by team and opens the selected project's board", async () => {
        mockApi({ "GET /api/projects": [alpha, beta] });
        const { router } = renderWithProviders(<ProjectSelect />);

        const select = await screen.findByRole("combobox", { name: "Projet" });
        expect(screen.getAllByRole("option").map(option => option.textContent)).toEqual([
            "Tous les projets",
            "equipe-a / Beta",
            "equipe-b / Alpha"
        ]);

        fireEvent.change(select, { target: { value: beta.id } });
        await waitFor(() => expect(router.state.location.pathname).toBe(`/projects/${beta.id}/board`));

        fireEvent.change(screen.getByRole("combobox", { name: "Projet" }), { target: { value: "" } });
        await waitFor(() => expect(router.state.location.pathname).toBe("/"));
    });

    it("selects the project of the current page and keeps its screen when switching", async () => {
        mockApi({ "GET /api/projects": [alpha, beta] });
        const { router } = renderWithProviders(<ProjectSelect />, { path: `/projects/${beta.id}/cave` });

        const select = await screen.findByRole("combobox", { name: "Projet" });
        expect(select).toHaveValue(beta.id);

        fireEvent.change(select, { target: { value: alpha.id } });
        await waitFor(() => expect(router.state.location.pathname).toBe(`/projects/${alpha.id}/cave`));
    });

    it("renders nothing without visible projects", async () => {
        mockApi({ "GET /api/projects": [] });
        const { queryClient } = renderWithProviders(<ProjectSelect />);

        await waitFor(() =>
            expect(queryClient.getQueryState(["/api/projects"])?.status).toBe("success")
        );
        expect(apiCalls).toHaveLength(1);
        expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    });
});

describe("currentScreen", () => {
    it("reads the project screen from the path, board by default", () => {
        expect(currentScreen("/projects/x/memory")).toBe("memory");
        expect(currentScreen("/projects/x/cave")).toBe("cave");
        expect(currentScreen("/projects/x/board")).toBe("board");
        expect(currentScreen("/projects/x")).toBe("board");
        expect(currentScreen("/cave")).toBe("board");
    });
});
