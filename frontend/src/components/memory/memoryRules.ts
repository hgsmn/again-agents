/**
 * Memory screen rules (SPEC §8.4, limits of the memory guards §10.5), free of React.
 */
import type { MemoryEntryOut, MemoryKind, MemoryStatus } from "@/api";

export const TITLE_MAX = 200;
export const CONTENT_MAX = 8000;
export const TAGS_MAX = 10;
const TAG = /^[a-z0-9-]{1,30}$/;

/** Default status filter: what still matters (SPEC §8.4). */
export const DEFAULT_STATUSES: readonly MemoryStatus[] = ["proposed", "approved"];
export const ALL_STATUSES: readonly MemoryStatus[] = ["proposed", "approved", "archived"];
export const ALL_KINDS: readonly MemoryKind[] = ["convention", "pitfall", "decision", "episode", "note"];
/** Episodes are written by the orchestrator when a PR is merged, not by hand. */
export const HUMAN_KINDS: readonly MemoryKind[] = ["convention", "pitfall", "decision", "note"];

/** Tags typed as "a, b c": lowercase, deduplicated, order kept; `invalid` lists those the API would refuse. */
export function parseTags(input: string): { tags: string[]; invalid: string[] } {
    const tags = [
        ...new Set(
            input
                .split(/[\s,;]+/)
                .map(tag => tag.trim().toLowerCase())
                .filter(Boolean)
        )
    ];
    return { tags, invalid: tags.filter(tag => !TAG.test(tag)) };
}

export type EntryDraft = { title: string; content: string; tags: string };
export type EntryErrors = Partial<
    Record<"title" | "content" | "tags", "missing" | "too long" | "invalid" | "too many">
>;

export function validateEntry(draft: EntryDraft): EntryErrors {
    const errors: EntryErrors = {};
    const title = draft.title.trim();
    if (!title) errors.title = "missing";
    else if (title.length > TITLE_MAX) errors.title = "too long";
    if (draft.content.length > CONTENT_MAX) errors.content = "too long";
    const { tags, invalid } = parseTags(draft.tags);
    if (invalid.length > 0) errors.tags = "invalid";
    else if (tags.length > TAGS_MAX) errors.tags = "too many";
    return errors;
}

export type EntryAction = "approve" | "edit and approve" | "edit" | "promote" | "archive" | "restore";

/** Actions offered on an entry (SPEC §8.4, §5.7): promotion to the team only once approved. */
export function entryActions(entry: Pick<MemoryEntryOut, "status" | "scope">): EntryAction[] {
    switch (entry.status) {
        case "proposed":
            return ["approve", "edit and approve", "archive"];
        case "approved":
            return entry.scope === "project" ? ["edit", "promote", "archive"] : ["edit", "archive"];
        case "archived":
            return ["restore"];
    }
}

/**
 * Display order: proposals first (they need a decision), then the most recently changed (`updated_at`, so an
 * entry just approved or edited comes up; the API itself orders by creation date).
 */
export function sortEntries<T extends Pick<MemoryEntryOut, "status" | "updated_at">>(
    entries: readonly T[]
): T[] {
    const rank = (status: MemoryStatus) => (status === "proposed" ? 0 : status === "approved" ? 1 : 2);
    return [...entries].sort(
        (a, b) => rank(a.status) - rank(b.status) || b.updated_at.localeCompare(a.updated_at)
    );
}
