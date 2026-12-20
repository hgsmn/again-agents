import { describe, expect, it } from "vitest";
import { apiError } from "@/test/apiMock";
import { shouldRetry } from "./queryClient";

describe("shouldRetry", () => {
    it("never retries client errors", () => {
        for (const status of [400, 401, 403, 404, 409, 422]) {
            expect(shouldRetry(0, apiError(status, "x", "x"))).toBe(false);
        }
    });

    it("retries server and network errors a few times", () => {
        expect(shouldRetry(0, apiError(503, "x", "x"))).toBe(true);
        expect(shouldRetry(2, new Error("Network Error"))).toBe(true);
        expect(shouldRetry(3, new Error("Network Error"))).toBe(false);
    });
});
