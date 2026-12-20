import { describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { apiCalls, apiError, mockApi } from "@/test/apiMock";
import { makeTask } from "@/test/fixtures";
import { renderWithProviders } from "@/test/render";
import { RelaunchDialog } from "./RelaunchDialog";

vi.mock("@/api/axiosInstance", () => import("@/test/apiMock"));

const inReview = makeTask({ number: 7, status: "review" });
const toDecide = makeTask({ number: 8, status: "needs_decision" });
const transitionUrl = (id: string) => `POST /api/tasks/${id}/transition`;
const posts = () => apiCalls.filter(call => call.method === "POST");

describe("RelaunchDialog", () => {
    it("requires feedback when relaunching from review", async () => {
        mockApi({ [transitionUrl(inReview.id)]: { ...inReview, status: "todo" } });
        const onClose = vi.fn();
        renderWithProviders(<RelaunchDialog task={inReview} onClose={onClose} />);

        expect(await screen.findByText("Relancer la tâche #7")).toBeInTheDocument();
        const feedback = screen.getByLabelText(/Retour pour l'agent \(obligatoire\)/);
        fireEvent.change(feedback, { target: { value: "   " } });
        fireEvent.click(screen.getByRole("button", { name: "Relancer" }));

        expect(await screen.findByText(/Un retour est obligatoire/)).toBeInTheDocument();
        expect(posts()).toEqual([]);
        expect(onClose).not.toHaveBeenCalled();
    });

    it("sends the feedback with the relaunch to todo", async () => {
        mockApi({ [transitionUrl(inReview.id)]: { ...inReview, status: "todo" } });
        const onClose = vi.fn();
        renderWithProviders(<RelaunchDialog task={inReview} onClose={onClose} />);

        fireEvent.change(await screen.findByLabelText(/Retour pour l'agent/), {
            target: { value: " Les tests échouent sur Python 3.12. " }
        });
        fireEvent.click(screen.getByRole("button", { name: "Relancer" }));

        await waitFor(() => expect(onClose).toHaveBeenCalled());
        expect(posts().map(call => call.data)).toEqual([
            { to: "todo", feedback: "Les tests échouent sur Python 3.12." }
        ]);
    });

    it("makes feedback optional from needs_decision", async () => {
        mockApi({ [transitionUrl(toDecide.id)]: { ...toDecide, status: "todo" } });
        const onClose = vi.fn();
        renderWithProviders(<RelaunchDialog task={toDecide} onClose={onClose} />);

        expect(await screen.findByLabelText(/Retour pour l'agent \(facultatif\)/)).toBeInTheDocument();
        fireEvent.click(screen.getByRole("button", { name: "Relancer" }));

        await waitFor(() => expect(onClose).toHaveBeenCalled());
        expect(posts().map(call => call.data)).toEqual([{ to: "todo", feedback: null }]);
    });

    it("shows a refused transition (409) and stays open", async () => {
        mockApi({
            [transitionUrl(inReview.id)]: () => {
                throw apiError(409, "invalid_transition", "cannot move from done to todo");
            }
        });
        const onClose = vi.fn();
        renderWithProviders(<RelaunchDialog task={inReview} onClose={onClose} />);

        fireEvent.change(await screen.findByLabelText(/Retour pour l'agent/), {
            target: { value: "encore" }
        });
        fireEvent.click(screen.getByRole("button", { name: "Relancer" }));

        expect(await screen.findByText("cannot move from done to todo")).toBeInTheDocument();
        expect(onClose).not.toHaveBeenCalled();
    });

    it("is closed without a task", () => {
        mockApi({});
        renderWithProviders(<RelaunchDialog task={undefined} onClose={vi.fn()} />);
        expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
});
