import { describe, expect, it, vi } from "vitest";
import { act, fireEvent, screen } from "@testing-library/react";
import { apiCalls, apiError, mockApi } from "@/test/apiMock";
import { makeMemoryEntry, makeProject } from "@/test/fixtures";
import { renderWithProviders } from "@/test/render";
import { ProjectLayout } from "./ProjectLayout";

vi.mock("@/api/axiosInstance", () => import("@/test/apiMock"));

const project = makeProject({ name: "Alpha", team_slug: "equipe-a" });

describe("ProjectLayout", () => {
    it("shows the project name, its team and the screen tabs", async () => {
        mockApi({ [`GET /api/projects/${project.id}`]: project });
        renderWithProviders(
            <ProjectLayout projectId={project.id}>
                <p>contenu</p>
            </ProjectLayout>,
            { path: `/projects/${project.id}/board` }
        );

        expect(await screen.findByRole("heading", { level: 1, name: "Alpha" })).toBeInTheDocument();
        expect(screen.getByText("equipe-a")).toBeInTheDocument();
        expect(screen.getByText("contenu")).toBeInTheDocument();

        const tabs = screen.getByRole("navigation", { name: "Écrans du projet" });
        expect(tabs).toBeInTheDocument();
        expect(screen.getByRole("link", { name: "Kanban" })).toHaveAttribute("aria-current", "page");
        expect(screen.getByRole("link", { name: "Caverne" })).not.toHaveAttribute("aria-current");
        expect(screen.getByRole("link", { name: "Mémoire" })).toHaveAttribute(
            "href",
            `/projects/${project.id}/memory`
        );
    });

    it("shows the number of memory proposals on the memory tab", async () => {
        mockApi({
            [`GET /api/projects/${project.id}`]: project,
            [`GET /api/projects/${project.id}/memory`]: [
                makeMemoryEntry({ id: "p1", status: "proposed" }),
                makeMemoryEntry({ id: "p2", status: "proposed" })
            ]
        });
        renderWithProviders(
            <ProjectLayout projectId={project.id}>
                <p>contenu</p>
            </ProjectLayout>,
            { path: `/projects/${project.id}/board` }
        );

        expect(
            await screen.findByRole("link", { name: /^Mémoire\s*, 2 propositions à valider$/ })
        ).toHaveAttribute("href", `/projects/${project.id}/memory`);
        const memoryCall = apiCalls.find(call => call.url === `/api/projects/${project.id}/memory`);
        expect(memoryCall?.params).toEqual({ status: ["proposed"] });
    });

    it("says the project is not found on 404 (other team or unknown)", async () => {
        mockApi({
            [`GET /api/projects/${project.id}`]: () => {
                throw apiError(404, "not_found", "project not found");
            }
        });
        renderWithProviders(
            <ProjectLayout projectId={project.id}>
                <p>contenu</p>
            </ProjectLayout>,
            { path: `/projects/${project.id}/board` }
        );

        expect(await screen.findByText("Projet introuvable")).toBeInTheDocument();
        expect(screen.queryByText("contenu")).not.toBeInTheDocument();
        expect(screen.getByRole("link", { name: "Retour aux projets" })).toHaveAttribute("href", "/");
        // A 404 is final: no retry, so the message shows at once.
        expect(apiCalls).toHaveLength(1);
    });

    it("treats a malformed project id (422) as not found", async () => {
        mockApi({
            "GET /api/projects/pas-un-uuid": () => {
                throw apiError(422, "validation_error", "project_id: Input should be a valid UUID");
            }
        });
        renderWithProviders(
            <ProjectLayout projectId="pas-un-uuid">
                <p>contenu</p>
            </ProjectLayout>,
            { path: "/projects/pas-un-uuid/board" }
        );

        expect(await screen.findByText("Projet introuvable")).toBeInTheDocument();
        expect(screen.queryByText(/valid UUID/)).not.toBeInTheDocument();
    });

    it("shows a loading state, then the API message of other errors", async () => {
        mockApi({
            [`GET /api/projects/${project.id}`]: () => {
                throw apiError(503, "unavailable", "database unavailable");
            }
        });
        renderWithProviders(
            <ProjectLayout projectId={project.id}>
                <p>contenu</p>
            </ProjectLayout>,
            { path: `/projects/${project.id}/board` }
        );

        expect(await screen.findByRole("status")).toHaveTextContent("Chargement du projet…");
        expect(await screen.findByText("Impossible de charger le projet")).toBeInTheDocument();
        expect(screen.getByText("database unavailable")).toBeInTheDocument();
        expect(screen.queryByText("contenu")).not.toBeInTheDocument();
    });

    it("keeps the screen (and unsaved input) when a background refresh fails", async () => {
        mockApi({ [`GET /api/projects/${project.id}`]: project });
        const { queryClient } = renderWithProviders(
            <ProjectLayout projectId={project.id}>
                <input aria-label="brouillon" />
            </ProjectLayout>,
            { path: `/projects/${project.id}/board` }
        );
        const draft = await screen.findByLabelText("brouillon");
        fireEvent.change(draft, { target: { value: "en cours" } });

        mockApi({
            [`GET /api/projects/${project.id}`]: () => {
                throw apiError(503, "unavailable", "database unavailable");
            }
        });
        await act(async () => {
            await queryClient.invalidateQueries();
            // Observers are notified in a later task.
            await new Promise(resolve => setTimeout(resolve, 20));
        });

        expect(queryClient.getQueryState([`/api/projects/${project.id}`])?.status).toBe("error");
        expect(screen.getByLabelText("brouillon")).toBe(draft);
        expect(draft).toHaveValue("en cours");
    });

    it("leaves the screen when the project is no longer visible", async () => {
        mockApi({ [`GET /api/projects/${project.id}`]: project });
        const { queryClient } = renderWithProviders(
            <ProjectLayout projectId={project.id}>
                <p>contenu</p>
            </ProjectLayout>,
            { path: `/projects/${project.id}/board` }
        );
        await screen.findByText("contenu");

        mockApi({});
        await act(async () => {
            await queryClient.invalidateQueries();
            // Observers are notified in a later task.
            await new Promise(resolve => setTimeout(resolve, 20));
        });

        expect(await screen.findByText("Projet introuvable")).toBeInTheDocument();
        expect(screen.queryByText("contenu")).not.toBeInTheDocument();
    });
});
