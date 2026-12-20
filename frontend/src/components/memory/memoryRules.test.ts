import { describe, expect, it } from "vitest";
import { entryActions, parseTags, sortEntries, validateEntry } from "./memoryRules";

describe("parseTags", () => {
    it("splits on commas and spaces, lowercases and deduplicates", () => {
        expect(parseTags(" Python, tests  ci;python ")).toEqual({
            tags: ["python", "tests", "ci"],
            invalid: []
        });
        expect(parseTags("")).toEqual({ tags: [], invalid: [] });
    });

    it("reports tags the API would refuse", () => {
        expect(parseTags("ok, pas_bon, é").invalid).toEqual(["pas_bon", "é"]);
        expect(parseTags("a".repeat(31)).invalid).toHaveLength(1);
    });
});

describe("validateEntry", () => {
    const valid = { title: "Toujours lancer ruff", content: "", tags: "python" };

    it("accepts a valid entry", () => {
        expect(validateEntry(valid)).toEqual({});
    });

    it("checks title, content and tags against the memory guards", () => {
        expect(validateEntry({ ...valid, title: "   " }).title).toBe("missing");
        expect(validateEntry({ ...valid, title: "x".repeat(201) }).title).toBe("too long");
        expect(validateEntry({ ...valid, content: "x".repeat(8001) }).content).toBe("too long");
        expect(validateEntry({ ...valid, tags: "Avec Espace_" }).tags).toBe("invalid");
        expect(
            validateEntry({ ...valid, tags: Array.from({ length: 11 }, (_, i) => `t${i}`).join(",") })
                .tags
        ).toBe("too many");
    });
});

describe("entryActions", () => {
    it("lets proposals be approved, edited then approved, or archived", () => {
        expect(entryActions({ status: "proposed", scope: "project" })).toEqual([
            "approve",
            "edit and approve",
            "archive"
        ]);
    });

    it("promotes to the team only approved project entries", () => {
        expect(entryActions({ status: "approved", scope: "project" })).toContain("promote");
        expect(entryActions({ status: "approved", scope: "team" })).not.toContain("promote");
        expect(entryActions({ status: "proposed", scope: "project" })).not.toContain("promote");
    });

    it("only restores archived entries", () => {
        expect(entryActions({ status: "archived", scope: "team" })).toEqual(["restore"]);
    });
});

describe("sortEntries", () => {
    it("puts proposals first, then the most recent", () => {
        const entries = [
            { id: "a", status: "approved" as const, updated_at: "2026-12-03T00:00:00Z" },
            { id: "b", status: "proposed" as const, updated_at: "2026-12-01T00:00:00Z" },
            { id: "c", status: "approved" as const, updated_at: "2026-12-04T00:00:00Z" },
            { id: "d", status: "archived" as const, updated_at: "2026-12-05T00:00:00Z" }
        ];
        expect(sortEntries(entries).map(entry => entry.id)).toEqual(["b", "c", "a", "d"]);
    });
});
