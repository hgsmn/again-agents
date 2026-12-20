import { useQueryClient } from "@tanstack/react-query";
import { getListMemoryEntriesQueryKey, useCreateMemoryEntry, useUpdateMemoryEntry } from "@/api";

/** Refreshes every memory list of the project (all filters) and the proposals badge. */
export function useInvalidateMemory(projectId: string): () => Promise<void> {
    const queryClient = useQueryClient();
    const prefix = getListMemoryEntriesQueryKey(projectId)[0];
    return () => queryClient.invalidateQueries({ queryKey: [prefix] });
}

export function useMemoryMutations(projectId: string) {
    const invalidate = useInvalidateMemory(projectId);
    // Settled, not only success: a 409 means someone else changed the entry, so the list is stale.
    const update = useUpdateMemoryEntry({ mutation: { onSettled: () => invalidate() } });
    const create = useCreateMemoryEntry({ mutation: { onSettled: () => invalidate() } });
    return { update, create };
}
