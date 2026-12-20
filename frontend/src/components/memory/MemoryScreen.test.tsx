import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { AxiosRequestConfig } from "axios";
import type { MemoryEntryOut } from "@/api";
import { apiCalls, apiError, mockApi } from "@/test/apiMock";
import { makeMemoryEntry, makeProject } from "@/test/fixtures";
import { renderWithProviders } from "@/test/render";
import { MemoryScreen } from "./MemoryScreen";
import { ProposedBadge } from "./ProposedBadge";

vi.mock("@/api/axiosInstance", () => import("@/test/apiMock"));

const project = makeProject();
const listUrl = `GET /api/projects/${project.id}/memory`;

const proposed = makeMemoryEntry({
    id: "e1",
    title: "Piège du cache CI",
    kind: "pitfall",
    status: "proposed",
    source_kind: "agent",
    created_by: "agent:worker",
    source_task_id: "t9",
    approved_by: null,
    approved_at: null,
    tags: ["ci"]
});
const approved = makeMemoryEntry({ id: "e2", title: "Lancer les tests avec uv" });
const teamEntry = makeMemoryEntry({
    id: "e3",
    title: "Style de commit",
    scope: "team",
    kind: "decision"
});
const archived = makeMemoryEntry({ id: "e4", title: "Vieille astuce", status: "archived" });

/** A fake list endpoint honouring the status / kind / q filters, like the backend. */
function listHandler(entries: MemoryEntryOut[]) {
    return (config: AxiosRequestConfig) => {
        const params = (config.params ?? {}) as { status?: string[]; kind?: string; q?: string };
        return entries.filter(
            entry =>
                (!params.status || params.status.includes(entry.status)) &&
                (!params.kind || entry.kind === params.kind) &&
                (!params.q || entry.title.toLowerCase().includes(params.q.toLowerCase()))
        );
    };
}

const listCalls = () =>
    apiCalls.filter(call => call.method === "GET" && call.url === `/api/projects/${project.id}/memory`);
const patches = () => apiCalls.filter(call => call.method === "PATCH");
const card = (title: string) => screen.getByRole("article", { name: title });
const titles = () =>
    within(screen.getByRole("list", { name: "Entrées de mémoire" }))
        .getAllByRole("heading", { level: 2 })
        .map(heading => heading.textContent);

function renderScreen(extra: Record<string, unknown> = {}) {
    mockApi({ [listUrl]: listHandler([approved, teamEntry, proposed, archived]), ...extra });
    return renderWithProviders(<MemoryScreen projectId={project.id} />);
}

