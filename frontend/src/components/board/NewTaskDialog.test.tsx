import { describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { apiCalls, apiError, mockApi } from "@/test/apiMock";
import { makeProject, makeTask } from "@/test/fixtures";
import { renderWithProviders } from "@/test/render";
import { NewTaskDialog } from "./NewTaskDialog";

vi.mock("@/api/axiosInstance", () => import("@/test/apiMock"));

const project = makeProject({
    repositories: [
        { id: "r1", full_name: "org/api", github_repo_id: 1, default_branch: "main" },
        { id: "r2", full_name: "org/front", github_repo_id: 2, default_branch: "main" }
    ]
});
const createUrl = `POST /api/projects/${project.id}/tasks`;

function open(onClose = vi.fn()) {
    renderWithProviders(
        <NewTaskDialog
            open
            onClose={onClose}
            projectId={project.id}
            repositories={project.repositories}
        />
    );
    return onClose;
}

const field = (label: RegExp) => screen.findByLabelText(label);
const posts = () => apiCalls.filter(call => call.method === "POST");

describe("NewTaskDialog", () => {
    it("offers the project's repositories and the worker role by default", async () => {
        mockApi({});
        open();

        const repository = await field(/^Dépôt/);
        expect(repository).toHaveValue("r1");
        expect(screen.getAllByRole("option").map(option => option.textContent)).toEqual([
            "org/api",
            "org/front"
        ]);
        expect(await field(/^Rôle de l'agent/)).toHaveValue("worker");
    });

    it("requires a title and a valid role before calling the API", async () => {
        mockApi({});
        const onClose = open();

        fireEvent.change(await field(/^Rôle de l'agent/), { target: { value: "Pas Bon" } });
        fireEvent.click(screen.getByRole("button", { name: "Créer la tâche" }));

        expect(await screen.findByText("Le titre est obligatoire.")).toBeInTheDocument();
        expect(screen.getByText(/^Rôle invalide/)).toBeInTheDocument();
        expect(posts()).toEqual([]);
        expect(onClose).not.toHaveBeenCalled();
    });

    it("creates the task with title, markdown description, repository and role", async () => {
        mockApi({ [createUrl]: makeTask() });
        const onClose = open();

        fireEvent.change(await field(/^Titre/), { target: { value: "  Ajouter la pagination  " } });
        fireEvent.change(await field(/^Description/), {
            target: { value: "## But\n- paginer `/items`" }
        });
        fireEvent.change(await field(/^Dépôt/), { target: { value: "r2" } });
        fireEvent.change(await field(/^Rôle de l'agent/), { target: { value: "reviewer" } });
        fireEvent.click(screen.getByRole("button", { name: "Créer la tâche" }));

        await waitFor(() => expect(onClose).toHaveBeenCalled());
        expect(posts()).toHaveLength(1);
        expect(posts()[0].url).toBe(`/api/projects/${project.id}/tasks`);
        expect(posts()[0].data).toEqual({
            title: "Ajouter la pagination",
            description: "## But\n- paginer `/items`",
            repository_id: "r2",
            role: "reviewer"
        });
    });

    it("shows the API error and stays open", async () => {
        mockApi({
            [createUrl]: () => {
                throw apiError(404, "not_found", "repository not found");
            }
        });
        const onClose = open();

        fireEvent.change(await field(/^Titre/), { target: { value: "Tâche" } });
        fireEvent.click(screen.getByRole("button", { name: "Créer la tâche" }));

        expect(await screen.findByText("repository not found")).toBeInTheDocument();
        expect(onClose).not.toHaveBeenCalled();
    });
});
