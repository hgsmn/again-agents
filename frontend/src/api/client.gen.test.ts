import { describe, expect, it } from "vitest";
import * as api from "./client.gen";

describe("generated API client", () => {
    it("exposes the task operations", () => {
        for (const name of [
            "useListTasks",
            "useGetTask",
            "useCreateTask",
            "useUpdateTask",
            "useTransitionTask",
            "useListTaskEvents"
        ]) {
            expect(api).toHaveProperty(name);
        }
    });
});