describe("MemoryScreen", () => {
    afterEach(() => vi.restoreAllMocks());

    it("lists proposed and approved entries, proposals first, with their provenance", async () => {
        renderScreen();

        await screen.findByText("Piège du cache CI");
        expect(titles()).toEqual(["Piège du cache CI", "Lancer les tests avec uv", "Style de commit"]);
        expect(listCalls()[0].params).toEqual({ status: ["proposed", "approved"] });

        const proposal = card("Piège du cache CI");
        expect(within(proposal).getByText("Proposée")).toBeInTheDocument();
        expect(within(proposal).getByText("Piège")).toBeInTheDocument();
        expect(within(proposal).getByText("ci")).toBeInTheDocument();
        expect(within(proposal).getByText(/Écrite par agent \(agent:worker\)/)).toBeInTheDocument();
        expect(within(proposal).getByRole("link", { name: "tâche d'origine" })).toHaveAttribute(
            "href",
            `/projects/${project.id}/board?task=t9`
        );
        expect(within(card("Style de commit")).getByText("Équipe")).toBeInTheDocument();
        expect(within(card("Lancer les tests avec uv")).getByText("uv run pytest")).toBeInTheDocument();
    });

    it("filters by status, kind and debounced search", async () => {
        renderScreen();
        await screen.findByText("Piège du cache CI");

        fireEvent.click(screen.getByLabelText("Archivée"));
        await screen.findByText("Vieille astuce");
        expect(listCalls().at(-1)?.params).toEqual({ status: ["proposed", "approved", "archived"] });

        fireEvent.click(screen.getByLabelText("Proposée"));
        fireEvent.click(screen.getByLabelText("Approuvée"));
        await waitFor(() => expect(titles()).toEqual(["Vieille astuce"]));

        // The last status cannot be unchecked: an empty filter would silently mean the API default.
        fireEvent.click(screen.getByLabelText("Archivée"));
        expect(screen.getByLabelText("Archivée")).toBeChecked();

        fireEvent.click(screen.getByLabelText("Approuvée"));
        fireEvent.change(screen.getByLabelText("Type"), { target: { value: "decision" } });
        await waitFor(() => expect(titles()).toEqual(["Style de commit"]));
        expect(listCalls().at(-1)?.params).toEqual({
            status: ["approved", "archived"],
            kind: "decision"
        });

        fireEvent.change(screen.getByLabelText("Type"), { target: { value: "" } });
        await waitFor(() => expect(titles()).toHaveLength(3));
        const withQuery = () => listCalls().filter(call => (call.params as { q?: string }).q);
        fireEvent.change(screen.getByLabelText("Rechercher"), { target: { value: "  vie" } });
        fireEvent.change(screen.getByLabelText("Rechercher"), { target: { value: "  vieille " } });
        expect(withQuery()).toHaveLength(0);
        await waitFor(() => expect(titles()).toEqual(["Vieille astuce"]));
        // Debounced: the intermediate "vie" was never sent.
        expect(withQuery()).toHaveLength(1);
        expect(listCalls().at(-1)?.params).toEqual({ status: ["approved", "archived"], q: "vieille" });
    });

    it("shows an empty state", async () => {
        mockApi({ [listUrl]: [] });
        renderWithProviders(<MemoryScreen projectId={project.id} />);
        expect(await screen.findByText("Aucune entrée pour ces filtres.")).toBeInTheDocument();
    });

    it("shows the API error when the list fails", async () => {
        mockApi({
            [listUrl]: () => {
                throw apiError(500, "internal", "Base indisponible");
            }
        });
        renderWithProviders(<MemoryScreen projectId={project.id} />);
        expect(await screen.findByText("Base indisponible", {}, { timeout: 5000 })).toBeInTheDocument();
    });

    it("approves a proposal and refreshes the list", async () => {
        let entries = [proposed, approved];
        renderScreen({
            [listUrl]: (config: AxiosRequestConfig) => listHandler(entries)(config),
            "PATCH /api/memory/e1": (config: AxiosRequestConfig) => {
                entries = [{ ...proposed, status: "approved", approved_by: "alice" }, approved];
                return { ...entries[0], ...(config.data as object) };
            }
        });
        await screen.findByText("Piège du cache CI");
        expect(
            within(card("Lancer les tests avec uv")).queryByRole("button", { name: "Approuver" })
        ).toBeNull();

        fireEvent.click(within(card("Piège du cache CI")).getByRole("button", { name: "Approuver" }));

        await waitFor(() => expect(patches()).toHaveLength(1));
        expect(patches()[0].data).toEqual({ status: "approved" });
        await waitFor(() =>
            expect(within(card("Piège du cache CI")).getByText("Approuvée")).toBeInTheDocument()
        );
        expect(
            within(card("Piège du cache CI")).queryByRole("button", { name: "Approuver" })
        ).toBeNull();
    });

    it("archives after confirmation only", async () => {
        const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
        renderScreen({ "PATCH /api/memory/e2": { ...approved, status: "archived" } });
        await screen.findByText("Lancer les tests avec uv");
        const archive = within(card("Lancer les tests avec uv")).getByRole("button", {
            name: "Archiver"
        });

        fireEvent.click(archive);
        expect(confirm).toHaveBeenCalledTimes(1);
        expect(patches()).toHaveLength(0);

        fireEvent.click(archive);
        await waitFor(() => expect(patches()).toHaveLength(1));
        expect(patches()[0].url).toBe("/api/memory/e2");
        expect(patches()[0].data).toEqual({ status: "archived" });
    });

    it("promotes a project entry to the team, but not a team entry", async () => {
        vi.spyOn(window, "confirm").mockReturnValue(true);
        renderScreen({ "PATCH /api/memory/e2": { ...approved, scope: "team" } });
        await screen.findByText("Lancer les tests avec uv");
        expect(
            within(card("Style de commit")).queryByRole("button", { name: "Promouvoir à l'équipe" })
        ).toBeNull();
        expect(
            within(card("Piège du cache CI")).queryByRole("button", { name: "Promouvoir à l'équipe" })
        ).toBeNull();

        fireEvent.click(
            within(card("Lancer les tests avec uv")).getByRole("button", {
                name: "Promouvoir à l'équipe"
            })
        );

        await waitFor(() => expect(patches()).toHaveLength(1));
        expect(patches()[0].data).toEqual({ scope: "team" });
        expect(window.confirm).toHaveBeenCalledWith(
            expect.stringContaining("ne pourra pas redescendre")
        );
    });

    it("shows the API error when an action is refused", async () => {
        renderScreen({
            "PATCH /api/memory/e1": () => {
                throw apiError(409, "conflict", "Entrée déjà modifiée");
            }
        });
        await screen.findByText("Piège du cache CI");
        fireEvent.click(within(card("Piège du cache CI")).getByRole("button", { name: "Approuver" }));
        expect(
            await within(card("Piège du cache CI")).findByText("Entrée déjà modifiée")
        ).toBeInTheDocument();
    });

    it("edits then approves a proposal from the dialog", async () => {
        renderScreen({ "PATCH /api/memory/e1": { ...proposed, status: "approved" } });
        await screen.findByText("Piège du cache CI");

        fireEvent.click(
            within(card("Piège du cache CI")).getByRole("button", { name: "Modifier puis approuver" })
        );
        const dialog = await screen.findByRole("dialog");
        expect(within(dialog).getByLabelText("Titre")).toHaveValue("Piège du cache CI");
        fireEvent.change(within(dialog).getByLabelText("Titre"), {
            target: { value: "Vider le cache CI" }
        });
        fireEvent.click(within(dialog).getByRole("button", { name: "Enregistrer et approuver" }));

        await waitFor(() => expect(patches()).toHaveLength(1));
        expect(patches()[0].data).toEqual({
            kind: "pitfall",
            title: "Vider le cache CI",
            content: proposed.content,
            tags: ["ci"],
            status: "approved"
        });
        await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    });

    it("creates a manual entry, validating the form first", async () => {
        renderScreen({
            [`POST /api/projects/${project.id}/memory`]: makeMemoryEntry({
                id: "new",
                title: "Nouvelle"
            })
        });
        await screen.findByText("Piège du cache CI");

        fireEvent.click(screen.getByRole("button", { name: "Nouvelle entrée" }));
        const dialog = await screen.findByRole("dialog");
        expect(within(dialog).queryByRole("option", { name: "Épisode" })).toBeNull();
        fireEvent.change(within(dialog).getByLabelText(/^Tags/), { target: { value: "python, c++" } });
        fireEvent.click(within(dialog).getByRole("button", { name: "Enregistrer" }));

        expect(within(dialog).getByText("Le titre est obligatoire.")).toBeInTheDocument();
        expect(within(dialog).getByText(/^Tag invalide/)).toBeInTheDocument();
        expect(apiCalls.filter(call => call.method === "POST")).toHaveLength(0);

        fireEvent.change(within(dialog).getByLabelText(/^Type/), { target: { value: "decision" } });
        fireEvent.change(within(dialog).getByLabelText("Titre"), { target: { value: " Nouvelle " } });
        fireEvent.change(within(dialog).getByLabelText(/^Contenu/), {
            target: { value: "Du *markdown*" }
        });
        fireEvent.change(within(dialog).getByLabelText(/^Tags/), { target: { value: "python, ok" } });
        fireEvent.click(within(dialog).getByRole("button", { name: "Enregistrer" }));

        await waitFor(() => expect(apiCalls.filter(call => call.method === "POST")).toHaveLength(1));
        expect(apiCalls.find(call => call.method === "POST")?.data).toEqual({
            kind: "decision",
            title: "Nouvelle",
            content: "Du *markdown*",
            tags: ["python", "ok"]
        });
        await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    });
    it("refreshes the list and explains when an action is refused as stale", async () => {
        renderScreen({
            "PATCH /api/memory/e1": () => {
                throw apiError(409, "invalid_memory_change", "only an approved entry can be promoted");
            }
        });
        await screen.findByText("Piège du cache CI");
        const before = listCalls().length;
        fireEvent.click(within(card("Piège du cache CI")).getByRole("button", { name: "Approuver" }));

        expect(
            await within(card("Piège du cache CI")).findByText(/Cette entrée a changé entre-temps/)
        ).toBeInTheDocument();
        await waitFor(() => expect(listCalls().length).toBeGreaterThan(before));
    });

    it("translates a secret refused by the API when creating", async () => {
        renderScreen({
            [`POST /api/projects/${project.id}/memory`]: () => {
                throw apiError(
                    422,
                    "secret_detected",
                    "the entry looks like it contains a secret (jwt)"
                );
            }
        });
        await screen.findByText("Piège du cache CI");
        fireEvent.click(screen.getByRole("button", { name: "Nouvelle entrée" }));
        const dialog = await screen.findByRole("dialog");
        fireEvent.change(within(dialog).getByLabelText("Titre"), { target: { value: "Jeton" } });
        fireEvent.click(within(dialog).getByRole("button", { name: "Enregistrer" }));

        expect(await within(dialog).findByText(/ressemble à un secret/)).toBeInTheDocument();
        expect(within(dialog).queryByText(/jwt/)).toBeNull();
        expect(screen.getByRole("dialog")).toBeInTheDocument();
    });

    it("edits an approved entry without changing its status", async () => {
        renderScreen({ "PATCH /api/memory/e2": approved });
        await screen.findByText("Lancer les tests avec uv");

        fireEvent.click(
            within(card("Lancer les tests avec uv")).getByRole("button", { name: "Modifier" })
        );
        const dialog = await screen.findByRole("dialog");
        expect(within(dialog).getByRole("heading", { name: "Modifier l'entrée" })).toBeInTheDocument();
        fireEvent.change(within(dialog).getByLabelText(/^Tags/), { target: { value: "python uv" } });
        fireEvent.click(within(dialog).getByRole("button", { name: "Enregistrer" }));

        await waitFor(() => expect(patches()).toHaveLength(1));
        expect(patches()[0].data).not.toHaveProperty("status");
        expect(patches()[0].data).toMatchObject({ tags: ["python", "uv"] });
    });

    it("restores an archived entry", async () => {
        renderScreen({ "PATCH /api/memory/e4": { ...archived, status: "approved" } });
        await screen.findByText("Piège du cache CI");
        fireEvent.click(screen.getByLabelText("Archivée"));
        await screen.findByText("Vieille astuce");
        expect(within(card("Vieille astuce")).queryByRole("button", { name: "Archiver" })).toBeNull();

        fireEvent.click(within(card("Vieille astuce")).getByRole("button", { name: "Restaurer" }));

        await waitFor(() => expect(patches()).toHaveLength(1));
        expect(patches()[0].data).toEqual({ status: "approved" });
    });

    it("links the source task only when it belongs to this project", async () => {
        const fromElsewhere = makeMemoryEntry({
            id: "e6",
            title: "Venue d'ailleurs",
            scope: "team",
            project_id: null,
            source_task_id: "t-other"
        });
        mockApi({ [listUrl]: [fromElsewhere] });
        renderWithProviders(<MemoryScreen projectId={project.id} />);

        const entry = await screen.findByRole("article", { name: "Venue d'ailleurs" });
        expect(within(entry).getByText(/tâche d'un autre projet/)).toBeInTheDocument();
        expect(within(entry).queryByRole("link")).toBeNull();
    });
});

describe("ProposedBadge", () => {
    it("counts the proposals, with a text for screen readers", async () => {
        mockApi({ [listUrl]: listHandler([proposed, { ...proposed, id: "e5" }, approved]) });
        const { container } = renderWithProviders(<ProposedBadge projectId={project.id} />);

        expect(await screen.findByText(", 2 propositions à valider")).toHaveClass("fr-sr-only");
        expect(container.querySelector(".fr-badge")).toHaveTextContent("2");
        expect(container.querySelector(".fr-badge")).toHaveAttribute("aria-hidden", "true");
        expect(listCalls()[0].params).toEqual({ status: ["proposed"] });
    });

    it("renders nothing without proposals", async () => {
        mockApi({ [listUrl]: listHandler([approved]) });
        const { container, queryClient } = renderWithProviders(<ProposedBadge projectId={project.id} />);
        await waitFor(() =>
            expect(
                queryClient
                    .getQueryCache()
                    .getAll()
                    .every(query => query.state.status === "success")
            ).toBe(true)
        );
        expect(queryClient.getQueryCache().getAll()).toHaveLength(1);
        expect(container).toBeEmptyDOMElement();
    });
});
