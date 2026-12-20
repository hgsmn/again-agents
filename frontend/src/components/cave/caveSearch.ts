export type CaveSearch = { demo?: true };

/** `?demo=1` (or `?demo=true`) switches the cave to demo agents. */
export function validateCaveSearch(search: Record<string, unknown>): CaveSearch {
    const demo = search.demo;
    return demo === 1 || demo === "1" || demo === true || demo === "true" ? { demo: true } : {};
}
