/**
 * Query string as FastAPI reads it: repeated keys for lists (`status=a&status=b`, not axios' default
 * `status[]=a`), null and undefined values left out.
 */
export function serializeParams(params: Record<string, unknown>): string {
    const search = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
        for (const item of Array.isArray(value) ? value : [value]) {
            if (item === null || item === undefined) continue;
            search.append(key, String(item));
        }
    }
    return search.toString();
}
