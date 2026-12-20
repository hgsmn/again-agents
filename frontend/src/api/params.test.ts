import { describe, expect, it } from "vitest";
import { serializeParams } from "./params";

describe("serializeParams", () => {
    it("repeats keys for lists, as FastAPI expects", () => {
        expect(serializeParams({ status: ["proposed", "approved"], kind: "pitfall" })).toBe(
            "status=proposed&status=approved&kind=pitfall"
        );
    });

    it("drops null and undefined values and encodes text", () => {
        expect(
            serializeParams({ q: "cache & tests", kind: null, project_id: undefined, status: [] })
        ).toBe("q=cache+%26+tests");
    });
});
